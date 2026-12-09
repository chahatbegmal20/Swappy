"""Studio Agents — Google ADK + shared free Gemini Developer API key.

Users do not bring their own keys. The API host sets GOOGLE_API_KEY (AI Studio
free tier). Each Swappy account has a soft daily chat cap so one user cannot
drain the whole free quota.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException, status

from apps.api.core.config import settings
from apps.api.models.database import (
    AgentThread,
    ContentScore,
    Project,
    User,
    utcnow,
)
from apps.api.services import trend_service

logger = logging.getLogger(__name__)

_agent_env_lock = asyncio.Lock()

MAX_THREAD_MESSAGES = 20
MAX_TRENDS_IN_CONTEXT = 8

_MODEL_META: dict[str, dict[str, str]] = {
    "gemini-flash-lite-latest": {
        "label": "Flash Lite (latest)",
        "best_for": "Fast drafts, hooks, and high-volume free-tier use",
    },
    "gemini-flash-latest": {
        "label": "Flash (latest)",
        "best_for": "Balanced content ideas and recommendations",
    },
    "gemini-3.5-flash-lite": {
        "label": "3.5 Flash Lite",
        "best_for": "Lightweight captions and quick rewrites",
    },
    "gemini-3.5-flash": {
        "label": "3.5 Flash",
        "best_for": "Richer scripts and trend-aware angles",
    },
}

CREATOR_COACH_INSTRUCTION = """You are Swappy Studio's creative agent — a practical coach for
short-form and social creators.

Help with: hooks, captions, scripts, hashtag angles, publish timing ideas, and
rewrites that fit the creator's project + live trend context.

