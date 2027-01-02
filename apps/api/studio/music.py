"""Licensed song discovery through Openverse. Tracks must allow reuse, with credit when the licence asks for it."""
from __future__ import annotations

import re
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

from apps.api.models.database import User
from apps.api.studio import projects
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioAsset, StudioProject
from apps.api.studio.ffmpeg import MediaError
from apps.api.studio.providers.base import ProviderError, download

API = "https://api.openverse.org/v1/audio/"
# Spotify and other commercial catalogues cannot be copied into a creator's video.
LICENCES = {"cc0", "pdm", "by", "by-sa"}
HOSTS = ("cdn.freesound.org", "upload.wikimedia.org", "jamendo.com", "ccmixter.org", "archive.org")
_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}


def _host_ok(url: str) -> bool:
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == h or host.endswith("." + h) for h in HOSTS)


def _track(row: dict[str, Any]) -> dict[str, Any] | None:
    seconds = (row.get("duration") or 0) / 1000
    licence = str(row.get("license") or "").lower()
    if licence not in LICENCES or not _host_ok(row.get("url", "")) or not 20 <= seconds <= 900:
        return None
    return {
        "id": row["id"], "title": str(row.get("title") or "Untitled")[:120], "creator": str(row.get("creator") or "")[:80],
        "licence": licence.upper(), "seconds": round(seconds, 1), "preview_url": row["url"],
        "source_url": row.get("foreign_landing_url") or "", "source": row.get("source") or "",
        "credit": licence in {"by", "by-sa"},
    }


async def _get(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    if not studio_settings.STUDIO_MUSIC_DISCOVERY:
        raise HTTPException(status_code=503, detail="Music search is switched off on this server.")
    try:
        async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "SwappyStudio/1.0"}) as client:
            response = await client.get(url, params=params)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Music search couldn't be reached. Try again or upload a track.") from exc
    if response.status_code == 429:
        raise HTTPException(status_code=429, detail="Music search is busy. Try again in a minute.")
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="That track is no longer available.")
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Music search isn't answering right now.")
    return response.json()


async def search(query: str) -> list[dict[str, Any]]:
    key = query.strip().lower()[:80] or "music"
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < 1800:
        return hit[1]
    body = await _get(API, {"q": key, "license": "cc0,pdm,by,by-sa", "page_size": 20, "mature": "false"})
    found = [t for t in (_track(r) for r in body.get("results", [])) if t]
    # Prefer full songs over short effects.
    tracks = sorted(found, key=lambda t: t["seconds"] < 45)[:12]
    if len(_cache) > 200:
        _cache.clear()
    _cache[key] = (time.monotonic(), tracks)
    return tracks


async def fetch(user: User, project: StudioProject, track_id: str) -> StudioAsset:
    if not re.fullmatch(r"[0-9a-f-]{36}", track_id):
        raise HTTPException(status_code=400, detail="Unknown track.")
    for asset in await projects.list_assets(project.id):
        if asset.provenance.get("track_id") == track_id:
            return asset
    track = _track(await _get(f"{API}{track_id}/"))
    if not track:
        raise HTTPException(status_code=422, detail="That track can't be used here.")
    folder = studio_settings.root / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, ignore_cleanup_errors=True) as temp:
        path = Path(temp) / "track"
        try:
            await download(track["preview_url"], path, HOSTS)
            return await projects.save_asset(
                user_id=user.id, project_id=project.id, path=path, role="music", filename=track["title"],
                provenance={"track_id": track_id, "licence": track["licence"], "creator": track["creator"], "source_url": track["source_url"], "credit": track["credit"]},
            )
        except (ProviderError, MediaError) as exc:
            raise HTTPException(status_code=502, detail="That track couldn't be downloaded. Try another.") from exc
