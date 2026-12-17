"""Studio subscriptions.

The first two AI recommendations or edits are free.
After that the account needs a weekly plan:

- silver: in-house model for trends and the rest of the score, with those 2 free AI uses included
- platinum, radiant, studio, house: Qwen reads trends and every other score
- platinum: personalised AI recommendations on a selected project
- radiant: agents that recommend, edit, and help scale
- studio: business, from the local equivalent of $79/week
- house: business plus, up to the local equivalent of $159/week
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status

from apps.api.models.database import User, utcnow

TRIAL_LIMIT = 2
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


def trials_remaining(user: User) -> int:
    used = int(getattr(user, "agent_trial_uses", 0) or 0)
    return max(0, TRIAL_LIMIT - used)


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
    used = int(getattr(user, "agent_trial_uses", 0) or 0)
    return {
        "plan": plan,
        "country": country,
        "trial_limit": TRIAL_LIMIT,
        "trial_uses": used,
        "trials_remaining": trials_remaining(user),
        "groq_access": groq_access(user),
    }


def require_groq_access(user: User, *, project_id: str | None) -> str:
    access = groq_access(user)
    if access == "locked":
        plan = normalize_plan(user)
        if plan == "silver":
            detail = (
                "Your 2 free AI recommendations and edits are complete. "
                "Silver keeps the in-house scorer with you. Choose Platinum, "
                "Radiant, or a Business plan to keep creating."
            )
        else:
            detail = (
                "Your 2 free AI recommendations and edits are complete. "
                "Choose an Individual or Business plan on Subscriptions to continue."
            )
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=detail)
    if access == "platinum" and not project_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Platinum recommendations run on a project. Select a project, "
                "or choose Radiant to create without one."
            ),
        )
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
