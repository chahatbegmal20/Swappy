"""Projects, files, versions and the conversation."""
from __future__ import annotations

import asyncio
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException, UploadFile
from pymongo.errors import DuplicateKeyError

from apps.api.ai import entitlements, google, registry, usage
from apps.api.models.database import User, utcnow
from apps.api.studio import edits, llm, media, patches, planner, policy, store
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioAnalysis, StudioAsset, StudioGeneration, StudioJob, StudioProject, StudioVersion
from apps.api.studio.ffmpeg import MediaError
from apps.api.studio.patches import EditError, Material
from apps.api.studio.providers import router as models
from apps.api.studio.schemas import AddAudio, AddScene, Brief, EditPatch, FitDuration, SetMusic, Timeline
from apps.api.studio.render import total_seconds


def _sentence(text: str) -> str:
    text = text.strip()
    return text if not text or text[-1] in ".!?" else f"{text}."


ROLES = {"footage", "product", "character", "reference", "music", "voiceover", "sfx"}
MAX_MESSAGES = 60


async def owned_project(user: User, project_id: str) -> StudioProject:
    project = await StudioProject.get(project_id)
    # The same answer for "missing" and "someone else's", so ids can't be probed.
    if project is None or project.user_id != user.id:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


async def owned_asset(user: User, project_id: str, asset_id: str) -> StudioAsset:
    asset = await StudioAsset.get(asset_id)
    if asset is None or asset.user_id != user.id or asset.project_id != project_id:
        raise HTTPException(status_code=404, detail="File not found.")
    return asset


# -- files ------------------------------------------------------------------


async def save_asset(
    *, user_id: str, project_id: str, path: Path, role: str, filename: str, provenance: dict[str, Any] | None = None,
    consent: bool = False, analyse: bool = True,
) -> StudioAsset:
    """Validate, measure and store a local file."""
    with path.open("rb") as f:
        mime, extension = media.sniff(f.read(64))
    info = await asyncio.to_thread(media.inspect, path, mime)
    if info.kind == "audio" and mime.startswith("video/"):
        mime = mime.replace("video/", "audio/")
    if analyse:
        info = await asyncio.to_thread(media.analyse, path, info)
    asset_id = str(uuid.uuid4())
    asset = StudioAsset(
        id=asset_id, user_id=user_id, project_id=project_id, role=role, filename=store.clean_name(filename), mime=mime,
        size_bytes=path.stat().st_size, sha256=await asyncio.to_thread(store.digest, path),
        storage_key=store.make_key(user_id, asset_id, extension), info=info, consent_confirmed=consent, provenance=provenance or {},
    )
    await store.put(path, asset.storage_key, mime)
    await asset.insert()
    return asset


async def storage_used(user_id: str) -> int:
    rows = await StudioAsset.get_pymongo_collection().aggregate(
        [{"$match": {"user_id": user_id}}, {"$group": {"_id": None, "bytes": {"$sum": "$size_bytes"}}}]
    ).to_list(1)
    return int(rows[0]["bytes"]) if rows else 0


async def upload(user: User, project: StudioProject, file: UploadFile, role: str, consent: bool) -> StudioAsset:
    if role not in ROLES:
        raise HTTPException(status_code=400, detail="Choose what this file is for.")
    limit = studio_settings.STUDIO_MAX_UPLOAD_MB * 1024 * 1024
    room = studio_settings.STUDIO_USER_STORAGE_MB * 1024 * 1024 - await storage_used(user.id)
    folder = studio_settings.root / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, ignore_cleanup_errors=True) as temp:
        path = Path(temp) / "upload"
        size = 0
        with path.open("wb") as out:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(status_code=413, detail=f"Files can be up to {studio_settings.STUDIO_MAX_UPLOAD_MB} MB.")
                if size > room:
                    raise HTTPException(status_code=413, detail="Your Studio storage is full. Delete an old project to make room.")
                out.write(chunk)
        if not size:
            raise HTTPException(status_code=400, detail="That file is empty.")
        sha = await asyncio.to_thread(store.digest, path)
        existing = await StudioAsset.find_one(
            StudioAsset.project_id == project.id, StudioAsset.sha256 == sha, StudioAsset.role == role)
        if existing:
            return existing
        try:
            asset = await save_asset(
                user_id=user.id, project_id=project.id, path=path, role=role, filename=file.filename or "file", consent=consent)
        except MediaError as exc:
            raise HTTPException(status_code=415, detail=str(exc)) from exc
    if role in {"music", "sfx", "voiceover"} and not asset.info.has_audio:
        await delete_asset_file(asset)
        raise HTTPException(status_code=415, detail="That file has no sound in it.")
    await touch(project)
    return asset


