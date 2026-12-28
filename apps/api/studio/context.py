"""Project context: everything AI Help should know about the open project."""
from __future__ import annotations

from typing import Any

from apps.api.ai import entitlements
from apps.api.models.database import User
from apps.api.studio import analysis, projects
from apps.api.studio.documents import StudioAnalysis, StudioProject, StudioVersion
from apps.api.studio.render import total_seconds


async def latest_analysis(project: StudioProject) -> StudioAnalysis | None:
    rows = await StudioAnalysis.find(StudioAnalysis.project_id == project.id).sort("-shown_at").limit(1).to_list()
    return rows[0] if rows else None


async def project_context(user: User, project: StudioProject, version: StudioVersion | None) -> dict[str, Any]:
    ent = entitlements.for_user(user)
    assets = {a.id: a for a in await projects.list_assets(project.id) if a.role != "render"}
    meta = analysis.metadata_of(project)
    history = await StudioVersion.find(StudioVersion.project_id == project.id).sort("-number").limit(6).to_list()
    found = await latest_analysis(project)
    out: dict[str, Any] = {
        "project": project.title, "tier": ent.label,
        "metadata": {k: v for k, v in meta.model_dump(exclude={"draft_generation"}).items() if v},
        "brief": project.brief.model_dump(include={"concept", "hook", "audience", "platform"}) if project.brief else None,
        "files": [
            {"file": i, "name": a.filename, "role": a.role, "kind": a.info.kind, "seconds": a.info.duration or None,
             "size": f"{a.info.width}x{a.info.height}" if a.info.width else None,
             "speech": " ".join(w.text for w in (a.transcript or []))[:600] or None}
            for i, a in enumerate(assets.values(), 1)
        ][:20],
        "recent_edits": [v.summary[:140] for v in history],
        "conversation": [{"role": m.get("role"), "text": str(m.get("text", ""))[:300]} for m in project.messages[-6:-1]],
    }
    if version:
        t = version.timeline
        out["timeline"] = {
            "output": t.output, "aspect": t.aspect, "seconds": round(total_seconds(t), 1), "look": t.look,
            "scenes": [{k: s[k] for k in ("scene", "start", "seconds", "title", "kind", "motion", "transition", "generated")}
                       for s in analysis.scenes_of(t, assets)[:30]],
            "audio": [{"role": a.role, "source": a.synth or (assets[a.asset_id].filename if a.asset_id in assets else "")} for a in t.audio[:8]],
            "levels": t.levels.model_dump(), "captions": t.captions.model_dump(),
            "text": [{"text": x.text, "style": x.style} for x in t.text[:10]],
        }
    if found:
        r = found.report
        out["last_analysis"] = {
            "readiness": r.get("readiness"), "summary": r.get("summary"), "current": found.version_id == (version.id if version else None),
            "recommendations": [{"title": x["title"], "detail": x["detail"][:240], "at": x.get("start"), "can_apply": bool(x.get("action"))}
                                for x in r.get("recommendations", [])[:6]],
            "hooks": r.get("hooks", [])[:3],
        }
    return out