Rules:
- Prefer concrete, usable copy over theory.
- When tools are available, call them before inventing project or trend facts.
- Keep replies concise unless the user asks for long-form.
- Never ask the user for API keys.
"""


def list_free_models() -> list[dict[str, str]]:
    models: list[dict[str, str]] = []
    for model_id in settings.agent_free_model_ids():
        meta = _MODEL_META.get(
            model_id,
            {"label": model_id, "best_for": "Free-tier Gemini Flash family"},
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
    return bool(settings.resolve_gemini_api_key())


async def ensure_daily_quota(user: User) -> tuple[int, int]:
    """Return (used_today, limit). Raises 429 if the soft daily cap is hit."""
    limit = max(1, int(settings.AGENT_DAILY_CHAT_LIMIT or 40))
    today = _utc_day()
    if user.agent_chats_day != today:
        user.agent_chats_day = today
        user.agent_chats_today = 0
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
    await user.save()


def status_payload(user: User) -> dict[str, Any]:
    today = _utc_day()
    used = int(user.agent_chats_today or 0) if user.agent_chats_day == today else 0
    limit = max(1, int(settings.AGENT_DAILY_CHAT_LIMIT or 40))
    return {
        "configured": platform_key_configured(),
        "preferred_model": user.preferred_agent_model or settings.AGENT_DEFAULT_MODEL,
        "daily_limit": limit,
        "chats_used_today": used,
        "chats_remaining_today": max(0, limit - used),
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
        "latest_score": score_summary,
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


def _map_gemini_error(exc: Exception) -> HTTPException:
    text = str(exc).lower()
    raw = str(exc)
    if any(token in text for token in ("429", "resource_exhausted", "rate limit", "quota")):
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Gemini free-tier rate limit hit on Swappy's shared AI Studio project. "
                "Wait a minute, switch to Flash Lite, or try again later."
            ),
        )
    if any(token in text for token in ("api key", "permission", "unauthenticated", "401", "403")):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Studio Agents cannot reach Gemini — check GOOGLE_API_KEY on the API host."
            ),
        )
    logger.exception("Agent run failed: %s", raw)
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Gemini agent request failed. Try again, or switch models.",
    )


async def _run_adk_agent(
    *,
    api_key: str,
    model: str,
    user_message: str,
    project_ctx: dict[str, Any],
    trends_ctx: list[dict[str, Any]],
) -> str:
    try:
        from google.adk.agents import LlmAgent
        from google.adk.runners import InMemoryRunner
        from google.genai import types
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Agent dependencies are not installed on this API host. "
                "Install google-adk and google-genai (see requirements-api.txt)."
            ),
        ) from exc

    def get_project_summary() -> dict:
        """Return the active Swappy project metadata and latest score summary."""
        return project_ctx

    def get_trend_radar() -> dict:
        """Return recent Swappy trend signals for content recommendations."""
        return {"trends": trends_ctx, "count": len(trends_ctx)}

    agent = LlmAgent(
        model=model,
        name="swappy_creator_coach",
        description="Helps Swappy creators write and refine content with project + trend context.",
        instruction=CREATOR_COACH_INSTRUCTION,
        tools=[get_project_summary, get_trend_radar],
    )

    app_name = "swappy_studio_agents"
    runner_user = "swappy_user"
    runner = InMemoryRunner(agent=agent, app_name=app_name)
    session = await runner.session_service.create_session(
        app_name=app_name,
        user_id=runner_user,
    )

    preamble_parts = [
        "Context for this turn (also available via tools):",
        f"- project: {project_ctx}",
    ]
    if trends_ctx:
        preamble_parts.append(f"- trends: {trends_ctx}")
    else:
        preamble_parts.append("- trends: (not included)")
    preamble_parts.append("")
    preamble_parts.append(f"User request:\n{user_message}")
    composed = "\n".join(preamble_parts)
    content = types.Content(role="user", parts=[types.Part.from_text(text=composed)])

    async with _agent_env_lock:
        previous_key = os.environ.get("GOOGLE_API_KEY")
        previous_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI")
        previous_enterprise = os.environ.get("GOOGLE_GENAI_USE_ENTERPRISE")
        os.environ["GOOGLE_API_KEY"] = api_key
        os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "FALSE"
        os.environ["GOOGLE_GENAI_USE_ENTERPRISE"] = "FALSE"
        try:
            final_text = ""
            async for event in runner.run_async(
                user_id=runner_user,
                session_id=session.id,
                new_message=content,
            ):
                if getattr(event, "is_final_response", None) and event.is_final_response():
                    if event.content and event.content.parts:
                        chunks = [
                            getattr(part, "text", None)
                            for part in event.content.parts
                            if getattr(part, "text", None)
                        ]
                        if chunks:
                            final_text = "\n".join(chunks)
                    break
                if event.content and event.content.parts:
                    chunks = [
                        getattr(part, "text", None)
                        for part in event.content.parts
                        if getattr(part, "text", None)
                    ]
                    if chunks:
                        final_text = "\n".join(chunks)
            if not final_text.strip():
                raise RuntimeError("Agent returned an empty response")
            return final_text.strip()
        except HTTPException:
            raise
        except Exception as exc:
            raise _map_gemini_error(exc) from exc
        finally:
            if previous_key is None:
                os.environ.pop("GOOGLE_API_KEY", None)
            else:
                os.environ["GOOGLE_API_KEY"] = previous_key
            if previous_vertex is None:
                os.environ.pop("GOOGLE_GENAI_USE_VERTEXAI", None)
            else:
                os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = previous_vertex
            if previous_enterprise is None:
                os.environ.pop("GOOGLE_GENAI_USE_ENTERPRISE", None)
            else:
                os.environ["GOOGLE_GENAI_USE_ENTERPRISE"] = previous_enterprise


def _message_dict(role: str, content: str, model: Optional[str] = None) -> dict:
    return {
        "role": role,
        "content": content,
        "model": model,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


async def chat(
    *,
    user: User,
    message: str,
    model: Optional[str] = None,
    project_id: Optional[str] = None,
    include_trends: bool = True,
    thread_id: Optional[str] = None,
) -> dict[str, Any]:
    api_key = settings.resolve_gemini_api_key()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Studio Agents is not configured. Set GOOGLE_API_KEY on the API "
                "(free key from https://aistudio.google.com/apikey)."
            ),
        )

    await ensure_daily_quota(user)
    chosen_model = resolve_model(model, user.preferred_agent_model)
    project_ctx = await build_project_context(user, project_id)
    trends_ctx = await build_trend_context(include_trends=include_trends)

    reply = await _run_adk_agent(
        api_key=api_key,
        model=chosen_model,
        user_message=message.strip(),
        project_ctx=project_ctx,
        trends_ctx=trends_ctx,
    )

    await bump_daily_quota(user)

    if model and model in set(settings.agent_free_model_ids()):
        if user.preferred_agent_model != chosen_model:
            user.preferred_agent_model = chosen_model
            await user.save()

    thread: AgentThread | None = None
    if thread_id:
        thread = await AgentThread.get(thread_id)
        if not thread or thread.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    else:
        thread = AgentThread(user_id=user.id, project_id=project_id, messages=[])
        await thread.insert()

    messages = list(thread.messages or [])
    messages.append(_message_dict("user", message.strip()))
    messages.append(_message_dict("assistant", reply, chosen_model))
    thread.messages = messages[-MAX_THREAD_MESSAGES:]
    thread.project_id = project_id or thread.project_id
    thread.updated_at = utcnow()
    await thread.save()

    return {
        "thread_id": thread.id,
        "model": chosen_model,
        "reply": reply,
        "messages": thread.messages,
        "chats_remaining_today": status_payload(user)["chats_remaining_today"],
    }
