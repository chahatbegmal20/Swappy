"""Spending limits. Money is reserved before a provider is called and settled after.

A paid request needs all of these: the server switch, room under the monthly and
per-user caps, and an amount the project owner approved after seeing the quote.
"""
from __future__ import annotations

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from apps.api.models.database import utcnow
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioProject, StudioSpend


class BudgetError(Exception):
    pass


def _periods(user_id: str) -> list[tuple[str, float, str]]:
    now = utcnow()
    return [
        (f"month:{now:%Y-%m}", studio_settings.STUDIO_MONTHLY_CAP_USD, "Swappy's monthly generation limit has been reached."),
        (f"day:{now:%Y-%m-%d}:{user_id}", studio_settings.STUDIO_USER_DAILY_CAP_USD, "You've reached today's generation limit."),
    ]


async def _add(period: str, amount: float, cap: float | None) -> bool:
    """Add to a running total if the result stays within the cap. Atomic."""
    spend = StudioSpend.get_pymongo_collection()
    try:
        await spend.insert_one({"_id": period, "committed_usd": 0.0})
    except DuplicateKeyError:
        pass
    query: dict = {"_id": period}
    if cap is not None:
        query["committed_usd"] = {"$lte": cap - amount + 1e-6}
    return await spend.find_one_and_update(query, {"$inc": {"committed_usd": amount}}) is not None


async def _add_project(project_id: str, amount: float, *, enforce: bool) -> bool:
    projects = StudioProject.get_pymongo_collection()
    for _ in range(5):
        row = await projects.find_one({"_id": project_id})
        if row is None:
            return False
        approved, committed = row.get("approved_budget_usd", 0), row.get("committed_usd", 0)
        if enforce and committed + amount > approved + 1e-6:
            return False
        # Matching the values just read makes this a compare-and-swap.
        done = await projects.find_one_and_update(
            {"_id": project_id, "committed_usd": committed, "approved_budget_usd": approved},
            {"$set": {"committed_usd": round(max(0, committed + amount), 6)}},
            return_document=ReturnDocument.AFTER,
        )
        if done is not None:
            return True
    return False


async def reserve(project_id: str, user_id: str, amount: float) -> list[str]:
    """Hold `amount`. Returns the periods charged, which settle() needs."""
    if amount <= 0:
        return []
    if not studio_settings.STUDIO_PAID_GENERATION:
        raise BudgetError("Paid generation is switched off on this server.")
    if not await _add_project(project_id, amount, enforce=True):
        raise BudgetError("This costs more than you've approved for the project.")
    held: list[str] = []
    for period, cap, message in _periods(user_id):
        if not await _add(period, amount, cap):
            for earlier in held:
                await _add(earlier, -amount, None)
            await _add_project(project_id, -amount, enforce=False)
            raise BudgetError(message)
        held.append(period)
    return held


async def remaining(user_id: str) -> float:
    """What is left today under both caps."""
    left = []
    for period, cap, _ in _periods(user_id):
        row = await StudioSpend.get(period)
        left.append(cap - (row.committed_usd if row else 0))
    return round(max(0.0, min(left)), 4)


async def reserve_usage(user_id: str, amount: float) -> list[str]:
    """Hold money for a small metered call such as an analysis. The same caps apply."""
    if not studio_settings.STUDIO_PAID_GENERATION:
        raise BudgetError("Paid AI is switched off on this server.")
    held: list[str] = []
    for period, cap, message in _periods(user_id):
        if not await _add(period, amount, cap):
            for earlier in held:
                await _add(earlier, -amount, None)
            raise BudgetError(message.replace("generation limit", "AI spending limit"))
        held.append(period)
    return held


async def settle_usage(periods: list[str], reserved: float, actual: float) -> None:
    difference = actual - reserved
    if abs(difference) < 1e-9:
        return
    for period in periods:
        await _add(period, difference, None)


async def settle(project_id: str, periods: list[str], reserved: float, actual: float) -> None:
    """Replace a hold with what was really spent. `actual=0` releases it."""
    difference = actual - reserved
    if not periods or abs(difference) < 1e-9:
        return
    for period in periods:
        await _add(period, difference, None)
    await _add_project(project_id, difference, enforce=False)
