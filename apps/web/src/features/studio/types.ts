/** Mirrors apps/api/studio/schemas.py and the responses in apps/api/routers/studio.py. */

export type Mode = "economy" | "professional" | "cinematic";
export type UploadRole = "footage" | "product" | "character" | "reference" | "music" | "voiceover" | "sfx";
export type Kind = "video" | "image" | "audio";
export type TextStyle = "hook" | "title" | "lower_third" | "cta" | "label";

export interface Grade {
  exposure: number;
  contrast: number;
  saturation: number;
  warmth: number;
  tint: number;
  highlights: number;
  shadows: number;
  grain: number;
  vignette: number;
  sharpen: number;
}

export interface Scene {
  id: string;
  title: string;
  shot: { description: string; shot_type: string; lens_mm: number; lighting: string; sound: string };
  asset_id: string | null;
  generation: { task: string; prompt: string; status: "needed" | "done" } | null;
  source_in: number;
  duration: number;
  speed: number;
  fit: "cover" | "blur";
  motion: { preset: string; strength: number; focus_x: number; focus_y: number };
  look: string | null;
  grade: Grade;
  stabilise: boolean;
  chroma_key: { color: string; background_asset_id: string | null } | null;
  audio: { gain_db: number; mute: boolean; enhance_voice: boolean };
  transition_out: { type: string; duration: number };
}

export interface Timeline {
  output: "video" | "image" | "carousel";
  aspect: string;
  fps: number;
  look: string;
  grade: Grade;
  scenes: Scene[];
  cutaways: { id: string; asset_id: string; start: number; duration: number }[];
  text: TextItem[];
  audio: {
    id: string;
    role: "music" | "sfx" | "ambience" | "voiceover";
    asset_id: string | null;
    synth: string | null;
    start: number;
    duration: number | null;
    gain_db: number;
    source_in: number;
    loop: boolean;
  }[];
  captions: { enabled: boolean; style: "clean" | "bold" | "highlight" };
  levels: { original: number; music: number };
}

export interface Asset {
  id: string;
  role: UploadRole | "generated" | "render";
  filename: string;
  mime: string;
  size_bytes: number;
  info: { kind: Kind; duration: number; width: number; height: number; has_audio: boolean; fps: number; loudness_lufs: number | null; brightness: number | null };
  has_transcript: boolean;
  consent_confirmed: boolean;
  url: string;
  poster_url: string | null;
  provenance: { version_id?: string; quality?: "preview" | "final"; simulated?: boolean; contains_ai_media?: boolean; provider?: string; model?: string; endpoint?: string; prompt?: string; cost_usd?: number; fallback_reason?: string; licence?: string; creator?: string; source_url?: string };
  created_at: string;
}

export type EditOp = { op: string; [field: string]: unknown };

export interface Check {
  id: string;
  label: string;
  basis: "measured" | "guideline" | "model_opinion";
  status: "pass" | "warn" | "fail";
  value: string;
  advice: string;
  fix: EditOp | null;
}

export interface Job {
  id: string;
  kind: "render" | "generate" | "analyse";
  version_id: string;
  state: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  stage: string;
  progress: number;
  error: string;
  params: { quality?: "preview" | "final"; counts_as_video?: boolean };
  result: {
    asset_ids?: string[];
    report?: { checks: Check[]; prediction_note: string };
    rendered?: string[];
    reused?: string[];
  };
}

export interface StudioState {
  project: {
    id: string;
    title: string;
    mode: Mode;
    messages: ChatMessage[];
    metadata: Metadata;
    pending_action: { id: string; summary: string } | null;
    updated_at: string;
    brief: { concept: string; hook: string; audience: string; platform: string; planned_by: string } | null;
    approved_budget_usd: number;
    committed_usd: number;
    can_undo: boolean;
    can_redo: boolean;
  };
  version: { id: string; number: number; summary: string; timeline: Timeline } | null;
  layout: { scene_id: string; start: number; seconds: number }[];
  total_seconds: number;
  ready_to_render: boolean;
  assets: Asset[];
  renders: Asset[];
  versions: { id: string; number: number; summary: string; created_at: string; current: boolean }[];
  jobs: Job[];
  captions: { start: number; end: number; text: string }[];
  ai_operations: AIOperation[];
  analyses: Analysis[];
  generations: { id: string; task: string; provider: string; model: string; state: string; cost_usd: number; error: string; asset_id: string | null; created_at: string }[];
  quote: {
    lines: {
      scene_id: string;
      title: string;
      model: string;
      seconds: number;
      resolution: string;
      usd: number;
      simulated: boolean;
      problem: string;
      model_id: string;
      provider: string;
    }[];
    total_usd: number;
    ready: boolean;
    simulated: boolean;
    remaining_usd: number | null;
    draft_available: boolean;
    draft: boolean;
  };
  /** Only on the response to a direct edit. */
  notes?: string[];
}

