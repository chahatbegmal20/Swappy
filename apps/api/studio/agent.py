"""AI Help: a tool-using assistant that works on the open project.

The conversational model only chooses tools and their arguments. Each call is validated
and run by our own code. Anything destructive or costly waits for the owner's confirmation.
"""
from __future__ import annotations

import re
import uuid
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from apps.api.ai import entitlements, usage
from apps.api.models.database import User
from apps.api.studio import analysis, clips, context, create, edits, jobs, llm, music, policy, projects
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioAnalysis, StudioProject, StudioVersion
from apps.api.studio.ffmpeg import MediaError
from apps.api.studio.patches import EditError
from apps.api.studio.render import total_seconds
from apps.api.studio.schemas import EditPatch, Metadata

Tool = Literal[
    "get_project_context", "analyse_media", "generate_video", "generate_image", "edit_video", "edit_image",
    "create_clip", "trim_clip", "split_clip", "add_music", "adjust_audio", "generate_captions", "apply_transition",
    "analyse_content", "predict_content_performance", "apply_recommendations", "save_project", "render_preview",
    "export_content", "prepare_publishing", "improve_hook", "professional_look", "use_reference", "plan_from_media",
]
BASIC = {"get_project_context", "edit_video", "edit_image", "trim_clip", "split_clip", "add_music", "adjust_audio",
         "generate_captions", "apply_transition", "analyse_content", "predict_content_performance", "save_project",
         "render_preview", "export_content", "prepare_publishing", "improve_hook", "analyse_media", "plan_from_media"}
CONFIRM = {
    "create_clip": "This replaces the current cut with the chosen clips. You can undo it.",
    "export_content": "Export the final version of this project?",
    "use_reference": "This re-plans the edit using the reference as inspiration. You can undo it.",
    "plan_from_media": "This builds a new edit from your uploaded media. You can undo it.",
}


class Call(BaseModel):
    tool: Tool
    scene: int
    file: int
    number: float
    text: str


class Plan(BaseModel):
    reply: str
    calls: list[Call]


SYSTEM = """You are AI Help inside Swappy Studio, a creative assistant working on the user's open project.
Answer in the JSON format provided. There are no functions to invoke; list actions as plain data in `calls`.
Answer questions using the project context. For a question, leave `calls` empty unless the user asks you to do something.
When the user wants a change, choose actions that do it.
Keep `reply` short and specific. Don't claim an action already ran. Unused fields: 0 or "".
Actions:
- get_project_context; analyse_media: file number
- generate_video / generate_image: text = description, number = seconds
- edit_video / edit_image: text = a plain editing instruction (colour, look, motion, text, speed, order)
- create_clip: number = how many clips; trim_clip: scene, number = new length; split_clip: scene, number = seconds into it
- add_music: text = mood; adjust_audio: text = original|music, number = percent 0-150
- generate_captions: text = highlight|bold|clean; apply_transition: text = dissolve|cut|fade_black|slide_left|zoom
- analyse_content / predict_content_performance; apply_recommendations
- save_project; render_preview; export_content; prepare_publishing: text = platform
- improve_hook: text = a short hook line for the opening
- professional_look: make footage look professionally filmed
- use_reference: file number of a reference to take inspiration from
- plan_from_media: text = the brief for a new edit built from the uploaded files
Only use actions listed in allowed_actions."""


def _call(tool: str, scene: int = 0, file: int = 0, number: float = 0, text: str = "") -> Call:
    return Call(tool=tool, scene=scene, file=file, number=number, text=text)


NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


