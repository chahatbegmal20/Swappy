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
  motion: { preset: string; strength: number };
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
  text: { id: string; scene_id: string; text: string; style: TextStyle; offset: number; duration: number }[];
  audio: {
    id: string;
    role: "music" | "sfx" | "ambience" | "voiceover";
    asset_id: string | null;
    synth: string | null;
    start: number;
    duration: number | null;
    gain_db: number;
  }[];
  captions: { enabled: boolean; style: "clean" | "bold" | "highlight" };
}

export interface Asset {
  id: string;
  role: UploadRole | "generated" | "render";
  filename: string;
  mime: string;
  size_bytes: number;
  info: { kind: Kind; duration: number; width: number; height: number; has_audio: boolean };
  has_transcript: boolean;
  consent_confirmed: boolean;
  url: string;
  poster_url: string | null;
  provenance: { version_id?: string; quality?: "preview" | "final"; simulated?: boolean; contains_ai_media?: boolean };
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
  kind: "render" | "generate";
  version_id: string;
  state: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  stage: string;
  progress: number;
  error: string;
  params: { quality?: "preview" | "final" };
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
    messages: { role: "user" | "studio"; text: string; at: string }[];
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
    }[];
    total_usd: number;
    ready: boolean;
    simulated: boolean;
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
}

export const isActive = (job: Job) => job.state === "queued" || job.state === "running";
