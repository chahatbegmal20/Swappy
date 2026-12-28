"""Studio subscriptions.

Each free or Silver account gets 2 AI prompts at signup.
Those 2 prompts refresh every 28 days. After they are used, the account can
wait for that refresh, or choose a weekly plan:

- silver: in-house model for trends and the rest of the score, with those 2 free AI uses included
- platinum, radiant, studio, house: Qwen reads trends and every other score
- platinum: personalised AI recommendations on a selected project
- radiant: agents that recommend, edit, and help scale
- studio: business, from the local equivalent of $79/week
- house: business plus, up to the local equivalent of $159/week
"""
from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status

from apps.api.models.database import User, utcnow

TRIAL_LIMIT = 2
TRIAL_DAYS = 28
trial_reserved: ContextVar[bool] = ContextVar("trial_reserved", default=False)
PLANS = ("silver", "platinum", "radiant", "studio", "house")
GROQ_PLANS = {"platinum", "radiant", "studio", "house"}
COUNTRY_CODES = {
    "US",
    "ID",
    "PK",
    "BR",
    "BD",
    "IN",
    "TH",
    "VN",
    "NG",
    "PH",
    "NP",
    "SA",
    "IQ",
    "ET",
    "MY",
}
TIER_LABEL = {
    "free": "free",
    "silver": "Silver",
    "platinum": "Platinum",
    "radiant": "Radiant",
    "studio": "Business",
    "house": "Business Plus",
}


def normalize_plan(user: User) -> str:
    plan = (getattr(user, "subscription_plan", None) or "free").strip().lower()
    if plan not in {"free", *PLANS}:
        return "free"
    return plan


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def trial_started_at(user: User) -> datetime:
    started = _aware(getattr(user, "agent_trial_started_at", None))
    if started is not None:
        return started
    created = _aware(getattr(user, "created_at", None))
    return created or utcnow()


def trial_refresh_due(user: User) -> bool:
    return utcnow() >= trial_started_at(user) + timedelta(days=TRIAL_DAYS)


def trial_uses(user: User) -> int:
    """Uses count only inside the current 28-day window."""
    if trial_refresh_due(user):
        return 0
    return int(getattr(user, "agent_trial_uses", 0) or 0)


def trials_remaining(user: User) -> int:
    return max(0, TRIAL_LIMIT - trial_uses(user))


def refresh_trial_if_due(user: User) -> None:
    """Start the 28-day window at signup, and restore 2 prompts when it ends."""
    started = _aware(getattr(user, "agent_trial_started_at", None))
    if started is None:
        created = _aware(getattr(user, "created_at", None)) or utcnow()
        if utcnow() >= created + timedelta(days=TRIAL_DAYS):
            user.agent_trial_uses = 0
            user.agent_trial_started_at = utcnow()
        else:
            user.agent_trial_started_at = created
        return
    if trial_refresh_due(user):
        user.agent_trial_uses = 0
        user.agent_trial_started_at = utcnow()


def consume_trial_prompt(user: User) -> None:
    """Spend one free prompt. Paid Groq plans are not counted here."""
    if groq_access(user) != "trial":
        return
    refresh_trial_if_due(user)
    user.agent_trial_uses = int(user.agent_trial_uses or 0) + 1


def _trial_fields(row: dict[str, Any]) -> tuple[str, int, datetime | None, datetime | None]:
    plan = (row.get("subscription_plan") or "free").strip().lower()
    if plan not in {"free", *PLANS}:
        plan = "free"
    uses = int(row.get("agent_trial_uses") or 0)
    started = _aware(row.get("agent_trial_started_at"))
    created = _aware(row.get("created_at"))
    return plan, uses, started, created


def _window_start(started: datetime | None, created: datetime | None) -> datetime:
    return started or created or utcnow()


async def refresh_trial_fields(user: User) -> None:
    """Copy the stored trial count back onto this request before a full user save."""
    row = await User.get_pymongo_collection().find_one({"_id": user.id})
    if not row:
        return
    user.agent_trial_uses = int(row.get("agent_trial_uses") or 0)
    user.agent_trial_started_at = row.get("agent_trial_started_at")


