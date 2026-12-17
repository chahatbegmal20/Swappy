"""Keep an original upload so the creator can download it after analysis.

S3 is used when the bucket is already connected. Otherwise the bytes go into
GridFS on the existing database. This does not create a new AWS service.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorGridFSBucket

from apps.api.core.config import settings
from apps.api.core.database import get_client
from apps.api.core.storage import s3_client

logger = logging.getLogger(__name__)

MAX_STORE_BYTES = 25 * 1024 * 1024


def content_disposition(filename: str) -> str:
    clean = (filename or "upload").replace("\\", "/").split("/")[-1]
    clean = clean.replace('"', "").replace("\r", "").replace("\n", "").strip() or "upload"
    return f'attachment; filename="{clean}"'


def _bucket() -> AsyncIOMotorGridFSBucket:
    database = get_client()[settings.MONGO_DB_NAME]
    return AsyncIOMotorGridFSBucket(database, bucket_name="swappy_uploads")


async def _delete_gridfs(file_id: str | None) -> None:
    if not file_id:
        return
    try:
        await _bucket().delete(ObjectId(file_id))
    except Exception:
        logger.info("Could not remove previous GridFS file %s", file_id)


def _put_s3(key: str, data: bytes, content_type: str) -> None:
    s3_client.put_object(
        Bucket=settings.S3_BUCKET,
        Key=key,
        Body=data,
        ContentType=content_type or "application/octet-stream",
    )


def _get_s3(key: str) -> bytes:
    obj = s3_client.get_object(Bucket=settings.S3_BUCKET, Key=key)
    return obj["Body"].read()


async def save_upload(upload: Any, data: bytes, content_type: str) -> None:
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The file was empty.")
    if len(data) > MAX_STORE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Uploads for download are kept up to 25 MB.",
        )
    mime = content_type or upload.mime_type or "application/octet-stream"
    if s3_client is not None:
        await asyncio.to_thread(_put_s3, upload.s3_key, data, mime)
        await _delete_gridfs(getattr(upload, "gridfs_id", None))
        upload.gridfs_id = None
        upload.storage_backend = "s3"
    else:
        await _delete_gridfs(getattr(upload, "gridfs_id", None))
        file_id = await _bucket().upload_from_stream(
            upload.original_filename or "upload",
            data,
            metadata={"content_type": mime, "upload_id": upload.id},
        )
        upload.gridfs_id = str(file_id)
        upload.storage_backend = "gridfs"
    upload.stored = True
    upload.mime_type = mime
    upload.file_size_bytes = len(data)


async def read_upload(upload: Any) -> tuple[bytes, str]:
    if not getattr(upload, "stored", False):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This upload was saved before files were kept. Upload it again to download the original.",
        )
    mime = upload.mime_type or "application/octet-stream"
    if upload.storage_backend == "s3" and s3_client is not None:
        try:
            data = await asyncio.to_thread(_get_s3, upload.s3_key)
        except Exception as exc:
            logger.exception("Could not read upload %s from S3", upload.id)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The original file is not available right now.",
            ) from exc
        return data, mime
    if upload.gridfs_id:
        try:
            stream = await _bucket().open_download_stream(ObjectId(upload.gridfs_id))
            data = await stream.read()
        except Exception as exc:
            logger.exception("Could not read upload %s from GridFS", upload.id)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The original file is not available right now.",
            ) from exc
        return data, mime
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="The original file is not available right now.",
    )
