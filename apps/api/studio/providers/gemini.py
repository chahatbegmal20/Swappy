"""Gemini Omni Flash through the Interactions API."""
from __future__ import annotations

import base64
from typing import Any

import httpx

from apps.api.studio.config import studio_settings
from apps.api.studio.providers.base import GenRequest, Poll, ProviderError, decode, raise_for

BASE = "https://generativelanguage.googleapis.com/v1beta/interactions"
HOSTS = ("generativelanguage.googleapis.com", "storage.googleapis.com")


def build_body(endpoint: str, r: GenRequest) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    for path, mime in r.references[:1]:
        parts.append({
            "type": mime.split("/")[0], "mime_type": mime, "data": base64.b64encode(path.read_bytes()).decode(),
        })
    text = r.prompt if r.task == "video_edit" else f"{r.prompt} In a single continuous shot, no scene cuts. No dialogue."
    parts.append({"type": "text", "text": text})
    output: dict[str, Any] = {"type": "video", "resolution": r.resolution}
    if r.task != "video_edit":
        output |= {"aspect_ratio": r.aspect, "duration": f"{r.seconds}s"}
    # Background work can be polled again after a restart, so a crash doesn't pay twice.
    return {"model": endpoint, "input": parts, "response_format": output, "background": True, "store": True}


class GeminiProvider:
    name = "gemini"

    async def _call(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                return await client.request(
                    method, url, headers={"x-goog-api-key": studio_settings.provider_key("gemini")}, **kwargs
                )
        except httpx.HTTPError as exc:
            started = url == BASE
            raise ProviderError("Gemini could not be reached.", transient=not started, charged=started) from exc

    async def submit(self, endpoint: str, request: GenRequest) -> dict[str, Any]:
        response = await self._call("POST", BASE, json=build_body(endpoint, request))
        raise_for(response, "Gemini")
        return {"id": response.json()["id"]}

    async def poll(self, reference: dict[str, Any]) -> Poll:
        response = await self._call("GET", f"{BASE}/{reference['id']}")
        raise_for(response, "Gemini")
        body = response.json()
        status = body.get("status")
        if status == "in_progress":
            return Poll("waiting")
        if status != "completed":
            raise ProviderError("Gemini could not make this shot.", charged=True)
        for step in body.get("steps") or []:
            for part in step.get("content") or [] if step.get("type") == "model_output" else []:
                if part.get("type") == "video":
                    if part.get("data"):
                        return Poll("done", data=decode(part["data"]))
                    if part.get("uri"):
                        return Poll("done", url=part["uri"])
        raise ProviderError("Gemini's safety rules blocked this shot.", charged=True)

    async def cancel(self, reference: dict[str, Any]) -> None:
        await self._call("POST", f"{BASE}/{reference['id']}/cancel")
