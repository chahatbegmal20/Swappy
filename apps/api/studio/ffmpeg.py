"""The only place the Studio starts a process.

Arguments are always a list built by our own code from validated schemas. There is
no shell, no user-supplied filter text, and inputs may only be local files.
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from apps.api.studio.config import studio_settings

logger = logging.getLogger(__name__)


class MediaError(Exception):
    """A media step failed. The message is safe to show to the user."""


class Cancelled(Exception):
    pass


def available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _input(path: Path | str) -> list[str]:
    return ["-protocol_whitelist", "file,pipe,crypto,data", "-i", str(path)]


def run(
    args: list[str],
    *,
    cwd: Path | None = None,
    cancel: Optional[threading.Event] = None,
    on_seconds: Optional[Callable[[float], None]] = None,
    timeout: int | None = None,
) -> str:
    """Run FFmpeg and return its log. Kills the process on cancel or timeout."""
    limit = timeout or studio_settings.STUDIO_FFMPEG_TIMEOUT
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"]
    command += [str(a) for a in args]
    started = time.monotonic()
    process = subprocess.Popen(
        command,
        cwd=str(cwd) if cwd else None,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log: list[str] = []
    reader = threading.Thread(target=lambda: log.extend(process.stderr), daemon=True)
    reader.start()
    stopped = threading.Event()

    def watch() -> None:
        while not stopped.wait(0.2):
            if (cancel and cancel.is_set()) or time.monotonic() - started > limit:
                process.kill()
                return

    threading.Thread(target=watch, daemon=True).start()
    try:
        for line in process.stdout:
            if on_seconds and line.startswith("out_time_us="):
                value = line.split("=", 1)[1].strip()
                if value.lstrip("-").isdigit():
                    on_seconds(max(0, int(value)) / 1_000_000)
        code = process.wait()
    finally:
        stopped.set()
    reader.join(timeout=5)
    text = "".join(log)
    if cancel and cancel.is_set():
        raise Cancelled()
    if time.monotonic() - started > limit:
        raise MediaError("This step took too long and was stopped.")
    if code != 0:
        logger.error("ffmpeg failed (%s): %s", code, text[-2000:])
        raise MediaError("FFmpeg could not process this media.")
    return text


def probe(path: Path) -> dict:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe,crypto,data",
            "-show_format", "-show_streams", "-of", "json", str(path),
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        stdin=subprocess.DEVNULL,
    )
    if result.returncode != 0:
        raise MediaError("This file is damaged or is not a supported media type.")
    return json.loads(result.stdout or "{}")


def threads() -> list[str]:
    return ["-threads", str(studio_settings.STUDIO_FFMPEG_THREADS)]


input_args = _input
