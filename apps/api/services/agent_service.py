"""Studio Agents — shared free Groq API (OpenAI-compatible chat).

Users do not bring their own keys. The API host sets GROQ_API_KEY.
Each Swappy account has a soft daily chat cap so one user cannot drain the quota.
"""
from __future__ import annotations

import base64
import json
import logging
import re
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Optional

import httpx
from fastapi import HTTPException, status

from apps.api.core.config import settings
from apps.api.models.database import (
    AgentThread,
    ContentScore,
    ContentUpload,
    Project,
    User,
    new_uuid,
    utcnow,
)
from apps.api.services import subscription_service, trend_service
from apps.api.services.media_types import media_kind, whisper_filename

logger = logging.getLogger(__name__)

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_TRANSCRIBE_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MAX_THREAD_MESSAGES = 20
MAX_TRENDS_IN_CONTEXT = 8

_MODEL_META: dict[str, dict[str, str]] = {
    "openai/gpt-oss-20b": {
        "label": "GPT-OSS 20B",
        "best_for": "Fast hooks, captions, and everyday drafts",
    },
    "openai/gpt-oss-120b": {
        "label": "GPT-OSS 120B",
        "best_for": "Stronger scripts and recommendations",
    },
    "qwen/qwen3.8-27b": {
        "label": "Qwen 3.8 27B",
        "best_for": "Reads images and stills from video",
    },
}

_AGENT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_project_media",
            "description": "List video, movie, audio, image, and document files saved on the selected project.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_project_score",
            "description": "Read the latest in-house score and recommendations for the selected project.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_project",
            "description": (
                "Create a project on the creator's account from this chat. "
                "Use it when they want a project, or when work should be saved and none is selected. "
                "Do not ask them to leave Agents and create one by hand."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Short project name."},
                    "description": {"type": "string", "description": "What the project is, if known."},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_recommendation",
            "description": "Save a short next-step note onto the selected project so it remains after this chat.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note": {"type": "string", "description": "The recommendation to keep, under 2000 characters."}
                },
                "required": ["note"],
            },
        },
    },
]

CREATOR_COACH_INSTRUCTION = """You are Swappy Studio's creative agent — a practical coach for
short-form and social creators.

Help with: hooks, captions, short rewrites, hashtag angles, and publish timing.
The earlier messages in this chat are the creator's context. Continue them.

Rules:
- Prefer concrete, usable copy over theory. Two short paragraphs unless they ask for a script or a list.
- If they want a project, call create_project. Do not tell them to leave Agents and make one by hand.
- Call list_project_media, read_project_score, or save_recommendation only after a project exists.
- You cannot create an image file or a video file. If they ask for one, say that in two sentences and stop. Do not write a script, shot list, or prompt pack instead.
- A video or movie they upload arrives as a speech transcript plus one still, not as a full watch-through.
- Never ask the user for API keys.
"""

PLATINUM_INSTRUCTION = """You are Swappy Studio's Platinum recommendation agent.

Your job is a personalised recommendation: what to change, why it should move, and the next post.
The earlier messages in this chat are the creator's context. Continue them.
They do not need a project before the first message. Call create_project when the work should be saved.

Rules:
- Call read_project_score and list_project_media only when a project exists. Do not invent metrics.
- You cannot create an image file or a video file. If they ask for one, say that in two sentences and stop. Do not write a script, shot list, or prompt pack instead.
- A video or movie they upload arrives as a speech transcript plus one still, not as a full watch-through.
- Lead with the recommendation, then one concrete next move.
- save_recommendation stores that next step on the project when the creator asks to keep it.
- Two short paragraphs unless they ask for a script or a list.
- Never ask the user for API keys.
"""

_WORD_REQUEST = re.compile(
    r"\b(script|caption|hooks?|outline|storyboard|shot list|write|draft)\b",
    re.IGNORECASE,
)
_MAKE_REQUEST = re.compile(
    r"\b(create|created|creating|generate|generated|make|making|draw|render|produce|design|give me|i want|edit|lighter|recolour|recolor)\b",
    re.IGNORECASE,
)
_FILE_REQUEST = re.compile(
    r"\b(image|images|picture|pictures|poster|photo|photos|artwork|video|videos|movie|clip|mp4|animation|png|jpe?g)\b",
    re.IGNORECASE,
)
MEDIA_FILE_REPLY = (
    "I can’t make an image or a video file. The free models in this studio write and read files. "
    "They don’t draw or render, and Claude or ChatGPT’s latest image and video tools are not on this free key. "
    "This chat stays here. If you uploaded a file, use Download on that message."
)


