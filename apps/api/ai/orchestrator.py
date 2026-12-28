"""Runs a routed Gemini call with budget, usage and error recording."""
from __future__ import annotations

import time
from typing import Any, Awaitable, Callable

from apps.api.ai import google, usage
from apps.api.ai.router import Route
from apps.api.models.database import User
from apps.api.studio import budget


class AIError(Exception):
    def __init__(self, message: str, code: str = "provider"):
        super().__init__(message)
        self.code = code


async def run_google(
    user: User, route: Route, work: Callable[[str], Awaitable[google.Reply]], *, hold: float, stage: str = "",
) -> google.Reply:
    spec = route.model
    base: dict[str, Any] = dict(stage=stage, requested_model=route.requested, resolved_model=spec.id, provider="gemini")
    try:
        periods = await usage.hold(user.id, hold)
    except budget.BudgetError as exc:
        await usage.record(user.id, route.capability, **base, status="unavailable", error=str(exc))
        raise AIError(str(exc), "budget") from exc
    started = time.monotonic()
    try:
        reply = await work(spec.id)
    except google.GoogleAIError as exc:
        spent = hold if exc.charged else 0
        await usage.settle(periods, hold, spent)
        await usage.record(user.id, route.capability, **base, actual_model=spec.id, status="failed",
                           duration_ms=int((time.monotonic() - started) * 1000), cost_usd=spent, error=str(exc))
        raise AIError(str(exc), exc.code) from exc
    except BaseException:
        await usage.settle(periods, hold, hold)
        raise
    cost = spec.cost.tokens(reply.input_tokens, reply.output_tokens)
    await usage.settle(periods, hold, cost)
    await usage.record(user.id, route.capability, **base, actual_model=reply.model, duration_ms=reply.duration_ms,
                       input_tokens=reply.input_tokens, output_tokens=reply.output_tokens, cost_usd=cost)
    return reply
