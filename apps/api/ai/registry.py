"""What each provider and model can do. Add a model here to make it routable."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from apps.api.core.config import settings
from apps.api.studio.config import studio_settings

Capability = Literal[
    "conversation", "planning", "editing_tools", "multimodal_analysis", "content_prediction",
    "image_generation", "image_editing", "video_generation", "video_editing", "speech_generation", "transcription",
]

CAPABILITIES: dict[str, str] = {
    "conversation": "General AI assistance",
    "planning": "Creative planning",
    "editing_tools": "Choosing editing tools",
    "multimodal_analysis": "Understanding video, images and audio",
    "content_prediction": "Content analysis and readiness",
    "image_generation": "Image generation",
    "image_editing": "AI image editing",
    "video_generation": "Video generation",
    "video_editing": "AI video editing",
    "speech_generation": "Voiceover generation",
    "transcription": "Speech transcription",
}

ALL_TIERS = ("free", "silver", "platinum", "radiant", "studio", "house")
PREMIUM_TIERS = ("platinum", "radiant", "studio", "house")


@dataclass(frozen=True)
class Cost:
    input_per_million: float = 0
    output_per_million: float = 0
    per_unit: float = 0
    unit: str = ""

    def tokens(self, input_tokens: int, output_tokens: int) -> float:
        return round((input_tokens * self.input_per_million + output_tokens * self.output_per_million) / 1_000_000, 6)


@dataclass(frozen=True)
class ModelSpec:
    id: str
    provider: str
    label: str
    capabilities: tuple[str, ...]
    media: tuple[str, ...]
    tiers: tuple[str, ...]
    context_tokens: int
    max_output_tokens: int
    cost: Cost = field(default_factory=Cost)
    # "none": fail with an actionable error. "disclosed": an alternative may be offered openly.
    fallback: Literal["none", "disclosed"] = "none"
    note: str = ""


def _flash_cost() -> Cost:
    if date.today() >= date(2027, 1, 1):
        return Cost(1.50, 7.50)
    return Cost(0.75, 3.75)


def models() -> dict[str, ModelSpec]:
    s = studio_settings
    chat = ("conversation", "planning", "editing_tools")
    specs = [
        ModelSpec("openai/gpt-oss-20b", "groq", "GPT-OSS 20B", chat, ("text",), ALL_TIERS, 131072, 4000,
                  fallback="disclosed", note="Fast hooks, captions and everyday edits"),
        ModelSpec("openai/gpt-oss-120b", "groq", "GPT-OSS 120B", chat, ("text",), PREMIUM_TIERS, 131072, 4000,
                  fallback="disclosed", note="Stronger scripts and editing decisions"),
        ModelSpec("qwen/qwen3.8-27b", "groq", "Qwen 3.8 27B", (*chat, "multimodal_analysis"), ("text", "image"), PREMIUM_TIERS,
                  131072, 950, fallback="disclosed", note="Reads images. Shorter replies on the shared Groq quota"),
        ModelSpec(settings.AGENT_TRANSCRIBE_MODEL, "groq", "Whisper", ("transcription",), ("audio",), ALL_TIERS, 0, 0,
                  fallback="disclosed"),
        ModelSpec(s.GEMINI_ANALYSIS_MODEL, "gemini", _gemini_label(s.GEMINI_ANALYSIS_MODEL),
                  ("multimodal_analysis", "content_prediction", "planning"), ("text", "image", "video", "audio"),
                  PREMIUM_TIERS, 1_048_576, 8192, _flash_cost(),
                  note="Google's multimodal understanding model, used for analysis and premium planning"),
        ModelSpec(s.GEMINI_VIDEO_MODEL, "gemini", _gemini_label(s.GEMINI_VIDEO_MODEL), ("video_generation", "video_editing"),
                  ("text", "image", "video"), ALL_TIERS, 131072, 65536, Cost(1.50, 12.0, 0.07, "second at 720p"),
                  note="Video generation and editing, 3 to 15 seconds per shot"),
        ModelSpec(s.GEMINI_IMAGE_MODEL, "gemini", _gemini_label(s.GEMINI_IMAGE_MODEL), ("image_generation", "image_editing"),
                  ("text", "image"), ALL_TIERS, 131072, 65536, Cost(1.50, 30.0, 0.0336, "1K image"),
                  note="Image generation and editing"),
        ModelSpec(s.GEMINI_TTS_MODEL, "gemini", _gemini_label(s.GEMINI_TTS_MODEL), ("speech_generation",), ("text",),
                  PREMIUM_TIERS, 8192, 16384, Cost(1.0, 18.0) if date.today() >= date(2027, 1, 1) else Cost(0.50, 9.0),
                  note="Spoken voiceover"),
    ]
    return {m.id: m for m in specs}


def _gemini_label(model_id: str) -> str:
    known = {
        "gemini-omni-1.2-flash": "Gemini Omni 1.2 Flash",
        "gemini-3.8-flash": "Gemini 3.8 Flash",
        "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
        "gemini-helium": "Gemini Helium",
        "gemini-nano-banana-3": "Gemini Nano Banana 3",
        "gemini-nano-banana-2.1": "Gemini Nano Banana 2.1",
        "gemini-3.8-flash-tts": "Gemini 3.8 Flash TTS",
    }
    return known.get(model_id, model_id)


def label(model_id: str) -> str:
    spec = models().get(model_id)
    return spec.label if spec else model_id


def provider_configured(provider: str) -> bool:
    if provider == "groq":
        return bool(settings.resolve_agent_api_key())
    if provider == "gemini":
        return bool(studio_settings.provider_key("gemini"))
    if provider == "fal":
        return bool(studio_settings.provider_key("fal"))
    return provider == "simulated" and studio_settings.STUDIO_SIMULATED_GENERATION


PROVIDERS = {"groq": "Groq", "gemini": "Google Gemini", "fal": "fal", "simulated": "Simulated"}
