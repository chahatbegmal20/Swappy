"""Content analysis and readiness.

Stages: measure the rendered piece, read its transcript and metadata, compare with the
target platform, and on premium plans have Gemini reason over that evidence. Scores are
a readiness assessment. Nothing here predicts views.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import tempfile
import threading
from collections import Counter
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pymongo.errors import DuplicateKeyError

from apps.api.ai import entitlements, google, orchestrator, registry, router as ai_router, usage
from apps.api.models.database import TrendSignal, User, utcnow
from apps.api.services import scoring_engine
from apps.api.studio import features, llm, patches, projects, store
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioAnalysis, StudioAsset, StudioJob, StudioMediaFeatures, StudioProject, StudioVersion
from apps.api.studio.ffmpeg import Cancelled, MediaError
from apps.api.studio.render import Renderer, Source, lay_out, timeline_words, total_seconds
from apps.api.studio.schemas import EditOp, EditPatch, Metadata, Timeline, Word

logger = logging.getLogger(__name__)
PIPELINE = 1

PLATFORMS: dict[str, dict[str, Any]] = {
    "instagram_reels": {"label": "Instagram Reels", "aspects": ["9:16"], "max": 180, "ideal": (7, 60), "shot": 4,
                        "notes": "Vertical 9:16. Keep text clear of the bottom caption area and right-side buttons. Viewers often start muted, so on-screen text and captions matter."},
    "youtube_shorts": {"label": "YouTube Shorts", "aspects": ["9:16", "1:1"], "max": 180, "ideal": (15, 60), "shot": 4,
                       "notes": "Vertical or square, up to 3 minutes. A clear payoff and an ending that loops cleanly suit the feed."},
    "youtube": {"label": "YouTube", "aspects": ["16:9"], "max": 600, "ideal": (60, 600), "shot": 12,
                "notes": "Landscape 16:9. Title and thumbnail set an expectation the opening should confirm. Chapters help longer videos."},
    "tiktok": {"label": "TikTok", "aspects": ["9:16"], "max": 600, "ideal": (9, 60), "shot": 3.5,
               "notes": "Vertical 9:16, sound-on. Native, direct delivery and an immediate subject work well. Keep text out of the interface areas."},
    "facebook": {"label": "Facebook", "aspects": ["9:16", "4:5", "1:1", "16:9"], "max": 600, "ideal": (10, 90), "shot": 6,
                 "notes": "Feed viewing is often muted, so captions help. 4:5 or 9:16 fill more of a phone screen."},
    "linkedin": {"label": "LinkedIn", "aspects": ["1:1", "4:5", "16:9", "9:16"], "max": 600, "ideal": (20, 120), "shot": 8,
                 "notes": "Professional audience, often muted in the feed. Lead with a specific insight and use captions."},
    "": {"label": "Any platform", "aspects": [], "max": 600, "ideal": (5, 120), "shot": 8,
         "notes": "No target platform was chosen, so only general guidance applies."},
}


class _Out(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Metric(_Out):
    label: str
    value: str
    meaning: str = ""
    basis: Literal["measured", "estimated", "ai"] = "measured"


class Dimension(_Out):
    id: str
    label: str
    score: Optional[int] = Field(None, ge=0, le=100)
    summary: str = ""
    basis: Literal["measured", "estimated", "ai"] = "estimated"
    metrics: list[Metric] = []


class Action(_Out):
    label: str
    ops: list[EditOp] = []
    metadata: dict[str, Any] = {}


class Recommendation(_Out):
    id: str
    title: str
    detail: str
    evidence: str = ""
    why: str = ""
    priority: Literal["high", "medium", "low"] = "medium"
    dimension: str = ""
    start: Optional[float] = None
    end: Optional[float] = None
    basis: Literal["measured", "estimated", "ai"] = "measured"
    action: Optional[Action] = None


class Finding(_Out):
    text: str
    start: Optional[float] = None
    basis: Literal["measured", "estimated", "ai"] = "measured"


class Section(_Out):
    id: str
    label: str
    text: str
    basis: Literal["measured", "estimated", "ai"] = "ai"


class Report(_Out):
    depth: str
    coverage: Literal["full_media", "sampled", "measured_only"]
    coverage_note: str
    readiness: int = Field(ge=0, le=100)
    readiness_label: str
    summary: str
    platform: str = ""
    duration: float = 0
    dimensions: list[Dimension] = []
    sections: list[Section] = []
    business: list[Section] = []
    strengths: list[Finding] = []
    weaknesses: list[Finding] = []
    retention_risks: list[Finding] = []
    recommendations: list[Recommendation] = []
    hooks: list[str] = []
    titles: list[str] = []
    captions: list[str] = []
    plan: list[str] = []
    transcript: list[dict[str, Any]] = []
    activity: list[float] = []
    activity_step: float = 0
    missing: list[str] = []
    confidence: Literal["low", "medium", "high"] = "low"
    limitations: list[str] = []
    stages: list[dict[str, Any]] = []


# -- fingerprints and caching -------------------------------------------------


def metadata_of(project: StudioProject) -> Metadata:
    try:
        return Metadata.model_validate(project.metadata or {})
    except ValidationError:
        return Metadata()


def fingerprint(project: StudioProject, version: StudioVersion, ent: entitlements.Entitlement, depth: str) -> str:
    meta = metadata_of(project).model_dump(exclude={"draft_generation"})
    model = studio_settings.GEMINI_ANALYSIS_MODEL if depth in {"premium", "business"} else ""
    spec = [PIPELINE, features.FEATURE_VERSION, project.id, version.timeline.model_dump(), meta, depth, model, ent.frames, ent.full_video_seconds]
    return hashlib.sha256(json.dumps(spec, sort_keys=True, default=str).encode()).hexdigest()[:40]


def depth_for(user: User, basic: bool = False) -> str:
    ent = entitlements.for_user(user)
    return "standard" if basic and ent.premium else ent.analysis


async def cached(project: StudioProject, key: str) -> StudioAnalysis | None:
    return await StudioAnalysis.find_one(StudioAnalysis.project_id == project.id, StudioAnalysis.fingerprint == key)


async def analyses_today(user_id: str) -> int:
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return await StudioAnalysis.find(StudioAnalysis.user_id == user_id, StudioAnalysis.created_at >= start).count()


async def request(user: User, project: StudioProject, basic: bool = False) -> StudioAnalysis | StudioJob:
    """Reuse a matching analysis, or queue a new one."""
    from apps.api.studio import jobs

    version = await projects.head(project)
    if version is None or not jobs.output_ready(version.timeline):
        raise HTTPException(status_code=409, detail="Add or generate the media for every scene before analysing.")
    ent = entitlements.for_user(user)
    depth = depth_for(user, basic)
    key = fingerprint(project, version, ent, depth)
    hit = await cached(project, key)
    if hit:
        await hit.set({"shown_at": utcnow(), "version_id": version.id, "version_number": version.number})
        return hit
    if depth in {"premium", "business"}:
        try:
            ai_router.route(user, "content_prediction")
        except ai_router.RouteError as exc:
            await usage.record(user.id, "content_prediction", project_id=project.id, stage="Content analysis",
                               requested_model=studio_settings.GEMINI_ANALYSIS_MODEL, provider="gemini", status="unavailable", error=str(exc))
            raise HTTPException(status_code=503, detail=f"{exc} You can run a standard measured analysis instead.") from exc
    if not studio_settings.worker_enabled:
        raise HTTPException(status_code=503, detail="Studio processing is switched off on this server.")
    running = await StudioJob.find_one(StudioJob.project_id == project.id, StudioJob.kind == "analyse", {"state": {"$in": jobs.ACTIVE}})
    if running:
        return running
    if await analyses_today(user.id) >= ent.daily_analyses:
        raise HTTPException(status_code=429, detail=f"You've used today's {ent.daily_analyses} analyses. More are available tomorrow (UTC).")
    stale = await StudioJob.find_one(StudioJob.user_id == user.id, StudioJob.idempotency_key == f"analyse:{key}", StudioJob.state == "succeeded")
    if stale:
        await stale.delete()
    job = await jobs.enqueue(project, version, "analyse", {"depth": depth, "fingerprint": key}, f"analyse:{key}")
    if job.version_id != version.id:
        await job.set({"version_id": version.id})
    return job


# -- evidence -----------------------------------------------------------------


def clock(t: float) -> str:
    t = max(0, int(t))
    return f"{t // 60}:{t % 60:02d}"


def _lines(words: list[Word]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    current: list[Word] = []
    for w in words:
        if current and (w.start - current[-1].end > 0.7 or len(current) >= 14):
            out.append({"start": current[0].start, "end": current[-1].end, "text": " ".join(x.text for x in current)})
            current = []
        current.append(w)
        if w.text.endswith((".", "?", "!")):
            out.append({"start": current[0].start, "end": current[-1].end, "text": " ".join(x.text for x in current)})
            current = []
    if current:
        out.append({"start": current[0].start, "end": current[-1].end, "text": " ".join(x.text for x in current)})
    return out


CTA = re.compile(r"\b(follow|subscribe|link in|comment|share|save this|buy|shop|order|sign up|book|download|try it|click|dm|visit|get yours)\b", re.I)


def speech_facts(words: list[Word], duration: float) -> dict[str, Any]:
    if not words:
        return {"spoken": False}
    lines = _lines(words)
    span = max(0.5, words[-1].end - words[0].start)
    pauses = [[round(a.end, 2), round(b.start, 2)] for a, b in zip(words, words[1:]) if b.start - a.end >= 0.8]
    tokens = [re.sub(r"\W", "", w.text.lower()) for w in words]
    grams = Counter(" ".join(tokens[i:i + 4]) for i in range(len(tokens) - 3))
    repeated = [g for g, n in grams.most_common(5) if n > 1 and len(g) > 12]
    ctas = [line for line in lines if CTA.search(line["text"])]
    return {
        "spoken": True, "words": len(words), "first_word_at": words[0].start, "wpm": round(len(words) / span * 60),
        "opening": " ".join(w.text for w in words if w.start < words[0].start + 3),
        "pauses": pauses[:20], "repeated": repeated[:3], "cta": ctas[-1] if ctas else None,
        "share_of_video": round(min(1, sum(w.end - w.start for w in words) / max(0.1, duration)), 2),
    }


def scenes_of(t: Timeline, assets: dict[str, StudioAsset]) -> list[dict[str, Any]]:
    out = []
    for i, p in enumerate(lay_out(t), 1):
        s, a = p.scene, assets.get(p.scene.asset_id or "")
        out.append({
            "scene": i, "id": s.id, "start": round(p.start / t.fps, 2), "seconds": round(p.frames / t.fps, 2), "title": s.title,
            "kind": a.info.kind if a else "", "source": f"{a.info.width}x{a.info.height}" if a else "",
            "source_fps": a.info.fps if a else 0, "generated": bool(a and a.role == "generated"),
            "motion": s.motion.preset, "speed": s.speed, "transition": s.transition_out.type, "fit": s.fit,
        })
    return out


async def _trends(meta: Metadata, text: str) -> list[dict[str, Any]]:
    """Live trend topics that share words with this content."""
    try:
        rows = await TrendSignal.find({"source": {"$in": ["google_trends", "reddit", "hackernews"]},
                                       "captured_at": {"$gte": utcnow() - timedelta(days=7)}}).sort("-velocity").limit(200).to_list()
    except Exception:
        return []
    words = {w for w in re.findall(r"[a-z]{4,}", f"{text} {meta.niche} {meta.category} {' '.join(meta.hashtags)}".lower())}
    found = []
    for r in rows:
        overlap = words & set(re.findall(r"[a-z]{4,}", r.topic.lower()))
        if overlap:
            found.append({"topic": r.topic[:120], "source": r.source, "signal": r.signal_type, "region": r.region})
    return found[:5]


def legacy_signals(meta: Metadata, assets: list[StudioAsset]) -> dict[str, Any]:
    """The deterministic inputs of Swappy's existing scoring engine."""
    stand_in = SimpleNamespace(name=meta.title, description=meta.description, target_platform=meta.platform, target_audience=meta.audience)
    uploads = [SimpleNamespace(content_type=a.info.kind) for a in assets]
    out: dict[str, Any] = {
        "engine": scoring_engine.MODEL_VERSION,
        "metadata_completeness": scoring_engine._metadata_completeness(stand_in),
        "content_richness": scoring_engine._content_richness(uploads),
    }
    try:
        from services.feature_engine.text_features import extract_text_features
        text = extract_text_features(title=meta.title, description=meta.description, hashtags=meta.hashtags,
                                     genre_tags=[meta.category] if meta.category else None, target_platform=meta.platform)
        out["text_features"] = {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in text.items() if isinstance(v, (int, float))}
    except Exception:
        pass
    return out


