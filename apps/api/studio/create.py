"""Content generation: turns the AI Create controls into a planned shot or sequence."""
from __future__ import annotations

import io
import tempfile
import wave
from pathlib import Path
from typing import Literal, Optional

from fastapi import HTTPException
from pydantic import Field

from apps.api.ai import entitlements, google, orchestrator, router as ai_router
from apps.api.models.database import User
from apps.api.studio import policy, projects
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioProject, StudioVersion
from apps.api.studio.patches import EditError
from apps.api.studio.prompts import shot_prompt
from apps.api.studio.schemas import (
    AddAudio, Aspect, GenerationSpec, LookId, MotionPreset, Scene, ShotSpec, ShotType, Strict, Timeline,
)

Kind = Literal["text_to_video", "image_to_video", "text_to_image", "image_edit", "video_edit", "sequence"]

PRESETS = {
    "cinematic": "Cinematic short film",
    "product_photo": "Product photograph",
    "product_ad": "Product advertisement",
    "social": "Social media clip",
    "promo": "Promotional content",
    "ugc": "Creator-style UGC video",
}
MOVES = {
    "static": "Locked-off camera on a tripod", "push_in": "Slow dolly push in", "pull_out": "Slow dolly pull out",
    "pan_left": "Smooth pan to the left", "pan_right": "Smooth pan to the right", "tilt_up": "Slow tilt up",
    "handheld": "Controlled handheld camera with natural micro-movement", "punch_in": "Quick push in",
}


class CreateRequest(Strict):
    kind: Kind
    prompt: str = Field(min_length=3, max_length=2000)
    preset: Literal["cinematic", "product_photo", "product_ad", "social", "promo", "ugc"] = "cinematic"
    style: str = Field("", max_length=200)
    framing: ShotType = "medium"
    movement: MotionPreset = "push_in"
    lighting: str = Field("", max_length=200)
    look: LookId = "none"
    rhythm: Literal["slow", "steady", "fast"] = "steady"
    seconds: int = Field(5, ge=3, le=60)
    aspect: Aspect = "9:16"
    audio_style: str = Field("", max_length=200)
    brand: str = Field("", max_length=400)
    reference_ids: list[str] = Field(default_factory=list, max_length=6)
    inspiration_id: Optional[str] = None
    scene_id: Optional[str] = None


def _describe(r: CreateRequest) -> str:
    moving = r.kind in {"text_to_video", "image_to_video", "video_edit", "sequence"}
    parts = [r.prompt.strip().rstrip(".") + "."]
    if r.style:
        parts.append(f"Visual style: {r.style}.")
    if moving and r.kind != "video_edit":
        parts.append(f"Camera: {MOVES[r.movement]}.")
    if r.brand:
        parts.append(f"Brand feel: {r.brand}.")
    return " ".join(parts)


def _inspired(m) -> str:
    """Borrow measured qualities from a reference without copying its footage."""
    info = m.info
    bits = []
    if info.brightness is not None:
        bits.append("low-key, moody light" if info.brightness < 0.3 else "bright, airy light" if info.brightness > 0.65 else "balanced natural light")
    if info.kind == "video" and info.duration:
        per = info.duration / (len(info.cuts) + 1)
        bits.append("energetic pacing" if per < 2 else "measured pacing" if per < 5 else "calm, unhurried pacing")
    return ("Inspired by " + " and ".join(bits) + ".") if bits else ""