async def delete_asset_file(asset: StudioAsset) -> None:
    await store.remove(asset.storage_key)
    await asset.delete()


async def list_assets(project_id: str) -> list[StudioAsset]:
    return await StudioAsset.find(StudioAsset.project_id == project_id).sort("+created_at").to_list()


def to_material(asset: StudioAsset, path: Path | None = None) -> Material:
    return Material(
        id=asset.id, role=asset.role, filename=asset.filename, info=asset.info, words=asset.transcript or [], path=path,
        generated=asset.role == "generated", consent=asset.consent_confirmed,
    )


async def materials(project_id: str) -> dict[str, Material]:
    return {a.id: to_material(a) for a in await list_assets(project_id) if a.role != "render"}


# -- versions ---------------------------------------------------------------


async def touch(project: StudioProject, **values: Any) -> None:
    # Only named fields are written: a whole-document save could undo a budget change made by a job.
    await project.set({**values, "updated_at": utcnow()})


async def head(project: StudioProject) -> StudioVersion | None:
    return await StudioVersion.get(project.head_version_id) if project.head_version_id else None


async def commit(project: StudioProject, timeline: Timeline, summary: str, ops: list[dict[str, Any]] | None = None) -> StudioVersion:
    """Store a new immutable version and make it current, unless someone else got there first."""
    parent = project.head_version_id
    for _ in range(5):
        latest = await StudioVersion.find(StudioVersion.project_id == project.id).sort("-number").limit(1).to_list()
        version = StudioVersion(
            project_id=project.id, user_id=project.user_id, number=latest[0].number + 1 if latest else 1, parent_id=parent,
            timeline=timeline, summary=summary[:400], ops=ops or [],
        )
        try:
            await version.insert()
            break
        except DuplicateKeyError:
            continue
    else:
        raise HTTPException(status_code=409, detail="The project is busy. Try that again.")
    moved = await StudioProject.get_pymongo_collection().find_one_and_update(
        {"_id": project.id, "head_version_id": parent},
        {"$set": {"head_version_id": version.id, "redo_version_ids": [], "updated_at": utcnow()}},
    )
    if moved is None:
        await version.delete()
        raise HTTPException(status_code=409, detail="This project changed in another window. Refresh and try again.")
    project.head_version_id, project.redo_version_ids = version.id, []
    return version


async def undo(project: StudioProject) -> StudioVersion:
    current = await head(project)
    if current is None or not current.parent_id:
        raise HTTPException(status_code=409, detail="There is nothing to undo.")
    await touch(project, head_version_id=current.parent_id, redo_version_ids=[*project.redo_version_ids, current.id])
    return await head(project)


async def redo(project: StudioProject) -> StudioVersion:
    if not project.redo_version_ids:
        raise HTTPException(status_code=409, detail="There is nothing to redo.")
    *rest, following = project.redo_version_ids
    await touch(project, head_version_id=following, redo_version_ids=rest)
    return await head(project)


async def restore(project: StudioProject, version_id: str) -> StudioVersion:
    old = await StudioVersion.get(version_id)
    if old is None or old.project_id != project.id:
        raise HTTPException(status_code=404, detail="Version not found.")
    return await commit(project, old.timeline, f"Restored version {old.number}")