# -- measured findings --------------------------------------------------------


class _Builder:
    def __init__(self, t: Timeline):
        self.t = t
        self.places = lay_out(t)
        self.dims: list[Dimension] = []
        self.recs: list[Recommendation] = []
        self.good: list[Finding] = []
        self.bad: list[Finding] = []
        self.risks: list[Finding] = []

    def scene_at(self, at: float):
        return next((p for p in reversed(self.places) if p.start / self.t.fps <= at + 1e-6), self.places[0])

    def rec(self, id: str, dim: str, title: str, detail: str, evidence: str, priority="medium", start=None, end=None,
            action: Action | None = None, basis="measured", why="") -> None:
        self.recs.append(Recommendation(id=id, dimension=dim, title=title, detail=detail, evidence=evidence, priority=priority,
                                        start=start, end=end, action=action, basis=basis, why=why))


def _act(label: str, *ops: dict[str, Any], **metadata: Any) -> Action:
    return Action(label=label, ops=EditPatch(ops=list(ops)).ops if ops else [], metadata=metadata)


def _score(value: float) -> int:
    return int(max(0, min(100, round(value))))


def measured_report(b: _Builder, f: dict[str, Any], speech: dict[str, Any], meta: Metadata, assets: dict[str, StudioAsset],
                    legacy: dict[str, Any], depth: str) -> None:
    t = b.t
    video = t.output == "video"
    plat = PLATFORMS[meta.platform]
    v, a = f["visual"], f["audio"]
    dur = total_seconds(t) if video else 0

    # Visual
    score, metrics = 85.0, []
    light = v.get("brightness", 0.5)
    metrics.append(Metric(label="Brightness", value=f"{light * 100:.0f}%", meaning="Average picture brightness. 30–70% is comfortable."))
    if light < 0.25:
        score -= 20
        b.rec("dark", "visual", "Brighten the picture", "The image is dark overall. Lift exposure so the subject reads on a phone screen.",
              f"Average brightness {light * 100:.0f}%", "high", action=_act("Brighten", {"op": "set_grade", "field": "exposure", "delta": 0.5}))
    elif light > 0.78:
        score -= 12
        b.rec("bright", "visual", "Bring exposure down", "The picture is very bright and may lose detail.",
              f"Average brightness {light * 100:.0f}%", action=_act("Reduce exposure", {"op": "set_grade", "field": "exposure", "delta": -0.4}))
    contrast = v.get("contrast", 0.5)
    metrics.append(Metric(label="Contrast", value=f"{contrast * 100:.0f}%", meaning="Spread between the darkest and lightest tones."))
    if contrast < 0.25:
        score -= 10
        b.rec("flat", "visual", "Add contrast", "Tones are bunched together, which can look flat.", f"Tonal spread {contrast * 100:.0f}%",
              action=_act("Add contrast", {"op": "set_grade", "field": "contrast", "delta": 0.2}))
    sharp = v.get("sharpness", 100)
    metrics.append(Metric(label="Edge detail", value="Soft" if sharp < 15 else "Clear", meaning="How crisp edges are in the rendered frame."))
    if sharp < 15:
        score -= 12
        b.rec("soft", "visual", "Sharpen a soft picture", "Edges look soft. A little sharpening helps, though a sharper source is better.",
              f"Edge detail {sharp:.0f}", action=_act("Sharpen", {"op": "set_grade", "field": "sharpen", "delta": 0.3}))
    used = [assets[s.asset_id] for s in t.scenes if s.asset_id in assets]
    small = min((min(x.info.width, x.info.height) for x in used), default=0)
    metrics.append(Metric(label="Source resolution", value=f"{small}px", meaning="Shortest side of the smallest source file."))
    if small and small < 700:
        score -= 15
        b.bad.append(Finding(text=f"A source file is only {small}px on its short side, so it may look soft when exported."))
    if v.get("clipped_highlights", 0) > 0.08:
        score -= 6
        b.rec("highlights", "visual", "Recover bright areas", "Parts of the frame are blown out.", f"{v['clipped_highlights'] * 100:.0f}% of pixels near white",
              "low", action=_act("Soften highlights", {"op": "set_grade", "field": "highlights", "delta": -0.3}))
    if score >= 80:
        b.good.append(Finding(text="Exposure, contrast and detail are in a comfortable range."))
    b.dims.append(Dimension(id="visual", label="Visual quality", score=_score(score), summary="Measured from the rendered frames.", metrics=metrics))

    if video:
        # Opening
        first = t.scenes[0]
        marks = sorted({round(p.start / t.fps, 2) for p in b.places[1:]} | {round(c, 2) for c in f["cuts"] if c > 0.2})
        hook_text = [x for x in t.text if x.scene_id == first.id and x.offset < 1.5]
        spoken_early = speech.get("spoken") and speech["first_word_at"] < 1.2
        change = marks[0] if marks else dur
        score = 50.0 + (20 if hook_text else 0) + (15 if spoken_early else 0) + (10 if change <= 3 else 0)
        score += 5 if v.get("opening_motion", 0) > 2 or first.motion.preset != "static" else -10
        metrics = [Metric(label="First cut", value=clock(change) if marks else "None", meaning="When the picture first changes shot."),
                   Metric(label="Opening text", value="Yes" if hook_text else "No", meaning="On-screen text in the first 1.5 seconds.")]
        if speech.get("spoken"):
            metrics.append(Metric(label="Speech starts", value=f"{speech['first_word_at']:.1f}s", meaning="When the first word is heard."))
        if speech.get("spoken") and speech["first_word_at"] > 1.2 and speech["first_word_at"] < first.duration - 0.5:
            cut = round(speech["first_word_at"] - 0.15, 2)
            b.rec("late_speech", "opening", "Trim the silent start", f"Cut the first {cut:.1f} seconds so the video opens on the speaker.",
                  f"First word at {speech['first_word_at']:.1f}s", "high", 0, speech["first_word_at"],
                  _act("Trim start", {"op": "trim_scene", "scene_id": first.id, "source_in": round(first.source_in + cut * first.speed, 3),
                                      "duration": round(first.duration - cut, 3)}))
        if not hook_text and not spoken_early:
            line = meta.title or (speech.get("opening") or "")
            b.rec("hook", "opening", "Open with a clear hook", "Nothing on screen or in the audio tells viewers what this is about in the first second.",
                  f"No text or speech before {clock(1)}", "high", 0, min(3, dur),
                  _act("Add hook text", {"op": "add_text", "scene_id": first.id, "text": line[:80], "style": "hook"}) if line else None, "estimated")
        if first.motion.preset == "static" and v.get("opening_motion", 9) < 1.5 and first.duration > 2:
            b.rec("static_open", "opening", "Add movement to the opening shot", "The opening frame barely moves. A slow push-in adds energy.",
                  f"Opening motion {v.get('opening_motion', 0):.1f}", "medium", 0, min(3, first.duration),
                  _act("Add push-in", {"op": "set_motion", "scene_id": first.id, "preset": "push_in", "strength": 0.35}))
        if score >= 80:
            b.good.append(Finding(text="The opening gets to the point quickly.", start=0))
        b.dims.append(Dimension(id="opening", label="Opening hook", score=_score(score), summary="What happens in the first three seconds.", metrics=metrics))

        # Pacing
        edges = [0.0, *marks, dur]
        shots = [(x, y) for x, y in zip(edges, edges[1:]) if y - x > 0.05]
        longest = max(shots, key=lambda s: s[1] - s[0])
        limit = plat["shot"] * 2
        avg = dur / max(1, len(shots))
        score = 85.0
        if longest[1] - longest[0] > limit:
            score -= min(30, (longest[1] - longest[0] - limit) * 2 + 10)
            p = b.scene_at(longest[0] + 0.05)
            b.risks.append(Finding(text=f"One shot holds for {longest[1] - longest[0]:.1f}s.", start=longest[0], basis="estimated"))
            if p.scene.motion.preset == "static":
                b.rec("long_shot", "pacing", "Break up the longest shot", "Add a gentle push-in, or cut part of this shot away.",
                      f"{clock(longest[0])}–{clock(longest[1])} without a cut", "medium", longest[0], longest[1],
                      _act("Add movement", {"op": "set_motion", "scene_id": p.scene.id, "preset": "push_in", "strength": 0.3}), "estimated")
        for i, (x, y) in enumerate(v.get("still_spans", [])[:3]):
            score -= 8
            b.risks.append(Finding(text=f"The picture is almost still for {y - x:.1f}s.", start=x))
            p = b.scene_at(x + 0.05)
            if i == 0 and p.scene.motion.preset == "static" and not any(r.id == "static_open" and p.scene.id == first.id for r in b.recs):
                b.rec("still", "pacing", "Animate the still section", "A slow camera move keeps a static shot alive.",
                      f"Little movement {clock(x)}–{clock(y)}", "medium", x, y,
                      _act("Add movement", {"op": "set_motion", "scene_id": p.scene.id, "preset": "push_in", "strength": 0.3}))
        b.dims.append(Dimension(id="pacing", label="Editing and pacing", score=_score(score), summary=f"{len(shots)} shots in {dur:.0f} seconds.", metrics=[
            Metric(label="Average shot", value=f"{avg:.1f}s", meaning=f"Time between cuts. Around {plat['shot']:g}s is typical for {plat['label']}."),
            Metric(label="Longest shot", value=f"{longest[1] - longest[0]:.1f}s", meaning="Longest stretch without a cut.")]))

        # Audio
        music = any(x.role == "music" for x in t.audio)
        if not a.get("present"):
            b.dims.append(Dimension(id="audio", label="Audio", score=35, summary="This video has no sound.", metrics=[Metric(label="Sound", value="None", meaning="No audible track.")]))
            b.rec("silent", "audio", "Add a soundtrack", "The video is silent. Add music or a voiceover.", "No audible sound measured", "high",
                  action=_act("Add music bed", {"op": "set_music", "synth": "bed_upbeat" if plat["shot"] <= 4 else "bed_calm"}))
        else:
            score = 85.0
            lufs = a.get("loudness_lufs")
            metrics = [Metric(label="Loudness", value=f"{lufs:.1f} LUFS" if lufs is not None else "Unknown", meaning="Integrated loudness. Around -14 LUFS suits social video."),
                       Metric(label="Quiet share", value=f"{a.get('silent_share', 0) * 100:.0f}%", meaning="Share of the video with near silence.")]
            if lufs is not None and lufs < -22:
                score -= 15
                if t.levels.original < 1 or t.levels.music < 1:
                    b.rec("quiet", "audio", "Raise the volume", "Your volume levels leave the mix quiet.", f"{lufs:.1f} LUFS",
                          action=_act("Reset levels", {"op": "set_levels", "original": 1, "music": 1}))
            if a.get("clipping", 0) > 0.001:
                score -= 15
                b.bad.append(Finding(text="The audio clips, which can sound distorted."))
            if a.get("silent_share", 0) > 0.3:
                score -= 15
                if not music:
                    b.rec("gaps", "audio", "Fill the silent gaps", "Much of the video is silent. A low music bed keeps it connected.",
                          f"{a['silent_share'] * 100:.0f}% near silence", action=_act("Add music bed", {"op": "set_music", "synth": "bed_calm"}))
            if speech.get("spoken") and speech.get("pauses"):
                total_pause = sum(y - x for x, y in speech["pauses"])
                if total_pause > 1.5:
                    x, y = speech["pauses"][0]
                    b.rec("pauses", "pacing", "Remove long pauses", f"Cut {len(speech['pauses'])} pauses totalling {total_pause:.1f}s.",
                          f"First pause {clock(x)}–{clock(y)}", "high" if total_pause > dur * 0.15 else "medium", x, y,
                          _act("Remove pauses", {"op": "remove_pauses", "min_pause": 0.6}))
                    b.risks.append(Finding(text=f"{total_pause:.1f}s of pauses in the speech.", start=x))
            if speech.get("spoken") and music and t.levels.music > 1:
                b.rec("music_loud", "audio", "Lower the music under speech", "Music is boosted above its default while someone is speaking.",
                      f"Music level {t.levels.music * 100:.0f}%", action=_act("Lower music", {"op": "set_levels", "music": 0.6}))
            b.dims.append(Dimension(id="audio", label="Audio", score=_score(score), summary="Measured from the final mix.", metrics=metrics))

        if speech.get("spoken"):
            score = 80.0
            wpm = speech["wpm"]
            metrics = [Metric(label="Speaking pace", value=f"{wpm} wpm", meaning="Words per minute. 130–180 is easy to follow."),
                       Metric(label="Captions", value="On" if t.captions.enabled else "Off", meaning="Whether speech is captioned.")]
            if wpm > 200 or wpm < 100:
                score -= 12
            if not t.captions.enabled:
                score -= 20
                b.rec("captions", "speech", "Turn on captions", "Speech is uncaptioned, so muted viewers miss it.",
                      f"{speech['words']} spoken words", "high", action=_act("Add captions", {"op": "set_captions", "style": "highlight"}))
            for phrase in speech.get("repeated", [])[:1]:
                b.bad.append(Finding(text=f"The phrase “{phrase}” is repeated."))
            b.dims.append(Dimension(id="speech", label="Speech and captions", score=_score(score), summary="Read from the transcript.", metrics=metrics))

    # Platform
    score, metrics = 85.0, [Metric(label="Format", value=f"{t.aspect}{f' · {dur:.0f}s' if video else ''}", meaning=f"Compared with {plat['label']}.")]
    if meta.platform:
        if video and t.aspect not in plat["aspects"]:
            score -= 30
            target = plat["aspects"][0]
            b.rec("aspect", "platform", f"Reframe for {plat['label']}", f"{plat['label']} is usually watched in {target}.", f"Currently {t.aspect}", "high",
                  action=_act(f"Reframe to {target}", {"op": "set_aspect", "aspect": target}))
        if video and dur > plat["max"]:
            score -= 30
            b.rec("too_long", "platform", f"Shorten for {plat['label']}", f"This is longer than {plat['label']} accepts.", f"{dur:.0f}s", "high",
                  action=_act("Shorten", {"op": "fit_duration", "seconds": plat["ideal"][1]}))
        elif video and dur > plat["ideal"][1] * 1.5:
            score -= 10
            b.rec("long", "platform", "Consider a tighter cut", f"Typical {plat['label']} videos run {plat['ideal'][0]}–{plat['ideal'][1]}s.", f"{dur:.0f}s",
                  "low", action=_act("Tighten", {"op": "fit_duration", "seconds": plat["ideal"][1]}), basis="estimated")
    else:
        score -= 15
    b.dims.append(Dimension(id="platform", label="Platform fit", score=_score(score), summary=plat["notes"], metrics=metrics))

    # Metadata
    filled = legacy["metadata_completeness"]
    score = 30 + filled * 60 + (10 if meta.hashtags else 0)
    b.dims.append(Dimension(id="metadata", label="Publishing details", score=_score(score), summary="How complete the title, description and audience are.", metrics=[
        Metric(label="Details filled", value=f"{round(filled * 4)} of 4", meaning="Title, description, platform and audience."),
        Metric(label="Hashtags", value=str(len(meta.hashtags)), meaning="Hashtags saved with this project.")]))
    if depth == "basic":
        b.recs = sorted(b.recs, key=lambda r: ("high", "medium", "low").index(r.priority))[:3]
        for r in b.recs:
            r.action = None