async def create(user: User, project: StudioProject, r: CreateRequest) -> StudioVersion:
    policy.check_prompt(f"{r.prompt} {r.style} {r.brand}")
    files = await projects.materials(project.id)
    refs = [files.get(i) for i in r.reference_ids]
    if any(m is None for m in refs):
        raise EditError("One of the chosen files isn't in this project.")
    if r.inspiration_id:
        muse = files.get(r.inspiration_id)
        if muse is None or muse.info.kind == "audio":
            raise EditError("Choose a video or photo from this project for inspiration.")
        r = r.model_copy(update={"style": (r.style + " " + _inspired(muse)).strip()[:200]})
    current = await projects.head(project)
    aspect = r.aspect if r.aspect != "original" else "4:5"

    if r.kind == "sequence":
        pace = {"slow": "slow, lingering pace", "steady": "steady pace", "fast": "fast, energetic cuts"}[r.rhythm]
        brief = (f"{PRESETS[r.preset]}. {r.seconds} second video, {aspect}. {_describe(r)} Lighting: {r.lighting or 'natural'}. "
                 f"Editing rhythm: {pace}. Audio: {r.audio_style or 'natural ambience'}.")
        timeline, planned, notes = await projects.plan(user, project, brief[:4000])
        if r.look != "none":
            timeline.look = r.look
        timeline.aspect = aspect
        version = await projects.commit(project, Timeline.model_validate(timeline.model_dump()), f"Planned: {planned.title}")
        await projects.touch(project, brief=planned.model_dump(), **({"title": planned.title} if project.title == "Untitled" else {}))
        if notes:
            await projects.say(project, "studio", " ".join(notes))
        return version

    image = r.kind in {"text_to_image", "image_edit"}
    if r.kind in {"image_to_video", "image_edit"} and (not refs or refs[0].info.kind != "image"):
        raise EditError("Choose a photo to start from.")
    if r.kind == "video_edit" and (not refs or refs[0].info.kind != "video"):
        raise EditError("Choose a video clip to change.")
    shot = ShotSpec(description=_describe(r)[:1500], shot_type=r.framing, lighting=r.lighting[:300],
                    sound="" if image else r.audio_style[:300], lens_mm=85 if r.preset == "product_photo" else 35)
    if r.kind in {"image_edit", "video_edit"}:
        prompt = f"{_describe(r)} Keep everything else the same."
    else:
        keep = " Keep the product's shape, colour, label and proportions exactly as shown." if any(m.role == "product" for m in refs) else ""
        prompt = shot_prompt(shot, r.look, realism=not r.style) + keep
        if r.style:
            prompt += " No added text, no watermark."
    spec = GenerationSpec(task=r.kind, prompt=prompt[:4000], reference_asset_ids=r.reference_ids, seed=(len(project.messages) * 7919 + 101) % 2_000_000)
    policy.check_generation(spec, refs)
    seconds = 3.0 if image else float(min(15, r.seconds))
    if r.kind == "video_edit":
        seconds = max(3.0, min(10.0, refs[0].info.duration, float(r.seconds)))
    scene = Scene(title=r.prompt.strip()[:60], shot=shot, duration=seconds, generation=spec,
                  asset_id=refs[0].id if r.kind in {"image_edit", "video_edit"} else None)

    if current is None:
        timeline = Timeline(output="image" if image else "video", aspect=aspect, look=r.look, scenes=[scene])
        if project.title == "Untitled":
            await projects.touch(project, title=r.prompt.strip()[:60])
    else:
        timeline = current.timeline.model_copy(deep=True)
        if r.scene_id:
            target = next((s for s in timeline.scenes if s.id == r.scene_id), None)
            if target is None:
                raise EditError("That scene doesn't exist.")
            target.generation, target.shot = spec, shot
        elif timeline.output == "video":
            if len(timeline.scenes) >= 120:
                raise EditError("The timeline is full. Trim or remove a clip first.")
            if sum(s.duration for s in timeline.scenes) + scene.duration > 600:
                raise EditError("The timeline is full. Trim or remove a clip first.")
            timeline.scenes = [*timeline.scenes, scene]
        elif image:
            timeline.output = "carousel"
            timeline.scenes = [*timeline.scenes, scene]
        else:
            timeline = Timeline(output="video", aspect=aspect, look=r.look, scenes=[scene])
    return await projects.commit(project, Timeline.model_validate(timeline.model_dump()), f"Added an AI shot: {scene.title}")


class VoiceoverRequest(Strict):
    text: str = Field(min_length=2, max_length=1200)
    voice: Literal["Kore", "Puck", "Charon", "Aoede", "Fenrir"] = "Kore"


def _wav(data: bytes, mime: str) -> bytes:
    if data[:4] == b"RIFF":
        return data
    rate = 24000
    for part in mime.split(";"):
        if part.strip().startswith("rate="):
            rate = int(part.split("=")[1])
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data)
    return out.getvalue()


async def voiceover(user: User, project: StudioProject, r: VoiceoverRequest) -> StudioVersion:
    entitlements.require_premium(user, "AI voiceover")
    policy.check_prompt(r.text)
    current = await projects.head(project)
    if current is None or current.timeline.output != "video":
        raise HTTPException(status_code=409, detail="Start a video first, then add a voiceover.")
    try:
        route = ai_router.route(user, "speech_generation")
        reply = await orchestrator.run_google(user, route, lambda m: google.speech(m, r.text, r.voice),
                                              hold=studio_settings.STUDIO_VOICEOVER_HOLD_USD, stage="Voiceover")
    except (ai_router.RouteError, orchestrator.AIError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    clip = reply.media[0]
    folder = studio_settings.root / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, ignore_cleanup_errors=True) as temp:
        path = Path(temp) / "voice.wav"
        path.write_bytes(_wav(clip.data, clip.mime))
        asset = await projects.save_asset(
            user_id=user.id, project_id=project.id, path=path, role="generated", filename="AI voiceover", consent=True,
            provenance={"provider": "gemini", "model": route.model.label, "endpoint": reply.model, "task": "speech",
                        "prompt": r.text, "cost_usd": route.model.cost.tokens(reply.input_tokens, reply.output_tokens), "simulated": False},
        )
    version, _ = await projects.apply_ops(user, project, current, [AddAudio(op="add_audio", asset_id=asset.id, role="voiceover")])
    return version
