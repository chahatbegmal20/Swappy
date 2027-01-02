"""The one place that says what each subscription tier may use."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from datetime import timedelta

from fastapi import HTTPException

from apps.api.ai import registry
from apps.api.core.config import settings
from apps.api.models.database import User, utcnow
from apps.api.services import subscription_service
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioJob

Depth = Literal["basic", "standard", "premium", "business"]


@dataclass(frozen=True)
class Entitlement:
    tier: str
    label: str
    premium: bool
    choose_model: bool
    analysis: Depth
    daily_ai_calls: int
    daily_analyses: int
    frames: int
    full_video_seconds: int
    generation_modes: tuple[str, ...]
    agent_tools: Literal["basic", "full"]
    voiceover: bool
    weekly_videos: int | None = None


_ALL_MODES = ("economy", "professional", "cinematic")


def _table() -> dict[str, Entitlement]:
    base = max(1, int(settings.AGENT_DAILY_CHAT_LIMIT or 40))
    # Daily AI calls keep the limits the agent service already applied.
    return {
        "free": Entitlement("free", "Free", False, False, "basic", base, 3, 0, 0, _ALL_MODES, "basic", False),
        "silver": Entitlement("silver", "Silver", False, False, "standard", base, 8, 0, 0, _ALL_MODES, "basic", False),
        "platinum": Entitlement("platinum", "Platinum", True, True, "premium", 20, 6, 8, 45, _ALL_MODES, "full", True, 20),
        "radiant": Entitlement("radiant", "Radiant", True, True, "premium", base, 10, 12, 60, _ALL_MODES, "full", True, 40),
        "studio": Entitlement("studio", "Business", True, True, "business", base, 10, 12, 60, _ALL_MODES, "full", True),
        "house": Entitlement("house", "Business Plus", True, True, "business", 80, 16, 14, 75, _ALL_MODES, "full", True),
    }


def for_tier(tier: str) -> Entitlement:
    table = _table()
    return table.get(tier, table["free"])


def for_user(user: User) -> Entitlement:
    return for_tier(subscription_service.normalize_plan(user))


def default_chat_model(ent: Entitlement) -> str:
    if ent.premium:
        return studio_settings.STUDIO_PREMIUM_DEFAULT_MODEL
    return studio_settings.STUDIO_SILVER_MODEL if ent.tier == "silver" else studio_settings.STUDIO_FREE_MODEL


def chat_models(ent: Entitlement) -> list[registry.ModelSpec]:
    """Conversational models this tier may run."""
    known = registry.models()
    if not ent.choose_model:
        spec = known.get(default_chat_model(ent)) or known["openai/gpt-oss-20b"]
        return [spec]
    return [
        known[i] for i in settings.agent_free_model_ids()
        if i in known and ent.tier in known[i].tiers and "conversation" in known[i].capabilities
    ]


def require_chat_model(user: User, requested: str | None) -> registry.ModelSpec:
    """Resolve the conversational model, refusing any choice the tier doesn't include."""
    ent = for_user(user)
    allowed = {m.id: m for m in chat_models(ent)}
    default = default_chat_model(ent)
    if default not in allowed:
        default = next(iter(allowed), "openai/gpt-oss-20b")
    if requested and requested not in allowed:
        if not ent.choose_model:
            raise HTTPException(status_code=403, detail="Choosing an AI model needs Platinum or above.")
        raise HTTPException(status_code=400, detail=f"The model '{requested}' isn't available on your plan.")
    if requested:
        return allowed[requested]
    preferred = getattr(user, "preferred_agent_model", None)
    if ent.choose_model and preferred in allowed:
        return allowed[preferred]
    return allowed.get(default) or registry.models()["openai/gpt-oss-20b"]


async def require_video_quota(user: User) -> None:
    """Platinum allows 20 videos a week and Radiant 40, counting updates."""
    limit = for_user(user).weekly_videos
    if not limit:
        return
    since = utcnow() - timedelta(days=7)
    used = await StudioJob.find(
        StudioJob.user_id == user.id,
        StudioJob.kind == "generate",
        StudioJob.created_at >= since,
        {"state": {"$in": ["queued", "running", "succeeded"]}},
        {"params.counts_as_video": True},
    ).count()
    if used >= limit:
        raise HTTPException(
            status_code=402,
            detail=f"Your plan includes {limit} videos a week, including updates. Try again after the weekly limit resets.",
        )


def require_premium(user: User, what: str) -> Entitlement:
    ent = for_user(user)
    if not ent.premium:
        raise HTTPException(status_code=403, detail=f"{what} needs Platinum or above.")
    return ent