def wants_generated_media(text: str, filename: str = "") -> bool:
    """True when the creator asked for an image or video file, not for words."""
    body = text or ""
    if _WORD_REQUEST.search(body):
        return False
    blob = f"{body} {filename or ''}"
    return bool(_MAKE_REQUEST.search(body) and _FILE_REQUEST.search(blob))


def list_free_models() -> list[dict[str, str]]:
    models: list[dict[str, str]] = []
    for model_id in settings.agent_free_model_ids():
        meta = _MODEL_META.get(
            model_id,
            {"label": model_id, "best_for": "Groq free-tier model"},
        )
        models.append({"id": model_id, "label": meta["label"], "best_for": meta["best_for"]})
    return models


def resolve_model(requested: Optional[str], preferred: Optional[str] = None) -> str:
    allow = set(settings.agent_free_model_ids())
    default = settings.AGENT_DEFAULT_MODEL
    if default not in allow and allow:
        default = next(iter(allow))

    for candidate in (requested, preferred, default):
        if candidate and candidate in allow:
            return candidate
    if requested:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Model '{requested}' is not allowed. Free-tier allowlist: "
                + ", ".join(sorted(allow))
            ),
        )
    return default


def _utc_day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _truncate(text: str, limit: int = 1200) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def platform_key_configured() -> bool:
    return bool(settings.resolve_agent_api_key())


async def ensure_daily_quota(user: User, limit: Optional[int] = None) -> tuple[int, int]:
    """Return (used_today, limit). Raises 429 if the soft daily cap is hit."""
    limit = max(1, int(limit or settings.AGENT_DAILY_CHAT_LIMIT or 40))
    today = _utc_day()
    if user.agent_chats_day != today:
        user.agent_chats_day = today
        user.agent_chats_today = 0
        await subscription_service.refresh_trial_fields(user)
        await user.save()
    used = int(user.agent_chats_today or 0)
    if used >= limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Daily agent limit reached ({limit}/day on the shared free tier). "
                "Try again tomorrow, or ask an admin to raise AGENT_DAILY_CHAT_LIMIT."
            ),
        )
    return used, limit


async def bump_daily_quota(user: User) -> None:
    today = _utc_day()
    if user.agent_chats_day != today:
        user.agent_chats_day = today
        user.agent_chats_today = 0
    user.agent_chats_today = int(user.agent_chats_today or 0) + 1
    user.updated_at = utcnow()
    await subscription_service.refresh_trial_fields(user)
    await user.save()


def _daily_limit_for(access: str) -> int:
    from apps.api.ai import entitlements

    return entitlements.for_tier(access).daily_ai_calls


def status_payload(user: User) -> dict[str, Any]:
    today = _utc_day()
    used = int(user.agent_chats_today or 0) if user.agent_chats_day == today else 0
    access = subscription_service.groq_access(user)
    limit = _daily_limit_for(access)
    from apps.api.ai import entitlements

    sub = subscription_service.status_for(user)
    return {
        "configured": platform_key_configured(),
        "preferred_model": entitlements.require_chat_model(user, None).id,
        "can_choose_model": entitlements.for_user(user).choose_model,
        "daily_limit": limit,
        "chats_used_today": used,
        "chats_remaining_today": max(0, limit - used),
        "plan": sub["plan"],
        "trial_limit": sub["trial_limit"],
        "trials_remaining": sub["trials_remaining"],
        "groq_access": access,
    }


async def build_project_context(user: User, project_id: Optional[str]) -> dict[str, Any]:
    if not project_id:
        return {"status": "none", "detail": "No project selected"}
    project = await Project.get(project_id)
    if not project or project.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    score = (
        await ContentScore.find(ContentScore.project_id == project.id)
        .sort(-ContentScore.scored_at)
        .first_or_none()
    )
    score_summary: dict[str, Any] | None = None
    if score:
        recs = score.recommendations or {}
        flat_recs: list[str] = []
        if isinstance(recs, dict):
            for values in recs.values():
                if isinstance(values, list):
                    flat_recs.extend(str(v) for v in values[:3])
        score_summary = {
            "overall_viability": score.overall_viability,
            "trend_alignment": score.trend_alignment,
            "virality_probability": score.virality_probability,
            "audience_fit": score.audience_fit,
            "recommendations": flat_recs[:8],
        }

    return {
        "status": "ok",
        "id": project.id,
        "name": project.name,
        "description": _truncate(project.description or "", 600),
        "target_platform": project.target_platform,
        "target_audience": project.target_audience,
        "hashtags": (project.hashtags or [])[:12],
        "genres": (project.genres or [])[:8],
        "moods": (project.moods or [])[:8],
        "language": project.language,
        "region": project.region,
        "saved_note": (project.agent_notes or "")[:500],
        "latest_score": score_summary,
        "media": await _media_rows(project.id),
    }


