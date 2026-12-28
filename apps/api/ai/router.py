"""Capability-based model routing.

The conversational model a user picks only affects conversation and editing-tool
selection. Analysis and generation are routed by capability and tier.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx

from apps.api.ai import entitlements, google, registry
from apps.api.core.config import settings
from apps.api.models.database import User
from apps.api.studio.config import studio_settings

logger = logging.getLogger(__name__)


class RouteError(Exception):
    def __init__(self, message: str, code: str = "unavailable"):
        super().__init__(message)
        self.code = code


@dataclass
class Route:
    capability: str
    requested: str
    model: registry.ModelSpec
    reason: str = ""


_groq_seen: tuple[float, set[str]] | None = None


async def available_ids(provider: str) -> set[str] | None:
    """Ids the provider reports for this key, or None when discovery is off or failed."""
    global _groq_seen
    if not studio_settings.STUDIO_MODEL_DISCOVERY or not registry.provider_configured(provider):
        return None
    try:
        if provider == "gemini":
            return set(await google.discover())
        if provider == "groq":
            if _groq_seen and time.monotonic() - _groq_seen[0] < 900:
                return _groq_seen[1]
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.get("https://api.groq.com/openai/v1/models",
                                            headers={"Authorization": f"Bearer {settings.resolve_agent_api_key()}"})
            if response.status_code != 200:
                return None
            ids = {m["id"] for m in response.json().get("data", []) if m.get("active", True)}
            _groq_seen = (time.monotonic(), ids)
            return ids
    except (google.GoogleAIError, httpx.HTTPError, ValueError):
        logger.warning("Model discovery for %s failed", provider)
    return None


def _gemini(capability: str, model_id: str, tier: str) -> registry.ModelSpec:
    spec = registry.models()[model_id]
    if capability not in spec.capabilities:
        raise RouteError(f"{spec.label} can't do {registry.CAPABILITIES.get(capability, capability).lower()}.", "unsupported")
    if tier not in spec.tiers:
        raise RouteError(f"{registry.CAPABILITIES[capability]} with {spec.label} needs Platinum or above.", "tier")
    if not registry.provider_configured("gemini"):
        raise RouteError("Google Gemini isn't connected on this server. An admin needs to set GEMINI_API_KEY on the API.", "not_configured")
    if not studio_settings.STUDIO_PAID_GENERATION:
        raise RouteError("Paid Google AI is switched off on this server (STUDIO_PAID_GENERATION).", "disabled")
    return spec


def route(user: User, capability: str, requested: str | None = None) -> Route:
    if capability not in registry.CAPABILITIES:
        raise RouteError(f"Unknown AI capability '{capability}'.", "unsupported")
    ent = entitlements.for_user(user)
    s = studio_settings
    if capability in {"conversation", "editing_tools"}:
        spec = entitlements.require_chat_model(user, requested)
        if not registry.provider_configured("groq"):
            raise RouteError("The AI assistant isn't connected on this server.", "not_configured")
        return Route(capability, requested or spec.id, spec)
    if capability == "transcription":
        spec = registry.models()[settings.AGENT_TRANSCRIBE_MODEL]
        return Route(capability, spec.id, spec)
    if capability in {"multimodal_analysis", "content_prediction"}:
        if not ent.premium:
            raise RouteError("Deep multimodal analysis needs Platinum or above.", "tier")
        spec = _gemini(capability, s.GEMINI_ANALYSIS_MODEL, ent.tier)
        return Route(capability, requested or spec.id, spec,
                     "Gemini Omni 1.2 Flash generates video, so analysis uses Google's multimodal understanding model.")
    if capability == "planning":
        if ent.premium:
            spec = _gemini(capability, s.GEMINI_ANALYSIS_MODEL, ent.tier)
            return Route(capability, spec.id, spec)
        spec = entitlements.require_chat_model(user, None)
        if not registry.provider_configured("groq"):
            raise RouteError("The AI assistant isn't connected on this server.", "not_configured")
        return Route(capability, spec.id, spec)
    target = {
        "video_generation": s.GEMINI_VIDEO_MODEL, "video_editing": s.GEMINI_VIDEO_MODEL,
        "image_generation": s.GEMINI_IMAGE_MODEL, "image_editing": s.GEMINI_IMAGE_MODEL,
        "speech_generation": s.GEMINI_TTS_MODEL,
    }[capability]
    spec = _gemini(capability, target, ent.tier)
    return Route(capability, requested or spec.id, spec)


async def describe(user: User) -> dict[str, Any]:
    """What the frontend may offer this user."""
    ent = entitlements.for_user(user)
    groq = await available_ids("groq")
    gemini = await available_ids("gemini")
    seen = {"groq": groq, "gemini": gemini}

    def status(spec: registry.ModelSpec) -> str:
        if not registry.provider_configured(spec.provider):
            return "not_connected"
        if spec.provider == "gemini" and not studio_settings.STUDIO_PAID_GENERATION:
            return "switched_off"
        ids = seen.get(spec.provider)
        return "unavailable" if ids is not None and spec.id not in ids else "available"

    choices = [m for m in entitlements.chat_models(ent) if status(m) == "available"] if ent.choose_model else []
    selected = entitlements.require_chat_model(user, None)
    routes = []
    for capability in ("planning", "content_prediction", "video_generation", "image_generation", "speech_generation"):
        try:
            r = route(user, capability)
            routes.append({"capability": capability, "label": registry.CAPABILITIES[capability], "model": r.model.id,
                           "model_label": r.model.label, "provider": registry.PROVIDERS[r.model.provider],
                           "status": status(r.model), "note": r.reason})
        except RouteError as exc:
            routes.append({"capability": capability, "label": registry.CAPABILITIES[capability], "model": "",
                           "model_label": "", "provider": "", "status": exc.code, "note": str(exc)})
    return {
        "tier": ent.tier, "tier_label": ent.label, "premium": ent.premium, "analysis_depth": ent.analysis,
        "choose_model": ent.choose_model and bool(choices),
        "chat_models": [{"id": m.id, "label": m.label, "note": m.note} for m in choices],
        "selected_model": selected.id if ent.choose_model else "",
        "daily_analyses": ent.daily_analyses, "voiceover": ent.voiceover, "agent_tools": ent.agent_tools,
        "routes": routes,
    }
