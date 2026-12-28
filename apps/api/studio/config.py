"""Studio settings. Paid generation and cloud rendering are off unless switched on."""
from __future__ import annotations

import tempfile
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from apps.api.core.config import ENV_FILE, settings


class StudioSettings(BaseSettings):
    # Provider keys. Server side only; the API never returns them.
    FAL_KEY: str = ""
    GEMINI_API_KEY: str = ""
    # Google model ids. Each one serves a different capability.
    GEMINI_VIDEO_MODEL: str = "gemini-omni-1.2-flash"
    GEMINI_ANALYSIS_MODEL: str = "gemini-3.8-flash"
    GEMINI_IMAGE_MODEL: str = "gemini-nano-banana-3"
    GEMINI_TTS_MODEL: str = "gemini-3.8-flash-tts"
    GEMINI_TIMEOUT_SECONDS: int = 120
    # Held against the spending caps before each paid analysis, then settled to the measured cost.
    STUDIO_ANALYSIS_HOLD_USD: float = 0.06
    STUDIO_VOICEOVER_HOLD_USD: float = 0.02

    # Conversational models. Premium plans may choose; the others use their fixed model.
    STUDIO_FREE_MODEL: str = "openai/gpt-oss-20b"
    STUDIO_SILVER_MODEL: str = "openai/gpt-oss-20b"
    STUDIO_PREMIUM_DEFAULT_MODEL: str = "openai/gpt-oss-120b"
    # Ask providers which models this key can use before offering them.
    STUDIO_MODEL_DISCOVERY: bool = True
    # Licensed music search (Openverse, CC0 and public domain only).
    STUDIO_MUSIC_DISCOVERY: bool = True

    # Three separate switches guard spending: this flag, these caps, and the
    # project owner's approval of the exact quote.
    STUDIO_PAID_GENERATION: bool = False
    STUDIO_MONTHLY_CAP_USD: float = 0
    STUDIO_USER_DAILY_CAP_USD: float = 0

    # Labelled test patterns instead of provider output. For development and tests.
    STUDIO_SIMULATED_GENERATION: bool = False

    # Rendering uses CPU. Unset means on for development and off in the cloud.
    STUDIO_WORKER: bool | None = None
    STUDIO_WORKER_CONCURRENCY: int = 1
    STUDIO_FFMPEG_THREADS: int = 0
    STUDIO_FFMPEG_TIMEOUT: int = 900
    STUDIO_MAX_ACTIVE_JOBS: int = 2

    STUDIO_DIR: str = ""
    STUDIO_CACHE_MAX_MB: int = 4096
    STUDIO_MAX_UPLOAD_MB: int = 300
    STUDIO_MAX_SOURCE_SECONDS: int = 900
    STUDIO_USER_STORAGE_MB: int = 3000

    model_config = SettingsConfigDict(env_file=str(ENV_FILE), env_file_encoding="utf-8", extra="ignore")

    @property
    def worker_enabled(self) -> bool:
        return settings.is_development if self.STUDIO_WORKER is None else self.STUDIO_WORKER

    @property
    def root(self) -> Path:
        # Outside the repo by default: this workspace syncs to OneDrive.
        return Path(self.STUDIO_DIR) if self.STUDIO_DIR else Path(tempfile.gettempdir()) / "swappy-studio"

    @property
    def cache_dir(self) -> Path:
        path = self.root / "cache"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def files_dir(self) -> Path:
        path = (Path(self.STUDIO_DIR) if self.STUDIO_DIR else Path("local_uploads").resolve() / "studio") / "files"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def provider_key(self, provider: str) -> str:
        return {
            "fal": self.FAL_KEY,
            "gemini": self.GEMINI_API_KEY,
        }.get(provider, "").strip()


studio_settings = StudioSettings()