async def build_trend_context(*, include_trends: bool) -> list[dict[str, Any]]:
    if not include_trends:
        return []
    signals = await trend_service.get_trends(limit=MAX_TRENDS_IN_CONTEXT)
    return [
        {
            "topic": s.topic,
            "category": s.category,
            "signal_type": s.signal_type,
            "velocity": s.velocity,
            "volume": s.volume,
            "region": s.region,
            "source": s.source,
        }
        for s in signals
    ]


def _map_groq_response(status_code: int, body: str) -> HTTPException:
    text = body.lower()
    if status_code == 429 or "rate limit" in text or "quota" in text:
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Groq free-tier limit hit. Wait a minute and try again.",
        )
    if status_code in {401, 403} or "invalid api key" in text or "invalid_api_key" in text:
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Studio Agents cannot reach Groq. Check GROQ_API_KEY on the API host.",
        )
    if status_code == 404 or "model_not_found" in text or "model_decommissioned" in text:
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The studio model is not available on Groq right now. Try again shortly.",
        )
    logger.error("Groq chat failed status=%s body=%s", status_code, body[:400])
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Groq agent request failed. Try again.",
    )


async def _media_rows(project_id: str) -> list[dict[str, Any]]:
    uploads = await ContentUpload.find(ContentUpload.project_id == project_id).limit(12).to_list()
    return [
        {
            "filename": item.original_filename,
            "kind": item.content_type,
            "bytes": item.file_size_bytes,
        }
        for item in uploads
    ]


async def _owned_project(user: User, project_id: Optional[str]) -> Project | None:
    if not project_id:
        return None
    project = await Project.get(project_id)
    if not project or project.user_id != user.id:
        return None
    return project


async def _execute_tool(user: User, state: dict[str, Any], name: str, arguments: str) -> str:
    try:
        parsed = json.loads(arguments or "{}")
    except json.JSONDecodeError:
        parsed = {}
    if not isinstance(parsed, dict):
        parsed = {}

    if name == "create_project":
        title = str(parsed.get("name") or "").strip()[:200]
        if not title:
            return "A project name is required."
        description = str(parsed.get("description") or "").strip()[:2000] or None
        project = Project(
            user_id=user.id,
            name=title,
            description=description,
            status="draft",
        )
        await project.insert()
        state["project_id"] = project.id
        return json.dumps({"created": True, "project_id": project.id, "name": project.name})

    project = await _owned_project(user, state.get("project_id"))
    if project is None:
        return "No project yet. Call create_project with a name."

    if name == "list_project_media":
        return json.dumps(await _media_rows(project.id))
    if name == "read_project_score":
        return json.dumps(await build_project_context(user, project.id))
    if name == "save_recommendation":
        note = str(parsed.get("note") or "").strip()
        if not note:
            return "No note was provided."
        project.agent_notes = note[:2000]
        project.updated_at = utcnow()
        await project.save()
        return "Saved the recommendation on the project."
    return f"Unknown tool {name}."


def _reply_text(message: dict) -> str:
    content = message.get("content")
    text = ""
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = "\n".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("text")
        )
    if not text.strip():
        reasoning = message.get("reasoning") or message.get("reasoning_content") or ""
        if isinstance(reasoning, str):
            text = reasoning
    return text.strip()


