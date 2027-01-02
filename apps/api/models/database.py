"""MongoDB document models (Beanie ODM).

These replace the former SQLAlchemy ORM models. Relationships that used to be
foreign keys are now stored as string ids (the `*_id` fields) and resolved with
explicit queries in the routers, since MongoDB has no joins.
"""
import uuid
from datetime import datetime, timezone
from typing import Optional, Any

import pymongo
from beanie import Document
from pydantic import Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class User(Document):
    id: str = Field(default_factory=new_uuid)
    email: Optional[str] = None
    name: str
    hashed_password: Optional[str] = None
    phone: Optional[str] = None
    auth_provider: str = "email"
    role: str = "creator"
    tier: str = "free"
    region: Optional[str] = None
    language: str = "en"
    avatar_url: Optional[str] = None
    # Subscriptions: 2 free AI prompts at signup, refreshed every 28 days.
    subscription_plan: str = "free"
    subscription_country: str = "AU"
    stripe_customer_id: Optional[str] = None
    stripe_subscription_id: Optional[str] = None
    agent_trial_uses: int = 0
    agent_trial_month: str = ""
    agent_trial_started_at: Optional[datetime] = None
    # Studio Agents (shared Groq key; soft per-user daily cap on paid plans)
    preferred_agent_model: str = "openai/gpt-oss-20b"
    agent_chats_day: Optional[str] = None  # YYYY-MM-DD UTC
    agent_chats_today: int = 0
    # The Agents thread to reopen after the creator leaves the page.
    agent_thread_id: Optional[str] = None
    # Last real sign-in or activity ping. Idle API calls do not move this.
    last_active_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "users"
        indexes = [
            [("email", pymongo.ASCENDING)],
            [("phone", pymongo.ASCENDING)],
        ]


class SocialAccount(Document):
    id: str = Field(default_factory=new_uuid)
    user_id: str
    provider: str
    provider_user_id: str
    provider_email: Optional[str] = None
    provider_name: Optional[str] = None
    provider_avatar: Optional[str] = None
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    token_expires_at: Optional[datetime] = None
    raw_data: Optional[dict] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "social_accounts"
        indexes = [
            [("provider", pymongo.ASCENDING), ("provider_user_id", pymongo.ASCENDING)],
            [("user_id", pymongo.ASCENDING)],
        ]


class Project(Document):
    id: str = Field(default_factory=new_uuid)
    user_id: str
    name: str
    description: Optional[str] = None
    status: str = "draft"
    target_platform: Optional[str] = None
    target_audience: Optional[str] = None
    hashtags: Optional[list] = None
    genres: Optional[list] = None
    moods: Optional[list] = None
    language: Optional[str] = None
    region: Optional[str] = None
    # Written by the agent tool save_recommendation. Idle chats do not set this.
    agent_notes: Optional[str] = None
    # Latest assistant edit, so the project page can offer one download.
    latest_edit: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "projects"
        indexes = [
            [("user_id", pymongo.ASCENDING)],
        ]


class ContentUpload(Document):
    id: str = Field(default_factory=new_uuid)
    project_id: str
    content_type: str
    s3_key: str
    original_filename: str
    mime_type: Optional[str] = None
    file_size_bytes: int
    metadata_: Optional[dict] = Field(default=None, alias="metadata")
    processing_status: str = "pending"
    # True once the original bytes are in S3 or GridFS and can be downloaded.
    stored: bool = False
    storage_backend: Optional[str] = None
    gridfs_id: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "content_uploads"
        indexes = [
            [("project_id", pymongo.ASCENDING)],
        ]

    model_config = {"populate_by_name": True}


class ContentScore(Document):
    id: str = Field(default_factory=new_uuid)
    project_id: str
    model_version: str
    trend_alignment: float
    virality_probability: float
    audience_fit: float
    novelty: float
    competitiveness: float
    launch_timing: float
    trend_creation_probability: float
    overall_viability: float
    confidence_lower: float
    confidence_upper: float
    explanations: Optional[dict] = None
    recommendations: Optional[dict] = None
    comparable_examples: Optional[Any] = None
    best_publish_window: Optional[dict] = None
    best_platforms: Optional[Any] = None
    models_used: Optional[list] = None
    feature_importance: Optional[list] = None
    scored_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "content_scores"
        indexes = [
            [("project_id", pymongo.ASCENDING)],
        ]


class TrendSignal(Document):
    id: str = Field(default_factory=new_uuid)
    source: str
    category: Optional[str] = None
    topic: str
    region: Optional[str] = None
    signal_type: str
    velocity: float
    volume: float
    raw_data: Optional[dict] = None
    captured_at: datetime = Field(default_factory=utcnow)
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "trend_signals"
        indexes = [
            [("topic", pymongo.ASCENDING)],
        ]


class PhoneOtp(Document):
    """Hashed phone one-time codes, stored in Mongo so any API task can verify them."""

    id: str  # normalised phone number
    code_hash: str
    expires_at: datetime
    attempts: int = 0
    last_sent_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "phone_otps"
        indexes = [
            [("expires_at", pymongo.ASCENDING)],
        ]


class OAuthState(Document):
    """Durable OAuth `state` so authorize + callback work across ECS tasks.

    In-memory dicts break when the load balancer sends the Google callback to a
    different task than the one that started the flow.
    """

    id: str  # OAuth state parameter (primary key)
    provider: str
    redirect_uri: str
    frontend_base: str
    code_verifier: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime

    class Settings:
        name = "oauth_states"
        indexes = [
            [("expires_at", pymongo.ASCENDING)],
        ]


class AgentThread(Document):
    """Light chat history for Studio Agents (capped to protect free-tier TPM)."""

    id: str = Field(default_factory=new_uuid)
    user_id: str
    project_id: Optional[str] = None
    # [{role, content, model?, created_at, filename?, file_id?}]
    messages: list[dict] = Field(default_factory=list)
    # Original files sent in this chat, so they can be downloaded later.
    files: list[dict] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "agent_threads"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("updated_at", pymongo.DESCENDING)],
        ]
