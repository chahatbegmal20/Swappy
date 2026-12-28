import { api, API_BASE, downloadTextFile } from "@/lib/api";
import type {
  AIOptions, Asset, Capabilities, CreateRequest, EditOp, Metadata, Mode, MusicTrack, ProjectRow, StudioState, UploadRole,
} from "./types";

const ROOT = "/api/v1/studio";

function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  return api.request<T>(`${ROOT}${path}`, {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

/** The API returns signed paths, because <img> and <video> can't send a token. */
export function mediaUrl(path: string, download = false) {
  return `${API_BASE}/api/v1${path}${download ? "&download=1" : ""}`;
}

export const studio = {
  capabilities: () => send<Capabilities>("GET", "/capabilities"),
  list: () => send<ProjectRow[]>("GET", "/projects"),
  create: (mode: Mode, title?: string) => send<StudioState>("POST", "/projects", { mode, ...(title ? { title } : {}) }),
  get: (id: string) => send<StudioState>("GET", `/projects/${id}`),
  change: (id: string, body: { title?: string; mode?: Mode; metadata?: Metadata }) => send<StudioState>("PATCH", `/projects/${id}`, body),
  remove: (id: string) => send<void>("DELETE", `/projects/${id}`),
  message: (id: string, text: string, model?: string) =>
    send<StudioState>("POST", `/projects/${id}/messages`, { text, ...(model ? { model } : {}) }),
  chooseModel: (model: string) => send<AIOptions>("PUT", "/ai/model", { model }),
  place: (id: string, assetIds: string[], output?: "video" | "image") =>
    send<StudioState>("POST", `/projects/${id}/place`, { asset_ids: assetIds, ...(output ? { output } : {}) }),
  createMedia: (id: string, body: CreateRequest) => send<StudioState>("POST", `/projects/${id}/create`, body),
  voiceover: (id: string, text: string, voice: string) => send<StudioState>("POST", `/projects/${id}/voiceover`, { text, voice }),
  findMusic: (q: string) => send<MusicTrack[]>("GET", `/music?q=${encodeURIComponent(q)}`),
  addMusic: (id: string, trackId: string) => send<StudioState>("POST", `/projects/${id}/music`, { track_id: trackId }),
  clips: (id: string, assetId: string, count: number, length: number) =>
    send<{ start: number; end: number }[]>("GET", `/projects/${id}/assets/${assetId}/clips?count=${count}&length=${length}`),
  confirm: (id: string, actionId: string, accept: boolean) => send<StudioState>("POST", `/projects/${id}/confirm`, { id: actionId, accept }),
  analyse: (id: string, basic = false) => send<StudioState>("POST", `/projects/${id}/analyses`, { basic }),
  apply: (id: string, analysisId: string, ids: string[]) => send<StudioState>("POST", `/projects/${id}/analyses/${analysisId}/apply`, { ids }),
  edit: (id: string, ops: EditOp[]) => send<StudioState>("POST", `/projects/${id}/edits`, { ops }),
  setMedia: (id: string, sceneId: string, assetId: string) =>
    send<StudioState>("PUT", `/projects/${id}/scenes/${sceneId}/media`, { asset_id: assetId }),
  undo: (id: string) => send<StudioState>("POST", `/projects/${id}/undo`),
  redo: (id: string) => send<StudioState>("POST", `/projects/${id}/redo`),
  restore: (id: string, versionId: string) => send<StudioState>("POST", `/projects/${id}/versions/${versionId}/restore`),
  generate: (id: string, usd: number) => send<StudioState>("POST", `/projects/${id}/generate`, { approve_usd: usd }),
  render: (id: string, quality: "preview" | "final") => send<StudioState>("POST", `/projects/${id}/render`, { quality }),
  cancel: (id: string, jobId: string) => send<StudioState>("POST", `/projects/${id}/jobs/${jobId}/cancel`),
  changeAsset: (id: string, assetId: string, body: { role?: UploadRole; consent_confirmed?: boolean }) =>
    send<Asset>("PATCH", `/projects/${id}/assets/${assetId}`, body),
  deleteAsset: (id: string, assetId: string) => send<void>("DELETE", `/projects/${id}/assets/${assetId}`),

  async captions(id: string, title: string) {
    const res = await fetch(`${API_BASE}${ROOT}/projects/${id}/captions.srt`, {
      headers: { Authorization: `Bearer ${api.getToken() ?? ""}` },
    });
    if (!res.ok) {
      const problem = await res.json().catch(() => null);
      throw new Error(problem?.detail ?? "The captions couldn't be downloaded.");
    }
    downloadTextFile(`${title}.srt`, await res.text());
  },

  /** XMLHttpRequest because fetch can't report upload progress. */
  upload(id: string, file: File, role: UploadRole, consent: boolean, onProgress: (fraction: number) => void) {
    return new Promise<Asset>((resolve, reject) => {
      const form = new FormData();
      form.append("file", file, file.name);
      form.append("role", role);
      form.append("consent_confirmed", String(consent));
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}${ROOT}/projects/${id}/assets`);
      xhr.setRequestHeader("Authorization", `Bearer ${api.getToken() ?? ""}`);
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
      xhr.onerror = () => reject(new Error(`${file.name} didn't upload. Check your connection and try again.`));
      xhr.onload = () => {
        let body: { detail?: unknown } | null = null;
        try {
          body = JSON.parse(xhr.responseText);
        } catch {
          // Handled below: a reply that isn't JSON is an error.
        }
        if (xhr.status >= 200 && xhr.status < 300 && body) resolve(body as Asset);
        else reject(new Error(typeof body?.detail === "string" ? `${file.name}: ${body.detail}` : `${file.name} didn't upload.`));
      };
      xhr.send(form);
    });
  },
};
