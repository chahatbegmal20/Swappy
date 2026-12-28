"""Deterministic measurements of a rendered piece. No model is involved here."""
from __future__ import annotations

import re
import tempfile
import threading
from pathlib import Path
from typing import Any

import numpy as np

from apps.api.studio import ffmpeg, media
from apps.api.studio.schemas import MediaInfo

FEATURE_VERSION = 1
SAMPLE_FPS = 2


def _frames(path: Path, info: MediaInfo, folder: Path, stop: threading.Event | None) -> tuple[np.ndarray, float]:
    width = 192
    height = max(2, round(info.height * width / max(1, info.width) / 2) * 2)
    rate = SAMPLE_FPS if info.duration <= 180 else 1.0
    raw = folder / "frames.rgb"
    chain = f"scale={width}:{height}" if info.kind == "image" else f"fps={rate},scale={width}:{height}"
    ffmpeg.run([*ffmpeg.input_args(path), "-an", "-vf", chain, "-pix_fmt", "rgb24", "-f", "rawvideo", str(raw)], cancel=stop)
    data = np.fromfile(raw, dtype=np.uint8)
    count = data.size // (width * height * 3)
    return data[: count * width * height * 3].reshape(count, height, width, 3).astype(np.float32), rate


def _spans(mask: list[bool], rate: float, minimum: float) -> list[list[float]]:
    out, start = [], None
    for i, on in enumerate([*mask, False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            if (i - start) / rate >= minimum:
                out.append([round(start / rate, 2), round(i / rate, 2)])
            start = None
    return out


def _visual(frames: np.ndarray, rate: float, video: bool) -> dict[str, Any]:
    grey = frames @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    light = grey.mean(axis=(1, 2)) / 255
    contrast = (np.percentile(grey, 95, axis=(1, 2)) - np.percentile(grey, 5, axis=(1, 2))) / 255
    top, bottom = frames.max(axis=3), frames.min(axis=3)
    saturation = ((top - bottom) / np.maximum(top, 1)).mean(axis=(1, 2))
    lap = grey[:, 1:-1, 1:-1] * 4 - grey[:, :-2, 1:-1] - grey[:, 2:, 1:-1] - grey[:, 1:-1, :-2] - grey[:, 1:-1, 2:]
    sharp = lap.var(axis=(1, 2))
    rgb = frames.mean(axis=(0, 1, 2))
    # Where the detail sits, as a rough guide to subject placement.
    energy = np.abs(lap).mean(axis=0)
    total = float(energy.sum()) or 1.0
    ys, xs = np.indices(energy.shape)
    out: dict[str, Any] = {
        "brightness": round(float(light.mean()), 3),
        "contrast": round(float(contrast.mean()), 3),
        "saturation": round(float(saturation.mean()), 3),
        "sharpness": round(float(np.median(sharp)), 1),
        "warmth": round(float((rgb[0] - rgb[2]) / 255), 3),
        "clipped_highlights": round(float((grey > 250).mean()), 3),
        "crushed_shadows": round(float((grey < 8).mean()), 3),
        "detail_centre": [round(float((xs * energy).sum() / total / energy.shape[1]), 2),
                          round(float((ys * energy).sum() / total / energy.shape[0]), 2)],
    }
    if video and len(grey) > 1:
        motion = np.abs(np.diff(grey, axis=0)).mean(axis=(1, 2))
        out["motion"] = round(float(motion.mean()), 2)
        out["opening_motion"] = round(float(motion[: int(3 * rate)].mean()), 2)
        out["still_spans"] = _spans([bool(m < 0.8) for m in motion], rate, 2.0)
        out["dark_spans"] = _spans([bool(v < 0.16) for v in light], rate, 1.5)
        out["light_spread"] = round(float(light.std()), 3)
        step = max(1, len(motion) // 60)
        out["activity"] = [round(float(motion[i:i + step].mean()), 1) for i in range(0, len(motion), step)]
        out["activity_step"] = round(step / rate, 2)
    return out


def _audio(path: Path, info: MediaInfo, folder: Path, stop: threading.Event | None) -> dict[str, Any]:
    if not info.has_audio:
        return {"present": False}
    raw = folder / "audio.pcm"
    log = ffmpeg.run([*ffmpeg.input_args(path), "-vn", "-af", "ebur128=peak=true", "-ac", "1", "-ar", "16000", "-f", "s16le", str(raw)], cancel=stop)
    loud = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
    peak = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)
    lra = re.findall(r"LRA:\s+([\d.]+) LU", log)
    samples = np.fromfile(raw, dtype=np.int16).astype(np.float32) / 32768
    block = 1600
    n = samples.size // block
    if n == 0:
        return {"present": False}
    rms = np.sqrt((samples[: n * block].reshape(n, block) ** 2).mean(axis=1))
    db = 20 * np.log10(np.maximum(rms, 1e-6))
    silent = float((db < -45).mean())
    quiet = [bool(v < -40) for v in db]
    return {
        "present": silent < 0.98,
        "loudness_lufs": float(loud[-1]) if loud else None,
        "peak_dbfs": float(peak[-1]) if peak else None,
        "range_lu": float(lra[-1]) if lra else None,
        "silent_share": round(silent, 3),
        "noise_floor_db": round(float(np.percentile(db, 10)), 1),
        "clipping": round(float((np.abs(samples) > 0.995).mean()), 5),
        "quiet_spans": _spans(quiet, 10, 0.8)[:40],
    }


def measure(path: Path, mime: str, stop: threading.Event | None = None) -> dict[str, Any]:
    info = media.inspect(path, mime)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        frames, rate = _frames(path, info, folder, stop)
        visual = _visual(frames, rate, info.kind == "video") if len(frames) else {}
        audio = _audio(path, info, folder, stop) if info.kind == "video" else {"present": False}
    cuts: list[float] = []
    if info.kind == "video":
        log = ffmpeg.run([*ffmpeg.input_args(path), "-an", "-vf", "scale=240:-2,scdet=threshold=10", "-f", "null", "-"], cancel=stop)
        cuts = [round(float(t), 2) for t in re.findall(r"lavfi\.scd\.time: ?([\d.]+)", log)]
    return {"duration": info.duration, "width": info.width, "height": info.height, "fps": info.fps,
            "visual": visual, "audio": audio, "cuts": cuts[:300]}


def sample_times(duration: float, cuts: list[float], count: int) -> list[float]:
    """Representative moments: the opening, each shot's middle, and the ending."""
    if duration <= 0 or count <= 0:
        return []
    edges = [0.0, *[c for c in cuts if 0.2 < c < duration - 0.2], duration]
    middles = [(a + b) / 2 for a, b in zip(edges, edges[1:])]
    wanted = [min(0.4, duration / 2), min(1.8, duration / 2), max(0.0, duration - 0.6)]
    room = max(0, count - len(wanted))
    if len(middles) > room and room:
        middles = [middles[round(i * (len(middles) - 1) / max(1, room - 1))] for i in range(room)]
    wanted += middles[:room]
    fill = [duration * (i + 0.5) / count for i in range(count)]
    chosen: list[float] = []
    gap = min(0.8, duration / (count * 2))
    for t in [*wanted, *fill]:
        if len(chosen) < count and all(abs(t - c) >= gap for c in chosen):
            chosen.append(round(t, 2))
    return sorted(chosen)


def still_at(path: Path, at: float, folder: Path, name: str, stop: threading.Event | None = None) -> bytes:
    out = folder / f"{name}.jpg"
    seek = ["-ss", f"{at:.2f}"] if at > 0 else []
    ffmpeg.run([*seek, *ffmpeg.input_args(path), "-frames:v", "1", "-vf", "scale='if(gt(iw,ih),640,-2)':'if(gt(iw,ih),-2,640)'",
                "-q:v", "4", "-update", "1", str(out)], cancel=stop)
    return out.read_bytes()


def proxy(path: Path, folder: Path, stop: threading.Event | None = None) -> bytes:
    """A small copy of the whole piece for the understanding model."""
    out = folder / "proxy.mp4"
    ffmpeg.run([*ffmpeg.input_args(path), "-map_metadata", "-1", "-vf", "scale='if(gt(iw,ih),-2,360)':'if(gt(iw,ih),360,-2)',fps=12",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-c:a", "aac", "-b:a", "48k", "-ac", "1", str(out)], cancel=stop)
    return out.read_bytes()
