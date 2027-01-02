"""Studio API. Every route checks that the caller owns the project."""
from __future__ import annotations

import re
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.api.ai import entitlements, router as ai_router, usage
from apps.api.core.config import settings
from apps.api.core.security import get_current_user
from apps.api.models.database import User, utcnow
from apps.api.services import subscription_service
from apps.api.studio import agent, analysis, budget, clips, create, ffmpeg, generate, jobs, llm, looks, music, patches, policy, projects, sound, store, text
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioAIOperation, StudioAnalysis, StudioAsset, StudioGeneration, StudioJob, StudioProject, StudioVersion
from apps.api.studio.ffmpeg import MediaError
from apps.api.studio.providers import router as models
from apps.api.studio.render import Source, lay_out, timeline_words, total_seconds
from apps.api.studio.schemas import ASPECT_SIZE, EditPatch, Metadata

router = APIRouter(prefix="/studio", tags=["studio"])


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewProject(Body):
    title: str = Field("Untitled", min_length=1, max_length=120)
    mode: Literal["economy", "professional", "cinematic"] = "economy"


class ProjectChange(Body):
    title: Optional[str] = Field(None, min_length=1, max_length=120)
    mode: Optional[Literal["economy", "professional", "cinematic"]] = None
    metadata: Optional[Metadata] = None


class Message(Body):
    text: str = Field(min_length=1, max_length=4000)
    model: Optional[str] = Field(None, max_length=120)


class Placement(Body):
    asset_ids: list[str] = Field(min_length=1, max_length=40)
    output: Optional[Literal["video", "image"]] = None


class Confirmation(Body):
    id: str = Field(max_length=40)
    accept: bool


class AnalysisRequest(Body):
    basic: bool = False


class ApplyRequest(Body):
    ids: list[str] = Field(min_length=1, max_length=12)


class Track(Body):
    track_id: str = Field(max_length=40)


class ModelChoice(Body):
    model: str = Field(max_length=120)


class Approval(Body):
    approve_usd: float = Field(ge=0, le=1000)


class RenderRequest(Body):
    quality: Literal["preview", "final"] = "preview"


class AssetChange(Body):
    role: Optional[Literal["footage", "product", "character", "reference", "music", "voiceover", "sfx"]] = None
    consent_confirmed: Optional[bool] = None


class SceneMedia(Body):
    asset_id: str


def _asset_view(asset: StudioAsset) -> dict[str, Any]:
    link = store.media_path(asset.id)
    return {
        "id": asset.id, "role": asset.role, "filename": asset.filename, "mime": asset.mime, "size_bytes": asset.size_bytes,
        "info": asset.info.model_dump(exclude={"silences", "cuts"}), "has_transcript": bool(asset.transcript),
        "consent_confirmed": asset.consent_confirmed, "url": link, "poster_url": f"{link}&poster=1" if asset.info.kind != "audio" else None,
        "provenance": asset.provenance if asset.role == "generated" else {k: v for k, v in asset.provenance.items() if k != "problems"},
        "created_at": asset.created_at,
    }


def _job_view(job: StudioJob) -> dict[str, Any]:
    view = job.model_dump(include={"id", "kind", "version_id", "state", "stage", "progress", "error", "result", "params", "created_at", "updated_at"})
    view["state"] = jobs.public_state(job.state)
    return view


