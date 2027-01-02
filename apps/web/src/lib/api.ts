import type { User } from "./store";

function getApiBase() {
  if (typeof window !== "undefined") {
    const { protocol, hostname } = window.location;
    if (hostname === "localhost" || hostname === "127.0.0.1" || hostname === "::1") {
      // Local pages talk to the local API, even when NEXT_PUBLIC_API_URL points at the live service.
      // Use 127.0.0.1 so Windows doesn't resolve localhost to ::1 while the API
      // is bound to IPv4 only (which makes fetch/uploads hang).
      return "http://127.0.0.1:8000";
    }
    const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
    if (configured) return configured.replace(/\/$/, "");
    return `${protocol}//${hostname}:8000`;
  }

  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (
    configured &&
    !/^(https?:\/\/)?(localhost|127\.0\.0\.1|0\.0\.0\.0|::1)(:\d+)?\/?$/i.test(configured)
  ) {
    return configured.replace(/\/$/, "");
  }
  return "http://127.0.0.1:8000";
}

export const API_BASE = getApiBase();

export function downloadBlob(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function downloadTextFile(filename: string, text: string) {
  downloadBlob(filename, new Blob([text], { type: "text/plain;charset=utf-8" }));
}

interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  status: string;
  target_platform: string | null;
  target_audience: string | null;
  hashtags: string[] | null;
  genres: string[] | null;
  moods: string[] | null;
  language: string | null;
  region: string | null;
  latest_edit?: string | null;
  created_at: string;
  updated_at: string;
  uploads?: Upload[];
  scores?: Score[];
}

export interface Upload {
  id: string;
  content_type: string;
  original_filename: string;
  file_size_bytes: number;
  processing_status: string;
  stored?: boolean;
  created_at: string;
}

export interface Score {
  id: string;
  project_id?: string;
  model_version: string;
  trend_alignment: number;
  virality_probability: number;
  audience_fit: number;
  novelty: number;
  competitiveness: number;
  launch_timing: number;
  trend_creation_probability: number;
  overall_viability: number;
  confidence_lower: number;
  confidence_upper: number;
  explanations: Record<string, string[]> | null;
  recommendations: Record<string, string[]> | null;
  comparable_examples: { title: string; score: number; similarity: number; outcome?: string }[] | null;
  best_publish_window: { best_days: string[]; best_hours: string } | null;
  best_platforms: { rankings: { platform: string; fit_score: number; selected?: boolean }[] } | null;
  models_used: string[] | null;
  feature_importance: { feature: string; importance: number; direction: string }[] | null;
  scored_at: string;
}

export interface TrendSignal {
  id: string;
  source: string;
  category: string | null;
  topic: string;
  region: string | null;
  signal_type: string;
  velocity: number;
  volume: number;
  captured_at: string;
  raw_data?: Record<string, unknown> | null;
  trend_score?: number | null;
}

export interface TrendEngagement {
  views: number;
  likes: number;
  comments: number;
  saves: number;
  shares: number;
  metrics_note: string;
}

export interface TrendDetail {
  id: string;
  source: string;
  category: string | null;
  topic: string;
  region: string | null;
  signal_type: string;
  velocity: number;
  volume: number;
  trend_score: number;
  captured_at: string;
  raw_data?: Record<string, unknown> | null;
  engagement: TrendEngagement;
  related_news: { title: string; url?: string }[];
  data_points: {
    date: string;
    captured_at?: string;
    velocity: number;
    volume: number;
    score: number;
    signal_type?: string;
    source?: string;
    estimated?: boolean;
  }[];
}

export interface CreatorDashboard {
  total_projects: number;
  total_uploads: number;
  average_viability: number | null;
  best_project: Project | null;
  recent_scores: Score[];
  score_history: { date: string; score: number }[];
}

export interface MarketOverview {
  hot_trends: TrendSignal[];
  emerging_trends: TrendSignal[];
  declining_trends: TrendSignal[];
  top_categories: { category: string; count: number }[];
  regional_highlights: { region: string; count: number }[];
}

export interface AgentModelInfo {
  id: string;
  label: string;
  best_for: string;
}

