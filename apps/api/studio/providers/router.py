"""Chooses a model for a task, and says what it will cost."""
from __future__ import annotations

import json
import math
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from apps.api.models.database import utcnow
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioCircuit
from apps.api.studio.providers import fal, gemini
from apps.api.studio.providers.base import Provider
from apps.api.studio.providers.simulated import SimulatedProvider

FAILURES_TO_OPEN = 3
REST_MINUTES = 10


class Price(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit: Literal["second", "megapixel", "image"]
    by_resolution: dict[str, float] = Field(default_factory=dict)
    first: float = 0
    extra: float = 0
    per_reference: float = 0
    input_allowance: float = 0


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    provider: Literal["fal", "gemini", "simulated"]
    endpoint: str
    label: str
    tasks: list[str]
    rank: int
    resolutions: list[str]
    seconds: tuple[int, int] = (1, 1)
    aspects: Optional[list[str]] = None
    max_references: int = 0
    price: Price
    docs: str
    checked: str

    def estimate(self, *, resolution: str, seconds: int, width: int, height: int, references: int) -> float:
        if self.price.unit == "image":
            return round(self.price.by_resolution[resolution] + self.price.input_allowance, 4)
        if self.price.unit == "second":
            return round(self.price.by_resolution[resolution] * seconds + self.price.input_allowance, 4)
        # Providers round megapixels up, so the estimate does too.
        megapixels = max(1, math.ceil(width * height / 1_000_000))
        return round(self.price.first + self.price.extra * (megapixels - 1) + self.price.per_reference * references, 4)


class Choice(BaseModel):
    model: Model
    resolution: str
    seconds: int
    estimate_usd: float


@lru_cache
def registry() -> list[Model]:
    data = json.loads((Path(__file__).parent / "registry.json").read_text(encoding="utf-8"))
    from apps.api.ai import registry as ai

    overrides = {
        "gemini-omni-flash": studio_settings.GEMINI_VIDEO_MODEL,
        "gemini-omni-flash-edit": studio_settings.GEMINI_VIDEO_MODEL,
        "gemini-nano-banana": studio_settings.GEMINI_IMAGE_MODEL,
    }
    found = []
    for raw in data["models"]:
        model = Model.model_validate(raw)
        if model.id in overrides and overrides[model.id] != model.endpoint:
            model = model.model_copy(update={"endpoint": overrides[model.id], "label": ai.label(overrides[model.id])})
        found.append(model)
    return found


def adapter(provider: str) -> Provider:
    return {"fal": fal.FalProvider, "gemini": gemini.GeminiProvider, "simulated": SimulatedProvider}[provider]()


def result_hosts(provider: str) -> tuple[str, ...]:
    return {"fal": fal.HOSTS, "gemini": gemini.HOSTS}.get(provider, ())


def usable(model: Model) -> bool:
    if model.provider == "simulated":
        return studio_settings.STUDIO_SIMULATED_GENERATION
    return studio_settings.STUDIO_PAID_GENERATION and bool(studio_settings.provider_key(model.provider))


def can_generate() -> bool:
    return any(usable(m) for m in registry())


async def rested_models() -> set[str]:
    now = utcnow()
    rows = await StudioCircuit.find(StudioCircuit.open_until != None).to_list()  # noqa: E711
    return {r.id for r in rows if r.open_until and r.open_until.replace(tzinfo=now.tzinfo) > now}


async def record(model_id: str, ok: bool) -> None:
    circuit = await StudioCircuit.get(model_id) or StudioCircuit(id=model_id)
    circuit.failures = 0 if ok else circuit.failures + 1
    circuit.open_until = utcnow() + timedelta(minutes=REST_MINUTES) if circuit.failures >= FAILURES_TO_OPEN else None
    await circuit.save()


def _resolution(model: Model, mode: str, draft: bool) -> str:
    if draft and "360p" in model.resolutions:
        return "360p"
    if mode == "economy":
        return "720p" if "720p" in model.resolutions else model.resolutions[0]
    return model.resolutions[-1]


def gemini_pinned(task: str) -> bool:
    """When Google is connected, its models are the only ones used for tasks they cover."""
    return any(m.provider == "gemini" and task in m.tasks and usable(m) for m in registry())


async def choose(
    *, task: str, mode: str, aspect: str, seconds: float, width: int, height: int, references: int, draft: bool = False,
) -> list[Choice]:
    """Models that can do this, best first for the chosen mode. Empty if none can."""
    resting = await rested_models()
    pinned = gemini_pinned(task)
    choices: list[Choice] = []
    for model in registry():
        if task not in model.tasks or not usable(model) or model.id in resting:
            continue
        if pinned and model.provider != "gemini":
            continue
        if references > 0 and model.max_references < 1:
            continue
        moving = task.endswith("video") or task == "video_edit"
        low, high = model.seconds if moving else (1, 1)
        length = max(low, math.ceil(seconds - 0.05)) if moving else 1
        if length > high:
            continue
        if task == "text_to_video" and model.aspects and aspect not in model.aspects:
            continue
        resolution = _resolution(model, mode, draft)
        cost = model.estimate(
            resolution=resolution, seconds=length, width=width, height=height,
            references=min(references, model.max_references),
        )
        choices.append(Choice(model=model, resolution=resolution, seconds=length, estimate_usd=cost))
    # A real model always beats the test pattern.
    if any(c.model.provider != "simulated" for c in choices):
        choices = [c for c in choices if c.model.provider != "simulated"]
    order: dict[str, Any] = {
        "economy": lambda c: (c.estimate_usd, -c.model.rank),
        "professional": lambda c: (c.estimate_usd / max(1, c.model.rank), -c.model.rank),
        "cinematic": lambda c: (-c.model.rank, c.estimate_usd),
    }
    return sorted(choices, key=order[mode])