async def say(project: StudioProject, role: str, text: str, **extra: Any) -> None:
    entry = {"role": role, "text": text[:4000], "at": utcnow().isoformat(), **{k: v for k, v in extra.items() if v}}
    await StudioProject.get_pymongo_collection().update_one(
        {"_id": project.id}, {"$push": {"messages": {"$each": [entry], "$slice": -MAX_MESSAGES}}})
    project.messages = [*project.messages, entry][-MAX_MESSAGES:]


# -- planning and editing ---------------------------------------------------


def _spoken(asset: StudioAsset, only: Optional[set[str]]) -> bool:
    made = asset.role == "generated" and only is not None and not asset.provenance.get("simulated")
    return asset.info.has_audio and (asset.role in {"footage", "voiceover"} or made) and (only is None or asset.id in only)


async def needs_transcription(project_id: str, only: Optional[set[str]] = None) -> bool:
    """True when a spoken clip still has no transcript."""
    for asset in await list_assets(project_id):
        spoken = _spoken(asset, only)
        if spoken and asset.transcript is None:
            return True
    return False


async def ensure_words(user: User, project_id: str, only: Optional[set[str]] = None) -> bool:
    """Transcribe clips that have speech and no transcript yet. False if any couldn't be done."""
    complete = True
    for asset in await list_assets(project_id):
        spoken = _spoken(asset, only)
        if spoken and asset.transcript is None:
            words = await llm.transcribe(user, await store.fetch(asset))
            if words is None:
                complete = False
            else:
                await asset.set({"transcript": [w.model_dump() for w in words]})
    return complete


def _describe(files: list[Material]) -> list[dict[str, Any]]:
    return [
        {
            "asset_number": i, "role": f.role, "kind": f.info.kind, "name": f.filename, "seconds": f.info.duration or None,
            "shape": f"{f.info.width}x{f.info.height}" if f.info.width else None,
            "speech": " ".join(w.text for w in f.words)[:1200] or None,
        }
        for i, f in enumerate(files, 1) if f.role != "reference"
    ]


async def _glimpses(project_id: str, files: list[Material]) -> list[google.Media]:
    """A still of each uploaded picture, so the planner can see what it is working with."""
    assets = {a.id: a for a in await list_assets(project_id)}
    out: list[google.Media] = []
    for i, f in enumerate(files, 1):
        if f.info.kind == "audio" or f.id not in assets or len(out) >= 6:
            continue
        try:
            poster = await store.poster(assets[f.id])
        except MediaError:
            continue
        label = "Style reference (inspiration only, never copy it):" if f.role == "reference" else f"asset_number {i}:"
        out.append(google.Media(poster.read_bytes(), "image/jpeg", label))
    return out