export interface AgentStatus {
  configured: boolean;
  preferred_model: string;
  can_choose_model?: boolean;
  daily_limit: number;
  chats_used_today: number;
  chats_remaining_today: number;
  plan?: string;
  trial_limit?: number;
  trials_remaining?: number;
  groq_access?: "trial" | "platinum" | "radiant" | "locked" | string;
}

export interface SubscriptionStatus {
  plan: string;
  country: string;
  trial_limit: number;
  trial_uses: number;
  trials_remaining: number;
  trial_days?: number;
  groq_access: string;
  cancel_at_period_end?: boolean;
  current_period_end?: number | null;
  stripe_linked?: boolean;
}

export interface BillingCatalogue {
  checkout: boolean;
  activation: boolean;
  manage?: boolean;
  plans: Record<string, { amount: number; currency: string; interval: string; available: boolean }>;
}

export interface AgentChatMessage {
  role: string;
  content: string;
  model?: string | null;
  created_at?: string | null;
  filename?: string | null;
  file_id?: string | null;
}

export interface AgentChatResponse {
  thread_id: string;
  model: string;
  reply: string;
  messages: AgentChatMessage[];
  chats_remaining_today?: number | null;
  project_id?: string | null;
}

export interface AgentThread {
  thread_id: string | null;
  project_id: string | null;
  messages: AgentChatMessage[];
}

class ApiClient {
  private token: string | null = null;

  setToken(token: string | null) {
    this.token = token;
    if (typeof window !== "undefined") {
      if (token) {
        localStorage.setItem("swappy_token", token);
        const now = String(Date.now());
        localStorage.setItem("swappy_last_active", now);
        sessionStorage.setItem("swappy_last_active", now);
      } else {
        localStorage.removeItem("swappy_token");
        localStorage.removeItem("swappy_last_active");
        sessionStorage.removeItem("swappy_last_active");
      }
    }
  }

  getToken(): string | null {
    if (this.token) return this.token;
    if (typeof window !== "undefined") {
      this.token = localStorage.getItem("swappy_token");
    }
    return this.token;
  }

  async request<T>(
    path: string,
    options: RequestInit = {},
  ): Promise<T> {
    const isForm = typeof FormData !== "undefined" && options.body instanceof FormData;
    const headers: Record<string, string> = {
      ...(isForm ? {} : { "Content-Type": "application/json" }),
      ...((options.headers as Record<string, string>) || {}),
    };

    const token = this.getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;

    const res = await fetch(`${API_BASE}${path}`, { ...options, headers });

    if (!res.ok) {
      const error = await res
        .json()
        .catch(() => ({ detail: "Request failed" }));
      const detail = error.detail;
      const message =
        typeof detail === "string"
          ? detail
          : Array.isArray(detail)
            ? detail
                .map((item) =>
                  typeof item === "string"
                    ? item
                    : item?.msg || JSON.stringify(item),
                )
                .join("; ")
            : detail
              ? JSON.stringify(detail)
              : `HTTP ${res.status}`;
      if (res.status === 401 && typeof window !== "undefined") {
        void import("./session").then((mod) => mod.endSession());
      }
      throw new Error(message);
    }

    if (res.status === 204) return undefined as T;
    return res.json();
  }

