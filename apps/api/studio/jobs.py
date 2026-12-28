"""Durable jobs kept in MongoDB, so no extra queue service is needed.

A worker holds a job with a lease it keeps renewing. If the worker dies the lease
runs out and another picks the job up; finished steps are found in the cache or in
the generation records, so nothing is rendered or paid for twice.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from apps.api.core.config import settings
from apps.api.models.database import utcnow
from apps.api.studio import budget, generate, policy, projects, quality, store
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioAsset, StudioJob, StudioProject, StudioVersion
from apps.api.studio.ffmpeg import Cancelled, MediaError
from apps.api.studio.render import Renderer, Source
from apps.api.studio.schemas import Timeline

logger = logging.getLogger(__name__)
LEASE = timedelta(seconds=45)
KEEP_PREVIEWS = 4
# Development shares a database with production but keeps files locally, so its jobs
# wait in their own state. A production worker never picks them up.
LOCAL = "queued_local"
ACTIVE = ["queued", LOCAL, "running"]


def _queue() -> str:
    return "local" if settings.is_development else ""


def _waiting() -> str:
    return LOCAL if _queue() else "queued"


def public_state(state: str) -> str:
    return "queued" if state == LOCAL else state


async def enqueue(project: StudioProject, version: StudioVersion, kind: str, params: dict[str, Any], key: str) -> StudioJob:
    """Queue work once. The same key returns the same job; a failed one is started again."""
    existing = await StudioJob.find_one(StudioJob.user_id == project.user_id, StudioJob.idempotency_key == key)
    if existing and existing.state in {*ACTIVE, "succeeded"}:
        return existing
    active = await StudioJob.find(StudioJob.user_id == project.user_id, {"state": {"$in": ACTIVE}}).to_list()
    if kind == "render":
        # Only the newest cut matters, so drop previews of older versions.
        for job in active:
            if job.project_id == project.id and job.kind == "render" and job.params.get("quality") == params.get("quality") == "preview":
                await cancel(job)
        active = [j for j in active if not (j.project_id == project.id and j.params.get("quality") == "preview")]
    if kind == "analyse":
        # Background previews shouldn't stop someone asking for an analysis.
        active = [j for j in active if not (j.kind == "render" and j.params.get("quality") == "preview")]
    if len(active) >= studio_settings.STUDIO_MAX_ACTIVE_JOBS:
        raise HTTPException(status_code=429, detail="You already have work running. Wait for it to finish or cancel it.")
    fresh = {
        "state": _waiting(), "queue": _queue(), "stage": "Waiting", "progress": 0, "attempts": 0, "cancel_requested": False, "error": "", "result": {},
        "run_after": utcnow(), "updated_at": utcnow(), "params": params,
    }
    if existing:
        await existing.set(fresh)
        return existing
    job = StudioJob(user_id=project.user_id, project_id=project.id, version_id=version.id, kind=kind, params=params, idempotency_key=key,
                    state=_waiting(), queue=_queue())
    try:
        await job.insert()
    except DuplicateKeyError:
        return await StudioJob.find_one(StudioJob.user_id == project.user_id, StudioJob.idempotency_key == key)
    return job


async def request_render(project: StudioProject, version: StudioVersion, quality_name: str) -> StudioJob:
    return await enqueue(project, version, "render", {"quality": quality_name}, f"render:{version.id}:{quality_name}")


async def cancel(job: StudioJob) -> None:
    jobs = StudioJob.get_pymongo_collection()
    done = await jobs.find_one_and_update(
        {"_id": job.id, "state": {"$in": ["queued", LOCAL]}}, {"$set": {"state": "cancelled", "stage": "Cancelled", "updated_at": utcnow()}})
    if done is None:
        await jobs.update_one({"_id": job.id, "state": "running"}, {"$set": {"cancel_requested": True}})


async def claim(owner: str) -> StudioJob | None:
    now = utcnow()
    mine = {"queue": "local"} if _queue() else {"queue": {"$in": ["", None]}}
    row = await StudioJob.get_pymongo_collection().find_one_and_update(
        {**mine, "$or": [{"state": _waiting(), "run_after": {"$lte": now}}, {"state": "running", "lease_until": {"$lt": now}}]},
        {"$set": {"state": "running", "lease_owner": owner, "lease_until": now + LEASE, "updated_at": now}, "$inc": {"attempts": 1}},
        sort=[("created_at", 1)], return_document=ReturnDocument.AFTER,
    )
    return await StudioJob.get(row["_id"]) if row else None


async def _render(job: StudioJob, stop: threading.Event, progress) -> dict[str, Any]:
    project = await StudioProject.get(job.project_id)
    version = await StudioVersion.get(job.version_id)
    if project is None or version is None:
        raise MediaError("This project was deleted.")
    needed = version.timeline.asset_ids()
    sources: dict[str, Source] = {}
    for asset in await projects.list_assets(project.id):
        if asset.id in needed:
            sources[asset.id] = Source(
                path=await store.fetch(asset), sha256=asset.sha256, info=asset.info, words=asset.transcript or [],
                generated=asset.role == "generated", simulated=bool(asset.provenance.get("simulated")),
            )
    shown = [s.asset_id for s in version.timeline.scenes] + [c.asset_id for c in version.timeline.cutaways]
    used = {k: v for k, v in sources.items() if k in shown}
    renderer = Renderer(version.timeline, sources, job.params["quality"], stop, progress)
    folder = studio_settings.root / "out" / job.id
    result = await asyncio.to_thread(renderer.render, folder, "video" if version.timeline.output == "video" else "photo")
    progress(0.99, "Checking the result")
    report = await asyncio.to_thread(quality.assess, result.path, version.timeline, used, renderer.size)
    if stop.is_set():
        raise Cancelled()
    saved = []
    for path in [result.path, *result.extra]:
        saved.append(await projects.save_asset(
            user_id=job.user_id, project_id=job.project_id, path=path, role="render", filename=f"{project.title} v{version.number}",
            provenance={
                "version_id": version.id, "quality": job.params["quality"],
                "contains_ai_media": any(s.generated for s in used.values()), "simulated": any(s.simulated for s in used.values()),
            }, analyse=False,
        ))
    for path in folder.glob("*"):
        path.unlink(missing_ok=True)
    folder.rmdir()
    await _drop_old_previews(job.project_id)
    return {
        "asset_ids": [a.id for a in saved], "report": report.model_dump(), "quality": job.params["quality"],
        "rendered": result.rendered, "reused": result.reused,
    }


async def _drop_old_previews(project_id: str) -> None:
    done = await StudioJob.find(
        StudioJob.project_id == project_id, StudioJob.kind == "render", StudioJob.state == "succeeded",
        {"params.quality": "preview"}).sort("-updated_at").to_list()
    # The job calling this isn't marked finished yet, so it isn't in the list.
    for old in done[KEEP_PREVIEWS - 1:]:
        for asset_id in old.result.get("asset_ids", []):
            asset = await StudioAsset.get(asset_id)
            if asset:
                await projects.delete_asset_file(asset)
        await old.delete()


async def _generate(job: StudioJob, stop: threading.Event, progress) -> dict[str, Any]:
    project = await StudioProject.get(job.project_id)
    version = await StudioVersion.get(job.version_id)
    if project is None or version is None:
        raise MediaError("This project was deleted.")
    result = await generate.run(project, version, stop, progress)
    project = await StudioProject.get(job.project_id)
    current = await projects.head(project)
    failed = result["failures"]
    text = f"{result['made']} {'shot is' if result['made'] == 1 else 'shots are'} ready."
    if failed:
        text += f" {len(failed)} didn't work: {next(iter(failed.values()))}"
    await projects.say(project, "studio", text)
    if not generate.waiting(current.timeline):
        await request_render(project, current, "preview")
    return result


async def run_job(job: StudioJob, owner: str) -> None:
    jobs = StudioJob.get_pymongo_collection()
    mine = {"_id": job.id, "lease_owner": owner, "state": "running"}
    stop = threading.Event()
    latest: dict[str, Any] = {"progress": 0.0, "stage": "Starting"}
    lost = False

    def progress(fraction: float, stage: str) -> None:
        latest.update(progress=round(fraction, 3), stage=stage or latest["stage"])

    async def beat() -> None:
        nonlocal lost
        while True:
            try:
                row = await jobs.find_one_and_update(
                    mine, {"$set": {**latest, "lease_until": utcnow() + LEASE, "updated_at": utcnow()}}, return_document=ReturnDocument.AFTER)
                if row is None:
                    lost = True
                    stop.set()
                    return
                if row.get("cancel_requested"):
                    stop.set()
            except Exception:
                # A database blip shouldn't kill a render. The lease covers a longer outage.
                logger.warning("Heartbeat for job %s failed", job.id, exc_info=True)
            await asyncio.sleep(0.7)

    async def end(**values: Any) -> None:
        await jobs.update_one(mine, {"$set": {**values, "lease_until": None, "updated_at": utcnow()}})

    if job.attempts > job.max_attempts:
        await end(state="failed", stage="Stopped", error="This kept being interrupted, so it was stopped. Try it again.")
        return
    if job.cancel_requested:
        await end(state="cancelled", stage="Cancelled")
        return
    heart = asyncio.create_task(beat())
    outcome: dict[str, Any]
    try:
        from apps.api.studio import analysis

        handler = {"render": _render, "generate": _generate, "analyse": analysis.run}[job.kind]
        outcome = {"state": "succeeded", "stage": "Done", "progress": 1, "result": await handler(job, stop, progress), "error": ""}
    except Cancelled:
        outcome = {"state": "cancelled", "stage": "Cancelled"}
    except (MediaError, budget.BudgetError, policy.PolicyError) as exc:
        outcome = {"state": "failed", "stage": "Stopped", "error": str(exc)}
    except asyncio.CancelledError:
        # The server is shutting down. Hand the job back for the next worker.
        stop.set()
        heart.cancel()
        await end(state=_waiting(), stage="Waiting", run_after=utcnow())
        raise
    except Exception:
        logger.exception("Studio job %s failed", job.id)
        # An analysis may already have paid for its model call, so it isn't repeated automatically.
        if job.attempts < job.max_attempts and job.kind != "analyse":
            outcome = {"state": _waiting(), "stage": "Trying again", "run_after": utcnow() + timedelta(seconds=5 * 2 ** job.attempts)}
        else:
            outcome = {"state": "failed", "stage": "Stopped", "error": "Something went wrong on our side. Try it again."}
    heart.cancel()
    if not lost:
        await end(**outcome)


async def work_once(owner: str = "test") -> bool:
    job = await claim(owner)
    if job:
        await run_job(job, owner)
    return job is not None


async def worker() -> None:
    owner = uuid.uuid4().hex[:12]
    logger.info("Studio worker %s started", owner)
    while True:
        try:
            busy = await work_once(owner)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Studio worker could not reach its queue")
            busy = False
            await asyncio.sleep(5)
        if not busy:
            await asyncio.sleep(1)


def start_workers() -> list[asyncio.Task]:
    if not studio_settings.worker_enabled:
        return []
    return [asyncio.create_task(worker()) for _ in range(max(1, studio_settings.STUDIO_WORKER_CONCURRENCY))]


def output_ready(timeline: Timeline) -> bool:
    return bool(timeline.scenes) and all(s.asset_id for s in timeline.scenes)