# -- model reasoning ----------------------------------------------------------

ACTION_TYPES = ("none", "trim_start", "trim_end", "move_to_front", "remove_scene", "remove_pauses", "add_hook_text", "add_cta_text",
                "captions", "aspect", "music", "lower_music", "raise_original", "enhance_voice", "motion", "grade", "stabilise",
                "speed", "fit_duration", "transition", "set_title", "set_description", "set_hashtags")


def action_from(spec: Any, t: Timeline) -> Action | None:
    """Turn the model's suggested action into validated edit operations."""
    if not isinstance(spec, dict) or not t.scenes:
        return None
    kind = str(spec.get("type") or "none")
    try:
        n = int(spec.get("scene") or 1)
        scene = t.scenes[min(max(n, 1), len(t.scenes)) - 1]
        value = float(spec.get("value") or 0)
        text = str(spec.get("text") or "").strip()
        video = t.output == "video"
        if kind == "trim_start" and video and 0.2 <= value < scene.duration - 0.5:
            return _act(f"Trim {value:.1f}s from start", {"op": "trim_scene", "scene_id": scene.id, "source_in": round(scene.source_in + value * scene.speed, 3), "duration": round(scene.duration - value, 3)})
        if kind == "trim_end" and video and 0.2 <= value < scene.duration - 0.5:
            return _act(f"Trim {value:.1f}s from end", {"op": "trim_scene", "scene_id": scene.id, "duration": round(scene.duration - value, 3)})
        if kind == "move_to_front" and scene.id != t.scenes[0].id:
            return _act("Move to opening", {"op": "move_scene", "scene_id": scene.id, "to_index": 0})
        if kind == "remove_scene" and len(t.scenes) > 1:
            return _act("Remove scene", {"op": "remove_scene", "scene_id": scene.id})
        if kind == "remove_pauses" and video:
            return _act("Remove pauses", {"op": "remove_pauses", "min_pause": 0.6})
        if kind == "add_hook_text" and text:
            return _act("Add hook text", {"op": "add_text", "scene_id": t.scenes[0].id, "text": text[:120], "style": "hook"})
        if kind == "add_cta_text" and text:
            return _act("Add call to action", {"op": "add_text", "scene_id": t.scenes[-1].id, "text": text[:120], "style": "cta"})
        if kind == "captions" and video and not t.captions.enabled:
            return _act("Add captions", {"op": "set_captions", "style": "highlight"})
        if kind == "aspect" and text in {"9:16", "16:9", "1:1", "4:5"} and text != t.aspect:
            return _act(f"Reframe to {text}", {"op": "set_aspect", "aspect": text})
        if kind == "music" and video:
            bed = text if text in {"bed_calm", "bed_cinematic", "bed_upbeat"} else "bed_calm"
            return _act("Add music bed", {"op": "set_music", "synth": bed})
        if kind == "lower_music" and any(a.role == "music" for a in t.audio):
            return _act("Lower music", {"op": "set_levels", "music": round(max(0.1, min(0.9, value or 0.6)), 2)})
        if kind == "raise_original" and video:
            return _act("Raise original audio", {"op": "set_levels", "original": round(max(1.05, min(1.5, value or 1.2)), 2)})
        if kind == "enhance_voice" and video:
            return _act("Clean up voice", {"op": "set_scene_audio", "enhance_voice": True})
        if kind == "motion" and video:
            preset = text if text in {"push_in", "pull_out", "pan_left", "pan_right", "handheld", "punch_in"} else "push_in"
            return _act("Add camera movement", {"op": "set_motion", "scene_id": scene.id, "preset": preset, "strength": 0.35})
        if kind == "grade" and text in {"exposure", "contrast", "saturation", "warmth", "shadows", "highlights", "sharpen", "vignette"}:
            return _act(f"Adjust {text}", {"op": "set_grade", "field": text, "delta": max(-0.6, min(0.6, value or 0.2))})
        if kind == "stabilise" and video:
            return _act("Stabilise", {"op": "set_stabilise", "scene_id": scene.id})
        if kind == "speed" and video and 0.5 <= value <= 2:
            return _act(f"Set {value:g}x speed", {"op": "set_speed", "scene_id": scene.id, "speed": value})
        if kind == "fit_duration" and video and 3 <= value < total_seconds(t):
            return _act(f"Cut to {value:.0f}s", {"op": "fit_duration", "seconds": value})
        if kind == "transition" and video and len(t.scenes) > 1:
            kind_ = text if text in {"cut", "dissolve", "fade_black", "slide_left", "zoom"} else "dissolve"
            return _act("Change transitions", {"op": "set_transition", "type": kind_})
        if kind == "set_title" and text:
            return _act("Use this title", title=text[:160])
        if kind == "set_description" and text:
            return _act("Use this description", description=text[:2200])
        if kind == "set_hashtags" and text:
            return _act("Use these hashtags", hashtags=re.findall(r"[\w]+", text)[:15])
    except (TypeError, ValueError, ValidationError):
        return None
    return None


