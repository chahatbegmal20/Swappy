"""Checks a finished render.

Every line says how it was reached: measured from the file, compared with a published
or common guideline, or (separately, on request) a model's opinion. There is no
virality score. The classifier in this repo was cross-validated at ROC-AUC 0.49, which
is chance, so presenting its output as a prediction would be made up.
"""
from __future__ import annotations

import re
from pathlib import Path

from apps.api.studio import ffmpeg, media
from apps.api.studio.render import Source, lay_out, timeline_words, total_seconds
from apps.api.studio.schemas import Check, FitDuration, QualityReport, Timeline
from apps.api.studio.text import caption_lines

PREDICTION_NOTE = (
    "These checks describe the file and common platform guidance. They don't predict views. "
    "Swappy has no validated model for that yet."
)


def _levels(log: str) -> tuple[float | None, float | None]:
    loud = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
    peak = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)
    return (float(loud[-1]) if loud else None, float(peak[-1]) if peak else None)


def check_clip(path: Path, seconds: float) -> list[str]:
    """Fast technical check of a generated clip. Returns problems; empty means usable."""
    info = media.inspect(path, "video/mp4")
    problems = []
    if info.duration < seconds - 0.35:
        problems.append(f"it is {info.duration:.1f}s instead of {seconds:.0f}s")
    log = ffmpeg.run([*ffmpeg.input_args(path), "-an", "-vf", "scale=320:-2,blackdetect=d=0.4:pix_th=0.06,freezedetect=n=0.0005:d=1.2", "-f", "null", "-"])
    if re.search(r"black_start", log):
        problems.append("part of it is black")
    if re.search(r"freeze_start", log):
        problems.append("the picture freezes")
    return problems


