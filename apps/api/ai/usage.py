"""Records every AI operation and the money it cost."""
from __future__ import annotations

import logging
from contextvars import ContextVar
from datetime import timedelta
from typing import Any

from apps.api.ai import registry
from apps.api.models.database import utcnow
from apps.api.studio import budget
from apps.api.studio.documents import StudioAIOperation

logger = logging.getLogger(__name__)

# The project and requested model for the request being served.
current_project: ContextVar[str | None] = ContextVar("ai_project", default=None)
requested_model: ContextVar[str | None] = ContextVar("ai_requested_model", default=None)
last_operation: ContextVar[dict[str, Any] | None] = ContextVar("ai_last_operation", default=None)


async def record(user_id: str, capability: str, **fields: Any) -> StudioAIOperation | None:
    fields.setdefault("project_id", current_project.get())
    op = StudioAIOperation(user_id=user_id, capability=capability, **fields)
    last_operation.set(view(op))
    try:
        await op.insert()
    except Exception:
        logger.warning("Could not store the AI operation record", exc_info=True)
        return None
    return op


def view(op: StudioAIOperation) -> dict[str, Any]:
    return {
        "id": op.id, "capability": op.capability, "stage": op.stage,
        "requested_model": op.requested_model, "resolved_model": op.resolved_model,
        "provider": op.provider, "provider_label": registry.PROVIDERS.get(op.provider, op.provider),
        "actual_model": op.actual_model, "model_label": registry.label(op.actual_model or op.resolved_model),
        "status": op.status, "duration_ms": op.duration_ms, "input_tokens": op.input_tokens,
        "output_tokens": op.output_tokens, "cost_usd": round(op.cost_usd, 5),
        "fallback_reason": op.fallback_reason, "error": op.error, "created_at": op.created_at.isoformat(),
    }


async def count_today(user_id: str, capability: str) -> int:
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return await StudioAIOperation.find(
        StudioAIOperation.user_id == user_id, StudioAIOperation.capability == capability,
        StudioAIOperation.status == "succeeded", StudioAIOperation.created_at >= start,
        StudioAIOperation.created_at < start + timedelta(days=1),
    ).count()


async def hold(user_id: str, amount: float) -> list[str]:
    return await budget.reserve_usage(user_id, amount)


async def settle(periods: list[str], held: float, actual: float) -> None:
    await budget.settle_usage(periods, held, actual)
