"""MongoDB documents for the Studio. All collections are new and prefixed `studio_`."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel

from apps.api.models.database import new_uuid, utcnow
from apps.api.studio.schemas import Brief, MediaInfo, Timeline, Word


class StudioProject(Document):
    id: str = Field(default_factory=new_uuid)
    user_id: str
    title: str = "Untitled"
    mode: str = "economy"
    brief: Optional[Brief] = None
    head_version_id: Optional[str] = None
    redo_version_ids: list[str] = Field(default_factory=list)
    messages: list[dict[str, Any]] = Field(default_factory=list)
    # Publishing details and audience context. Only what the owner entered is stored.
    metadata: dict[str, Any] = Field(default_factory=dict)
    # An AI Help action waiting for the owner's confirmation.
    pending_action: Optional[dict[str, Any]] = None
    # Money the owner has explicitly approved for this project, and what is used of it.
    approved_budget_usd: float = 0
    committed_usd: float = 0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "studio_projects"
        indexes = [[("user_id", ASCENDING), ("updated_at", DESCENDING)]]


class StudioVersion(Document):
    """Immutable. An edit inserts a new version; undo moves the project's head."""

    id: str = Field(default_factory=new_uuid)
    project_id: str
    user_id: str
    number: int
    parent_id: Optional[str] = None
    summary: str = ""
    timeline: Timeline
    ops: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "studio_versions"
        indexes = [
            IndexModel([("project_id", ASCENDING), ("number", ASCENDING)], unique=True),
        ]


class StudioAsset(Document):
    id: str = Field(default_factory=new_uuid)
    user_id: str
    project_id: str
    role: str
    filename: str
    mime: str
    size_bytes: int
    sha256: str
    storage_key: str
    info: MediaInfo
    transcript: Optional[list[Word]] = None
    consent_confirmed: bool = False
    # Provenance: provider, model, prompt, settings, references, cost, simulated.
    provenance: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "studio_assets"
        indexes = [
            [("project_id", ASCENDING), ("created_at", ASCENDING)],
            [("user_id", ASCENDING), ("sha256", ASCENDING)],
        ]


class StudioJob(Document):
    id: str = Field(default_factory=new_uuid)
    user_id: str
    project_id: str
    version_id: str
    kind: str  # generate | render | analyse
    queue: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str
    state: str = "queued"  # queued | running | succeeded | failed | cancelled
    stage: str = "Waiting"
    progress: float = 0
    attempts: int = 0
    max_attempts: int = 3
    lease_owner: Optional[str] = None
    lease_until: Optional[datetime] = None
    run_after: datetime = Field(default_factory=utcnow)
    cancel_requested: bool = False
    result: dict[str, Any] = Field(default_factory=dict)
    error: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "studio_jobs"
        indexes = [
            IndexModel([("user_id", ASCENDING), ("idempotency_key", ASCENDING)], unique=True),
            [("state", ASCENDING), ("run_after", ASCENDING)],
            [("project_id", ASCENDING), ("created_at", DESCENDING)],
        ]


class StudioGeneration(Document):
    """One provider request. The id is a content hash, so a retry never pays twice."""

    id: str
    user_id: str
    project_id: str
    scene_id: str
    task: str
    model_id: str
    provider: str
    request: dict[str, Any] = Field(default_factory=dict)
    state: str = "reserved"  # reserved | submitted | succeeded | failed
    provider_ref: dict[str, Any] = Field(default_factory=dict)
    reserved_usd: float = 0
    actual_usd: Optional[float] = None
    asset_id: Optional[str] = None
    error: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "studio_generations"
        indexes = [[("project_id", ASCENDING), ("created_at", DESCENDING)]]


class StudioSpend(Document):
    """Running totals with hard caps, updated atomically. Id is a period key."""

    id: str
    committed_usd: float = 0

    class Settings:
        name = "studio_spend"


class StudioCircuit(Document):
    """Per-model failure count. A model that keeps failing is rested for a while."""

    id: str
    failures: int = 0
    open_until: Optional[datetime] = None

    class Settings:
        name = "studio_circuits"


class StudioAIOperation(Document):
    """One AI call: what was asked for and what actually ran."""

    id: str = Field(default_factory=new_uuid)
    user_id: str
    project_id: Optional[str] = None
    capability: str
    stage: str = ""
    requested_model: str = ""
    resolved_model: str = ""
    provider: str = ""
    actual_model: str = ""
    status: str = "succeeded"  # succeeded | failed | unavailable
    duration_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0
    fallback_reason: str = ""
    error: str = ""
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "studio_ai_operations"
        indexes = [
            [("project_id", ASCENDING), ("created_at", DESCENDING)],
            [("user_id", ASCENDING), ("created_at", DESCENDING)],
        ]


class StudioAnalysis(Document):
    """A stored content analysis. `fingerprint` lets identical requests reuse it."""

    id: str = Field(default_factory=new_uuid)
    user_id: str
    project_id: str
    version_id: str
    version_number: int = 0
    fingerprint: str
    depth: str
    report: dict[str, Any] = Field(default_factory=dict)
    applied: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    shown_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "studio_analyses"
        indexes = [
            [("project_id", ASCENDING), ("created_at", DESCENDING)],
            [("user_id", ASCENDING), ("fingerprint", ASCENDING)],
        ]


class StudioMediaFeatures(Document):
    """Measured features of one file, keyed by its content hash."""

    id: str
    features: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "studio_media_features"


STUDIO_DOCUMENTS = [
    StudioProject, StudioVersion, StudioAsset, StudioJob, StudioGeneration, StudioSpend, StudioCircuit,
    StudioAIOperation, StudioAnalysis, StudioMediaFeatures,
]