SECTIONS = {
    "opening": "Opening hook", "visual": "Visual quality", "audio": "Audio quality", "story": "Storytelling",
    "pacing": "Editing and pacing", "audience": "Audience relevance", "platform": "Platform compatibility",
    "trends": "Trend relevance", "metadata": "Metadata effectiveness", "engagement": "Engagement opportunities",
    "conversion": "Conversion opportunities",
}
IMAGE_SECTIONS = {
    "composition": "Composition", "visual": "Image quality", "lighting": "Lighting and colour", "hierarchy": "Visual hierarchy",
    "text": "Text readability", "emotion": "Emotional impact", "audience": "Audience relevance", "platform": "Platform suitability",
    "trends": "Trend relevance", "metadata": "Metadata effectiveness", "engagement": "Engagement opportunities",
}
BUSINESS = {
    "positioning": "Brand positioning", "marketing": "Marketing effectiveness", "product": "Product presentation",
    "customer": "Customer relevance", "conversion": "Conversion opportunities", "cta": "Call to action",
    "consistency": "Brand consistency", "campaign": "Campaign alignment", "objective": "Business objective",
}


def _instructions(video: bool, business: bool) -> str:
    keys = list(SECTIONS if video else IMAGE_SECTIONS)
    shape = {
        "summary": "2-3 sentences on what this content is and how ready it is",
        "sections": {k: {"score": "0-100", "text": "specific assessment citing evidence"} for k in keys},
        "strengths": [{"text": "", "start": "seconds or null"}],
        "weaknesses": [{"text": "", "start": "seconds or null"}],
        "retention_risks": [{"text": "", "start": "seconds"}],
        "recommendations": [{"title": "", "detail": "exact change to make", "evidence": "what you saw, heard or read",
                             "why": "why it should help", "priority": "high|medium|low", "dimension": "one section key",
                             "start": "seconds or null", "end": "seconds or null",
                             "action": {"type": "|".join(ACTION_TYPES), "scene": "scene number", "value": "number", "text": "string"}}],
        "hooks": ["alternative opening lines"], "titles": [""], "captions": ["post captions"], "plan": ["ordered next steps"],
    }
    if business:
        shape["business"] = {k: "specific assessment" for k in BUSINESS}
    return (
        "You are a senior content strategist and video editor reviewing a creator's actual media. "
        "Base every statement on the attached media and the evidence JSON. Cite timestamps (m:ss), transcript quotes or metadata fields. "
        "Never give generic advice such as 'use trending hashtags' or 'make it engaging' without a concrete, specific change. "
        "Do not invent metrics, audience data, past performance or product claims. If metadata is missing, say so. "
        "Do not claim knowledge of proprietary recommendation algorithms and never promise virality. "
        "Only discuss trends listed in the evidence; if none, say no matching trend data was found. "
        "Give 4 to 7 recommendations ordered by impact. Attach an action only when one of the listed types really does the change: "
        "trim_start/trim_end value=seconds removed from that scene; move_to_front scene; remove_scene scene; add_hook_text/add_cta_text text=the words; "
        "aspect text=9:16|16:9|1:1|4:5; music text=bed_calm|bed_cinematic|bed_upbeat; lower_music value=0.1-0.9; raise_original value=1.05-1.5; "
        "motion text=push_in|pull_out|pan_left|pan_right|handheld|punch_in; grade text=exposure|contrast|saturation|warmth|shadows|highlights|sharpen|vignette and value=-0.6..0.6; "
        "speed value; fit_duration value=seconds; transition text; set_title/set_description/set_hashtags text. Otherwise type none. "
        + ("This is a business account: assess brand, product, customer and conversion in depth. " if business else "")
        + f"{llm.GUARD}\nReply with JSON shaped like:\n{json.dumps(shape)}"
    )