  // Auth
  async register(data: {
    email: string;
    name: string;
    password: string;
    region?: string;
    language?: string;
  }): Promise<TokenResponse> {
    return this.request("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async touchSession(): Promise<{ ok: boolean }> {
    return this.request("/api/v1/auth/session/touch", { method: "POST" });
  }

  async login(email: string, password: string): Promise<TokenResponse> {
    return this.request("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
  }

  async socialLogin(provider: string, token: string): Promise<TokenResponse> {
    return this.request("/api/v1/auth/social", {
      method: "POST",
      body: JSON.stringify({ provider, token }),
    });
  }

  async getSocialProviders(): Promise<
    Record<string, { configured: boolean; authorize_url: string; redirect_uri?: string }>
  > {
    type ProviderInfo = {
      configured: boolean;
      authorize_url: string;
      redirect_uri?: string;
    };

    const payload = await this.request<
      Record<string, ProviderInfo> | { providers: Record<string, ProviderInfo> }
    >("/api/v1/auth/social/providers");

    if (
      payload &&
      typeof payload === "object" &&
      "providers" in payload &&
      payload.providers &&
      typeof payload.providers === "object"
    ) {
      return payload.providers as Record<string, ProviderInfo>;
    }

    return payload as Record<string, ProviderInfo>;
  }

  async phoneSendOtp(phone: string): Promise<{
    message: string;
    expires_in_seconds: number;
    phone?: string;
    delivery?: string;
    otp?: string;
    dev_otp?: string;
  }> {
    return this.request("/api/v1/auth/phone/send-otp", {
      method: "POST",
      body: JSON.stringify({ phone }),
    });
  }

  async phoneVerify(phone: string, code: string): Promise<TokenResponse> {
    return this.request("/api/v1/auth/phone/verify", {
      method: "POST",
      body: JSON.stringify({ phone, code }),
    });
  }

  async getMe(): Promise<User> {
    return this.request("/api/v1/auth/me");
  }

  async getSocialAccounts(): Promise<{ id: string; provider: string; provider_user_id: string; provider_email: string | null; provider_name: string | null; created_at: string }[]> {
    return this.request("/api/v1/auth/social/accounts");
  }

  async updateMe(data: Record<string, string>): Promise<User> {
    return this.request("/api/v1/auth/me", {
      method: "PUT",
      body: JSON.stringify(data),
    });
  }

  async setPassword(data: {
    new_password: string;
    current_password?: string;
  }): Promise<void> {
    return this.request("/api/v1/auth/set-password", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  // Projects
  async createProject(data: {
    name: string;
    description?: string;
    target_platform?: string;
    target_audience?: string;
  }): Promise<Project> {
    return this.request("/api/v1/projects/", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async getProjects(): Promise<Project[]> {
    return this.request("/api/v1/projects/");
  }

  async getProject(id: string): Promise<Project> {
    return this.request(`/api/v1/projects/${id}`);
  }

  async updateProjectMetadata(
    id: string,
    data: {
      name?: string;
      description?: string;
      target_platform?: string;
      target_audience?: string;
      hashtags?: string[];
      genres?: string[];
      moods?: string[];
      language?: string;
      region?: string;
    },
  ): Promise<Project> {
    return this.request(`/api/v1/projects/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  }

  async deleteProject(id: string): Promise<void> {
    return this.request(`/api/v1/projects/${id}`, { method: "DELETE" });
  }

  // Uploads
  async getPresignedUrl(data: {
    filename: string;
    content_type: string;
    file_size_bytes: number;
    project_id: string;
  }): Promise<{ upload_url: string; s3_key: string; upload_id: string }> {
    return this.request("/api/v1/uploads/presign", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async storeUploadFile(uploadId: string, file: File): Promise<Upload> {
    const body = new FormData();
    body.append("file", file, file.name);
    return this.request(`/api/v1/uploads/${uploadId}/file`, {
      method: "POST",
      body,
    });
  }

  async downloadUpload(uploadId: string, filename: string): Promise<void> {
    const token = this.getToken();
    const res = await fetch(`${API_BASE}/api/v1/uploads/${uploadId}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      const error = await res.json().catch(() => ({ detail: "Download failed" }));
      const detail = error.detail;
      throw new Error(typeof detail === "string" ? detail : "Download failed");
    }
    const blob = await res.blob();
    downloadBlob(filename || "upload", blob);
  }

  async completeUpload(data: {
    upload_id: string;
    content_type: string;
    metadata?: Record<string, unknown>;
  }): Promise<Upload> {
    return this.request("/api/v1/uploads/complete", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  // Scoring
  async analyzeProject(projectId: string): Promise<Score> {
    return this.request("/api/v1/scoring/analyze", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId }),
    });
  }

  async getScores(projectId: string): Promise<Score[]> {
    return this.request(`/api/v1/scoring/${projectId}/scores`);
  }

  async getLatestScore(projectId: string): Promise<Score> {
    return this.request(`/api/v1/scoring/${projectId}/latest`);
  }

  // Trends
  async getTrends(params?: {
    category?: string;
    region?: string;
    signal_type?: string;
    source?: string;
    limit?: number;
  }): Promise<TrendSignal[]> {
    const query = new URLSearchParams();
    if (params?.category) query.set("category", params.category);
    if (params?.region) query.set("region", params.region);
    if (params?.signal_type) query.set("signal_type", params.signal_type);
    if (params?.source) query.set("source", params.source);
    if (params?.limit) query.set("limit", String(params.limit));
    const qs = query.toString();
    return this.request(`/api/v1/trends/${qs ? `?${qs}` : ""}`);
  }

  async refreshTrends(force = true): Promise<{
    refreshed: boolean;
    reason: string;
    total: number;
    fetched: number;
    inserted: number;
    sources?: string[];
  }> {
    const qs = force ? "?force=true" : "";
    return this.request(`/api/v1/trends/refresh${qs}`, { method: "POST" });
  }

  async searchTrends(q: string): Promise<TrendSignal[]> {
    return this.request(
      `/api/v1/trends/search?q=${encodeURIComponent(q)}`,
    );
  }

  async getTrendHeatmap(): Promise<
    { region: string; count: number; avg_velocity: number }[]
  > {
    return this.request("/api/v1/trends/heatmap");
  }

  async getTrendTrajectory(
    topic: string,
  ): Promise<{
    topic: string;
    trend?: TrendSignal | null;
    engagement?: TrendEngagement;
    related_news?: { title: string; url?: string }[];
    data_points: TrendDetail["data_points"];
  }> {
    return this.request(
      `/api/v1/trends/${encodeURIComponent(topic)}/trajectory`,
    );
  }

  async getTrendDetail(topic: string): Promise<TrendDetail> {
    return this.request(
      `/api/v1/trends/detail/${encodeURIComponent(topic)}`,
    );
  }

  // Dashboard
  async getCreatorDashboard(): Promise<CreatorDashboard> {
    return this.request("/api/v1/dashboard/creator");
  }

  async getMarketOverview(): Promise<MarketOverview> {
    return this.request("/api/v1/dashboard/market");
  }

  async getSubscription(): Promise<SubscriptionStatus> {
    return this.request("/api/v1/subscriptions/me");
  }

  async getBilling(): Promise<BillingCatalogue> {
    return this.request("/api/v1/subscriptions/billing");
  }

  async startCheckout(data: { plan: string; country: string }): Promise<{ url: string }> {
    return this.request("/api/v1/subscriptions/checkout", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async confirmCheckout(sessionId: string): Promise<SubscriptionStatus> {
    return this.request("/api/v1/subscriptions/confirm", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId }),
    });
  }

  async cancelSubscription(): Promise<SubscriptionStatus> {
    return this.request("/api/v1/subscriptions/cancel", { method: "POST" });
  }

  async resumeSubscription(): Promise<SubscriptionStatus> {
    return this.request("/api/v1/subscriptions/resume", { method: "POST" });
  }

  async openBillingPortal(): Promise<{ url: string }> {
    return this.request("/api/v1/subscriptions/portal", { method: "POST" });
  }

  // Studio Agents (shared Groq key on the API host)
  async getAgentModels(): Promise<AgentModelInfo[]> {
    return this.request("/api/v1/agents/models");
  }

  async getAgentStatus(): Promise<AgentStatus> {
    return this.request("/api/v1/agents/status");
  }

  async updateAgentSettings(data: {
    preferred_model?: string;
  }): Promise<AgentStatus> {
    return this.request("/api/v1/agents/settings", {
      method: "PUT",
      body: JSON.stringify(data),
    });
  }

  async agentChat(data: {
    message: string;
    model?: string;
    project_id?: string;
    include_trends?: boolean;
    thread_id?: string;
  }): Promise<AgentChatResponse> {
    return this.request("/api/v1/agents/chat", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async agentChatMedia(form: FormData): Promise<AgentChatResponse> {
    return this.request("/api/v1/agents/chat/media", {
      method: "POST",
      body: form,
    });
  }

  async getAgentThread(): Promise<AgentThread> {
    return this.request("/api/v1/agents/thread");
  }

  async clearAgentThread(): Promise<AgentThread> {
    return this.request("/api/v1/agents/thread/clear", { method: "POST" });
  }

  async downloadAgentFile(fileId: string, filename: string): Promise<void> {
    const token = this.getToken();
    const res = await fetch(`${API_BASE}/api/v1/agents/files/${fileId}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      const error = await res.json().catch(() => ({ detail: "Download failed" }));
      const detail = error.detail;
      throw new Error(typeof detail === "string" ? detail : "Download failed");
    }
    downloadBlob(filename || "upload", await res.blob());
  }
}

export const api = new ApiClient();