async def _state(project: StudioProject) -> dict[str, Any]:
    """Everything the workspace shows, in one response."""
    project = await StudioProject.get(project.id)
    version = await projects.head(project)
    assets = await projects.list_assets(project.id)
    versions = await StudioVersion.find(StudioVersion.project_id == project.id).sort("-number").limit(40).to_list()
    recent = await StudioJob.find(StudioJob.project_id == project.id).sort("-updated_at").limit(12).to_list()
    timeline = version.timeline if version else None
    quote = await generate.quote(project, timeline) if timeline else generate.Quote()
    operations = await StudioAIOperation.find(StudioAIOperation.project_id == project.id).sort("-created_at").limit(20).to_list()
    analyses = await StudioAnalysis.find(StudioAnalysis.project_id == project.id).sort("-shown_at").limit(2).to_list()
    generations = await StudioGeneration.find(StudioGeneration.project_id == project.id).sort("-created_at").limit(20).to_list()
    reports = [analysis.view(a, version.id if version else None) for a in analyses]
    if analyses and version:
        owner = await User.get(project.user_id)
        if owner:
            ent = entitlements.for_user(owner)
            for row, shown in zip(analyses, reports):
                shown["stale"] = row.fingerprint != analysis.fingerprint(project, version, ent, row.depth)
    pending = project.pending_action
    words = []
    if timeline and timeline.output == "video":
        sources = {a.id: Source(path=None, sha256=a.sha256, info=a.info, words=a.transcript or []) for a in assets if a.transcript}
        if sources:
            words = [{"start": x.start, "end": x.end, "text": " ".join(w.text for w in x.words)}
                     for x in text.caption_lines(timeline_words(timeline, sources))][:400]
    return {
        "project": {
            **project.model_dump(include={"id", "title", "mode", "messages", "approved_budget_usd", "committed_usd", "updated_at"}),
            "brief": project.brief, "can_undo": bool(version and version.parent_id), "can_redo": bool(project.redo_version_ids),
            "metadata": analysis.metadata_of(project),
            "pending_action": {"id": pending["id"], "summary": pending["summary"]} if pending else None,
        },
        "captions": words,
        "ai_operations": [usage.view(o) for o in operations],
        "analyses": reports,
        "generations": [
            {"id": g.id, "task": g.task, "provider": g.provider, "model": g.request.get("requested_model") or g.model_id, "state": g.state,
             "cost_usd": g.actual_usd if g.actual_usd is not None else g.reserved_usd, "error": g.error, "asset_id": g.asset_id, "created_at": g.created_at}
            for g in generations
        ],
        "version": {"id": version.id, "number": version.number, "summary": version.summary, "timeline": timeline} if version else None,
        "layout": [
            {"scene_id": p.scene.id, "start": p.start / timeline.fps, "seconds": p.frames / timeline.fps} for p in lay_out(timeline)
        ] if timeline else [],
        "total_seconds": total_seconds(timeline) if timeline and timeline.scenes else 0,
        "ready_to_render": bool(timeline and jobs.output_ready(timeline)),
        "assets": [_asset_view(a) for a in assets if a.role != "render"],
        "renders": [_asset_view(a) for a in assets if a.role == "render"],
        "versions": [
            {"id": v.id, "number": v.number, "summary": v.summary, "created_at": v.created_at, "current": bool(version and v.id == version.id)}
            for v in versions
        ],
        "jobs": [_job_view(j) for j in recent],
        "quote": quote,
    }


async def _preview(project: StudioProject, version: StudioVersion | None) -> None:
    """Start a preview of the current cut if there is something to show and a worker to do it."""
    if version and studio_settings.worker_enabled and jobs.output_ready(version.timeline):
        try:
            await jobs.request_render(project, version, "preview")
        except HTTPException as exc:
            if exc.status_code != 429:
                raise


def _require_ready() -> None:
    if not store.ready():
        raise HTTPException(status_code=503, detail="Studio storage isn't set up on this server yet.")


@router.get("/capabilities")
async def capabilities(user: User = Depends(get_current_user)) -> dict[str, Any]:
    paid = [m for m in models.registry() if m.provider != "simulated" and models.usable(m)]
    return {
        "rendering": studio_settings.worker_enabled and ffmpeg.available(),
        "storage": store.ready(),
        "generation": "connected" if paid else "simulated" if models.can_generate() else "off",
        "generation_models": sorted({m.label for m in paid}),
        "assistant": llm.allowed(user),
        "looks": looks.catalogue(),
        "aspects": list(ASPECT_SIZE),
        "sounds": [{"id": k, "label": v[1]} for k, v in sound.SOUNDS.items()],
        "max_upload_mb": studio_settings.STUDIO_MAX_UPLOAD_MB,
        "ai": await ai_router.describe(user),
        "music_discovery": studio_settings.STUDIO_MUSIC_DISCOVERY,
        "tokens_left": int(max(0, (await budget.remaining(str(user.id))) / 0.001)) if studio_settings.STUDIO_USER_DAILY_CAP_USD else None,
        "platforms": [{"id": k, "label": v["label"], "aspects": v["aspects"], "max_seconds": v["max"], "notes": v["notes"]}
                      for k, v in analysis.PLATFORMS.items() if k],
        "publishing": {"connected": [], "note": "Direct publishing isn't connected yet. Export the file and copy the prepared post details."},
    }