def recognise(text: str) -> list[Call]:
    """Direct requests that map to one tool without needing a model."""
    low = text.lower().strip()
    if re.search(r"\b(apply|use|do)\b.{0,30}\b(recommendations?|suggestions?)\b", low):
        return [_call("apply_recommendations")]
    if re.search(r"\b(predict|prediction|how (will|would) (this|it) (do|perform))\b", low):
        return [_call("predict_content_performance")]
    if re.match(r"(please )?(analy[sz]e|review|critique|assess|evaluate)\b", low) or re.search(r"why (this|it|my).{0,40}(perform|flop|work)", low):
        return [_call("analyse_content")]
    m = re.search(r"\b(?:create|make|cut|get|find|extract)\b.{0,20}?\b(\d|one|two|three|four|five|six)?\s*(?:short |best |highlight )?(?:clips|shorts|highlights)\b", low)
    if m:
        n = m.group(1) or "3"
        return [_call("create_clip", number=int(n) if n.isdigit() else NUMBERS[n])]
    if re.search(r"\b(prepare|ready|optimi[sz]e)\b.{0,30}\b(instagram|reels?|tiktok|youtube|shorts|facebook|linkedin|publish\w*|posting)\b", low):
        return [_call("prepare_publishing", text=low)]
    if re.fullmatch(r"(please )?(export|render final|download)( (this|it|the|my))?( video| project| image| photo)?[.!]?", low):
        return [_call("export_content")]
    if re.fullmatch(r"(please )?save( (this|it|the|my))?( project| draft)?[.!]?", low):
        return [_call("save_project")]
    if re.search(r"\b(opening|hook|intro|first (few|three|\d) seconds)\b", low) and re.search(r"engag|strong|better|improv|punch|grab|catch", low) and not edits.quoted(text):
        return [_call("improve_hook")]
    if re.search(r"professional(ly)? (camera|filmed|shot|operator|cinematograph)|filmed by a professional|camera operator", low):
        return [_call("professional_look")]
    if re.search(r"\breference\b.{0,40}\b(inspiration|inspire|style|feel)\b|\binspir\w+.{0,30}\breference\b", low):
        return [_call("use_reference")]
    if re.match(r"(please )?(create|make|build|turn)\b.{0,60}\b(video|montage|reel|ad|slideshow)\b.{0,20}\b(from|using|with|out of) (these|my|the|those)\b", low):
        return [_call("plan_from_media", text=text)]
    if re.match(r"(please )?(generate|create|add) (a |an )?(new )?(ai )?(image|photo|picture) of\b", low):
        return [_call("generate_image", text=text)]
    if re.match(r"(please )?(generate|add) (a |an )?(new )?(ai )?(video|shot|clip|scene) of\b", low):
        return [_call("generate_video", text=text, number=edits.seconds_in(low) or 5)]
    return []


def platform_in(text: str) -> str:
    low = text.lower()
    for pattern, key in ((r"short", "youtube_shorts"), (r"youtube", "youtube"), (r"tiktok", "tiktok"), (r"insta|reel", "instagram_reels"),
                         (r"facebook", "facebook"), (r"linkedin", "linkedin")):
        if re.search(pattern, low):
            return key
    return ""


class Session:
    def __init__(self, user: User, project: StudioProject, version: StudioVersion):
        self.user, self.project, self.version = user, project, version
        self.said: list[str] = []
        self.used: list[str] = []
        self.open = ""

    async def ops(self, *ops: dict[str, Any]) -> None:
        patch = EditPatch(ops=list(ops))
        self.version, outcome = await projects.apply_ops(self.user, self.project, self.version, patch.ops)
        self.said += [f"{c}." for c in outcome.changes] + outcome.notes
        if not outcome.changes and not outcome.notes:
            self.said.append("That's already how it is.")

    def scene(self, n: int):
        scenes = self.version.timeline.scenes
        if n < 0 or n > len(scenes):
            raise EditError(f"There are only {len(scenes)} scenes.")
        return scenes[max(1, n) - 1]

    async def file(self, n: int):
        files = list((await projects.materials(self.project.id)).values())
        if n:
            if not 0 < n <= len(files):
                raise EditError("That file isn't in this project.")
            return files[n - 1]
        return None


