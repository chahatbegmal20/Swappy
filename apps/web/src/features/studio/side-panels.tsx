"use client";

import { useRef, useState } from "react";
import { AlertTriangle, Check as CheckIcon, Music, Trash2, Upload, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { mediaUrl, studio } from "./client";
import { Panel, Progress, Select, Toggle } from "./controls";
import { isActive, type Asset, type Capabilities, type Check, type Mode, type StudioState, type UploadRole } from "./types";
import type { StudioApi } from "./use-studio";

interface Props {
  state: StudioState;
  api: StudioApi;
}

const ROLES: { id: UploadRole; label: string }[] = [
  { id: "footage", label: "My footage or photo" },
  { id: "product", label: "Product to show" },
  { id: "character", label: "Person or character" },
  { id: "reference", label: "Style reference only" },
  { id: "music", label: "Music" },
  { id: "voiceover", label: "Voiceover" },
  { id: "sfx", label: "Sound effect" },
];
const SOUND_ROLES = ["music", "voiceover", "sfx"];

export function FilesPanel({ state, api, capabilities }: Props & { capabilities?: Capabilities }) {
  const picker = useRef<HTMLInputElement>(null);
  const [role, setRole] = useState<UploadRole>("footage");
  const [consent, setConsent] = useState(false);
  const [over, setOver] = useState(false);
  const sound = SOUND_ROLES.includes(role);
  const add = (files: FileList | null) => files?.length && api.upload([...files], role, consent);

  return (
    <div className="space-y-4">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          void add(e.dataTransfer.files);
        }}
        className={cn("space-y-4 rounded-2xl border border-dashed p-4", over ? "border-champagne bg-champagne/5" : "border-atelier")}
      >
        <Select
          label="What are you adding?"
          value={role}
          options={ROLES}
          onChange={(v) => setRole(v as UploadRole)}
          hint={role === "reference" ? "Guides the pace and style. Its pictures and sound are never used in your video." : undefined}
        />
        {!sound && role !== "reference" && (
          <Toggle label="I own this, and anyone shown has agreed to AI changes. Only needed for AI changes." checked={consent} onChange={setConsent} />
        )}
        <input
          ref={picker}
          type="file"
          multiple
          accept={sound ? "audio/*,video/*" : role === "reference" ? "video/*,image/*" : "image/*,video/*"}
          className="hidden"
          onChange={(e) => {
            void add(e.target.files);
            e.target.value = "";
          }}
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="secondary" disabled={!!api.busy} onClick={() => picker.current?.click()}>
            <Upload className="h-4 w-4" />
            Choose files
          </Button>
          <span className="text-xs text-muted-atelier">or drop them here, up to {capabilities?.max_upload_mb ?? 300} MB each</span>
        </div>
        {api.uploading && (
          <Progress value={api.uploading.fraction} label={api.uploading.fraction < 1 ? api.uploading.name : `Checking ${api.uploading.name}`} />
        )}
      </div>
      {!state.assets.length ? (
        <p className="py-6 text-center text-sm text-muted-atelier">No files yet.</p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2">
          {state.assets.map((a) => (
            <FileCard key={a.id} asset={a} state={state} api={api} />
          ))}
        </ul>
      )}
    </div>
  );
}