@router.put("/ai/model")
async def choose_model(body: ModelChoice, user: User = Depends(get_current_user)) -> dict[str, Any]:
    if not entitlements.for_user(user).choose_model:
        raise HTTPException(status_code=403, detail="Choosing an AI model needs Platinum or above.")
    spec = entitlements.require_chat_model(user, body.model)
    await user.set({"preferred_agent_model": spec.id})
    return await ai_router.describe(user)


@router.get("/music")
async def find_music(q: str = Query("", max_length=80), user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    return await music.search(q)


@router.get("/projects")
async def list_projects(user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    rows = await StudioProject.find(StudioProject.user_id == user.id).sort("-updated_at").limit(100).to_list()
    ids = [r.id for r in rows]
    heads = [r.head_version_id for r in rows if r.head_version_id]
    versions = {v["_id"]: v for v in await StudioVersion.get_pymongo_collection().find(
        {"_id": {"$in": heads}}, {"timeline.output": 1, "timeline.aspect": 1, "timeline.scenes.asset_id": 1, "timeline.scenes.duration": 1,
                                  "timeline.scenes.generation.status": 1}).to_list(None)}
    files: dict[str, list[dict[str, Any]]] = {}
    async for a in StudioAsset.get_pymongo_collection().find(
            {"project_id": {"$in": ids}}, {"project_id": 1, "role": 1, "info.kind": 1, "provenance.quality": 1, "provenance.version_id": 1}).sort("created_at", 1):
        files.setdefault(a["project_id"], []).append(a)
    out = []
    for r in rows:
        mine = files.get(r.id, [])
        t = (versions.get(r.head_version_id) or {}).get("timeline")
        scenes = (t or {}).get("scenes", [])
        pictures = {a["_id"]: a for a in mine if a.get("info", {}).get("kind") != "audio" and a["role"] not in {"render", "reference"}}
        exported = any(a["role"] == "render" and a.get("provenance", {}).get("quality") == "final"
                       and a.get("provenance", {}).get("version_id") == r.head_version_id for a in mine)
        cover = next((s.get("asset_id") for s in scenes if s.get("asset_id") in pictures), None) or next(iter(pictures), None)
        waiting = any((s.get("generation") or {}).get("status") == "needed" for s in scenes)
        status = "exported" if exported else "needs_generation" if waiting else "draft" if t else "empty"
        out.append({
            **r.model_dump(include={"id", "title", "mode", "created_at", "updated_at"}),
            "status": status, "output": (t or {}).get("output"), "aspect": (t or {}).get("aspect"),
            "seconds": round(sum(s.get("duration", 0) for s in scenes), 1) if (t or {}).get("output") == "video" else 0,
            "thumbnail_url": f"{store.media_path(cover)}&poster=1" if cover else None,
        })
    return out


@router.post("/projects", status_code=201)
async def create_project(body: NewProject, user: User = Depends(get_current_user)) -> dict[str, Any]:
    _require_ready()
    if await StudioProject.find(StudioProject.user_id == user.id).count() >= 200:
        raise HTTPException(status_code=409, detail="You've reached 200 projects. Delete one to make room.")
    project = StudioProject(user_id=user.id, title=body.title, mode=body.mode)
    await project.insert()
    return await _state(project)


@router.get("/projects/{project_id}")
async def get_project(project_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    return await _state(await projects.owned_project(user, project_id))


@router.patch("/projects/{project_id}")
async def change_project(project_id: str, body: ProjectChange, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    await projects.touch(project, **body.model_dump(exclude_none=True))
    return await _state(project)


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(project_id: str, user: User = Depends(get_current_user)) -> None:
    await projects.delete_project(await projects.owned_project(user, project_id))


@router.post("/projects/{project_id}/assets", status_code=201)
async def upload_asset(
    project_id: str, file: UploadFile = File(...), role: str = Form("footage"), consent_confirmed: bool = Form(False),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    _require_ready()
    project = await projects.owned_project(user, project_id)
    return _asset_view(await projects.upload(user, project, file, role, consent_confirmed))


@router.patch("/projects/{project_id}/assets/{asset_id}")
async def change_asset(project_id: str, asset_id: str, body: AssetChange, user: User = Depends(get_current_user)) -> dict[str, Any]:
    await projects.owned_project(user, project_id)
    asset = await projects.owned_asset(user, project_id, asset_id)
    if asset.role in {"generated", "render"}:
        raise HTTPException(status_code=409, detail="This file was made by the Studio, so its type can't change.")
    if body.role == "reference" and await _in_use(project_id, asset_id):
        raise HTTPException(status_code=409, detail="This file is already in your video, so it can't become a style reference.")
    changes = body.model_dump(exclude_none=True)
    if changes:
        await asset.set(changes)
    return _asset_view(asset)


async def _in_use(project_id: str, asset_id: str) -> bool:
    versions = await StudioVersion.find(StudioVersion.project_id == project_id).to_list()
    return any(asset_id in v.timeline.asset_ids() for v in versions)


@router.delete("/projects/{project_id}/assets/{asset_id}", status_code=204)
async def delete_asset(project_id: str, asset_id: str, user: User = Depends(get_current_user)) -> None:
    await projects.owned_project(user, project_id)
    asset = await projects.owned_asset(user, project_id, asset_id)
    if await _in_use(project_id, asset_id):
        raise HTTPException(status_code=409, detail="A version of this project uses that file, so it can't be deleted.")
    await projects.delete_asset_file(asset)


def _context(user: User, project: StudioProject, model: str | None = None) -> None:
    """Tie AI records in this request to the project, and check any chosen model."""
    usage.current_project.set(project.id)
    usage.last_operation.set(None)
    usage.requested_model.set(entitlements.require_chat_model(user, model).id if model else None)


async def _changed(project: StudioProject, work) -> dict[str, Any]:
    try:
        version = await work
    except (patches.EditError, policy.PolicyError, MediaError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await _preview(project, version)
    return await _state(project)


@router.post("/projects/{project_id}/place")
async def place(project_id: str, body: Placement, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Put uploaded files on the timeline, starting the edit if needed."""
    project = await projects.owned_project(user, project_id)
    return await _changed(project, projects.place_media(user, project, body.asset_ids, body.output))


@router.post("/projects/{project_id}/create")
async def create_media(project_id: str, body: create.CreateRequest, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Plan an AI shot or sequence. Generation itself still needs the cost to be approved."""
    project = await projects.owned_project(user, project_id)
    _context(user, project)
    if body.kind != "sequence":
        return await _changed(project, create.create(user, project, body))
    reserved = await subscription_service.reserve_trial_prompt(user)
    try:
        return await _changed(project, create.create(user, project, body))
    except Exception:
        if reserved:
            await subscription_service.release_trial_prompt(user)
        raise


@router.post("/projects/{project_id}/voiceover")
async def voiceover(project_id: str, body: create.VoiceoverRequest, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    _context(user, project)
    return await _changed(project, create.voiceover(user, project, body))


@router.post("/projects/{project_id}/music")
async def add_music(project_id: str, body: Track, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    current = await projects.head(project)
    if current is None or current.timeline.output != "video":
        raise HTTPException(status_code=409, detail="Start a video first, then add music.")
    asset = await music.fetch(user, project, body.track_id)
    return await _changed(project, projects.place_media(user, project, [asset.id]))


@router.get("/projects/{project_id}/assets/{asset_id}/clips")
async def suggest_clips(project_id: str, asset_id: str, count: int = Query(3, ge=1, le=8), length: float = Query(15, ge=2, le=90),
                        user: User = Depends(get_current_user)) -> list[dict[str, float]]:
    await projects.owned_project(user, project_id)
    asset = await projects.owned_asset(user, project_id, asset_id)
    return [{"start": a, "end": b} for a, b in clips.suggest(projects.to_material(asset), count, length)]


@router.post("/projects/{project_id}/confirm")
async def confirm(project_id: str, body: Confirmation, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    _context(user, project)
    if body.accept and subscription_service.normalize_plan(user) not in subscription_service.GROQ_PLANS:
        # The prompt that proposed this action was already counted.
        subscription_service.trial_reserved.set(True)
    return await _changed(project, agent.confirm(user, project, body.id, body.accept))


@router.post("/projects/{project_id}/analyses", status_code=202)
async def analyse(project_id: str, body: AnalysisRequest, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    _context(user, project)
    await analysis.request(user, project, body.basic)
    return await _state(project)


@router.post("/projects/{project_id}/analyses/{analysis_id}/apply")
async def apply_recommendations(project_id: str, analysis_id: str, body: ApplyRequest, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    _context(user, project)
    try:
        version, notes = await analysis.apply(user, project, analysis_id, body.ids)
    except (patches.EditError, policy.PolicyError, MediaError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await _preview(project, version)
    return {**await _state(project), "notes": notes}


@router.post("/projects/{project_id}/messages")
async def send_message(project_id: str, body: Message, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    _context(user, project, body.model)
    text = body.text.strip()
    plain = re.sub(r"[^a-z ]", "", text.lower()).strip()
    # Undo and redo never call the language model. Every other message does, including
    # those same words on a project that has nothing to undo.
    counts = plain not in {"undo", "undo that", "go back", "revert", "revert that", "redo", "redo that"}
    reserved = False
    if counts:
        reserved = await subscription_service.reserve_trial_prompt(user)
    try:
        version = await projects.converse(user, project, text)
    except policy.PolicyError as exc:
        if reserved:
            await subscription_service.release_trial_prompt(user)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (patches.EditError, MediaError) as exc:
        if reserved:
            await subscription_service.release_trial_prompt(user)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        if reserved:
            await subscription_service.release_trial_prompt(user)
        raise
    await _preview(project, version)
    return await _state(project)


@router.post("/projects/{project_id}/edits")
async def edit(project_id: str, body: EditPatch, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Direct edits from the timeline controls. Same operations the conversation uses."""
    project = await projects.owned_project(user, project_id)
    _context(user, project)
    current = await projects.head(project)
    if current is None:
        raise HTTPException(status_code=409, detail="Describe what you want to make first.")
    reserved = False
    wants_captions = any(getattr(op, "op", None) == "set_captions" and getattr(op, "enabled", False) for op in body.ops)
    if (
        wants_captions
        and settings.resolve_agent_api_key()
        and await projects.needs_transcription(project.id, current.timeline.asset_ids())
    ):
        reserved = await subscription_service.reserve_trial_prompt(user)
    try:
        version, outcome = await projects.apply_ops(user, project, current, body.ops)
    except (patches.EditError, policy.PolicyError, MediaError) as exc:
        if reserved:
            await subscription_service.release_trial_prompt(user)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        if reserved:
            await subscription_service.release_trial_prompt(user)
        raise
    await _preview(project, version)
    return {**await _state(project), "notes": outcome.notes}


@router.put("/projects/{project_id}/scenes/{scene_id}/media")
async def set_scene_media(project_id: str, scene_id: str, body: SceneMedia, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Use an uploaded or generated file as a scene's picture."""
    project = await projects.owned_project(user, project_id)
    current = await projects.head(project)
    asset = await projects.owned_asset(user, project_id, body.asset_id)
    if asset.role in {"reference", "render", "music", "sfx", "voiceover"} or asset.info.kind == "audio":
        raise HTTPException(status_code=422, detail="Choose a photo or clip of your own. References can only guide the style.")
    timeline = current.timeline.model_copy(deep=True) if current else None
    scene = next((s for s in timeline.scenes if s.id == scene_id), None) if timeline else None
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found.")
    scene.asset_id, scene.source_in, scene.generation = asset.id, 0, None
    if asset.info.kind == "video":
        scene.duration = round(max(0.2, min(scene.duration, asset.info.duration / scene.speed)), 3)
    number = [s.id for s in timeline.scenes].index(scene_id) + 1
    version = await projects.commit(project, timeline, f"Put {asset.filename} in scene {number}")
    await _preview(project, version)
    return await _state(project)


@router.post("/projects/{project_id}/undo")
async def undo(project_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    await _preview(project, await projects.undo(project))
    return await _state(project)


@router.post("/projects/{project_id}/redo")
async def redo(project_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    await _preview(project, await projects.redo(project))
    return await _state(project)


@router.post("/projects/{project_id}/versions/{version_id}/restore")
async def restore(project_id: str, version_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    await _preview(project, await projects.restore(project, version_id))
    return await _state(project)


@router.post("/projects/{project_id}/generate", status_code=202)
async def start_generation(project_id: str, body: Approval, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Generate waiting shots. The caller must approve the current total, to the cent."""
    project = await projects.owned_project(user, project_id)
    version = await projects.head(project)
    if version is None or not generate.waiting(version.timeline):
        raise HTTPException(status_code=409, detail="No shots are waiting to be generated.")
    if not studio_settings.worker_enabled:
        raise HTTPException(status_code=503, detail="Studio processing is switched off on this server.")
    quote = await generate.quote(project, version.timeline)
    if not any(not line.problem for line in quote.lines):
        raise HTTPException(status_code=503, detail="No connected model can make these shots. Add your own clips instead.")
    if body.approve_usd + 0.005 < quote.total_usd:
        raise HTTPException(status_code=409, detail=f"The cost is now US${quote.total_usd:.2f}. Check it and approve again.")
    files = await projects.materials(project.id)
    for scene in generate.waiting(version.timeline):
        try:
            policy.check_generation(scene.generation, [files[i] for i in scene.generation.reference_asset_ids if i in files])
        except policy.PolicyError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if await StudioJob.find_one(StudioJob.project_id == project.id, StudioJob.kind == "generate", {"state": {"$in": jobs.ACTIVE}}):
        raise HTTPException(status_code=409, detail="Shots are already being made for this project.")
    video_tasks = {"text_to_video", "image_to_video", "video_edit", "sequence"}
    counts_as_video = any(scene.generation and scene.generation.task in video_tasks for scene in generate.waiting(version.timeline))
    if counts_as_video:
        await entitlements.require_video_quota(user)
    # Approval covers this quote only. Anything left from an earlier approval isn't carried over.
    spent = (await StudioProject.get(project.id)).committed_usd
    await project.set({"approved_budget_usd": round(spent + quote.total_usd, 4)})
    try:
        await jobs.enqueue(
            project,
            version,
            "generate",
            {"quoted_usd": quote.total_usd, "counts_as_video": counts_as_video},
            f"generate:{version.id}",
        )
    except HTTPException:
        await project.set({"approved_budget_usd": spent})
        raise
    return await _state(project)


@router.post("/projects/{project_id}/render", status_code=202)
async def render(project_id: str, body: RenderRequest, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    version = await projects.head(project)
    if not studio_settings.worker_enabled or not ffmpeg.available():
        raise HTTPException(status_code=503, detail="Rendering is switched off on this server.")
    if version is None or not jobs.output_ready(version.timeline):
        raise HTTPException(status_code=409, detail="Some scenes have no picture yet. Add a clip or generate them first.")
    await jobs.request_render(project, version, body.quality)
    return await _state(project)


@router.post("/projects/{project_id}/jobs/{job_id}/cancel")
async def cancel_job(project_id: str, job_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    project = await projects.owned_project(user, project_id)
    job = await StudioJob.get(job_id)
    if job is None or job.project_id != project.id:
        raise HTTPException(status_code=404, detail="Job not found.")
    await jobs.cancel(job)
    return await _state(project)


@router.get("/projects/{project_id}/captions.srt", response_class=PlainTextResponse)
async def captions_file(project_id: str, user: User = Depends(get_current_user)) -> str:
    project = await projects.owned_project(user, project_id)
    version = await projects.head(project)
    if version is None:
        raise HTTPException(status_code=404, detail="There are no captions yet.")
    sources = {
        a.id: Source(path=None, sha256=a.sha256, info=a.info, words=a.transcript or []) for a in await projects.list_assets(project.id)
    }
    words = timeline_words(version.timeline, sources)
    if not words:
        raise HTTPException(status_code=404, detail="No speech has been transcribed in this project.")
    return text.to_srt(words)


@router.get("/media/{asset_id}")
async def media_file(
    asset_id: str, e: int = Query(...), s: str = Query(..., max_length=128), poster: int = 0, download: int = 0,
) -> FileResponse:
    """Serves a file to <img> and <video>, which can't send a token. The link is signed and expires."""
    if not store.link_is_valid(asset_id, e, s):
        raise HTTPException(status_code=403, detail="This link has expired. Refresh the page.")
    asset = await StudioAsset.get(asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="File not found.")
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600", "Content-Security-Policy": "default-src 'none'"}
    try:
        if poster and asset.info.kind != "audio":
            return FileResponse(await store.poster(asset), media_type="image/jpeg", headers=headers)
        path = await store.fetch(asset)
    except MediaError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    name = f"{asset.filename.rsplit('.', 1)[0]}{path.suffix}" if download else None
    return FileResponse(path, media_type=asset.mime, headers=headers, filename=name)