async def execute(s: Session, c: Call) -> None:
    t = s.version.timeline
    tool = c.tool
    s.used.append(tool)
    if tool == "get_project_context":
        s.said.append(f"{s.project.title} is a {t.aspect} {t.output} with {len(t.scenes)} scene(s), {total_seconds(t):.0f} seconds long.")
    elif tool == "analyse_media":
        files = await projects.materials(s.project.id)
        m = await s.file(c.file) or files.get(t.scenes[0].asset_id or "")
        if not m:
            raise EditError("There's no media to look at yet.")
        i = m.info
        bits = [f"{m.filename}: {i.kind}"]
        if i.width:
            bits.append(f"{i.width}x{i.height}")
        if i.duration:
            bits.append(f"{i.duration:.1f}s")
        if i.fps:
            bits.append(f"{i.fps:g} fps")
        if i.brightness is not None:
            bits.append(f"brightness {i.brightness * 100:.0f}%")
        if i.loudness_lufs is not None:
            bits.append(f"{i.loudness_lufs:.1f} LUFS")
        s.said.append(", ".join(bits) + ".")
    elif tool in {"generate_video", "generate_image"}:
        kind = "text_to_video" if tool == "generate_video" else "text_to_image"
        s.version = await create.create(s.user, s.project, create.CreateRequest(
            kind=kind, prompt=(c.text or "A new shot")[:2000], seconds=int(min(15, max(3, c.number or 5))), aspect=t.aspect, look=t.look))
        s.said.append("I added the shot. Check the cost and approve it to generate.")
        s.open = "generate"
    elif tool in {"edit_video", "edit_image"}:
        files = await projects.materials(s.project.id)
        reading = await projects.edit_ops(s.user, s.project, t, c.text, files)
        if not reading.ops:
            raise EditError("I couldn't turn that into an edit.")
        await s.ops(*[o.model_dump() for o in reading.ops])
    elif tool == "create_clip":
        files = await projects.materials(s.project.id)
        videos = [m for m in files.values() if m.info.kind == "video" and m.role != "reference"]
        m = await s.file(c.file) or max(videos, key=lambda x: x.info.duration, default=None)
        if not m or m.info.kind != "video":
            raise EditError("Add a video first to cut clips from it.")
        await projects.ensure_words(s.user, s.project.id, {m.id})
        m = (await projects.materials(s.project.id))[m.id]
        spans = clips.suggest(m, int(min(8, max(1, c.number or 3))))
        if not spans:
            raise EditError("That video is too short to cut clips from.")
        await s.ops({"op": "keep_clips", "asset_id": m.id, "spans": spans})
    elif tool == "trim_clip":
        await s.ops({"op": "trim_scene", "scene_id": s.scene(c.scene).id, "duration": max(0.2, c.number)})
    elif tool == "split_clip":
        scene = s.scene(c.scene)
        await s.ops({"op": "split_scene", "scene_id": scene.id, "at": c.number or scene.duration / 2})
    elif tool == "add_music":
        await _music(s, c.text)
    elif tool == "adjust_audio":
        which = "music" if "music" in c.text.lower() else "original"
        await s.ops({"op": "set_levels", which: min(1.5, max(0, c.number / 100))})
    elif tool == "generate_captions":
        style = c.text if c.text in {"highlight", "bold", "clean"} else "highlight"
        await s.ops({"op": "set_captions", "style": style})
    elif tool == "apply_transition":
        kind = c.text if c.text in {"cut", "dissolve", "fade_black", "fade_white", "slide_left", "slide_up", "wipe", "zoom"} else "dissolve"
        await s.ops({"op": "set_transition", "type": kind})
    elif tool in {"analyse_content", "predict_content_performance"}:
        found = await analysis.request(s.user, s.project)
        s.open = "analysis"
        if isinstance(found, StudioAnalysis):
            r = found.report
            top = "; ".join(x["title"] for x in r["recommendations"][:3])
            s.said.append(f"Readiness {r['readiness']}/100. {r['summary']}" + (f" Top fixes: {top}." if top else ""))
        else:
            s.said.append("I've started analysing the actual media. The report will open in the Analysis panel.")
    elif tool == "apply_recommendations":
        found = await context.latest_analysis(s.project)
        if not found:
            raise EditError("Analyse the project first, then I can apply the recommendations.")
        ids = [r["id"] for r in found.report["recommendations"] if r.get("action") and r["id"] not in found.applied][:5]
        if not ids:
            raise EditError("There are no new recommendations I can apply automatically.")
        s.version, notes = await analysis.apply(s.user, s.project, found.id, ids)
        s.said.append(f"Applied the recommendations. {s.version.summary}.")
        s.said += notes
    elif tool == "save_project":
        await projects.touch(s.project)
        s.said.append(f"Saved. Version {s.version.number} is stored.")
    elif tool in {"render_preview", "export_content"}:
        if not studio_settings.worker_enabled:
            raise EditError("Rendering is switched off on this server.")
        if not jobs.output_ready(t):
            raise EditError("Some scenes have no picture yet.")
        await jobs.request_render(s.project, s.version, "final" if tool == "export_content" else "preview")
        s.said.append("Exporting the final version." if tool == "export_content" else "Rendering a preview.")
        s.open = "export" if tool == "export_content" else ""
    elif tool == "prepare_publishing":
        await _publish(s, platform_in(c.text))
    elif tool == "improve_hook":
        await _hook(s, c.text)
    elif tool == "professional_look":
        ops: list[dict[str, Any]] = [{"op": "set_look", "look": "arri_alexa"}, {"op": "set_grade", "field": "contrast", "delta": 0.1}]
        if t.output == "video":
            ops += [{"op": "set_stabilise"}, {"op": "set_motion", "preset": "push_in", "strength": 0.25}]
        await s.ops(*ops)
    elif tool == "plan_from_media":
        timeline, brief, notes = await projects.plan(s.user, s.project, (c.text or "Make a video from my media")[:4000])
        s.version = await projects.commit(s.project, timeline, f"Planned: {brief.title}")
        await projects.touch(s.project, brief=brief.model_dump())
        s.said += [f"I built a new edit with {len(timeline.scenes)} scenes.", brief.concept, *notes]
    elif tool == "use_reference":
        files = list((await projects.materials(s.project.id)).values())
        ref = await s.file(c.file) or next((m for m in files if m.role == "reference"), None)
        if not ref:
            raise EditError("Upload a reference and mark it as a style reference first.")
        if ref.role != "reference":
            raise EditError(f"Mark {ref.filename} as a style reference in Media first.")
        prompt = (s.project.brief.prompt if s.project.brief else f"A {total_seconds(t):.0f} second video") + " Match the feel of my reference."
        timeline, brief, notes = await projects.plan(s.user, s.project, prompt[:4000])
        s.version = await projects.commit(s.project, timeline, "Re-planned from the reference")
        await projects.touch(s.project, brief=brief.model_dump())
        s.said += ["I re-planned the edit with the reference as inspiration.", *notes]