async def plan(user: User, project: StudioProject, prompt: str) -> tuple[Timeline, Brief, list[str]]:
    files = list((await materials(project.id)).values())
    intent = planner.intent_of(prompt, files)
    usable = [f for f in files if f.role in {"footage", "product", "character", "generated"} and f.info.kind != "audio"]
    generate = models.can_generate()
    aspect = planner.aspect_in(prompt) or {
        "photo": "original" if usable else "4:5", "carousel": "4:5", "cinematic": "16:9"}.get(intent, "9:16")
    seconds = planner.seconds_in(prompt) or 15.0
    lowered = prompt.lower()
    brief = Brief(
        prompt=prompt, intent=intent, target_seconds=seconds,
        platform="tiktok" if "tiktok" in lowered else "youtube" if "youtube" in lowered else "instagram" if re.search(r"insta|reel|stor(y|ies)\b", lowered) else "general",
    )
    notes: list[str] = []

    if intent == "talking_head":
        await ensure_words(user, project.id)
        files = list((await materials(project.id)).values())
        main = max((f for f in files if f.info.kind == "video" and f.info.has_audio and f.role == "footage"), key=lambda f: f.info.duration)
        hook = planner.quoted(prompt) or planner.first_sentence(main)
        look = planner.look_in(prompt) or "none"
        timeline, notes = planner.talking_head(brief, files, aspect, look, hook)
        brief.title, brief.hook = (hook or "Talking edit")[:120], hook[:160]
        return timeline, brief, notes

    reference = next((f for f in files if f.role == "reference"), None)
    pace = planner.rhythm(reference)
    if pace:
        notes.append(f"I matched the reference's pace of about {sum(pace) / len(pace):.1f} seconds a shot. None of its footage is used.")
    draft = None
    if not (intent == "photo" and usable):
        seen = await _glimpses(project.id, files) if entitlements.for_user(user).premium and registry.provider_configured("gemini") else []
        draft = await llm.ask(user, planner.SYSTEM, {
            "request": prompt, "format": intent, "aspect": aspect, "target_seconds": seconds if intent not in {"photo", "carousel"} else None,
            "files": _describe(files), "can_generate": generate or not usable, "looks": list(planner.LOOKS), "reference_rhythm": pace or None,
            "brand": project.metadata.get("brand") or None, "audience": project.metadata.get("audience") or None,
        }, planner.Draft, capability="planning", media=seen)
    if draft and draft.scenes:
        brief.planned_by = "language_model"
        done = usage.last_operation.get() or {}
        if done.get("fallback_reason"):
            notes.append(done["fallback_reason"])
    else:
        draft = planner.rule_draft(prompt, intent, files, seconds, pace)
        if not (intent == "photo" and usable):
            why = llm.problem.get()
            notes.append("The writing assistant wasn't available, so this is a simpler plan from built-in rules." + (f" {why}" if why else ""))
    if intent == "photo":
        draft.scenes = draft.scenes[:1]
    asked = planner.look_in(prompt)
    if asked:
        draft.look = asked
    if usable and not generate:
        numbers = [i for i, f in enumerate(files, 1) if f in usable]
        for i, scene in enumerate(draft.scenes):
            if scene.asset_number not in numbers:
                scene.asset_number = numbers[i % len(numbers)]
    fresh = generate and bool(re.search(r"\b(animate|bring .{0,30}to life|image[- ]to[- ]video|generate)\b", lowered))
    timeline = planner.build(draft, brief, files, aspect, fresh=fresh)
    known = {f.id: f for f in files}
    if timeline.output == "video" and abs(total_seconds(timeline) - seconds) > 0.1:
        result = patches.apply_patch(timeline, EditPatch(ops=[FitDuration(op="fit_duration", seconds=seconds)]), known)
        timeline = result.timeline
        notes += result.notes
    if intent == "photo" and usable:
        ops = [o for o in edits.read_rules(prompt, timeline, known).ops if o.op in {"set_grade", "regenerate"}]
        if ops:
            result = patches.apply_patch(timeline, EditPatch(ops=ops), known)
            timeline, notes = result.timeline, notes + result.notes
    brief.title = (draft.title or "Untitled")[:120]
    brief.audience, brief.concept, brief.hook = draft.audience[:300], draft.concept[:800], draft.hook[:160]
    return timeline, brief, notes


async def edit_ops(user: User, project: StudioProject, timeline: Timeline, text: str, files: dict[str, Material]) -> edits.Reading:
    reading = edits.read_rules(text, timeline, files)
    if not reading.missed:
        return reading
    ordered = [f for f in files.values()]
    reply = await llm.ask(user, edits.SYSTEM, {
        "request": text,
        "scenes": [
            {"scene_number": i, "title": s.title, "seconds": s.duration, "shows": s.shot.description[:200],
             "text": [t.text for t in timeline.text if t.scene_id == s.id]}
            for i, s in enumerate(timeline.scenes[:60], 1)
        ],
        "sound": [{"role": a.role, "what": a.synth or "uploaded file"} for a in timeline.audio],
        "files": _describe(ordered), "looks": list(planner.LOOKS), "aspect": timeline.aspect, "captions": timeline.captions.model_dump(),
    }, edits.ModelReading)
    return edits.convert(reply, timeline, ordered) if reply else reading


