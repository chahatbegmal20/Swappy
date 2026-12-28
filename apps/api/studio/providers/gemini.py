"""Gemini Omni Flash video through the Interactions API, and Nano Banana images."""
from __future__ import annotations

import base64
import uuid
from typing import Any

import httpx

from apps.api.ai import google
from apps.api.studio.config import studio_settings
from apps.api.studio.providers.base import GenRequest, Poll, ProviderError, decode

BASE = google.INTERACTIONS
HOSTS = ("generativelanguage.googleapis.com", "storage.googleapis.com")
IMAGE_TASKS = {"text_to_image", "image_edit"}


def _wants_dialogue(prompt: str) -> bool:
    text = prompt.lower()
    return any(token in text for token in ("dialogue", "says:", "says ", "speaking", "speaks ", '"', "“"))


def build_body(endpoint: str, r: GenRequest) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    limit = 1 if r.task == "video_edit" else 6
    for path, mime in r.references[:limit]:
        parts.append({
            "type": mime.split("/")[0], "mime_type": mime, "data": base64.b64encode(path.read_bytes()).decode(),
        })
    if r.task == "video_edit":
        text = r.prompt
    else:
        text = f"{r.prompt} In a single continuous shot, no scene cuts."
        if not _wants_dialogue(r.prompt):
            text += " No dialogue."
    parts.append({"type": "text", "text": text})
    output: dict[str, Any] = {"type": "video", "resolution": r.resolution}
    if r.task != "video_edit":
        output |= {"aspect_ratio": r.aspect, "duration": f"{r.seconds}s"}
    # 1080p files are often larger than 4MB, so ask Gemini to host the file.
    if r.resolution in {"1080p", "4k"}:
        output["delivery"] = "uri"
    # Background work can be polled again after a restart, so a crash doesn't pay twice.
    return {"model": endpoint, "input": parts, "response_format": output, "background": True, "store": True}


def _raise(response: httpx.Response, model: str = "") -> None:
    if response.status_code < 400:
        return
    error = google.error_for(response, model)
    raise ProviderError(str(error), transient=error.retryable)


class GeminiProvider:
    name = "gemini"

    async def _call(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            async with httpx.AsyncClient(timeout=studio_settings.GEMINI_TIMEOUT_SECONDS) as client:
                return await client.request(
                    method, url, headers={"x-goog-api-key": studio_settings.provider_key("gemini")}, **kwargs
                )
        except httpx.HTTPError as exc:
            started = url == BASE
            raise ProviderError("Gemini could not be reached.", transient=not started, charged=started) from exc

    async def submit(self, endpoint: str, request: GenRequest) -> dict[str, Any]:
        if request.task in IMAGE_TASKS:
            return await self._image(endpoint, request)
        response = await self._call("POST", BASE, json=build_body(endpoint, request))
        _raise(response, endpoint)
        return {"id": response.json()["id"], "model": endpoint}

    async def _image(self, endpoint: str, request: GenRequest) -> dict[str, Any]:
        refs = [google.Media(path.read_bytes(), mime) for path, mime in request.references]
        size = "2K" if request.resolution == "2K" else "1K"
        try:
            reply = await google.image(endpoint, request.prompt, request.aspect, refs, size)
        except google.GoogleAIError as exc:
            raise ProviderError(str(exc), retryable=exc.retryable, charged=exc.charged) from exc
        picture = next(m for m in reply.media if m.mime.startswith("image/"))
        folder = studio_settings.root / "gemini"
        folder.mkdir(parents=True, exist_ok=True)
        name = uuid.uuid4().hex
        (folder / name).write_bytes(picture.data)
        return {"file": name, "model": reply.model, "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens}

    async def poll(self, reference: dict[str, Any]) -> Poll:
        if "file" in reference:
            path = studio_settings.root / "gemini" / reference["file"]
            if not path.exists():
                raise ProviderError("The finished image was lost before it could be saved.", charged=True)
            return Poll("done", data=path.read_bytes(), usage=reference)
        response = await self._call("GET", f"{BASE}/{reference['id']}")
        _raise(response, reference.get("model", ""))
        body = response.json()
        status = body.get("status")
        if status in {"in_progress", "queued", "pending"}:
            return Poll("waiting")
        if status != "completed":
            error = body.get("error") or {}
            reason = str(error.get("message") or "")[:200] if isinstance(error, dict) else ""
            raise ProviderError(f"Gemini could not make this shot ({status}).{(' ' + reason) if reason else ''}", charged=True)
        usage = body.get("usage") or {}
        meta = {
            "model": body.get("model") or reference.get("model", ""),
            "input_tokens": int(usage.get("total_input_tokens") or 0),
            "output_tokens": int(usage.get("total_output_tokens") or 0),
        }
        for step in body.get("steps") or []:
            for part in step.get("content") or [] if step.get("type") == "model_output" else []:
                if part.get("type") == "video":
                    if part.get("data"):
                        return Poll("done", data=decode(part["data"]), usage=meta)
                    if part.get("uri"):
                        return Poll("done", url=part["uri"], usage=meta)
        raise ProviderError("Gemini's safety rules blocked this shot.", charged=True)

    async def cancel(self, reference: dict[str, Any]) -> None:
        if "id" in reference:
            await self._call("POST", f"{BASE}/{reference['id']}/cancel")