async def _music(s: Session, mood: str) -> None:
    files = await projects.materials(s.project.id)
    own = [m for m in files.values() if m.role == "music"]
    if own:
        await s.ops({"op": "set_music", "asset_id": own[-1].id})
        return
    low = mood.lower()
    bed = "bed_upbeat" if re.search(r"upbeat|energ|fun|happy|fast", low) else "bed_calm" if re.search(r"calm|soft|relax|chill|lofi", low) else "bed_cinematic"
    if studio_settings.STUDIO_MUSIC_DISCOVERY:
        try:
            tracks = await music.search(f"{mood or bed.split('_')[1]} music")
            if tracks:
                asset = await music.fetch(s.user, s.project, tracks[0]["id"])
                await s.ops({"op": "set_music", "asset_id": asset.id})
                s.said.append(f"Track: {asset.filename} ({tracks[0]['licence']}).")
                return
        except HTTPException:
            pass
    await s.ops({"op": "set_music", "synth": bed})


async def _hook(s: Session, line: str) -> None:
    t = s.version.timeline
    first = t.scenes[0]
    found = await context.latest_analysis(s.project)
    files = await projects.materials(s.project.id)
    m = files.get(first.asset_id or "")
    ops: list[dict[str, Any]] = []
    if m and m.info.kind == "video":
        lead = next((b for a, b in m.info.silences if a <= first.source_in + 0.05 < b), None)
        if lead and 0.4 < lead - first.source_in < first.source_duration - 1:
            cut = (lead - first.source_in) / first.speed
            ops.append({"op": "trim_scene", "scene_id": first.id, "source_in": round(lead - 0.1, 3), "duration": round(first.duration - cut + 0.1, 3)})
    hooks = (found.report.get("hooks") if found else None) or []
    meta = analysis.metadata_of(s.project)
    words = " ".join(w.text for w in (m.words if m else [])[:10])
    text = line or (hooks[0] if hooks else "") or (s.project.brief.hook if s.project.brief else "") or meta.title or words
    if text:
        ops.append({"op": "add_text", "scene_id": first.id, "text": text[:90], "style": "hook"})
    if t.output == "video":
        ops.append({"op": "set_motion", "scene_id": first.id, "preset": "punch_in", "strength": 0.3})
    if not ops:
        raise EditError("Tell me the hook line you'd like on screen.")
    await s.ops(*ops)
    if not text:
        s.said.append("Give me a short line and I'll put it on screen as the hook.")