async def apply_ops(user: User, project: StudioProject, version: StudioVersion, ops: list[Any]) -> tuple[StudioVersion, patches.Outcome]:
    if any(o.op == "set_captions" and o.enabled for o in ops):
        await ensure_words(user, project.id, version.timeline.asset_ids())
    files = await materials(project.id)
    if any(o.op == "sync_to_beat" for o in ops):
        for asset in await list_assets(project.id):
            if asset.role == "music":
                files[asset.id].path = await store.fetch(asset)
    for op in ops:
        if op.op == "regenerate":
            policy.check_prompt(op.instruction)
    outcome = await asyncio.to_thread(patches.apply_patch, version.timeline, EditPatch(ops=ops), files)
    if outcome.timeline == version.timeline:
        return version, outcome
    summary = ". ".join(outcome.changes) or "Edited"
    return await commit(project, outcome.timeline, summary, [o.model_dump() for o in ops]), outcome


async def converse(user: User, project: StudioProject, text: str) -> StudioVersion | None:
    """Handle one message. Records both sides of the conversation and returns the current version."""
    policy.check_prompt(text)
    current = await head(project)
    plain = re.sub(r"[^a-z ]", "", text.lower()).strip()
    await say(project, "user", text)
    if plain in {"undo", "undo that", "go back", "revert", "revert that"}:
        version = await undo(project)
        await say(project, "studio", f"Back to version {version.number}.")
        return version
    if plain in {"redo", "redo that"}:
        version = await redo(project)
        await say(project, "studio", f"Forward to version {version.number}.")
        return version

    from apps.api.studio import agent

    if current is None and agent.wants_advice(text, following=len(project.messages) > 1):
        await agent.advise(user, project, text)
        return None

    if current is None or re.search(r"\b(start over|start again|new plan|from scratch)\b", text, re.I):
        timeline, brief, notes = await plan(user, project, text)
        version = await commit(project, timeline, f"Planned: {brief.title}")
        await touch(project, title=brief.title, brief=brief.model_dump())
        count = len(timeline.scenes)
        waiting = sum(1 for s in timeline.scenes if s.generation and s.generation.status == "needed")
        thing = "a photo" if timeline.output == "image" else f"{count} slides" if timeline.output == "carousel" else (
            f"a {total_seconds(timeline):.0f}-second video in {count} {'scene' if count == 1 else 'scenes'}")
        reply = [f"I've planned {thing}."]
        if brief.concept:
            reply.append(brief.concept)
        if waiting:
            reply.append(
                f"{waiting} {'shot needs' if waiting == 1 else 'shots need'} to be generated. Check the storyboard and the cost before you start."
                if models.can_generate() else
                f"{waiting} {'shot needs' if waiting == 1 else 'shots need'} footage. AI generation isn't connected on this server, so add your own clips or photos to those scenes."
            )
        done = usage.last_operation.get() if brief.planned_by == "language_model" else None
        await say(project, "studio", " ".join(_sentence(part) for part in [*reply, *notes]),
                  **({"model": done["model_label"], "provider": done["provider_label"]} if done else {}))
        return version

    if project.pending_action:
        await touch(project, pending_action=None)
    llm.problem.set("")
    handled = await agent.handle(user, project, current, text)
    if handled is not None:
        return handled
    files = await materials(project.id)
    if llm.problem.get():
        reading = edits.read_rules(text, current.timeline, files)
    else:
        reading = await edit_ops(user, project, current.timeline, text, files)
    tag = agent._model_tag()
    if not reading.ops:
        why = llm.problem.get() if reading.missed and not tag else ""
        if why and llm.allowed(user) and text.strip().endswith("?"):
            await say(project, "studio", f"I couldn't answer that right now. {why}")
            return current
        await say(project, "studio", "I didn't change anything. " + (
            f"I couldn't do this part: {'; '.join(reading.missed)}." if reading.missed else "Tell me what you'd like to be different.")
            + (f" {why}" if why and llm.allowed(user) else ""), **tag)
        return current
    try:
        version, outcome = await apply_ops(user, project, current, reading.ops)
    except (EditError, MediaError, policy.PolicyError) as exc:
        await say(project, "studio", str(exc))
        return current
    parts = [f"{c}." for c in outcome.changes] + outcome.notes
    if reading.missed:
        parts.append(f"I couldn't do this part: {'; '.join(reading.missed)}.")
    await say(project, "studio", " ".join(parts) or "That's already how it is.", version_id=version.id if version.id != current.id else "", **tag)
    return version


