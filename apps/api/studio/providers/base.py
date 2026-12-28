"""The contract every generation provider implements."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import urlparse

import httpx

MAX_OUTPUT_BYTES = 500 * 1024 * 1024


class ProviderError(Exception):
    """`retryable`: a new attempt may work. `charged`: the provider may have billed us.
    `transient`: the call failed, which says nothing about work already accepted."""

    def __init__(self, message: str, *, retryable: bool = False, charged: bool = False, transient: bool = False):
        super().__init__(message)
        self.retryable = retryable or transient
        self.charged = charged
        self.transient = transient


@dataclass
class GenRequest:
    task: str
    prompt: str
    width: int
    height: int
    aspect: str
    seconds: int
    resolution: str
    seed: int
    title: str = ""
    # Files prepared by us: right shape, sensible size, metadata removed.
    references: list[tuple[Path, str]] = field(default_factory=list)


@dataclass
class Poll:
    state: Literal["waiting", "done"]
    # Set when done: exactly one of url, data or path.
    url: str = ""
    data: bytes = b""
    path: Path | None = None
    # What the provider reported: model, input_tokens, output_tokens.
    usage: dict[str, Any] = field(default_factory=dict)


class Provider(Protocol):
    name: str

    async def submit(self, endpoint: str, request: GenRequest) -> dict[str, Any]:
        """Start the work. The returned reference must be enough to resume polling after a restart."""

    async def poll(self, reference: dict[str, Any]) -> Poll: ...

    async def cancel(self, reference: dict[str, Any]) -> None: ...


def data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def decode(data: str) -> bytes:
    try:
        return base64.b64decode(data, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ProviderError("The provider returned unreadable data.", charged=True) from exc


def raise_for(response: httpx.Response, provider: str) -> None:
    """Turn an HTTP failure into a ProviderError without leaking the response to users."""
    code = response.status_code
    if code < 400:
        return
    if code in {401, 403}:
        raise ProviderError(f"{provider} rejected the server's key or account.")
    if code == 402:
        raise ProviderError(f"{provider} has no credit left.")
    if code == 429:
        raise ProviderError(f"{provider} is rate limiting requests.", transient=True)
    if code >= 500:
        raise ProviderError(f"{provider} is having problems.", transient=True)
    raise ProviderError(f"{provider} refused this request. Its safety rules or limits may not allow it.")


async def download(url: str, target: Path, allowed_hosts: tuple[str, ...], headers: dict[str, str] | None = None) -> None:
    """Fetch a result. Only HTTPS and only the provider's own hosts, including after redirects."""

    def check(address: httpx.URL | str) -> None:
        parsed = urlparse(str(address))
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not any(host == h or host.endswith("." + h) for h in allowed_hosts):
            raise ProviderError("The provider returned a result from an unexpected address.", charged=True)

    check(url)
    size = 0
    async with httpx.AsyncClient(timeout=180, follow_redirects=False) as client:
        for _ in range(4):
            async with client.stream("GET", url, headers=headers) as response:
                if response.is_redirect:
                    url = str(response.next_request.url)
                    check(url)
                    headers = None
                    continue
                if response.status_code >= 400:
                    raise ProviderError("The finished result could not be downloaded.", retryable=True, charged=True)
                with target.open("wb") as out:
                    async for chunk in response.aiter_bytes(1 << 20):
                        size += len(chunk)
                        if size > MAX_OUTPUT_BYTES:
                            raise ProviderError("The finished result was too large.", charged=True)
                        out.write(chunk)
                return
    raise ProviderError("The finished result redirected too many times.", charged=True)
