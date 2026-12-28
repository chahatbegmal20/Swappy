"""fal.ai queue API: FLUX.2, Wan and Kling behind one key."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from apps.api.studio.config import studio_settings
from apps.api.studio.providers.base import GenRequest, Poll, ProviderError, data_uri, raise_for

QUEUE = "https://queue.fal.run"
HOSTS = ("fal.media", "fal.run", "fal.ai")


def build_input(endpoint: str, r: GenRequest) -> dict[str, Any]:
    """Request body for each supported endpoint, from its published schema."""
    if r.task in {"text_to_image", "image_edit"}:
        body: dict[str, Any] = {
            "prompt": r.prompt, "seed": r.seed, "output_format": "jpeg",
            "image_size": {"width": r.width, "height": r.height},
        }
        if r.task == "image_edit":
            body["image_urls"] = [data_uri(p, m) for p, m in r.references[:4]]
        # FLUX.2 pro manages safety itself; the open variants take an explicit switch.
        if not endpoint.endswith("-pro"):
            body["enable_safety_checker"] = True
        return body
    body = {"prompt": r.prompt, "duration": r.seconds, "resolution": r.resolution}
    if r.task == "text_to_video":
        body["aspect_ratio"] = r.aspect
    if endpoint.startswith("kling/"):
        if r.task == "image_to_video":
            body["start_image_url"] = data_uri(*r.references[0])
        return body
    if r.task == "image_to_video":
        body["image_url"] = data_uri(*r.references[0])
    # Prompts are already written in full, and an expander could change the product.
    return {**body, "seed": r.seed, "enable_prompt_expansion": False, "enable_safety_checker": True}


class FalProvider:
    name = "fal"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Key {studio_settings.provider_key('fal')}"}

    async def _call(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if urlparse(url).hostname != "queue.fal.run":
            raise ProviderError("fal returned an unexpected address.")
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                return await client.request(method, url, headers=self._headers(), **kwargs)
        except httpx.HTTPError as exc:
            # A lost connection on submit is ambiguous: the request may have been accepted.
            raise ProviderError("fal could not be reached.", transient=method != "POST", charged=method == "POST") from exc

    async def submit(self, endpoint: str, request: GenRequest) -> dict[str, Any]:
        response = await self._call("POST", f"{QUEUE}/{endpoint}", json=build_input(endpoint, request))
        raise_for(response, "fal")
        body = response.json()
        return {k: body[k] for k in ("request_id", "status_url", "response_url", "cancel_url")}

    async def poll(self, reference: dict[str, Any]) -> Poll:
        response = await self._call("GET", reference["status_url"])
        raise_for(response, "fal")
        status = response.json()
        if status.get("status") != "COMPLETED":
            return Poll("waiting")
        if status.get("error"):
            raise ProviderError("The model could not make this shot.", retryable=True)
        response = await self._call("GET", reference["response_url"])
        raise_for(response, "fal")
        result = response.json()
        if any(result.get("has_nsfw_concepts") or []):
            raise ProviderError("The provider's safety check blocked this result.", charged=True)
        url = (result.get("video") or {}).get("url") or next((i.get("url") for i in result.get("images") or []), "")
        if not url:
            raise ProviderError("The model finished without returning media.", charged=True)
        return Poll("done", url=url)

    async def cancel(self, reference: dict[str, Any]) -> None:
        await self._call("PUT", reference["cancel_url"])
