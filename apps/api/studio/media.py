"""Upload validation and measured analysis of media files."""
from __future__ import annotations

import re
from pathlib import Path

from apps.api.studio import ffmpeg
from apps.api.studio.config import studio_settings
from apps.api.studio.ffmpeg import MediaError
from apps.api.studio.schemas import MediaInfo

MAX_PIXELS = 8192 * 8192


def sniff(head: bytes) -> tuple[str, str]:
    """Return (mime, extension) from the file's own bytes. Names and headers are not trusted.

    Playlists, SVG and other formats that can point at outside files are not on the list.
    """
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg", ".jpg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", ".png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", ".webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav", ".wav"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in {b"M4A ", b"M4B "}:
            return "audio/mp4", ".m4a"
        if brand in {b"heic", b"heix", b"mif1", b"msf1", b"avif"}:
            raise MediaError("HEIC and AVIF photos aren't supported yet. Export the photo as JPEG or PNG.")
        return ("video/quicktime", ".mov") if brand == b"qt  " else ("video/mp4", ".mp4")
    if head[:4] == b"\x1aE\xdf\xa3":
        return "video/webm", ".webm"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE6 == 0xE2):
        return "audio/mpeg", ".mp3"
    if head[:4] == b"OggS":
        return "audio/ogg", ".ogg"
    if head[:4] == b"fLaC":
        return "audio/flac", ".flac"
    raise MediaError("Use JPEG, PNG, WebP, MP4, MOV, WebM, MP3, WAV, M4A, OGG or FLAC.")


def _rate(value: str) -> float:
    top, _, bottom = (value or "0/1").partition("/")
    try:
        return round(float(top) / float(bottom or 1), 3)
    except (ValueError, ZeroDivisionError):
        return 0.0


def inspect(path: Path, mime: str) -> MediaInfo:
    """Measure the container and streams, and enforce size limits."""
    data = ffmpeg.probe(path)
    streams = data.get("streams") or []
    video = next(
        (s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    family = mime.split("/")[0]
    if family == "image":
        kind = "image"
    elif video:
        kind = "video"
    else:
        kind = "audio"
    if kind == "audio" and not audio:
        raise MediaError("There is no picture or sound in this file.")
    if kind == "image" and not video:
        raise MediaError("This image could not be read.")

    duration = float((data.get("format") or {}).get("duration") or 0)
    if kind != "image" and not duration:
        # Browser-recorded WebM often has no duration in its header.
        log = ffmpeg.run([*ffmpeg.input_args(path), "-f", "null", "-"], timeout=300)
        stamps = re.findall(r"time=(\d+):(\d+):([\d.]+)", log)
        if stamps:
            h, m, s = stamps[-1]
            duration = int(h) * 3600 + int(m) * 60 + float(s)
    if kind != "image" and duration <= 0:
        raise MediaError("The length of this file could not be read.")
    if kind != "image" and duration > studio_settings.STUDIO_MAX_SOURCE_SECONDS:
        raise MediaError(f"Clips can be up to {studio_settings.STUDIO_MAX_SOURCE_SECONDS // 60} minutes.")

    width = height = 0
    if video:
        width, height = int(video.get("width") or 0), int(video.get("height") or 0)
        rotation = 0
        for side in video.get("side_data_list") or []:
            rotation = int(side.get("rotation") or rotation)
        if abs(rotation) % 180 == 90:
            width, height = height, width
        if not width or width * height > MAX_PIXELS:
            raise MediaError("This picture is too large to process.")
    return MediaInfo(
        kind=kind,
        duration=0 if kind == "image" else round(duration, 3),
        width=width,
        height=height,
        fps=_rate(video.get("avg_frame_rate", "")) if video and kind == "video" else 0,
        has_audio=bool(audio) and kind != "image",
        video_codec=(video or {}).get("codec_name", ""),
        audio_codec=(audio or {}).get("codec_name", ""),
        hdr=(video or {}).get("color_transfer") in {"smpte2084", "arib-std-b67"},
    )


def analyse(path: Path, info: MediaInfo) -> MediaInfo:
    """Add silences, shot changes, loudness and brightness."""
    updated = info.model_copy(deep=True)
    if info.has_audio:
        log = ffmpeg.run(
            [*ffmpeg.input_args(path), "-vn", "-af", "silencedetect=noise=-35dB:d=0.3,ebur128", "-f", "null", "-"]
        )
        starts = [float(v) for v in re.findall(r"silence_start: (-?[\d.]+)", log)]
        ends = [float(v) for v in re.findall(r"silence_end: (-?[\d.]+)", log)]
        ends += [info.duration] * (len(starts) - len(ends))
        updated.silences = [(max(0.0, round(a, 3)), round(b, 3)) for a, b in zip(starts, ends)]
        loud = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
        updated.loudness_lufs = float(loud[-1]) if loud else None
    if info.kind in {"video", "image"}:
        chain = "scale=320:-2,signalstats,metadata=print:key=lavfi.signalstats.YAVG"
        if info.kind == "video":
            chain = "scale=320:-2,scdet=threshold=10,fps=4,signalstats,metadata=print:key=lavfi.signalstats.YAVG"
        log = ffmpeg.run([*ffmpeg.input_args(path), "-an", "-vf", chain, "-f", "null", "-"])
        updated.cuts = [round(float(t), 3) for t in re.findall(r"lavfi\.scd\.time: ?([\d.]+)", log)]
        levels = [float(v) for v in re.findall(r"signalstats\.YAVG=([\d.]+)", log)]
        updated.brightness = round(sum(levels) / len(levels) / 255, 3) if levels else None
    return updated


def speech_spans(info: MediaInfo, start: float, end: float, min_pause: float, pad: float = 0.1) -> list[tuple[float, float]]:
    """The parts of [start, end] worth keeping once pauses of `min_pause` or longer go."""
    spans: list[tuple[float, float]] = []
    cursor = start
    for quiet_start, quiet_end in info.silences:
        if quiet_end - quiet_start < min_pause:
            continue
        cut_from = max(start, quiet_start + pad) if quiet_start > start else start
        cut_to = min(end, quiet_end - pad) if quiet_end < end else end
        if cut_to <= cursor or cut_from >= end or cut_to <= cut_from:
            continue
        if cut_from - cursor >= 0.25:
            spans.append((round(cursor, 3), round(cut_from, 3)))
        cursor = max(cursor, cut_to)
    if end - cursor >= 0.25:
        spans.append((round(cursor, 3), round(end, 3)))
    return spans


def beats(path: Path) -> list[float]:
    """Beat times. Needs librosa, which the slim cloud image doesn't carry."""
    try:
        import librosa
    except ImportError as exc:
        raise MediaError("Beat matching isn't available on this server.") from exc
    samples, rate = librosa.load(str(path), sr=22050, mono=True, duration=600)
    _, times = librosa.beat.beat_track(y=samples, sr=rate, units="time")
    return [round(float(t), 3) for t in times]