def _num(x: Any, limit: float) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return round(v, 2) if 0 <= v <= limit + 0.5 and limit > 0 else None


def _str(x: Any, n: int = 900) -> str:
    return str(x).strip()[:n] if isinstance(x, (str, int, float)) else ""


def _list(x: Any, n: int = 6, size: int = 400) -> list[str]:
    return [s for s in (_str(i, size) for i in (x if isinstance(x, list) else [])) if s][:n]


def _findings(x: Any, dur: float) -> list[Finding]:
    out = []
    for i in (x if isinstance(x, list) else [])[:6]:
        text = _str(i.get("text") if isinstance(i, dict) else i, 400)
        if text:
            out.append(Finding(text=text, start=_num(i.get("start"), dur) if isinstance(i, dict) else None, basis="ai"))
    return out


# -- pipeline -----------------------------------------------------------------


async def _sources(project: StudioProject, t: Timeline) -> tuple[dict[str, StudioAsset], dict[str, Source]]:
    assets = {a.id: a for a in await projects.list_assets(project.id) if a.role != "render"}
    sources = {}
    for i in t.asset_ids():
        if i in assets:
            a = assets[i]
            sources[i] = Source(path=await store.fetch(a), sha256=a.sha256, info=a.info, words=a.transcript or [],
                                generated=a.role == "generated", simulated=bool(a.provenance.get("simulated")))
    return assets, sources


