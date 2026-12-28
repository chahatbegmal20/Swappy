"""Studio subscriptions.

Each free or Silver account gets 2 AI prompts a month.
After that the account can wait until next month, or choose a weekly plan:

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


def trial_month() -> str:
    return utcnow().strftime("%Y-%m")


def trial_uses(user: User) -> int:
    """Uses count only inside the current UTC month."""
    if (getattr(user, "agent_trial_month", None) or "") != trial_month():
        return 0
    return int(getattr(user, "agent_trial_uses", 0) or 0)


def trials_remaining(user: User) -> int:
    return max(0, TRIAL_LIMIT - trial_uses(user))


def consume_trial_prompt(user: User) -> None:
    """Spend one free prompt. Paid Groq plans are not counted here."""
    if groq_access(user) != "trial":
        return
    month = trial_month()
    if (getattr(user, "agent_trial_month", None) or "") != month:
        user.agent_trial_uses = 0
        user.agent_trial_month = month
    user.agent_trial_uses = int(user.agent_trial_uses or 0) + 1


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
        "trial_month": trial_month(),
        "groq_access": groq_access(user),
    }


def require_groq_access(user: User, *, project_id: str | None) -> str:
    access = groq_access(user)
    if access == "locked":
        plan = normalize_plan(user)
        if plan == "silver":
            detail = (
                "You've used your 2 free prompts for this month. "
                "Silver keeps the in-house scorer with you. Choose Radiant, "
                "the highest Individual plan, or Business Plus, the highest "
                "Business plan, to keep creating. Or wait until next month."
            )
        else:
            detail = (
                "You've used your 2 free prompts for this month. "
                "Choose Radiant, the highest Individual plan, or Business Plus, "
                "the highest Business plan, to keep creating. Or wait until next month."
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
