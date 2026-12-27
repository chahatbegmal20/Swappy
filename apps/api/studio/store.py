"""Studio files: private S3 in the cloud, a local folder in development.

GridFS is deliberately not used here. Video in the shared Atlas cluster could fill it
and take the rest of Swappy down.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from apps.api.core import storage
from apps.api.core.config import settings
from apps.api.studio import ffmpeg
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioAsset
from apps.api.studio.ffmpeg import MediaError


def ready() -> bool:
    return settings.is_development or storage.s3_client is not None


def make_key(user_id: str, asset_id: str, extension: str) -> str:
    """Keys come from ids only, never from an uploaded filename."""
    return f"studio/{user_id}/{asset_id}{extension}"


def _local(key: str) -> Path:
    return studio_settings.files_dir / key


async def put(path: Path, key: str, mime: str) -> None:
    if settings.is_development:
        target = _local(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.copyfile, path, target)
        return
    if storage.s3_client is None:
        raise MediaError("File storage isn't available right now.")
    await asyncio.to_thread(
        storage.s3_client.upload_file, str(path), settings.S3_BUCKET, key,
        ExtraArgs={"ContentType": mime, "ServerSideEncryption": "AES256"},
    )


async def fetch(asset: StudioAsset) -> Path:
    """A local copy of the file, downloaded once and then reused."""
    if settings.is_development:
        path = _local(asset.storage_key)
        if not path.exists():
            raise MediaError(f"{asset.filename} is missing from storage. Upload it again.")
        return path
    path = studio_settings.cache_dir / f"src-{asset.sha256}{Path(asset.storage_key).suffix}"
    if path.exists():
        os.utime(path)
        return path
    if storage.s3_client is None:
        raise MediaError("File storage isn't available right now.")
    partial = path.with_suffix(f".{uuid.uuid4().hex}.part")
    await asyncio.to_thread(storage.s3_client.download_file, settings.S3_BUCKET, asset.storage_key, str(partial))
    os.replace(partial, path)
    return path


async def remove(key: str) -> None:
    if settings.is_development:
        _local(key).unlink(missing_ok=True)
    elif storage.s3_client is not None:
        await asyncio.to_thread(storage.s3_client.delete_object, Bucket=settings.S3_BUCKET, Key=key)


async def poster(asset: StudioAsset) -> Path:
    target = studio_settings.cache_dir / f"poster-{asset.sha256}.jpg"
    if not target.exists():
        source = await fetch(asset)
        partial = target.with_name(f"{uuid.uuid4().hex}.part.jpg")
        seek = ["-ss", f"{min(1.0, asset.info.duration / 3):.2f}"] if asset.info.kind == "video" else []
        await asyncio.to_thread(
            ffmpeg.run,
            [*seek, *ffmpeg.input_args(source), "-an", "-frames:v", "1", "-vf", "scale='min(480,iw)':-2", "-q:v", "4", "-update", "1", str(partial)],
        )
        os.replace(partial, target)
    return target


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def clean_name(name: str) -> str:
    """A display name only: no paths, no control characters."""
    base = re.split(r"[\\/]", name or "")[-1]
    return re.sub(r"[^\w .()\-]", "", base).strip()[:100] or "file"


# -- signed links: <video> and <img> can't send an Authorization header -----


def _signature(asset_id: str, expires: int) -> str:
    key = hashlib.sha256(b"studio-media:" + settings.JWT_SECRET.encode()).digest()
    return hmac.new(key, f"{asset_id}:{expires}".encode(), hashlib.sha256).hexdigest()


def media_path(asset_id: str) -> str:
    # Rounded to the hour so the link stays the same between refreshes and the player doesn't reload.
    expires = (int(time.time()) // 3600 + 2) * 3600
    return f"/studio/media/{asset_id}?e={expires}&s={_signature(asset_id, expires)}"


def link_is_valid(asset_id: str, expires: int, signature: str) -> bool:
    return expires > time.time() and hmac.compare_digest(_signature(asset_id, expires), signature)