export interface ProjectRow {
  id: string;
  title: string;
  mode: Mode;
  created_at: string;
  updated_at: string;
  status: "empty" | "draft" | "needs_generation" | "exported";
  output: Timeline["output"] | null;
  aspect: string | null;
  seconds: number;
  thumbnail_url: string | null;
}

export interface Capabilities {
  rendering: boolean;
  storage: boolean;
  generation: "connected" | "simulated" | "off";
  generation_models: string[];
  assistant: boolean;
  looks: { id: string; label: string; description: string }[];
  aspects: string[];
  sounds: { id: string; label: string }[];
  max_upload_mb: number;
  ai: AIOptions;
  music_discovery: boolean;
  tokens_left: number | null;
  platforms: { id: string; label: string; aspects: string[]; max_seconds: number; notes: string }[];
  publishing: { connected: string[]; note: string };
}

export interface TextItem {
  id: string;
  scene_id: string;
  text: string;
  style: TextStyle;
  offset: number;
  duration: number;
  x: number | null;
  y: number | null;
}

export interface ChatMessage {
  role: "user" | "studio";
  text: string;
  at: string;
  model?: string;
  provider?: string;
  tools?: string[];
  open?: "analysis" | "generate" | "export" | "publish";
  version_id?: string;
}

export interface Metadata {
  title: string;
  description: string;
  hashtags: string[];
  category: string;
  platform: string;
  audience: string;
  region: string;
  language: string;
  objective: string;
  niche: string;
  brand: string;
  draft_generation: boolean;
}

export interface AIOperation {
  id: string;
  capability: string;
  stage: string;
  requested_model: string;
  resolved_model: string;
  provider: string;
  provider_label: string;
  actual_model: string;
  model_label: string;
  status: "succeeded" | "failed" | "unavailable";
  duration_ms: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  fallback_reason: string;
  error: string;
  created_at: string;
}

export interface AIOptions {
  tier: string;
  tier_label: string;
  premium: boolean;
  analysis_depth: "basic" | "standard" | "premium" | "business";
  choose_model: boolean;
  chat_models: { id: string; label: string; note: string }[];
  selected_model: string;
  daily_analyses: number;
  voiceover: boolean;
  agent_tools: "basic" | "full";
  routes: { capability: string; label: string; model: string; model_label: string; provider: string; status: string; note: string }[];
}

export type Basis = "measured" | "estimated" | "ai";
export interface Finding {
  text: string;
  start: number | null;
  basis: Basis;
}
export interface Recommendation {
  id: string;
  title: string;
  detail: string;
  evidence: string;
  why: string;
  priority: "high" | "medium" | "low";
  dimension: string;
  start: number | null;
  end: number | null;
  basis: Basis;
  action: { label: string; ops: EditOp[]; metadata: Record<string, unknown> } | null;
}
export interface Section {
  id: string;
  label: string;
  text: string;
  basis: Basis;
}
export interface Report {
  depth: AIOptions["analysis_depth"];
  coverage: "full_media" | "sampled" | "measured_only";
  coverage_note: string;
  readiness: number;
  readiness_label: string;
  summary: string;
  platform: string;
  duration: number;
  dimensions: { id: string; label: string; score: number | null; summary: string; basis: Basis; metrics: { label: string; value: string; meaning: string; basis: Basis }[] }[];
  sections: Section[];
  business: Section[];
  strengths: Finding[];
  weaknesses: Finding[];
  retention_risks: Finding[];
  recommendations: Recommendation[];
  hooks: string[];
  titles: string[];
  captions: string[];
  plan: string[];
  transcript: { start: number; end: number; text: string }[];
  activity: number[];
  activity_step: number;
  missing: string[];
  confidence: "low" | "medium" | "high";
  limitations: string[];
  stages: { stage: string; by: string; provider: string; model?: string }[];
}
export interface Analysis {
  id: string;
  version_id: string;
  version_number: number;
  depth: string;
  stale: boolean;
  applied: string[];
  created_at: string;
  report: Report;
}

export interface MusicTrack {
  id: string;
  title: string;
  creator: string;
  licence: string;
  seconds: number;
  preview_url: string;
  source_url: string;
  source: string;
  credit?: boolean;
}

export interface CreateRequest {
  kind: "text_to_video" | "image_to_video" | "text_to_image" | "image_edit" | "video_edit" | "sequence";
  prompt: string;
  preset: string;
  style: string;
  framing: string;
  movement: string;
  lighting: string;
  look: string;
  rhythm: string;
  seconds: number;
  aspect: string;
  audio_style: string;
  brand: string;
  reference_ids: string[];
  inspiration_id?: string | null;
  scene_id?: string | null;
}

export const isActive = (job: Job) => job.state === "queued" || job.state === "running";
