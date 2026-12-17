"""Studio Agents — shared free Groq API (OpenAI-compatible chat).

Users do not bring their own keys. The API host sets GROQ_API_KEY.
Each Swappy account has a soft daily chat cap so one user cannot drain the quota.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from fastapi import HTTPException, status

from apps.api.core.config import settings
from apps.api.models.database import (
    AgentThread,
    ContentScore,
    Project,
    User,
    utcnow,
)
from apps.api.services import subscription_service, trend_service

logger = logging.getLogger(__name__)

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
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
        "best_for": "Alternate voice for rewrites and angles",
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

PLATINUM_INSTRUCTION = """You are Swappy Studio's Platinum recommendation agent.

The creator already has an in-house score. Your job is a personalised recommendation
on the project in context: what to change, why it should move, and the next post.

Rules:
- Use the project score, audience, and trend context. Do not invent metrics.
- Lead with the recommendation, then one concrete rewrite or angle.
- Keep it shorter than a full content series unless the user asks.
- Never ask the user for API keys.
"""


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


def _daily_limit_for(access: str) -> int:
    if access == "platinum":
        return 20
    if access == "house":
        return 80
    return max(1, int(settings.AGENT_DAILY_CHAT_LIMIT or 40))


def status_payload(user: User) -> dict[str, Any]:
    today = _utc_day()
    used = int(user.agent_chats_today or 0) if user.agent_chats_day == today else 0
    access = subscription_service.groq_access(user)
    limit = _daily_limit_for(access)
    sub = subscription_service.status_for(user)
    return {
        "configured": platform_key_configured(),
        "preferred_model": settings.AGENT_DEFAULT_MODEL,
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


async def _run_groq_agent(
    *,
    api_key: str,
    model: str,
    user_message: str,
    project_ctx: dict[str, Any],
    trends_ctx: list[dict[str, Any]],
    instruction: str,
) -> str:
    preamble_parts = [
        "Context for this turn:",
        f"- project: {project_ctx}",
        f"- trends: {trends_ctx if trends_ctx else '(not included)'}",
        "",
        f"User request:\n{user_message}",
    ]
    composed = "\n".join(preamble_parts)
    payload = {
        "model": model,
        "temperature": 0.7,
        "max_tokens": 1200,
        "reasoning_effort": "low",
        "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": composed},
        ],
    }
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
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

    if response.status_code >= 400:
        raise _map_groq_response(response.status_code, response.text)

    data = response.json()
    choices = data.get("choices") or []
    message = (choices[0] or {}).get("message") if choices else None
    text = ""
    if isinstance(message, dict):
        content = message.get("content")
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
    text = text.strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Groq returned an empty reply. Try again.",
        )
    return text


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
    _ = model  # Accounts no longer pick a model. Groq stays on the studio default.
    api_key = settings.resolve_agent_api_key()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Studio Agents is not configured. Set GROQ_API_KEY on the API "
                "(free key from https://console.groq.com/keys)."
            ),
        )

    access = subscription_service.require_groq_access(user, project_id=project_id)
    if access in subscription_service.GROQ_PLANS:
        await ensure_daily_quota(user, limit=_daily_limit_for(access))
    chosen_model = resolve_model(None, None)
    project_ctx = await build_project_context(user, project_id)
    trends_ctx = await build_trend_context(include_trends=include_trends)
    instruction = PLATINUM_INSTRUCTION if access == "platinum" else CREATOR_COACH_INSTRUCTION

    reply = await _run_groq_agent(
        api_key=api_key,
        model=chosen_model,
        user_message=message.strip(),
        project_ctx=project_ctx,
        trends_ctx=trends_ctx,
        instruction=instruction,
    )

    if access == "trial":
        user.agent_trial_uses = int(user.agent_trial_uses or 0) + 1
    await bump_daily_quota(user)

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
