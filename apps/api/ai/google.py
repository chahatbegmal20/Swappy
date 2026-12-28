"""The single client for Google's Gemini Developer API.

Uses Google's documented REST endpoints (generateContent and Interactions) over httpx,
so retries, timeouts and error mapping are handled in one place. The key is sent in a
header and never appears in a URL or a log line.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from apps.api.studio.config import studio_settings

logger = logging.getLogger(__name__)
ROOT = "https://generativelanguage.googleapis.com/v1beta"
INTERACTIONS = f"{ROOT}/interactions"
INLINE_LIMIT = 18 * 1024 * 1024


class GoogleAIError(Exception):
    def __init__(self, message: str, *, code: str = "provider", retryable: bool = False, charged: bool = False, status: int = 0):
        super().__init__(message)
        self.code, self.retryable, self.charged, self.status = code, retryable, charged, status


@dataclass
class Media:
    data: bytes
    mime: str
    label: str = ""


@dataclass
class Reply:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    media: list[Media] = field(default_factory=list)
    duration_ms: int = 0


def configured() -> bool:
    return bool(studio_settings.provider_key("gemini"))


def _scrub(text: str) -> str:
    key = studio_settings.provider_key("gemini")
    return text.replace(key, "***") if key else text


def error_for(response: httpx.Response, model: str = "") -> GoogleAIError:
    status = response.status_code
    try:
        body = response.json()
        body = body[0] if isinstance(body, list) and body else body
        detail = str((body.get("error") or {}).get("message") or "")
    except (ValueError, AttributeError):
        detail = ""
    detail = _scrub(detail)[:300]
    logger.warning("Gemini %s returned %s: %s", model or "request", status, detail)
    low = detail.lower()
    if status == 402 or "prepay" in low or "credits are depleted" in low or "billing" in low:
        return GoogleAIError("Google Gemini needs billing or credits on its API project. Check billing in Google AI Studio.", code="billing", status=status)
    if status in {401, 403} or "api key" in low:
        return GoogleAIError("Google Gemini rejected the server's API key. Check GEMINI_API_KEY and that the Gemini API is enabled.", code="auth", status=status)
    if status == 404:
        return GoogleAIError(f"The Google model {model or 'requested'} isn't available to this API project.", code="model", status=status)
    if status == 429:
        if "limit: 0" in low or "free_tier" in low or "free tier" in low:
            return GoogleAIError("This Google model needs a paid Gemini API tier on the project behind GEMINI_API_KEY.", code="billing", status=status)
        return GoogleAIError("Google Gemini is rate limiting requests. Try again in a minute.", code="rate_limit", retryable=True, status=status)
    if status >= 500:
        return GoogleAIError("Google Gemini is having problems. Try again shortly.", code="unavailable", retryable=True, status=status)
    return GoogleAIError("Google Gemini refused this request. Its safety rules or limits may not allow it.", code="refused", status=status)


async def call(method: str, url: str, *, model: str = "", timeout: float | None = None, retries: int = 2, **kwargs: Any) -> httpx.Response:
    """One request with bounded retries for rate limits and server errors."""
    key = studio_settings.provider_key("gemini")
    if not key:
        raise GoogleAIError("Google Gemini isn't connected on this server. Set GEMINI_API_KEY on the API.", code="not_configured")
    wait = timeout or studio_settings.GEMINI_TIMEOUT_SECONDS
    for attempt in range(retries + 1):
        try:
            async with httpx.AsyncClient(timeout=wait) as client:
                response = await client.request(method, url, headers={"x-goog-api-key": key}, **kwargs)
        except httpx.TimeoutException as exc:
            raise GoogleAIError("Google Gemini took too long to answer.", code="timeout", charged=method == "POST") from exc
        except httpx.ConnectError as exc:
            if attempt < retries:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            raise GoogleAIError("Google Gemini could not be reached.", code="network", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise GoogleAIError("The connection to Google Gemini dropped.", code="network", charged=method == "POST") from exc
        if response.status_code < 400:
            return response
        error = error_for(response, model)
        if error.retryable and attempt < retries:
            after = response.headers.get("retry-after", "")
            delay = min(10.0, float(after)) if re.fullmatch(r"\d+(\.\d+)?", after) else 2.0 * (attempt + 1)
            await asyncio.sleep(delay)
            continue
        raise error
    raise GoogleAIError("Google Gemini could not be reached.", code="network")


_discovered: tuple[float, dict[str, dict[str, Any]]] | None = None


async def discover(force: bool = False) -> dict[str, dict[str, Any]]:
    """Models this key can see, cached for 15 minutes."""
    global _discovered
    if _discovered and not force and time.monotonic() - _discovered[0] < 900:
        return _discovered[1]
    response = await call("GET", f"{ROOT}/models", params={"pageSize": 1000}, timeout=15, retries=0)
    found = {m["name"].removeprefix("models/"): m for m in response.json().get("models", [])}
    _discovered = (time.monotonic(), found)
    return found


def _parts(prompt: str, media: list[Media]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    total = 0
    for item in media:
        total += len(item.data)
        if total > INLINE_LIMIT:
            raise GoogleAIError("The media prepared for analysis is too large to send.", code="too_large")
        if item.label:
            parts.append({"text": item.label})
        parts.append({"inline_data": {"mime_type": item.mime, "data": base64.b64encode(item.data).decode()}})
    parts.append({"text": prompt})
    return parts


def _reply(body: dict[str, Any], model: str, started: float) -> Reply:
    candidates = body.get("candidates") or []
    if not candidates:
        raise GoogleAIError("Google Gemini's safety rules blocked this request.", code="blocked", charged=True)
    content = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in content if not p.get("thought"))
    media = []
    for p in content:
        blob = p.get("inlineData") or p.get("inline_data")
        if blob and blob.get("data") and not p.get("thought"):
            media.append(Media(base64.b64decode(blob["data"]), blob.get("mimeType") or blob.get("mime_type") or ""))
    usage = body.get("usageMetadata") or {}
    return Reply(
        text=text, model=body.get("modelVersion") or model, input_tokens=int(usage.get("promptTokenCount") or 0),
        output_tokens=int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0),
        media=media, duration_ms=int((time.monotonic() - started) * 1000),
    )


async def generate(
    model: str, prompt: str, *, system: str = "", media: list[Media] | None = None, json_output: bool = False,
    max_tokens: int = 8192, config: dict[str, Any] | None = None, retries: int = 2,
) -> Reply:
    started = time.monotonic()
    generation: dict[str, Any] = {"maxOutputTokens": max_tokens, **(config or {})}
    if json_output:
        generation["responseMimeType"] = "application/json"
    body: dict[str, Any] = {"contents": [{"role": "user", "parts": _parts(prompt, media or [])}], "generationConfig": generation}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    response = await call("POST", f"{ROOT}/models/{model}:generateContent", model=model, json=body, retries=retries)
    return _reply(response.json(), model, started)


def parse_json(text: str) -> dict[str, Any]:
    raw = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.S)
    if fence:
        raw = fence.group(1)
    start, end = raw.find("{"), raw.rfind("}")
    try:
        value = json.loads(raw[start:end + 1])
    except ValueError as exc:
        raise GoogleAIError("Google Gemini returned an unreadable answer. Try again.", code="format", charged=True) from exc
    if not isinstance(value, dict):
        raise GoogleAIError("Google Gemini returned an unreadable answer. Try again.", code="format", charged=True)
    return value


async def image(model: str, prompt: str, aspect: str, references: list[Media], size: str = "1K") -> Reply:
    reply = await generate(model, prompt, media=references, max_tokens=8192, retries=0, config={
        "responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect, "imageSize": size},
    })
    if not any(m.mime.startswith("image/") for m in reply.media):
        raise GoogleAIError("Google Gemini's safety rules blocked this image.", code="blocked", charged=True)
    return reply


async def speech(model: str, text: str, voice: str = "Kore") -> Reply:
    reply = await generate(model, text, max_tokens=8192, retries=0, config={
        "responseModalities": ["AUDIO"],
        "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
    })
    if not reply.media:
        raise GoogleAIError("Google Gemini didn't return any speech.", code="blocked", charged=True)
    return reply