async def transcribe_media(api_key: str, data: bytes, filename: str, kind: str) -> str:
    """Speech track of a video or audio file, via the free Whisper model."""
    limit = int(settings.AGENT_MEDIA_MAX_BYTES or 25 * 1024 * 1024)
    if len(data) > limit:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                "Free transcription covers video and audio up to 25 MB. "
                "Send a still from the movie and its length for a longer file."
            ),
        )
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                GROQ_TRANSCRIBE_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                data={
                    "model": settings.AGENT_TRANSCRIBE_MODEL,
                    "response_format": "json",
                    "temperature": "0",
                },
                files={
                    "file": (
                        whisper_filename(filename, kind),
                        data,
                        "application/octet-stream",
                    )
                },
            )
    except httpx.HTTPError as exc:
        logger.exception("Groq transcription failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not transcribe this media file. Try again in a moment.",
        ) from exc
    if response.status_code >= 400:
        raise _map_groq_response(response.status_code, response.text)
    payload = response.json()
    text = payload.get("text") if isinstance(payload, dict) else ""
    return (text or "").strip()[:6000]


async def _post_chat(api_key: str, payload: dict) -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            return await client.post(
                GROQ_CHAT_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except httpx.HTTPError as exc:
        logger.exception("Groq request failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach Groq. Try again in a moment.",
        ) from exc


def _history_messages(prior: list[dict]) -> list[dict[str, str]]:
    history: list[dict[str, str]] = []
    for item in prior[-8:]:
        role = item.get("role")
        content = item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
            history.append({"role": role, "content": _truncate(content, 700)})
    return history


async def _run_groq_agent(
    *,
    api_key: str,
    model: str,
    user: User,
    state: dict[str, Any],
    user_message: str,
    project_ctx: dict[str, Any],
    trends_ctx: list[dict[str, Any]],
    instruction: str,
    history: list[dict[str, str]] | None = None,
    media_note: str = "",
    image_bytes: bytes | None = None,
    image_mime: str = "image/jpeg",
) -> str:
    preamble_parts = [
        "Context for this turn:",
        f"- project: {project_ctx}",
        f"- trends: {trends_ctx if trends_ctx else '(not included)'}",
    ]
    if media_note:
        preamble_parts.append(f"- media: {media_note}")
    preamble_parts.extend(["", f"User request:\n{user_message}"])
    composed = "\n".join(preamble_parts)
    if image_bytes:
        encoded = base64.b64encode(image_bytes).decode("ascii")
        user_content: str | list[dict[str, Any]] = [
            {"type": "text", "text": composed},
            {
                "type": "image_url",
                "image_url": {"url": f"data:{image_mime};base64,{encoded}"},
            },
        ]
    else:
        user_content = composed

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": instruction},
        *(history or []),
        {"role": "user", "content": user_content},
    ]
    use_tools = True
    for step in range(3):
        payload: dict[str, Any] = {
            "model": model,
            "temperature": 0.7,
            "max_tokens": 1200,
            "reasoning_effort": "low",
            "messages": messages,
        }
        allow_tools = use_tools and step < 2
        if allow_tools:
            payload["tools"] = _AGENT_TOOLS
            payload["tool_choice"] = "auto"
        response = await _post_chat(api_key, payload)
        if response.status_code >= 400 and allow_tools:
            logger.warning("Groq tool call rejected status=%s", response.status_code)
            use_tools = False
            continue
        if response.status_code >= 400:
            raise _map_groq_response(response.status_code, response.text)

        data = response.json()
        choices = data.get("choices") or []
        message = (choices[0] or {}).get("message") if choices else None
        if not isinstance(message, dict):
            break
        tool_calls = message.get("tool_calls") or []
        if not tool_calls or not allow_tools:
            text = _reply_text(message)
            if text:
                return text
            break
        messages.append(
            {
                "role": "assistant",
                "content": message.get("content") or "",
                "tool_calls": tool_calls,
            }
        )
        for call in tool_calls:
            if not isinstance(call, dict):
                continue
            fn = call.get("function") or {}
            result = await _execute_tool(
                user,
                state,
                str(fn.get("name") or ""),
                str(fn.get("arguments") or "{}"),
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or "",
                    "content": result,
                }
            )
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Groq returned an empty reply. Try again.",
    )