def shape_of(info) -> str:
    ratio = info.width / max(1, info.height)
    return min((("9:16", 9 / 16), ("4:5", 0.8), ("1:1", 1.0), ("16:9", 16 / 9)), key=lambda a: abs(a[1] - ratio))[0]


async def place_media(user: User, project: StudioProject, asset_ids: list[str], output: str | None = None) -> StudioVersion:
    """Put files on the timeline, starting one if the project has none yet."""
    files = await materials(project.id)
    chosen = [files.get(i) for i in asset_ids]
    if not chosen or any(m is None for m in chosen):
        raise EditError("That file isn't in this project.")
    pictures = [m for m in chosen if m.info.kind != "audio" and m.role not in {"reference", "music", "voiceover", "sfx"}]
    sounds = [m for m in chosen if m.info.has_audio and m.role in {"music", "voiceover", "sfx"}]
    current = await head(project)
    if current is None:
        if not pictures:
            raise EditError("Add a video or photo first.")
        still = all(m.info.kind == "image" for m in pictures) and (output == "image" or (output is None and len(pictures) == 1))
        first = pictures[0]
        timeline = Timeline(output="image" if still else "video", aspect="original" if still else shape_of(first.info))
        ops: list[Any] = []
        budget_left = 600.0
        for m in pictures[:1] if still else pictures:
            length = min(m.info.duration or 3.0, budget_left)
            if length < 0.2:
                break
            budget_left -= length
            ops.append(AddScene(op="add_scene", asset_id=m.id, duration=round(length, 3)))
        if not still:
            ops += _sound_ops(sounds)
        outcome = patches.apply_patch(timeline, EditPatch(ops=ops[:40]), files)
        version = await commit(project, outcome.timeline, f"Started with {first.filename}", [o.model_dump() for o in ops[:40]])
        if project.title == "Untitled":
            await touch(project, title=first.filename.rsplit(".", 1)[0][:120] or "Untitled")
        return version
    ops = [AddScene(op="add_scene", asset_id=m.id) for m in pictures] + _sound_ops(sounds)
    if not ops:
        return current
    version, _ = await apply_ops(user, project, current, ops[:40])
    return version


def _sound_ops(sounds: list[Material]) -> list[Any]:
    out: list[Any] = []
    for m in sounds:
        out.append(SetMusic(op="set_music", asset_id=m.id) if m.role == "music" else AddAudio(op="add_audio", asset_id=m.id, role=m.role))
    return out


async def delete_project(project: StudioProject) -> None:
    active = await StudioJob.find(StudioJob.project_id == project.id, {"state": {"$in": ["queued", "queued_local", "running"]}}).to_list()
    for job in active:
        await job.set({"cancel_requested": True, **({"state": "cancelled"} if job.state != "running" else {})})
    if any(j.state == "running" for j in active):
        raise HTTPException(status_code=409, detail="A job is still stopping. Try again in a few seconds.")
    for asset in await list_assets(project.id):
        await delete_asset_file(asset)
    # Spending records stay: they are the audit trail for provider bills.
    await StudioGeneration.find(StudioGeneration.project_id == project.id).update({"$set": {"request": {}}})
    await StudioVersion.find(StudioVersion.project_id == project.id).delete()
    await StudioAnalysis.find(StudioAnalysis.project_id == project.id).delete()
    await StudioJob.find(StudioJob.project_id == project.id).delete()
    await project.delete()