async def _preview_file(project: StudioProject, version: StudioVersion, sources: dict[str, Source], folder: Path,
                        stop: threading.Event, progress) -> tuple[Path, str]:
    for a in reversed(await projects.list_assets(project.id)):
        if a.role == "render" and a.provenance.get("version_id") == version.id:
            try:
                return await store.fetch(a), a.mime
            except MediaError:
                break
    t = version.timeline
    renderer = Renderer(t, sources, "preview", stop, lambda f, s: progress(0.05 + f * 0.3, "Preparing a preview"))
    result = await asyncio.to_thread(renderer.render, folder, "analysis")
    return result.path, "video/mp4" if t.output == "video" else "image/jpeg"


async def run(job: StudioJob, stop: threading.Event, progress: Callable[[float, str], None]) -> dict[str, Any]:
    user = await User.get(job.user_id)
    project = await StudioProject.get(job.project_id)
    version = await StudioVersion.get(job.version_id)
    if not (user and project and version):
        raise MediaError("This project was deleted.")
    usage.current_project.set(project.id)
    ent = entitlements.for_user(user)
    depth = job.params.get("depth", ent.analysis)
    if depth in {"premium", "business"} and depth != ent.analysis:
        raise MediaError("Your plan changed before this analysis started. Start it again.")
    key = job.params["fingerprint"]
    hit = await cached(project, key)
    if hit:
        return {"analysis_id": hit.id}
    t = version.timeline
    video = t.output == "video"
    premium = depth in {"premium", "business"}
    meta = metadata_of(project)
    dur = total_seconds(t) if video else 0.0
    stages: list[dict[str, Any]] = []
    limitations = ["This is a readiness assessment of the content itself. It does not predict views or engagement."]

    def check() -> None:
        if stop.is_set():
            raise Cancelled()

    if video and depth != "basic":
        progress(0.03, "Reading the speech")
        voiced = {s.asset_id for s in t.scenes if s.asset_id and not s.audio.mute} | {a.asset_id for a in t.audio if a.role == "voiceover" and a.asset_id}
        if premium and voiced:
            if not await projects.ensure_words(user, project.id, voiced):
                limitations.append("Some speech couldn't be transcribed.")
            else:
                stages.append({"stage": "Transcription", "by": registry.label(registry.settings.AGENT_TRANSCRIBE_MODEL), "provider": "Groq"})
    check()
    assets, sources = await _sources(project, t)
    words = timeline_words(t, sources) if video else []
    speech = speech_facts(words, dur)

    work = studio_settings.root / "analysis"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work, ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        path, mime = await _preview_file(project, version, sources, folder, stop, progress)
        check()
        progress(0.4, "Measuring picture and sound")
        digest = f"{features.FEATURE_VERSION}:{await asyncio.to_thread(store.digest, path)}"
        known = await StudioMediaFeatures.get(digest)
        if known:
            f = known.features
        else:
            f = await asyncio.to_thread(features.measure, path, mime, stop)
            try:
                await StudioMediaFeatures(id=digest, features=f).insert()
            except DuplicateKeyError:
                pass
        stages.append({"stage": "Media measurement", "by": "FFmpeg", "provider": "Swappy"})
        check()

        legacy = legacy_signals(meta, [assets[i] for i in sources])
        stages.append({"stage": "Metadata signals", "by": f"Swappy scoring engine ({legacy['engine']})", "provider": "Swappy"})
        b = _Builder(t)
        measured_report(b, f, speech, meta, assets, legacy, depth)
        lines = _lines(words)
        missing = [label for field, label in (("title", "Title"), ("description", "Description"), ("platform", "Target platform"),
                                              ("audience", "Target audience"), ("objective", "Objective"), ("niche", "Niche")) if not getattr(meta, field)]
        missing += ["Historical performance", "Audience analytics"]
        limitations.append("No account performance history or audience analytics are connected, so nothing here is personalised to past results.")
        if any(s.simulated for s in sources.values()):
            limitations.append("This project contains simulated placeholder media.")

        coverage, note = "measured_only", "Measured the rendered file's picture, sound and timeline. No AI model looked at the media."
        sections: list[Section] = []
        business: list[Section] = []
        hooks: list[str] = []
        titles: list[str] = []
        captions: list[str] = []
        plan: list[str] = []
        summary = ""
        if premium:
            progress(0.55, "Preparing media for Gemini")
            media: list[google.Media] = []
            if not video:
                media.append(google.Media(await asyncio.to_thread(features.still_at, path, 0, folder, "still", stop), "image/jpeg", "The rendered image:"))
                coverage, note = "full_media", "Gemini looked at the rendered image."
            else:
                whole = b""
                if dur <= ent.full_video_seconds:
                    whole = await asyncio.to_thread(features.proxy, path, folder, stop)
                if whole and len(whole) < 14 * 1024 * 1024:
                    media.append(google.Media(whole, "video/mp4", "The full rendered video with its audio:"))
                    coverage, note = "full_media", f"Gemini watched the whole {dur:.0f}-second video with its audio."
                else:
                    cuts = sorted(set(f["cuts"]) | {p.start / t.fps for p in b.places[1:]})
                    times = features.sample_times(dur, cuts, ent.frames)
                    for i, at in enumerate(times):
                        media.append(google.Media(await asyncio.to_thread(features.still_at, path, at, folder, f"f{i}", stop), "image/jpeg", f"Frame at {clock(at)} ({at:.1f}s):"))
                    coverage = "sampled"
                    note = f"Gemini saw {len(times)} representative frames plus the transcript and measurements, rather than the full video."
                    limitations.append("Sampled analysis: moments between the sampled frames were only measured, not viewed.")
            check()
            trends = await _trends(meta, f"{meta.title} {meta.description} {' '.join(w.text for w in words)}")
            evidence = {
                "output": t.output, "aspect": t.aspect, "duration_seconds": round(dur, 2), "fps": t.fps if video else None,
                "platform": {"name": PLATFORMS[meta.platform]["label"], "guidance": PLATFORMS[meta.platform]["notes"]},
                "metadata": {k: v for k, v in meta.model_dump(exclude={"draft_generation"}).items() if v},
                "missing_metadata": missing,
                "brief": project.brief.model_dump(include={"concept", "hook", "audience"}) if project.brief else None,
                "scenes": [{k: v for k, v in s.items() if k != "id"} for s in scenes_of(t, assets)][:60],
                "on_screen_text": [{"text": x.text, "style": x.style, "scene": [s.id for s in t.scenes].index(x.scene_id) + 1, "offset": x.offset} for x in t.text[:30]],
                "captions": t.captions.model_dump(), "audio_tracks": [{"role": a.role, "source": a.synth or "file"} for a in t.audio[:10]],
                "levels": t.levels.model_dump(), "look": t.look,
                "measured": {"visual": {k: v for k, v in f["visual"].items() if k not in {"activity", "activity_step"}}, "audio": f["audio"], "detected_cuts": f["cuts"][:60]},
                "speech": speech, "transcript": lines[:120], "trends": trends,
                "measured_findings": [{"title": r.title, "evidence": r.evidence} for r in b.recs],
            }
            progress(0.65, "Gemini is reviewing the content")
            try:
                route = ai_router.route(user, "content_prediction")
                reply = await orchestrator.run_google(
                    user, route, lambda m: google.generate(m, json.dumps(evidence, ensure_ascii=False, default=str),
                                                           system=_instructions(video, depth == "business"), media=media,
                                                           json_output=True, max_tokens=8192),
                    hold=studio_settings.STUDIO_ANALYSIS_HOLD_USD, stage="Content analysis")
                data = google.parse_json(reply.text)
            except (ai_router.RouteError, orchestrator.AIError, google.GoogleAIError) as exc:
                raise MediaError(f"{exc} You can run a standard measured analysis instead.") from exc
            check()
            stages.append({"stage": "Multimodal reasoning", "by": registry.label(reply.model), "model": reply.model, "provider": "Google Gemini"})
            summary = _str(data.get("summary"), 1200)
            names = SECTIONS if video else IMAGE_SECTIONS
            raw_sections = data.get("sections") if isinstance(data.get("sections"), dict) else {}
            have = {d.id: d for d in b.dims}
            for k, label in names.items():
                item = raw_sections.get(k)
                text = _str(item.get("text") if isinstance(item, dict) else item)
                if not text:
                    continue
                sections.append(Section(id=k, label=label, text=text))
                score = _num(item.get("score"), 100) if isinstance(item, dict) else None
                if k in have:
                    have[k].summary = text
                    if score is not None:
                        have[k].score = _score(have[k].score * 0.5 + score * 0.5)
                elif score is not None and k in {"story", "audience", "composition", "hierarchy", "emotion", "engagement"}:
                    b.dims.append(Dimension(id=k, label=label, score=_score(score), summary=text, basis="ai"))
            if depth == "business":
                raw = data.get("business") if isinstance(data.get("business"), dict) else {}
                business = [Section(id=k, label=label, text=_str(raw.get(k))) for k, label in BUSINESS.items() if _str(raw.get(k))]
            files = await projects.materials(project.id)
            ai_recs: list[Recommendation] = []
            for i, r in enumerate((data.get("recommendations") or [])[:8] if isinstance(data.get("recommendations"), list) else []):
                if not isinstance(r, dict) or not _str(r.get("title")) or not _str(r.get("detail")):
                    continue
                action = action_from(r.get("action"), t)
                if action and action.ops:
                    try:
                        if patches.apply_patch(t, EditPatch(ops=action.ops), files).timeline == t and action.ops[0].op != "set_captions":
                            action = None
                    except (patches.EditError, ValidationError, MediaError):
                        action = None
                start = _num(r.get("start"), dur)
                end = _num(r.get("end"), dur)
                ai_recs.append(Recommendation(
                    id=f"ai{i}", title=_str(r["title"], 120), detail=_str(r["detail"]), evidence=_str(r.get("evidence"), 500), why=_str(r.get("why"), 500),
                    priority=r.get("priority") if r.get("priority") in {"high", "medium", "low"} else "medium",
                    dimension=_str(r.get("dimension"), 30), start=start, end=end if start is not None and end is not None and end > start else None,
                    basis="ai", action=action))
            taken = {json.dumps([o.model_dump() for o in r.action.ops], sort_keys=True) for r in ai_recs if r.action and r.action.ops}
            kept = [r for r in b.recs if not (r.action and json.dumps([o.model_dump() for o in r.action.ops], sort_keys=True) in taken)]
            b.recs = ai_recs + kept
            b.good = _findings(data.get("strengths"), dur) + b.good
            b.bad = _findings(data.get("weaknesses"), dur) + b.bad
            b.risks = _findings(data.get("retention_risks"), dur) + b.risks
            hooks, titles, captions, plan = _list(data.get("hooks"), 4, 160), _list(data.get("titles"), 4, 160), _list(data.get("captions"), 3, 1200), _list(data.get("plan"), 6)
        elif depth == "standard":
            progress(0.7, "Writing suggestions")
            ideas = await _standard_ideas(user, meta, lines, b)
            if ideas:
                summary, titles, captions = ideas.summary[:800], _list(ideas.titles, 3, 160), _list(ideas.captions, 2, 800)
                done = usage.last_operation.get() or {}
                stages.append({"stage": "Written suggestions", "by": done.get("model_label", ""), "model": done.get("actual_model", ""), "provider": "Groq"})

    order = {"high": 0, "medium": 1, "low": 2}
    recs = sorted(b.recs, key=lambda r: order[r.priority])[:12]
    weights = {"opening": 1.6, "visual": 1.2, "pacing": 1.2, "audio": 1.1, "story": 1.2, "metadata": 0.6}
    scored = [d for d in b.dims if d.score is not None]
    readiness = _score(sum(d.score * weights.get(d.id, 1) for d in scored) / sum(weights.get(d.id, 1) for d in scored))
    label = "Ready to publish" if readiness >= 80 else "Nearly there" if readiness >= 65 else "Needs work" if readiness >= 45 else "Early draft"
    if not summary:
        top = recs[0].title.lower() if recs else ""
        summary = f"{label}. " + (f"The most useful next step: {top}." if top else "No major issues were measured.")
    report = Report(
        depth=depth, coverage=coverage, coverage_note=note, readiness=readiness, readiness_label=label, summary=summary,
        platform=PLATFORMS[meta.platform]["label"], duration=round(dur, 2), dimensions=b.dims, sections=sections, business=business,
        strengths=b.good[:6], weaknesses=b.bad[:6], retention_risks=sorted(b.risks, key=lambda x: x.start or 0)[:8], recommendations=recs,
        hooks=hooks, titles=titles, captions=captions, plan=plan or [r.title for r in recs[:4]], transcript=lines[:200],
        activity=f["visual"].get("activity", []), activity_step=f["visual"].get("activity_step", 0), missing=missing,
        confidence="medium" if premium and coverage == "full_media" else "low", limitations=limitations, stages=stages,
    )
    row = StudioAnalysis(user_id=user.id, project_id=project.id, version_id=version.id, version_number=version.number,
                         fingerprint=key, depth=depth, report=report.model_dump())
    await row.insert()
    old = await StudioAnalysis.find(StudioAnalysis.project_id == project.id).sort("-created_at").skip(10).to_list()
    for o in old:
        await o.delete()
    return {"analysis_id": row.id}


