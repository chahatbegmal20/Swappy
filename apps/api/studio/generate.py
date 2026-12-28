"""Quotes and runs generation for the scenes that need it."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException
from pydantic import BaseModel
from pymongo.errors import DuplicateKeyError

from apps.api.ai import usage
from apps.api.models.database import utcnow
from apps.api.studio import budget, ffmpeg, policy, projects, quality, store
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioAsset, StudioGeneration, StudioProject, StudioVersion
from apps.api.studio.ffmpeg import Cancelled, MediaError
from apps.api.studio.providers import router as models
from apps.api.studio.providers.base import GenRequest, ProviderError, download
from apps.api.studio.schemas import ASPECT_SIZE, Scene, Timeline

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
PARALLEL = 3
WAIT_LIMIT = 20 * 60


class QuoteLine(BaseModel):
    scene_id: str
    title: str
    model: str
    seconds: int
    resolution: str
    usd: float
    simulated: bool = False
    problem: str = ""
    model_id: str = ""
    provider: str = ""


class Quote(BaseModel):
    lines: list[QuoteLine] = []
    total_usd: float = 0
    ready: bool = True
    simulated: bool = False
    remaining_usd: float | None = None
    draft_available: bool = False
    draft: bool = False


def waiting(timeline: Timeline) -> list[Scene]:
    return [s for s in timeline.scenes if s.generation and s.generation.status == "needed"]


def _dimensions(timeline: Timeline, scene: Scene, mode: str, assets: dict[str, StudioAsset]) -> tuple[int, int, str]:
    aspect = timeline.aspect
    if aspect == "original":
        ref = next((assets[i] for i in scene.generation.reference_asset_ids if i in assets), None)
        ratio = ref.info.width / ref.info.height if ref and ref.info.height else 0.8
        aspect = "4:5" if ratio < 1 else "16:9"
    else:
        width, height = ASPECT_SIZE[aspect]
        ratio = width / height
    if scene.generation.task in {"text_to_image", "image_edit"}:
        # Just under a whole number of megapixels, because providers round up.
        area = 990_000 if mode == "economy" else 1_980_000
        width, height = (area * ratio) ** 0.5, (area / ratio) ** 0.5
        scale = min(1.0, 2048 / max(width, height))
        return max(512, int(width * scale) // 16 * 16), max(512, int(height * scale) // 16 * 16), aspect
    if aspect not in {"9:16", "16:9"} and models.gemini_pinned(scene.generation.task):
        # Gemini video is made in 9:16 or 16:9. The edit crops it to the project's shape.
        aspect = "9:16" if ratio <= 1 else "16:9"
        width, height = ASPECT_SIZE[aspect]
        ratio = width / height
    short = 720 if mode == "economy" else 1080
    width, height = (short, short / ratio) if ratio < 1 else (short * ratio, short)
    return int(width) // 2 * 2, int(height) // 2 * 2, aspect


async def _choices(project: StudioProject, timeline: Timeline, scene: Scene, assets: dict[str, StudioAsset]) -> list[models.Choice]:
    width, height, aspect = _dimensions(timeline, scene, project.mode, assets)
    return await models.choose(
        task=scene.generation.task, mode=project.mode, aspect=aspect, seconds=scene.source_duration, width=width, height=height,
        references=len(scene.generation.reference_asset_ids), draft=bool(project.metadata.get("draft_generation")),
    )


def _why_none(scene: Scene) -> str:
    task = scene.generation.task
    if not models.can_generate():
        if not studio_settings.provider_key("gemini"):
            return "Google Gemini isn't connected on this server. An admin needs to set GEMINI_API_KEY on the API."
        return "Paid generation is switched off on this server."
    if models.gemini_pinned(task):
        if scene.source_duration > 15:
            return "Gemini Omni makes shots of up to 15 seconds. Shorten or split this scene."
        return "Gemini is resting after repeated failures. Try again in a few minutes."
    return "No connected model can make this shot. Add your own clip or change the shot."


async def quote(project: StudioProject, timeline: Timeline) -> Quote:
    result = Quote()
    todo = waiting(timeline)
    if not todo:
        return result
    assets = {a.id: a for a in await projects.list_assets(project.id)}
    for scene in todo:
        options = await _choices(project, timeline, scene, assets)
        if options:
            best = options[0]
            result.lines.append(QuoteLine(
                scene_id=scene.id, title=scene.title, model=best.model.label, seconds=best.seconds, resolution=best.resolution,
                usd=best.estimate_usd, simulated=best.model.provider == "simulated",
                model_id=best.model.endpoint, provider=best.model.provider,
            ))
            result.draft_available = result.draft_available or "360p" in best.model.resolutions
        else:
            result.ready = False
            result.lines.append(QuoteLine(
                scene_id=scene.id, title=scene.title, model="", seconds=0, resolution="", usd=0, problem=_why_none(scene),
            ))
    result.total_usd = round(sum(x.usd for x in result.lines), 4)
    result.simulated = any(x.simulated for x in result.lines)
    result.draft = bool(project.metadata.get("draft_generation"))
    if result.total_usd > 0:
        result.remaining_usd = await budget.remaining(project.user_id)
    return result


async def _reference(scene: Scene, asset: StudioAsset, width: int, height: int, folder: Path, crop: bool) -> tuple[Path, str]:
    """A copy to send out: cropped to shape, reduced, and with location and device details removed."""
    source = await store.fetch(asset)
    if scene.generation.task == "video_edit":
        out = folder / "clip.mp4"
        start = min(scene.source_in, max(0.0, asset.info.duration - 3))
        length = min(10.0, max(3.0, scene.source_duration), asset.info.duration)
        if asset.info.duration < 3:
            raise MediaError("AI video changes need a clip of at least 3 seconds.")
        await asyncio.to_thread(ffmpeg.run, [
            "-ss", f"{start:.3f}", "-t", f"{length:.3f}", *ffmpeg.input_args(source), "-map_metadata", "-1",
            "-vf", "scale='if(gt(iw,ih),-2,720)':'if(gt(iw,ih),720,-2)',format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", str(out)])
        return out, "video/mp4"
    out = folder / f"{asset.id}.jpg"
    shape = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}" if crop else "scale='min(2048,iw)':-2"
    flat = "format=rgba,split[a][b];[b]drawbox=c=0xF3F1EE:t=fill:replace=1[c];[c][a]overlay=format=auto,"
    seek = ["-ss", f"{scene.source_in:.3f}"] if asset.info.kind == "video" else []
    await asyncio.to_thread(ffmpeg.run, [
        *seek, *ffmpeg.input_args(source), "-map_metadata", "-1", "-frames:v", "1",
        "-vf", f"{flat if asset.info.kind == 'image' else ''}{shape}", "-q:v", "2", "-update", "1", str(out)])
    return out, "image/jpeg"


def _key(project: StudioProject, scene: Scene, timeline: Timeline, attempt: int) -> str:
    spec = [project.id, scene.id, scene.generation.model_dump(exclude={"status"}), timeline.aspect, scene.source_duration, project.mode, attempt]
    if project.metadata.get("draft_generation"):
        spec.append("draft")
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:40]


async def _pause(seconds: float, cancel: threading.Event) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cancel.is_set():
            raise Cancelled()
        await asyncio.sleep(min(0.5, seconds))


async def _collect(gen: StudioGeneration, scene: Scene, folder: Path, cancel: threading.Event) -> Path:
    """Wait for a submitted request and bring its file here. Safe to call again after a restart."""
    provider = models.adapter(gen.provider)
    started = time.monotonic()
    misses = 0
    while True:
        try:
            state = await provider.poll(gen.provider_ref)
            misses = 0
        except ProviderError as exc:
            # A failed status check says nothing about the job itself, so ask again.
            if not exc.transient or misses >= 8:
                raise
            misses += 1
            state = None
        if state and state.state == "done":
            break
        if time.monotonic() - started > WAIT_LIMIT:
            raise ProviderError("The provider took too long.", charged=True)
        try:
            await _pause(4, cancel)
        except Cancelled:
            await provider.cancel(gen.provider_ref)
            raise
    if state.usage:
        gen.request["usage"] = {k: state.usage.get(k) for k in ("model", "input_tokens", "output_tokens")}
        if gen.provider_ref.get("file"):
            (studio_settings.root / "gemini" / gen.provider_ref["file"]).unlink(missing_ok=True)
    raw = folder / "result"
    if state.path:
        return state.path
    if state.data:
        raw.write_bytes(state.data)
    else:
        headers = {"x-goog-api-key": studio_settings.provider_key("gemini")} if gen.provider == "gemini" else None
        await download(state.url, raw, models.result_hosts(gen.provider), headers)
    return raw


async def _finish(gen: StudioGeneration, state: str, actual: float, error: str = "", asset_id: str | None = None) -> None:
    await gen.set({"state": state, "actual_usd": actual, "error": error, "asset_id": asset_id, "updated_at": utcnow()})
    await budget.settle(gen.project_id, gen.request.get("periods", []), gen.reserved_usd, actual)
    model = next((m for m in models.registry() if m.id == gen.model_id), None)
    endpoint = model.endpoint if model else gen.model_id
    reported = gen.request.get("usage") or {}
    capability = {"text_to_image": "image_generation", "image_edit": "image_editing", "video_edit": "video_editing"}.get(gen.task, "video_generation")
    created = gen.created_at if gen.created_at.tzinfo else gen.created_at.replace(tzinfo=utcnow().tzinfo)
    await usage.record(
        gen.user_id, capability, project_id=gen.project_id, stage="Media generation",
        requested_model=gen.request.get("requested_model") or endpoint, resolved_model=endpoint, provider=gen.provider,
        actual_model=reported.get("model") or endpoint, status="succeeded" if state == "succeeded" else "failed",
        duration_ms=max(0, int((utcnow() - created).total_seconds() * 1000)),
        input_tokens=int(reported.get("input_tokens") or 0), output_tokens=int(reported.get("output_tokens") or 0),
        cost_usd=actual, error=error, fallback_reason=gen.request.get("fallback_reason", ""),
    )


async def make_scene(project: StudioProject, timeline: Timeline, scene: Scene, cancel: threading.Event) -> StudioAsset:
    assets = {a.id: a for a in await projects.list_assets(project.id)}
    spec = scene.generation
    missing = [i for i in spec.reference_asset_ids if i not in assets]
    if missing:
        raise MediaError("A file this shot depends on was deleted.")
    policy.check_generation(spec, [projects.to_material(assets[i]) for i in spec.reference_asset_ids])
    width, height, aspect = _dimensions(timeline, scene, project.mode, assets)
    options = await _choices(project, timeline, scene, assets)
    ceiling = options[0].estimate_usd if options else 0
    tried: set[str] = set()
    last = "No connected model can make this shot."

    for attempt in range(MAX_ATTEMPTS):
        if cancel.is_set():
            raise Cancelled()
        gen = await StudioGeneration.get(_key(project, scene, timeline, attempt))
        if gen and gen.state == "succeeded" and gen.asset_id in assets:
            return assets[gen.asset_id]
        if gen and gen.state == "reserved":
            # We stopped between paying and hearing back. Assume it was billed and don't repeat it blindly.
            await _finish(gen, "failed", gen.reserved_usd, "Interrupted while being sent")
            gen = await StudioGeneration.get(gen.id)
        if gen and gen.state in {"failed", "succeeded"}:
            tried.add(gen.model_id)
            last = gen.error or last
            continue
        with tempfile.TemporaryDirectory(dir=_scratch(), ignore_cleanup_errors=True) as temp:
            folder = Path(temp)
            if gen is None:
                # Fallbacks may cost the same or less than what was quoted, never more.
                fitting = [c for c in options if c.estimate_usd <= ceiling + 1e-6]
                choice = next((c for c in fitting if c.model.id not in tried), fitting[0] if fitting else None)
                if choice is None:
                    break
                refs = [
                    await _reference(scene, assets[i], width, height, folder, crop=n == 0 and timeline.aspect != "original")
                    for n, i in enumerate(spec.reference_asset_ids[: choice.model.max_references])
                ]
                periods = await budget.reserve(project.id, project.user_id, choice.estimate_usd)
                gen = StudioGeneration(
                    id=_key(project, scene, timeline, attempt), user_id=project.user_id, project_id=project.id, scene_id=scene.id,
                    task=spec.task, model_id=choice.model.id, provider=choice.model.provider, reserved_usd=choice.estimate_usd,
                    request={
                        "prompt": spec.prompt, "seed": spec.seed, "seconds": choice.seconds, "resolution": choice.resolution,
                        "aspect": aspect, "references": spec.reference_asset_ids, "periods": periods,
                        "requested_model": options[0].model.endpoint,
                        "fallback_reason": f"{options[0].model.label} failed: {last}" if choice.model.id != options[0].model.id else "",
                    },
                )
                try:
                    await gen.insert()
                except DuplicateKeyError:
                    await budget.settle(project.id, periods, choice.estimate_usd, 0)
                    raise MediaError("This shot is already being made.") from None
                try:
                    reference = await models.adapter(choice.model.provider).submit(choice.model.endpoint, GenRequest(
                        task=spec.task, prompt=spec.prompt, width=width, height=height, aspect=aspect, seconds=choice.seconds,
                        resolution=choice.resolution, seed=spec.seed, title=scene.title, references=refs,
                    ))
                except ProviderError as exc:
                    await _failed(gen, exc)
                    tried.add(gen.model_id)
                    last = str(exc)
                    if exc.charged:
                        raise MediaError(f"{exc} It may have been billed, so I haven't sent it again.") from exc
                    if exc.retryable:
                        await _pause(2 * (attempt + 1), cancel)
                    continue
                await gen.set({"state": "submitted", "provider_ref": reference, "updated_at": utcnow()})
            try:
                raw = await _collect(gen, scene, folder, cancel)
                simulated = gen.provider == "simulated"
                problems = [] if spec.task in {"text_to_image", "image_edit"} or simulated else await asyncio.to_thread(
                    quality.check_clip, raw, min(gen.request["seconds"], 10 if spec.task == "video_edit" else 60))
                model = next((m for m in models.registry() if m.id == gen.model_id), None)
                asset = await projects.save_asset(
                    user_id=project.user_id, project_id=project.id, path=raw, role="generated", filename=scene.title, consent=True,
                    provenance={
                        "provider": gen.provider, "model": model.label if model else gen.model_id,
                        "endpoint": (gen.request.get("usage") or {}).get("model") or (model.endpoint if model else ""),
                        "fallback_reason": gen.request.get("fallback_reason", ""),
                        "task": spec.task, "prompt": spec.prompt, "seed": spec.seed, "references": spec.reference_asset_ids,
                        "resolution": gen.request["resolution"], "cost_usd": gen.reserved_usd, "simulated": simulated,
                        "problems": problems, "made_at": utcnow().isoformat(),
                    },
                )
            except Cancelled:
                # The provider may already have done the work, so the money stays counted.
                await _finish(gen, "failed", gen.reserved_usd, "Cancelled")
                raise
            except ProviderError as exc:
                await _failed(gen, exc)
                tried.add(gen.model_id)
                last = str(exc)
                continue
            except MediaError as exc:
                await _finish(gen, "failed", gen.reserved_usd, str(exc))
                tried.add(gen.model_id)
                last = "The provider returned a damaged file."
                continue
            await _finish(gen, "succeeded", gen.reserved_usd, asset_id=asset.id)
            await models.record(gen.model_id, True)
            return asset
    raise MediaError(last)


async def _failed(gen: StudioGeneration, exc: ProviderError) -> None:
    logger.warning("Generation %s on %s failed: %s", gen.id, gen.model_id, exc)
    await _finish(gen, "failed", gen.reserved_usd if exc.charged else 0, str(exc))
    await models.record(gen.model_id, False)


def _scratch() -> Path:
    path = studio_settings.root / "generate"
    path.mkdir(parents=True, exist_ok=True)
    return path


async def run(project: StudioProject, version: StudioVersion, cancel: threading.Event, progress: Callable[[float, str], None]) -> dict[str, Any]:
    """Make every waiting shot, then put the finished ones into the current version."""
    todo = waiting(version.timeline)
    # A fresh approval may try again after attempts that were refused without charge.
    for scene in todo:
        keys = [_key(project, scene, version.timeline, n) for n in range(MAX_ATTEMPTS)]
        rows = [r for r in [await StudioGeneration.get(k) for k in keys] if r]
        if len(rows) == MAX_ATTEMPTS and all(r.state == "failed" and not r.actual_usd for r in rows):
            for r in rows:
                await r.delete()
    made: dict[str, StudioAsset] = {}
    failures: dict[str, str] = {}
    gate = asyncio.Semaphore(PARALLEL)

    async def one(scene: Scene) -> None:
        async with gate:
            try:
                made[scene.id] = await make_scene(project, version.timeline, scene, cancel)
            except (MediaError, budget.BudgetError, policy.PolicyError) as exc:
                failures[scene.id] = str(exc)
            progress((len(made) + len(failures)) / max(1, len(todo)), f"Made {len(made)} of {len(todo)} shots")

    progress(0, f"Making {len(todo)} {'shot' if len(todo) == 1 else 'shots'}")
    results = await asyncio.gather(*(one(s) for s in todo), return_exceptions=True)
    problem = next((r for r in results if isinstance(r, BaseException)), None)
    current = version
    if made:
        # Finished shots are kept even if another failed or the job was cancelled: they are paid for.
        current = await _place(project.id, version, made)
    if problem:
        raise problem
    if failures and not made:
        raise MediaError(next(iter(failures.values())))
    return {"version_id": current.id, "made": len(made), "failures": failures}


async def _place(project_id: str, version: StudioVersion, made: dict[str, StudioAsset]) -> StudioVersion:
    wanted = {s.id: s.generation for s in version.timeline.scenes if s.id in made}
    for _ in range(5):
        project = await StudioProject.get(project_id)
        current = await projects.head(project)
        timeline = current.timeline.model_copy(deep=True)
        placed = 0
        scored = any(a.role in {"music", "ambience"} for a in timeline.audio)
        for scene in timeline.scenes:
            # The user may have edited while this ran. Only fill scenes still waiting for this exact shot.
            if scene.id in made and scene.generation == wanted[scene.id]:
                asset = made[scene.id]
                scene.asset_id, scene.source_in = asset.id, 0
                if asset.info.kind == "video":
                    scene.duration = round(min(scene.duration, asset.info.duration / scene.speed), 3)
                    scene.audio.mute = scored and scene.generation.task != "video_edit"
                scene.generation = scene.generation.model_copy(update={"status": "done"})
                placed += 1
        if not placed:
            return current
        try:
            return await projects.commit(project, Timeline.model_validate(timeline.model_dump()), f"Added {placed} generated {'shot' if placed == 1 else 'shots'}")
        except HTTPException:
            continue
    raise MediaError("The project kept changing while shots were being added. They are saved in your files.")