async def _publish(s: Session, platform: str) -> None:
    meta = analysis.metadata_of(s.project)
    platform = platform or meta.platform
    if not platform:
        raise EditError("Which platform is this for? For example Instagram Reels, TikTok or YouTube Shorts.")
    spec = analysis.PLATFORMS[platform]
    t = s.version.timeline
    ops: list[dict[str, Any]] = []
    if t.output == "video":
        if t.aspect not in spec["aspects"]:
            ops.append({"op": "set_aspect", "aspect": spec["aspects"][0]})
        if total_seconds(t) > spec["max"]:
            ops.append({"op": "fit_duration", "seconds": spec["max"]})
        files = await projects.materials(s.project.id)
        spoken = any(files[x.asset_id].info.has_audio and files[x.asset_id].role == "footage" for x in t.scenes if x.asset_id in files)
        if spoken and not t.captions.enabled:
            await projects.ensure_words(s.user, s.project.id, t.asset_ids())
            files = await projects.materials(s.project.id)
            if any(files[x.asset_id].words for x in t.scenes if x.asset_id in files):
                ops.append({"op": "set_captions", "style": "highlight"})
    if ops:
        await s.ops(*ops)
    found = await context.latest_analysis(s.project)
    update: dict[str, Any] = {"platform": platform}
    if found:
        if not meta.title and found.report.get("titles"):
            update["title"] = found.report["titles"][0][:160]
        if not meta.description and found.report.get("captions"):
            update["description"] = found.report["captions"][0][:2200]
    await projects.touch(s.project, metadata=Metadata.model_validate({**meta.model_dump(), **update}).model_dump())
    s.said.append(f"Set up for {spec['label']}. Review the publishing details and export when you're happy.")
    s.open = "publish"


def allowed(user: User) -> set[str]:
    return set(Tool.__args__) if entitlements.for_user(user).agent_tools == "full" else set(BASIC)


def _model_tag() -> dict[str, Any]:
    done = usage.last_operation.get()
    return {"model": done["model_label"], "provider": done["provider_label"]} if done and done.get("status") == "succeeded" else {}


class Advice(BaseModel):
    reply: str


ADVICE = """You are AI Help inside Swappy Studio. Help the creator with hooks, captions, scripts, ideas and content advice.
Answer directly in `reply`, in plain text. Be specific and practical. Don't claim to have made or changed any media."""

_WRITING = re.compile(r"\b(write|draft|suggest|give me|come up with|brainstorm|ideas? for|help me (write|think))\b.{0,60}"
                      r"\b(hooks?|captions?|scripts?|titles?|hashtags?|ideas?|descriptions?|copy|bio|outline|posts?)\b", re.I)
_ASKING = re.compile(r"(what|why|how|should|which|when|where|who|is|are|do|does|tell me)\b", re.I)


def wants_advice(text: str, following: bool = False) -> bool:
    """Writing and advice requests on a project that has no edit yet."""
    t = text.strip()
    if _ASKING.match(t) and t.endswith("?"):
        return True
    if _WRITING.search(t):
        return True
    if re.search(r"\b(make|create|generate|produce|build|plan|turn|convert)\b.{0,40}\b(videos?|reels?|images?|photos?|clips?|carousel)\b", t, re.I):
        return False
    if following and not re.search(r"\b\d+[- ]?(s|sec|seconds?|minutes?)\b.{0,40}\b(video|reel|clip)\b", t, re.I):
        return True
    return False