function FileCard({ asset, state, api }: Props & { asset: Asset }) {
  const id = state.project.id;
  const own = asset.role !== "generated";
  const picture = asset.info.kind !== "audio";
  const isMusic = state.version?.timeline.audio.some((a) => a.role === "music" && a.asset_id === asset.id);
  return (
    <li className="flex gap-3 rounded-xl border border-atelier bg-surface/60 p-3">
      <span className="flex h-16 w-16 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-canvas text-muted-atelier">
        {asset.poster_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={mediaUrl(asset.poster_url)} alt="" className="h-full w-full object-cover" />
        ) : (
          <Music className="h-5 w-5" />
        )}
      </span>
      <div className="min-w-0 flex-1 space-y-2">
        <div>
          <p className="truncate text-sm text-pearl">{asset.filename}</p>
          <p className="text-xs text-muted-atelier">
            {own ? ROLES.find((r) => r.id === asset.role)?.label : asset.provenance.simulated ? "Test placeholder" : "Made with AI"}
            {asset.info.duration ? ` · ${asset.info.duration.toFixed(1)} s` : ""}
            {picture ? ` · ${asset.info.width} × ${asset.info.height}` : ""}
          </p>
        </div>
        {own && picture && asset.role !== "reference" && (
          <Toggle
            label={<span className="text-xs text-muted-atelier">AI changes allowed</span>}
            checked={asset.consent_confirmed}
            disabled={!!api.busy}
            onChange={(consent_confirmed) => api.run("Saving", () => studio.changeAsset(id, asset.id, { consent_confirmed }))}
          />
        )}
        <div className="flex flex-wrap gap-1">
          {asset.info.has_audio && !picture && asset.role !== "reference" && state.version?.timeline.output === "video" && !isMusic && (
            <Button size="sm" variant="secondary" disabled={!!api.busy} onClick={() => api.edit({ op: "set_music", asset_id: asset.id })}>
              Use as music
            </Button>
          )}
          <Button
            size="sm"
            variant="ghost"
            aria-label={`Delete ${asset.filename}`}
            disabled={!!api.busy}
            onClick={() => api.run("Deleting", () => studio.deleteAsset(id, asset.id))}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </li>
  );
}

const BASIS: Record<Check["basis"], string> = { measured: "Measured", guideline: "Guideline", model_opinion: "AI opinion" };