class Ideas(BaseModel):
    summary: str
    titles: list[str]
    captions: list[str]


async def _standard_ideas(user: User, meta: Metadata, lines: list[dict[str, Any]], b: _Builder) -> Ideas | None:
    """Silver gets short written suggestions from the measured findings, without sending media."""
    if entitlements.for_user(user).tier != "silver" and not entitlements.for_user(user).premium:
        return None
    return await llm.ask(user, "Write a two-sentence summary of this content's readiness, three titles and two post captions. "
                         "Use only the facts given. Do not claim to have seen the media.", {
        "metadata": meta.model_dump(exclude={"draft_generation"}), "transcript": " ".join(x["text"] for x in lines)[:1500],
        "findings": [r.title for r in b.recs], "scenes": [s.title for s in b.t.scenes[:10]],
    }, Ideas, capability="conversation", unmetered=True)


def view(row: StudioAnalysis, current_version: str | None) -> dict[str, Any]:
    return {"id": row.id, "version_id": row.version_id, "version_number": row.version_number, "depth": row.depth,
            "stale": row.version_id != current_version, "applied": row.applied, "created_at": row.created_at, "report": row.report}


async def apply(user: User, project: StudioProject, analysis_id: str, rec_ids: list[str]) -> tuple[StudioVersion, list[str]]:
    row = await StudioAnalysis.get(analysis_id)
    if row is None or row.project_id != project.id or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Analysis not found.")
    report = Report.model_validate(row.report)
    chosen = [r for r in report.recommendations if r.id in rec_ids and r.action]
    if not chosen:
        raise HTTPException(status_code=422, detail="Choose a recommendation that can be applied.")
    version = await projects.head(project)
    ops: list[Any] = []
    meta: dict[str, Any] = {}
    notes: list[str] = []
    done: list[str] = []
    files = await projects.materials(project.id)
    for r in chosen:
        trial = [*ops, *r.action.ops]
        if r.action.ops:
            try:
                patches.apply_patch(version.timeline, EditPatch(ops=trial), files)
            except (patches.EditError, ValidationError, MediaError) as exc:
                if len(chosen) == 1:
                    raise HTTPException(status_code=422, detail=str(exc) if isinstance(exc, (patches.EditError, MediaError)) else "That change no longer fits this edit.") from exc
                notes.append(f"Skipped “{r.title}”: it no longer fits this edit.")
                continue
            ops = trial
        meta.update(r.action.metadata)
        done.append(r.id)
    if ops:
        version, outcome = await projects.apply_ops(user, project, version, ops)
        notes += outcome.notes
    if meta:
        merged = Metadata.model_validate({**metadata_of(project).model_dump(), **meta})
        await projects.touch(project, metadata=merged.model_dump())
    await row.set({"applied": sorted(set(row.applied) | set(done))})
    return version, notes