async def reserve_trial_prompt(user: User) -> bool:
    """Hold one free prompt before model work. Paid plans are not counted.

    Returns True when a free prompt was held. Raises 402 when none remain.
    """
    if normalize_plan(user) in GROQ_PLANS:
        return False
    users = User.get_pymongo_collection()
    for _ in range(8):
        row = await users.find_one({"_id": user.id})
        if row is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found.")
        plan, uses, started, created = _trial_fields(row)
        if plan in GROQ_PLANS:
            return False
        now = utcnow()
        expired = now >= _window_start(started, created) + timedelta(days=TRIAL_DAYS)
        if not expired and uses >= TRIAL_LIMIT:
            user.agent_trial_uses = uses
            user.agent_trial_started_at = started
            require_groq_access(user, project_id=None)
        new_uses = 1 if expired else uses + 1
        if expired:
            new_started = now
        elif started is not None:
            new_started = started
        else:
            new_started = created or now
        match: dict[str, Any] = {"_id": user.id, "agent_trial_uses": row.get("agent_trial_uses", 0)}
        if "agent_trial_started_at" in row:
            match["agent_trial_started_at"] = row.get("agent_trial_started_at")
        else:
            match["$or"] = [{"agent_trial_started_at": None}, {"agent_trial_started_at": {"$exists": False}}]
        updated = await users.find_one_and_update(
            match,
            {"$set": {"agent_trial_uses": new_uses, "agent_trial_started_at": new_started, "updated_at": now}},
        )
        if updated is not None:
            user.agent_trial_uses = new_uses
            user.agent_trial_started_at = new_started
            trial_reserved.set(True)
            return True
    require_groq_access(user, project_id=None)
    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The free prompt count could not be reserved. Try again.")


async def release_trial_prompt(user: User) -> None:
    """Return a prompt that was reserved for work that did not finish."""
    users = User.get_pymongo_collection()
    for _ in range(8):
        row = await users.find_one({"_id": user.id})
        if row is None:
            return
        uses = int(row.get("agent_trial_uses") or 0)
        if uses <= 0:
            user.agent_trial_uses = 0
            return
        updated = await users.find_one_and_update(
            {"_id": user.id, "agent_trial_uses": uses},
            {"$set": {"agent_trial_uses": uses - 1, "updated_at": utcnow()}},
        )
        if updated is not None:
            user.agent_trial_uses = uses - 1
            return


def uses_qwen_analysis(user: User) -> bool:
    """Platinum, Radiant, and both business plans. Silver stays in-house."""
    return normalize_plan(user) in GROQ_PLANS


def groq_access(user: User) -> str:
    """trial, platinum, radiant, or locked."""
    plan = normalize_plan(user)
    if plan in GROQ_PLANS:
        return plan
    if trials_remaining(user) > 0:
        return "trial"
    return "locked"


def status_for(user: User) -> dict[str, Any]:
    plan = normalize_plan(user)
    country = (getattr(user, "subscription_country", None) or "US").upper()
    if country not in COUNTRY_CODES:
        country = "US"
    used = trial_uses(user)
    return {
        "plan": plan,
        "country": country,
        "trial_limit": TRIAL_LIMIT,
        "trial_uses": used,
        "trials_remaining": trials_remaining(user),
        "trial_days": TRIAL_DAYS,
        "groq_access": groq_access(user),
    }


def require_groq_access(user: User, *, project_id: str | None) -> str:
    access = groq_access(user)
    if access == "locked":
        plan = normalize_plan(user)
        if plan == "silver":
            detail = (
                "You've used your 2 free prompts for this 28-day period. "
                "Silver keeps the in-house scorer with you. Choose Radiant, "
                "the highest Individual plan, or Business Plus, the highest "
                "Business plan, to keep creating. Or wait until the 2 prompts refresh."
            )
        else:
            detail = (
                "You've used your 2 free prompts for this 28-day period. "
                "Choose Radiant, the highest Individual plan, or Business Plus, "
                "the highest Business plan, to keep creating. Or wait until the 2 prompts refresh."
            )
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=detail)
    _ = project_id
    return access


async def set_plan(user: User, *, plan: str, country: str) -> dict[str, Any]:
    chosen = (plan or "").strip().lower()
    if chosen not in PLANS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Plan must be silver, platinum, radiant, studio, or house.",
        )
    code = (country or "").strip().upper()
    if code not in COUNTRY_CODES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Choose one of the 15 supported countries.",
        )
    user.subscription_plan = chosen
    user.subscription_country = code
    user.tier = TIER_LABEL[chosen]
    user.updated_at = utcnow()
    await user.save()
    return status_for(user)