def assess(path: Path, timeline: Timeline, sources: dict[str, Source], size: tuple[int, int]) -> QualityReport:
    checks: list[Check] = []

    def add(id: str, label: str, basis: str, ok: bool | str, value: str, advice: str = "", fix=None) -> None:
        status = ok if isinstance(ok, str) else "pass" if ok else "warn"
        checks.append(Check(id=id, label=label, basis=basis, status=status, value=value, advice="" if status == "pass" else advice, fix=None if status == "pass" else fix))

    still = timeline.output != "video"
    info = media.inspect(path, "image/jpeg" if still else "video/mp4")
    add("size", "Picture size", "measured", (info.width, info.height) == size or "fail", f"{info.width} x {info.height}", "The file isn't the expected size. Render it again.")
    if still:
        first = sources.get(timeline.scenes[0].asset_id or "")
        if first:
            enough = min(first.info.width, first.info.height) >= 1000
            add("source", "Source detail", "measured", enough, f"{first.info.width} x {first.info.height}", "The original is small, so the photo may look soft when enlarged.")
        return QualityReport(checks=checks, prediction_note=PREDICTION_NOTE)

    expected = total_seconds(timeline)
    add("length", "Length", "measured", abs(info.duration - expected) < 0.12 or "fail", f"{info.duration:.2f} s", f"Expected {expected:.2f} s. Render it again.")

    vf = "scale=320:-2,blackdetect=d=0.5:pix_th=0.06,freezedetect=n=0.0008:d=2.5,signalstats,metadata=print:key=lavfi.signalstats.YAVG"
    log = ffmpeg.run([*ffmpeg.input_args(path), "-an", "-vf", vf, "-f", "null", "-"])
    black = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)
    add("black", "Black gaps", "measured", not black, "None" if not black else f"{float(black[0][0]):.1f}\u2013{float(black[0][1]):.1f} s", "Part of the video is black. Check the clip at that point.")
    held = re.findall(r"freeze_start: ([\d.]+)", log)
    add("freeze", "Frozen picture", "measured", not held, "None" if not held else f"From {float(held[0]):.1f} s", "The picture stops moving. Add camera movement or shorten that scene.")
    luma = [float(v) for v in re.findall(r"signalstats\.YAVG=([\d.]+)", log)]
    jumps = [abs(a - 2 * b + c) for a, b, c in zip(luma, luma[1:], luma[2:])]
    flicker = sum(1 for j in jumps if j > 10) / max(1, len(jumps)) * 100
    add("flicker", "Brightness flicker", "measured", flicker < 6, f"{flicker:.1f}% of frames", "The light level jumps often. Look for a flickering clip or very fast cuts.")

    if info.has_audio:
        log = ffmpeg.run([*ffmpeg.input_args(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"])
        loud, peak = _levels(log)
        quiet_piece = not any(a.role in {"music", "voiceover"} for a in timeline.audio) and not any(
            s.info.has_audio for k, s in sources.items() if k in {x.asset_id for x in timeline.scenes})
        low, high = (-32, -15) if quiet_piece else (-17, -12)
        if timeline.levels.original < 1 or timeline.levels.music < 1:
            low = -40
        if loud is not None:
            add("loudness", "Loudness", "measured", low <= loud <= high, f"{loud:.1f} LUFS", "Outside the usual range for social video. Check the original recording's level.")
        if peak is not None:
            add("peak", "Peak level", "measured", peak <= -0.3, f"{peak:.1f} dBFS", "The sound may distort. Turn the loudest track down.")
    else:
        add("audio", "Sound", "measured", "warn", "No sound track", "Add music or ambience. Silent video usually feels unfinished.")

    placed = lay_out(timeline)
    lengths = [p.frames / timeline.fps for p in placed]
    marks = sorted([p.start / timeline.fps for p in placed[1:]] + [c.start for c in timeline.cutaways])
    first_change = min([m for m in marks if m > 0.1] + [t.offset for t in timeline.text if t.scene_id == placed[0].scene.id] + [expected])
    add("opening", "Something happens early", "guideline", first_change <= 3 or placed[0].scene.motion.preset != "static", f"{first_change:.1f} s", "Add a hook line, or cut sooner in the first three seconds.")
    longest = max(lengths)
    talking = any(s.words for s in sources.values())
    limit = 8 if timeline.aspect == "9:16" or talking else 12
    add("pace", "Longest shot", "guideline", longest <= limit, f"{longest:.1f} s", "Break this shot up with a cutaway, a zoom or a cut.")
    if timeline.aspect == "9:16":
        add("fit", "Short-form length", "guideline", expected <= 90, f"{expected:.0f} s", "Shorter cuts usually hold attention better in this format.", FitDuration(op="fit_duration", seconds=60) if expected > 90 else None)

    words = timeline_words(timeline, sources)
    if timeline.captions.enabled and words:
        lines = caption_lines(words)
        speeds = [sum(len(w.text) + 1 for w in x.words) / max(0.2, x.end - x.start) for x in lines]
        fast = sum(1 for v in speeds if v > 24) / max(1, len(speeds))
        add("captions", "Caption reading speed", "guideline", fast < 0.25, f"{sum(speeds) / max(1, len(speeds)):.0f} characters/s", "Captions go by quickly. Slow the speech slightly or trim words.")
    elif words:
        add("captions", "Captions", "guideline", "warn", "Off", "Many people watch without sound. Turn captions on.")
    small = [s for s in sources.values() if s.info.kind != "audio" and s.info.width and min(s.info.width, s.info.height) < 700]
    add("source", "Source detail", "measured", not small, "Good" if not small else f"{min(min(s.info.width, s.info.height) for s in small)} px on the short side", "At least one source is low resolution and may look soft.")
    if any(s.simulated for s in sources.values()):
        checks.insert(0, Check(id="simulated", label="Simulated shots", basis="measured", status="fail", value="Test patterns", advice="These are placeholders, not generated footage. Connect a provider to make the real shots."))
    return QualityReport(checks=checks, prediction_note=PREDICTION_NOTE)