async def advise(user: User, project: StudioProject, text: str) -> None:
    llm.problem.set("")
    ctx = await context.project_context(user, project, None)
    answer = await llm.ask(user, ADVICE, {"request": text, "context": ctx}, Advice, capability="conversation")
    if answer is None or not answer.reply.strip():
        why = llm.problem.get() if llm.allowed(user) else ""
        await projects.say(project, "studio", f"I couldn't answer that right now. {why}".strip())
        return
    await projects.say(project, "studio", answer.reply.strip()[:4000], **_model_tag())


async def handle(user: User, project: StudioProject, version: StudioVersion, text: str) -> StudioVersion | None:
    """Run the request through tools. None hands it back to the plain editor."""
    calls = recognise(text)
    reply = ""
    if not calls:
        files = await projects.materials(project.id)
        reading = edits.read_rules(text, version.timeline, files)
        if not reading.missed:
            return None
        question = text.strip().endswith("?") or re.match(r"(what|why|how|should|which|is|are|can you tell|tell me|do you)\b", text.lower().strip())
        if reading.ops and not question:
            return None
        permitted = allowed(user)
        ctx = await context.project_context(user, project, version)
        plan = await llm.ask(user, SYSTEM, {"request": text, "allowed_actions": sorted(permitted), "context": ctx}, Plan)
        if plan is None:
            return None
        calls = [c for c in plan.calls[:5] if c.tool in permitted]
        if question and not re.match(r"(can|could|would|will) you\b", text.lower().strip()):
            # A question gets an answer. It doesn't start paid work or change the edit.
            dropped = [c for c in calls if c.tool not in {"get_project_context", "analyse_media"}]
            calls = [c for c in calls if c not in dropped]
            if dropped and (len(plan.reply.strip()) < 80 or re.search(r"\b(i'?ll|let me|i will|going to)\b", plan.reply.lower())):
                await projects.say(project, "studio", "I can look into that. Ask me to analyse the content, or tell me what to change.", **_model_tag())
                return version
        reply = plan.reply.strip()[:1200]
        if not calls:
            if not reply:
                return None
            await projects.say(project, "studio", reply, **_model_tag())
            return version
    tag = _model_tag()
    permitted = allowed(user)
    blocked = [c.tool for c in calls if c.tool not in permitted]
    if blocked:
        await projects.say(project, "studio", "That AI Help action needs Platinum or above. You can still do it with the editing tools.")
        return version
    costly = next((c for c in calls if c.tool in CONFIRM), None)
    if costly:
        await projects.touch(project, pending_action={"id": uuid.uuid4().hex[:12], "summary": CONFIRM[costly.tool],
                                                      "calls": [c.model_dump() for c in calls], "version_id": version.id})
        await projects.say(project, "studio", CONFIRM[costly.tool], **tag)
        return version
    return await _run(user, project, version, calls, reply, tag)


async def _run(user: User, project: StudioProject, version: StudioVersion, calls: list[Call], reply: str, tag: dict[str, Any]) -> StudioVersion:
    s = Session(user, project, version)
    for c in calls:
        try:
            await execute(s, c)
        except HTTPException as exc:
            s.said.append(str(exc.detail))
            break
        except (EditError, MediaError, policy.PolicyError) as exc:
            s.said.append(str(exc))
            break
        except ValidationError:
            s.said.append("I couldn't apply that change with those settings.")
            break
    body = " ".join(x for x in [reply, *s.said] if x) or "Done."
    changed = s.version.id != version.id
    await projects.say(project, "studio", body, tools=s.used, open=s.open, version_id=s.version.id if changed else "", **tag)
    return s.version


async def confirm(user: User, project: StudioProject, action_id: str, accept: bool) -> StudioVersion:
    pending = project.pending_action
    version = await projects.head(project)
    if not pending or pending.get("id") != action_id or version is None:
        raise HTTPException(status_code=409, detail="That action is no longer waiting.")
    await projects.touch(project, pending_action=None)
    if not accept:
        await projects.say(project, "studio", "Okay, I left it as it is.")
        return version
    if pending.get("version_id") != version.id:
        raise HTTPException(status_code=409, detail="The project changed since then. Ask again.")
    calls = [Call.model_validate(c) for c in pending["calls"]]
    if any(c.tool not in allowed(user) for c in calls):
        raise HTTPException(status_code=403, detail="That AI Help action needs Platinum or above.")
    return await _run(user, project, version, calls, "", {})