def _message_dict(
    role: str,
    content: str,
    model: Optional[str] = None,
    *,
    filename: Optional[str] = None,
    file_id: Optional[str] = None,
) -> dict:
    row = {
        "role": role,
        "content": content,
        "model": model,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if filename:
        row["filename"] = filename
    if file_id:
        row["file_id"] = file_id
    return row


async def prepare_media_turn(
    api_key: str,
    *,
    filename: str,
    mime: str,
    file_bytes: bytes | None,
    still_bytes: bytes | None,
    duration_seconds: float | None,
) -> tuple[str, bytes | None, str, str]:
    """Return a media note, an optional still, its mime, and the model to force.

    Video and audio under 25 MB are transcribed with free Whisper. A still is
    sent to the free vision model. Longer movies keep the still and the length.
    """
    kind = media_kind(filename, mime)
    notes: list[str] = [f"file {filename or 'upload'} ({kind})"]
    if duration_seconds and duration_seconds > 0:
        notes.append(f"length {round(duration_seconds, 1)} seconds")
    image: bytes | None = None
    image_mime = "image/jpeg"
    forced = ""

    if kind == "image" and file_bytes:
        image = file_bytes
        image_mime = mime if (mime or "").startswith("image/") else "image/jpeg"
    elif still_bytes:
        image = still_bytes

    if kind in {"video", "audio"} and file_bytes:
        try:
            transcript = await transcribe_media(api_key, file_bytes, filename or "clip", kind)
            notes.append(f"speech transcript: {transcript or '(no speech detected)'}")
        except HTTPException as exc:
            if exc.status_code == status.HTTP_413_REQUEST_ENTITY_TOO_LARGE:
                notes.append(str(exc.detail))
            else:
                notes.append("Speech transcription was unavailable for this file.")
                logger.warning("Transcription skipped: %s", exc.detail)
    elif kind in {"video", "audio"}:
        notes.append(
            "The whole file was over 25 MB, so only a still and the length were sent."
        )
    elif kind == "document":
        notes.append("Document name only. Paste the script if you want a line-by-line edit.")

    if image:
        vision = settings.AGENT_VISION_MODEL
        if vision in set(settings.agent_free_model_ids()):
            forced = vision
    return "; ".join(notes), image, image_mime, forced


async def _open_thread(user: User, thread_id: Optional[str]) -> AgentThread | None:
    tid = thread_id or user.agent_thread_id
    if not tid:
        return None
    thread = await AgentThread.get(tid)
    if not thread or thread.user_id != user.id:
        if thread_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
        return None
    return thread


async def current_thread_payload(user: User) -> dict[str, Any]:
    thread = await _open_thread(user, None)
    if not thread:
        return {"thread_id": None, "project_id": None, "messages": []}
    return {
        "thread_id": thread.id,
        "project_id": thread.project_id,
        "messages": thread.messages or [],
    }


async def clear_current_thread(user: User) -> None:
    user.agent_thread_id = None
    user.updated_at = utcnow()
    await user.save()


async def read_agent_file(user: User, file_id: str) -> tuple[bytes, str, str]:
    from apps.api.services.file_store import read_upload

    threads = (
        await AgentThread.find(AgentThread.user_id == user.id)
        .sort(-AgentThread.updated_at)
        .limit(20)
        .to_list()
    )
    for thread in threads:
        for item in thread.files or []:
            if item.get("id") != file_id:
                continue
            data, mime = await read_upload(SimpleNamespace(**item))
            name = item.get("original_filename") or "upload"
            return data, mime, name
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")


async def _remember_file(
    user: User,
    thread: AgentThread,
    project_id: Optional[str],
    attachment: tuple[str, str, bytes],
) -> tuple[str, str] | None:
    from apps.api.services.file_store import save_upload

    filename, mime, data = attachment
    if not data:
        return None
    file_id = new_uuid()
    kind = media_kind(filename, mime)
    content_type = {"video": "video", "audio": "audio", "image": "thumbnail"}.get(kind, "text")
    record = {
        "id": file_id,
        "s3_key": f"agents/{user.id}/{thread.id}/{file_id}/{filename}",
        "original_filename": filename,
        "mime_type": mime or "application/octet-stream",
        "file_size_bytes": len(data),
        "stored": False,
        "storage_backend": None,
        "gridfs_id": None,
    }
    bag = SimpleNamespace(**record)
    try:
        await save_upload(bag, data, record["mime_type"])
    except HTTPException:
        logger.warning("Could not keep the uploaded file %s", filename)
        return None
    record.update(
        {
            "stored": True,
            "storage_backend": bag.storage_backend,
            "gridfs_id": bag.gridfs_id,
            "file_size_bytes": bag.file_size_bytes,
            "mime_type": bag.mime_type,
        }
    )
    thread.files = [*(thread.files or []), record]
    if project_id:
        upload = ContentUpload(
            id=file_id,
            project_id=project_id,
            content_type=content_type,
            s3_key=bag.s3_key,
            original_filename=filename,
            mime_type=bag.mime_type,
            file_size_bytes=bag.file_size_bytes,
            processing_status="completed",
            stored=True,
            storage_backend=bag.storage_backend,
            gridfs_id=bag.gridfs_id,
        )
        await upload.insert()
    return file_id, filename


async def chat(
    *,
    user: User,
    message: str,
    model: Optional[str] = None,
    project_id: Optional[str] = None,
    include_trends: bool = True,
    thread_id: Optional[str] = None,
    media_note: str = "",
    image_bytes: bytes | None = None,
    image_mime: str = "image/jpeg",
    force_model: str = "",
    attachment: Optional[tuple[str, str, bytes]] = None,
) -> dict[str, Any]:
    text = message.strip()
    filename = attachment[0] if attachment else ""
    from apps.api.ai import entitlements, usage

    access = subscription_service.require_groq_access(user, project_id=project_id)
    conversational = entitlements.require_chat_model(user, model).id
    media_refusal = wants_generated_media(text, filename)
    api_key = settings.resolve_agent_api_key()
    chosen_model = "studio"

    thread = await _open_thread(user, thread_id)
    state: dict[str, Any] = {
        "project_id": project_id or (thread.project_id if thread else None),
    }

    if media_refusal:
        reply = MEDIA_FILE_REPLY
    else:
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Studio Agents is not configured. Set GROQ_API_KEY on the API "
                    "(free key from https://console.groq.com/keys)."
                ),
            )
        reserved = False
        if access == "trial":
            reserved = await subscription_service.reserve_trial_prompt(user)
        try:
            if access in subscription_service.GROQ_PLANS:
                await ensure_daily_quota(user, limit=_daily_limit_for(access))
            chosen_model = conversational
            if force_model and force_model in set(settings.agent_free_model_ids()):
                chosen_model = force_model
            project_ctx = await build_project_context(user, state["project_id"])
            trends_ctx = await build_trend_context(include_trends=include_trends)
            instruction = PLATINUM_INSTRUCTION if access == "platinum" else CREATOR_COACH_INSTRUCTION
            reply = await _run_groq_agent(
                api_key=api_key,
                model=chosen_model,
                user=user,
                state=state,
                user_message=text,
                project_ctx=project_ctx,
                trends_ctx=trends_ctx,
                instruction=instruction,
                history=_history_messages(list(thread.messages or []) if thread else []),
                media_note=media_note,
                image_bytes=image_bytes,
                image_mime=image_mime,
            )
            await bump_daily_quota(user)
            await usage.record(
                user.id, "multimodal_analysis" if image_bytes else "conversation", stage="AI help chat",
                requested_model=model or conversational, resolved_model=chosen_model, provider="groq", actual_model=chosen_model,
                fallback_reason="An image was attached, so the vision model read it." if chosen_model != conversational else "",
            )
        except Exception:
            if reserved:
                await subscription_service.release_trial_prompt(user)
            raise

    project_id = state.get("project_id")
    if thread is None:
        thread = AgentThread(user_id=user.id, project_id=project_id, messages=[], files=[])
        await thread.insert()

    kept = None
    if attachment:
        kept = await _remember_file(user, thread, project_id, attachment)

    messages = list(thread.messages or [])
    messages.append(
        _message_dict(
            "user",
            text,
            filename=kept[1] if kept else None,
            file_id=kept[0] if kept else None,
        )
    )
    messages.append(_message_dict("assistant", reply, chosen_model))
    thread.messages = messages[-MAX_THREAD_MESSAGES:]
    thread.project_id = project_id or thread.project_id
    thread.updated_at = utcnow()
    await thread.save()

    user.agent_thread_id = thread.id
    user.updated_at = utcnow()
    await subscription_service.refresh_trial_fields(user)
    await user.save()

    if project_id and reply.strip() and not media_refusal:
        project = await Project.get(project_id)
        if project and project.user_id == user.id:
            project.latest_edit = reply.strip()[:12000]
            project.updated_at = utcnow()
            await project.save()

    return {
        "thread_id": thread.id,
        "model": chosen_model,
        "reply": reply,
        "messages": thread.messages,
        "project_id": thread.project_id,
        "chats_remaining_today": status_payload(user)["chats_remaining_today"],
    }
