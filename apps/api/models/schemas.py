from pydantic import BaseModel, EmailStr, Field
from typing import Optional, Any
from datetime import datetime


# Auth
class UserRegister(BaseModel):
    email: EmailStr
    name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8)
    region: Optional[str] = None
    language: str = "en"


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class SetPasswordRequest(BaseModel):
    """Attach or rotate the Swappy password on an already-authenticated account.

    - `current_password` is required only when the account already has one (rotation).
    - Social/phone-only accounts (no password on file yet) can set one without it.
    """
    new_password: str = Field(min_length=8)
    current_password: Optional[str] = None


class SocialLoginRequest(BaseModel):
    provider: str = Field(description="google | tiktok")
    token: str = Field(description="OAuth ID token or access token from the provider")


class PhoneLoginRequest(BaseModel):
    phone: str = Field(min_length=7, max_length=32)


class PhoneVerifyRequest(BaseModel):
    phone: str
    code: str = Field(min_length=6, max_length=6)


class PhoneOtpResponse(BaseModel):
    message: str
    expires_in_seconds: int
    phone: str
    delivery: str
    otp: Optional[str] = None
    dev_otp: Optional[str] = None


class UserResponse(BaseModel):
    id: str
    email: Optional[str] = None
    name: str
    role: str
    tier: str
    phone: Optional[str] = None
    auth_provider: str = "email"
    region: Optional[str] = None
    language: str
    avatar_url: Optional[str] = None
    subscription_plan: str = "free"
    subscription_country: str = "AU"
    agent_trial_uses: int = 0
    created_at: datetime
    # True if the account has a Swappy email/password credential set. Social-only
    # users start out as False and can toggle it via /auth/set-password.
    has_password: bool = False
    model_config = {"from_attributes": True}

    @classmethod
    def from_user(cls, user) -> "UserResponse":
        data = {k: getattr(user, k, None) for k in cls.model_fields if k != "has_password"}
        return cls(**data, has_password=bool(getattr(user, "hashed_password", None)))


class SocialAccountResponse(BaseModel):
    id: str
    provider: str
    provider_user_id: str
    provider_email: Optional[str] = None
    provider_name: Optional[str] = None
    provider_avatar: Optional[str] = None
    created_at: datetime
    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# Projects
class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    target_platform: Optional[str] = None
    target_audience: Optional[str] = None


class ProjectMetadataUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    target_platform: Optional[str] = None
    target_audience: Optional[str] = None
    hashtags: Optional[list[str]] = None
    genres: Optional[list[str]] = None
    moods: Optional[list[str]] = None
    language: Optional[str] = None
    region: Optional[str] = None


class ProjectResponse(BaseModel):
    id: str
    name: str
    description: Optional[str]
    status: str
    target_platform: Optional[str]
    target_audience: Optional[str]
    hashtags: Optional[list[str]] = None
    genres: Optional[list[str]] = None
    moods: Optional[list[str]] = None
    language: Optional[str] = None
    region: Optional[str] = None
    latest_edit: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    model_config = {"from_attributes": True}


class ProjectDetailResponse(ProjectResponse):
    uploads: list["UploadResponse"] = []
    scores: list["ScoreResponse"] = []


# Uploads
class PresignRequest(BaseModel):
    filename: str
    content_type: str
    file_size_bytes: int
    project_id: str


class PresignResponse(BaseModel):
    upload_url: str
    s3_key: str
    upload_id: str


class UploadCompleteRequest(BaseModel):
    upload_id: str
    content_type: str
    metadata: Optional[dict] = None


class UploadResponse(BaseModel):
    id: str
    content_type: str
    original_filename: str
    file_size_bytes: int
    processing_status: str
    stored: bool = False
    created_at: datetime
    model_config = {"from_attributes": True}


# Scores
class ScoreResponse(BaseModel):
    id: str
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
    explanations: Optional[dict]
    recommendations: Optional[dict]
    comparable_examples: Optional[Any] = None
    best_publish_window: Optional[dict] = None
    best_platforms: Optional[Any] = None
    models_used: Optional[list[str]] = None
    feature_importance: Optional[list[dict]] = None
    scored_at: datetime
    model_config = {"from_attributes": True}


class AnalyzeRequest(BaseModel):
    project_id: str


# Trends
class TrendResponse(BaseModel):
    id: str
    source: str
    category: Optional[str]
    topic: str
    region: Optional[str]
    signal_type: str
    velocity: float
    volume: float
    captured_at: datetime
    raw_data: Optional[dict] = None
    trend_score: Optional[float] = None
    model_config = {"from_attributes": True}


class TrendEngagement(BaseModel):
    views: int
    likes: int
    comments: int
    saves: int
    shares: int
    metrics_note: str


class TrendDetailResponse(BaseModel):
    id: str
    source: str
    category: Optional[str]
    topic: str
    region: Optional[str]
    signal_type: str
    velocity: float
    volume: float
    trend_score: float
    captured_at: datetime
    raw_data: Optional[dict] = None
    engagement: TrendEngagement
    related_news: list[dict] = []
    data_points: list[dict] = []


class TrendSearchParams(BaseModel):
    query: Optional[str] = None
    category: Optional[str] = None
    region: Optional[str] = None
    signal_type: Optional[str] = None
    limit: int = 50


# Dashboard
class CreatorDashboard(BaseModel):
    total_projects: int
    total_uploads: int
    average_viability: Optional[float]
    best_project: Optional[ProjectResponse]
    recent_scores: list[ScoreResponse] = []
    score_history: list[dict] = []


class MarketOverview(BaseModel):
    hot_trends: list[TrendResponse] = []
    emerging_trends: list[TrendResponse] = []
    declining_trends: list[TrendResponse] = []
    top_categories: list[dict] = []
    regional_highlights: list[dict] = []


# Studio Agents (shared Groq free-tier key)
class AgentModelInfo(BaseModel):
    id: str
    label: str
    best_for: str


class AgentStatusResponse(BaseModel):
    configured: bool
    preferred_model: str
    can_choose_model: bool = False
    daily_limit: int
    chats_used_today: int
    chats_remaining_today: int
    plan: str = "free"
    trial_limit: int = 2
    trials_remaining: int = 2
    groq_access: str = "trial"


class SubscriptionStatus(BaseModel):
    plan: str
    country: str
    trial_limit: int
    trial_uses: int
    trials_remaining: int
    trial_days: int = 28
    groq_access: str
    cancel_at_period_end: bool = False
    current_period_end: int | None = None
    stripe_linked: bool = False


class SubscriptionUpdate(BaseModel):
    plan: str
    country: str


class CheckoutRequest(BaseModel):
    plan: str
    country: str = "AU"


class CheckoutConfirm(BaseModel):
    session_id: str


class AgentSettingsUpdate(BaseModel):
    preferred_model: Optional[str] = None


class AgentChatMessage(BaseModel):
    role: str
    content: str
    model: Optional[str] = None
    created_at: Optional[datetime] = None
    filename: Optional[str] = None
    file_id: Optional[str] = None


class AgentChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    model: Optional[str] = None
    project_id: Optional[str] = None
    include_trends: bool = True
    thread_id: Optional[str] = None


class AgentChatResponse(BaseModel):
    thread_id: str
    model: str
    reply: str
    messages: list[AgentChatMessage] = []
    chats_remaining_today: Optional[int] = None
    project_id: Optional[str] = None


class AgentThreadResponse(BaseModel):
    thread_id: Optional[str] = None
    project_id: Optional[str] = None
    messages: list[AgentChatMessage] = []