export function ChecksPanel({ state, api }: Props) {
  const job = state.jobs.find((j) => j.kind === "render" && j.state === "succeeded" && j.version_id === state.version?.id);
  const report = job?.result.report;
  if (!report) return <p className="py-10 text-center text-sm text-muted-atelier">Checks appear once this version has a preview.</p>;
  return (
    <div className="space-y-4">
      <ul className="divide-y divide-[color:var(--border)] rounded-2xl border border-atelier bg-surface/60">
        {report.checks.map((c) => (
          <li key={c.id} className="flex gap-3 px-4 py-3">
            <span className="mt-0.5">
              {c.status === "pass" ? (
                <CheckIcon className="h-4 w-4 text-[#6f9b7a]" aria-label="Good" />
              ) : c.status === "warn" ? (
                <AlertTriangle className="h-4 w-4 text-champagne" aria-label="Worth a look" />
              ) : (
                <XCircle className="h-4 w-4 text-[#b45a5a]" aria-label="Problem" />
              )}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-pearl">
                <span>
                  {c.label}: <span className="text-muted-atelier">{c.value}</span>
                </span>
                <Badge>{BASIS[c.basis]}</Badge>
              </div>
              {c.advice && <p className="mt-1 text-xs leading-relaxed text-muted-atelier">{c.advice}</p>}
              {c.fix && (
                <Button size="sm" variant="secondary" className="mt-2" disabled={!!api.busy} onClick={() => c.fix && api.edit(c.fix)}>
                  Fix this
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {report.prediction_note && <p className="text-xs leading-relaxed text-muted-atelier">{report.prediction_note}</p>}
    </div>
  );
}

export function HistoryPanel({ state, api }: Props) {
  const id = state.project.id;
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <Panel title="Versions" hint="Every change is kept. Restoring adds a new version, so nothing is lost.">
        {!state.versions.length && <p className="text-sm text-muted-atelier">No versions yet.</p>}
        <ol className="max-h-96 space-y-3 overflow-y-auto">
          {state.versions.map((v) => (
            <li key={v.id} className="flex items-start justify-between gap-3 text-sm">
              <div className="min-w-0">
                <p className="text-pearl">
                  {v.number}. {v.summary}
                </p>
                <p className="text-xs text-muted-atelier">{new Date(v.created_at).toLocaleString("en-AU")}</p>
              </div>
              {v.current ? (
                <Badge variant="success">Current</Badge>
              ) : (
                <Button size="sm" variant="ghost" disabled={!!api.busy} onClick={() => api.run("Restoring", () => studio.restore(id, v.id))}>
                  Restore
                </Button>
              )}
            </li>
          ))}
        </ol>
      </Panel>
      <Panel title="Project">
        <form
          key={state.project.title}
          className="flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const title = String(new FormData(e.currentTarget).get("title")).trim();
            if (title) void api.run("Saving", () => studio.change(id, { title }));
          }}
        >
          <label className="flex-1 text-xs text-muted-atelier">
            Name
            <input
              name="title"
              required
              maxLength={120}
              defaultValue={state.project.title}
              className="mt-1.5 w-full rounded-lg border border-atelier bg-surface px-3 py-2 text-sm text-pearl"
            />
          </label>
          <Button size="sm" type="submit" variant="secondary" className="h-9" disabled={!!api.busy}>
            Save
          </Button>
        </form>
        <Select
          label="AI quality"
          value={state.project.mode}
          disabled={!!api.busy}
          options={[
            { id: "economy", label: "Economy: lowest cost" },
            { id: "professional", label: "Professional: better detail" },
            { id: "cinematic", label: "Cinematic: best models, highest cost" },
          ]}
          onChange={(mode) => api.run("Saving", () => studio.change(id, { mode: mode as Mode }))}
          hint="Only affects shots made by AI. You always see the cost first."
        />
      </Panel>
    </div>
  );
}

const money = (usd: number) => `US$${usd.toFixed(2)}`;

/** Shows what generation will cost and asks before anything is spent. */
export function QuotePanel({ state, api, capabilities }: Props & { capabilities?: Capabilities }) {
  const { lines, total_usd, simulated } = state.quote;
  const possible = lines.filter((l) => !l.problem);
  if (!lines.length || state.jobs.some((j) => j.kind === "generate" && isActive(j))) return null;
  const shots = (n: number) => `${n} ${n === 1 ? "shot" : "shots"}`;

  if (!possible.length) {
    return (
      <section className="rounded-2xl border border-champagne/35 bg-champagne/5 p-4 text-sm text-pearl">
        <p>
          {shots(lines.length)} still {lines.length === 1 ? "needs" : "need"} a picture.
        </p>
        <p className="mt-1 text-muted-atelier">
          {capabilities?.generation === "off"
            ? "AI video isn't connected yet. Add your own clip or photo to each scene in the storyboard."
            : "No connected model can make these. Add your own clips, or change the shots."}
        </p>
      </section>
    );
  }
  return (
    <section className="rounded-2xl border border-champagne/35 bg-champagne/5 p-4">
      <h3 className="font-display text-lg text-pearl">{simulated ? "Make test placeholders" : `Make ${shots(possible.length)} with AI`}</h3>
      {simulated && (
        <p className="mt-1 text-sm text-muted-atelier">
          No AI video service is connected, so these will be labelled test patterns, not real footage. They cost nothing.
        </p>
      )}
      <ul className="mt-3 space-y-1.5 text-sm">
        {lines.map((l) => (
          <li key={l.scene_id} className="flex justify-between gap-3 text-pearl">
            <span className="min-w-0 truncate">
              {l.title}
              <span className="text-muted-atelier">
                {" "}
                · {l.problem || [l.model, l.seconds ? `${l.seconds} s` : "", l.resolution].filter(Boolean).join(" · ")}
              </span>
            </span>
            {!l.problem && <span className="tabular-nums">{money(l.usd)}</span>}
          </li>
        ))}
      </ul>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-atelier">
          Most it can cost: <span className="text-pearl">{money(total_usd)}</span>
          {state.project.committed_usd > 0 && ` · ${money(state.project.committed_usd)} used on this project so far`}
        </p>
        <Button disabled={!!api.busy} onClick={() => api.run("Starting", () => studio.generate(state.project.id, total_usd))}>
          {simulated ? "Make placeholders" : `Approve ${money(total_usd)} and make`}
        </Button>
      </div>
    </section>
  );
}
