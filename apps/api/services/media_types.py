"""File kinds the studio accepts. Browsers often leave MIME blank for .mp4."""
from __future__ import annotations

import os

VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".mpeg", ".mpg"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".mpga"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
DOCUMENT_EXTENSIONS = {".pdf", ".txt"}

# Groq Whisper free tier accepts these containers, including video with a speech track.
WHISPER_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS | {".mpeg", ".mpga"}


def media_kind(filename: str, mime: str | None = None) -> str:
    """Return video, audio, image, document, or other."""
    mime_l = (mime or "").split(";", 1)[0].strip().lower()
    ext = os.path.splitext(filename or "")[1].lower()
    if mime_l.startswith("video/") or ext in VIDEO_EXTENSIONS:
        return "video"
    if mime_l.startswith("audio/") or ext in AUDIO_EXTENSIONS:
        return "audio"
    if mime_l.startswith("image/") or ext in IMAGE_EXTENSIONS:
        return "image"
    if mime_l == "application/pdf" or ext in DOCUMENT_EXTENSIONS:
        return "document"
    return "other"


def whisper_filename(filename: str, kind: str) -> str:
    """Give Whisper a name it accepts when the browser sent no extension."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in WHISPER_EXTENSIONS:
        return filename
    if kind == "video":
        return "clip.mp4"
    return "clip.m4a"
