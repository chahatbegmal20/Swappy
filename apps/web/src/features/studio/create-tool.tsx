"use client";

import { useRef, useState } from "react";
import { Sparkles, Upload } from "lucide-react";
import { cn } from "@/lib/utils";
import { studio } from "./client";
import { useEditor } from "./editor-context";
import { MOTIONS, Thumb, usable } from "./tools";
import { isActive, type CreateRequest, type Mode } from "./types";
import { Bar, Btn, Chips, Group, opts, Pick, Switch, Text, tokenLabel } from "./ui";

const KINDS: { id: CreateRequest["kind"]; label: string; hint: string }[] = [
  { id: "text_to_video", label: "Video", hint: "One shot from a description" },
  { id: "image_to_video", label: "Animate photo", hint: "Bring one of your photos to life" },
  { id: "sequence", label: "Full video", hint: "A planned multi-shot edit" },
  { id: "text_to_image", label: "Image", hint: "A still from a description" },
  { id: "image_edit", label: "Edit image", hint: "Change something in a photo" },
  { id: "video_edit", label: "Edit video", hint: "Change something in a clip" },
];
const PRESETS = [
  { id: "cinematic", label: "Cinematic" },
  { id: "product_photo", label: "Product photo" },
  { id: "product_ad", label: "Product ad" },
  { id: "social", label: "Social clip" },
  { id: "promo", label: "Promo" },
  { id: "ugc", label: "Creator UGC" },
];
const FRAMING = opts(["establishing", "wide", "medium", "close_up", "extreme_close_up", "macro", "over_the_shoulder", "pov", "tracking", "orbit", "aerial"]);

export const blankCreate = (): CreateRequest => ({
  kind: "text_to_video", prompt: "", preset: "cinematic", style: "", framing: "medium", movement: "push_in", lighting: "", look: "none",
  rhythm: "steady", seconds: 5, aspect: "9:16", audio_style: "", brand: "", reference_ids: [], inspiration_id: null, scene_id: null,
});

export function CreateTool() {
  const { state, api, id, caps, timeline, createSeed, openDialog } = useEditor();
  const [r, setR] = useState<CreateRequest>(() => ({
    ...blankCreate(),
    aspect: timeline && timeline.aspect !== "original" ? timeline.aspect : "9:16",
    brand: state.project.metadata.brand.slice(0, 400),
    ...createSeed,
  }));
  const [more, setMore] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const set = <K extends keyof CreateRequest>(k: K, v: CreateRequest[K]) => setR((p) => ({ ...p, [k]: v }));
  const image = r.kind === "text_to_image" || r.kind === "image_edit";
  const needs = r.kind === "video_edit" ? "video" : r.kind === "image_to_video" || r.kind === "image_edit" ? "image" : null;
  const editing = r.kind === "image_edit" || r.kind === "video_edit";
  const pool = state.assets.filter((a) => usable(a) && a.info.kind === (needs ?? "image"));
  const refs = pool.filter((a) => r.reference_ids.includes(a.id));
  const unconsented = refs.filter((a) => a.role !== "generated" && a.role !== "product" && !a.consent_confirmed);
  const muses = state.assets.filter((a) => a.info.kind !== "audio");
  const route = caps?.ai.routes.find((x) => x.capability === (image ? "image_generation" : "video_generation"));
  const replaces = !!timeline && (r.kind === "sequence" || (timeline.output !== "video" && !image && !r.scene_id));
  const max = r.kind === "sequence" ? 60 : r.kind === "video_edit" ? 10 : 15;
  const seconds = Math.min(max, Math.max(3, r.seconds));
  const job = state.jobs.find((j) => j.kind === "generate" && isActive(j));
  const failed = state.jobs.find((j) => j.kind === "generate");
  const platform = caps?.platforms.find((p) => p.id === state.project.metadata.platform);

  function kind(k: CreateRequest["kind"]) {
    setR((p) => ({ ...p, kind: k, reference_ids: [], scene_id: null, seconds: k === "sequence" ? 15 : Math.min(p.seconds, 10) }));
  }
  function toggle(aid: string) {
    set("reference_ids", r.reference_ids.includes(aid) ? r.reference_ids.filter((x) => x !== aid) : editing ? [aid] : [...r.reference_ids, aid].slice(0, 6));
  }
  async function submit() {
    const body: CreateRequest = { ...r, prompt: r.prompt.trim(), seconds, reference_ids: r.kind === "sequence" ? [] : refs.map((a) => a.id) };
    if (await api.run("Planning", () => studio.createMedia(id, body))) openDialog("generate");
  }

  return (
    <>
      {(job || state.quote.lines.length > 0) && (
        <Group title="Waiting shots">
          {job ? (
            <Bar value={job.progress} label={job.stage || "Generating"} />
          ) : (
            <Btn tone="primary" className="w-full" onClick={() => openDialog("generate")}>
              Review {state.quote.lines.length} {state.quote.lines.length === 1 ? "shot" : "shots"} · {tokenLabel(state.quote.total_usd)}
            </Btn>
          )}
        </Group>
      )}
      {failed?.state === "failed" && !job && (
        <Group>
          <p role="alert" className="text-xs text-[#e0a0a0]">{failed.error || "The last generation failed."}</p>
        </Group>
      )}
      <Group title="Create with AI">
        <Chips label="What to create" value={r.kind} options={KINDS} onChange={(k) => kind(k as CreateRequest["kind"])} />
        <p className="text-[11.5px] text-[var(--st-mute)]">{KINDS.find((k) => k.id === r.kind)?.hint}</p>
        {r.scene_id && <p className="rounded-lg bg-[var(--st-accent-wash)] px-2.5 py-2 text-xs">This will replace the selected clip.</p>}

        {r.kind !== "sequence" && (
          <div>
            <span className="st-label">{needs === "video" ? "Clip to change" : needs ? "Photo to start from" : "Reference images (optional)"}</span>
            <div className="flex flex-wrap gap-1.5">
              {pool.map((a) => (
                <button key={a.id} type="button" aria-pressed={r.reference_ids.includes(a.id)} aria-label={a.filename} title={a.filename} onClick={() => toggle(a.id)} className={cn("overflow-hidden rounded-lg border-2", r.reference_ids.includes(a.id) ? "border-[var(--st-accent)]" : "border-transparent opacity-70 hover:opacity-100")}>
                  <Thumb asset={a} className="h-12 w-12" />
                </button>
              ))}
              <button type="button" aria-label="Upload a reference" onClick={() => picker.current?.click()} className="flex h-[52px] w-[52px] items-center justify-center rounded-lg border border-dashed border-[var(--st-line-strong)] text-[var(--st-mute)] hover:text-[var(--st-ink)]">
                <Upload className="h-4 w-4" />
              </button>
              <input
                ref={picker}
                type="file"
                hidden
                accept={needs === "video" ? "video/*" : "image/*"}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  e.target.value = "";
                  if (!f) return;
                  void api.run("Uploading", async () => {
                    const a = await studio.upload(id, f, r.preset.startsWith("product") ? "product" : "footage", false, () => undefined);
                    setR((p) => ({ ...p, reference_ids: editing ? [a.id] : [...p.reference_ids, a.id].slice(0, 6) }));
                  });
                }}
              />
            </div>
            {unconsented.map((a) => (
              <div key={a.id} className="mt-2">
                <Switch label={<span className="text-xs">I own {a.filename} and anyone shown agrees to AI changes</span>} checked={false} onChange={() => api.run("Saving", () => studio.changeAsset(id, a.id, { consent_confirmed: true }))} />
              </div>
            ))}
          </div>
        )}

        <Text label={editing ? "What should change?" : "Describe it"} rows={4} max={2000} value={r.prompt} onChange={(v) => set("prompt", v)} placeholder={editing ? "Make it golden hour" : "A ceramic coffee cup on a marble counter, steam rising"} />
        {!editing && <Pick label="Purpose" value={r.preset} options={PRESETS} onChange={(v) => set("preset", v)} />}
        <div className="grid grid-cols-2 gap-2">
          {!image && (
            <Pick label="Duration" value={String(seconds)} options={[...new Set([3, 5, 8, 10, 15, 20, 30, 45, 60, seconds])].filter((s) => s <= max).sort((a, b) => a - b).map((s) => ({ id: String(s), label: `${s} s` }))} onChange={(v) => set("seconds", Number(v))} />
          )}
          <Pick label="Aspect" value={r.aspect} options={(caps?.aspects ?? ["9:16", "16:9"]).map((a) => ({ id: a, label: a }))} onChange={(v) => set("aspect", v)} />
        </div>
        {caps && (
          <Pick
            label="Platform"
            value={state.project.metadata.platform}
            options={[{ id: "", label: "Any platform" }, ...caps.platforms]}
            onChange={(p) => {
              const found = caps.platforms.find((x) => x.id === p);
              if (found?.aspects[0] && !found.aspects.includes(r.aspect)) set("aspect", found.aspects[0]);
              void api.run("Saving", () => studio.change(id, { metadata: { ...state.project.metadata, platform: p } }));
            }}
            hint={platform?.notes}
          />
        )}
        {timeline && r.kind !== "sequence" && !replaces && <p className="text-[11.5px] text-[var(--st-mute)]">New shots use this project&apos;s {timeline.aspect} frame.</p>}

        <button type="button" aria-expanded={more} onClick={() => setMore(!more)} className="text-xs text-[var(--st-accent)]">
          {more ? "Fewer creative controls" : "Creative controls"}
        </button>
        {more && (
          <div className="st-fade space-y-3">
            <Text label="Visual style" value={r.style} onChange={(v) => set("style", v)} placeholder="Photorealistic by default" />
            {!editing && <Pick label="Framing" value={r.framing} options={FRAMING} onChange={(v) => set("framing", v)} />}
            {!image && !editing && <Pick label="Camera movement" value={r.movement} options={MOTIONS} onChange={(v) => set("movement", v)} />}
            <Text label="Lighting" value={r.lighting} onChange={(v) => set("lighting", v)} placeholder="Soft window light from the left" />
            <Pick label="Colour grade" value={r.look} options={caps?.looks ?? [{ id: "none", label: "None" }]} onChange={(v) => set("look", v)} />
            {r.kind === "sequence" && <Pick label="Editing rhythm" value={r.rhythm} options={opts(["slow", "steady", "fast"])} onChange={(v) => set("rhythm", v)} />}
            {!image && <Text label="Audio style" value={r.audio_style} onChange={(v) => set("audio_style", v)} placeholder="Quiet café ambience" />}
            <Text label="Brand identity" max={400} value={r.brand} onChange={(v) => set("brand", v)} placeholder="Minimal, warm, premium" />
            {muses.length > 0 && <Pick label="Take inspiration from" value={r.inspiration_id ?? ""} options={[{ id: "", label: "Nothing" }, ...muses.map((m) => ({ id: m.id, label: m.filename }))]} onChange={(v) => set("inspiration_id", v || null)} hint="Borrows measured light and pacing. Footage is never copied." />}
          </div>
        )}

        {replaces && <p className="text-[11.5px] text-[var(--st-accent)]">This replaces the current edit. You can undo it.</p>}
        <Btn tone="primary" className="w-full" loading={api.busy === "Planning"} disabled={r.prompt.trim().length < 3 || (!!needs && !refs.length) || unconsented.length > 0 || !!api.busy} onClick={submit}>
          {api.busy !== "Planning" && <Sparkles className="h-3.5 w-3.5" />} Plan and see tokens
        </Btn>
        {route && (
          <p className="text-[11.5px] leading-snug text-[var(--st-mute)]">
            {route.status === "available" ? `Made with ${route.model_label}. Nothing is spent until you approve.` : route.note || "Generation isn't available right now."}
          </p>
        )}
      </Group>
    </>
  );
}

export function QuoteBody() {
  const { state, api, id, openDialog, openTool } = useEditor();
  const q = state.quote;
  const job = state.jobs.find((j) => j.kind === "generate" && isActive(j));
  const possible = q.lines.filter((l) => !l.problem);
  const over = q.remaining_usd !== null && q.total_usd > q.remaining_usd + 0.001;
  if (job)
    return (
      <Group>
        <Bar value={job.progress} label={job.stage || "Generating"} />
        <Btn size="sm" tone="ghost" onClick={() => api.run("Cancelling", () => studio.cancel(id, job.id))}>
          Cancel generation
        </Btn>
      </Group>
    );
  if (!q.lines.length) return <Group><p className="text-sm text-[var(--st-mute)]">No shots are waiting to be generated.</p></Group>;
  return (
    <>
      <Group>
        {q.simulated && <p className="text-xs text-[var(--st-accent)]">No AI service is connected, so these will be labelled test placeholders.</p>}
        <ul className="divide-y divide-[var(--st-line)]">
          {q.lines.map((l) => (
            <li key={l.scene_id} className="flex justify-between gap-3 py-2.5 text-[13px]">
              <div className="min-w-0">
                <p className="truncate">{l.title}</p>
                <p className={cn("text-xs", l.problem ? "text-[#e0a0a0]" : "text-[var(--st-mute)]")}>{l.problem || [l.model, l.seconds ? `${l.seconds} s` : "", l.resolution].filter(Boolean).join(" · ")}</p>
                {l.model_id && <p className="text-[10.5px] text-[var(--st-mute)]">{l.model_id}</p>}
              </div>
              {!l.problem && <span className="st-mono">{tokenLabel(l.usd)}</span>}
            </li>
          ))}
        </ul>
      </Group>
      <Group>
        <Pick
          label="Quality"
          value={state.project.mode}
          options={[{ id: "economy", label: "Economy" }, { id: "professional", label: "Professional" }, { id: "cinematic", label: "Cinematic" }]}
          onChange={(mode) => api.run("Saving", () => studio.change(id, { mode: mode as Mode }))}
        />
        {(q.draft_available || q.draft) && (
          <Switch label="Draft quality (360p) to use fewer tokens" checked={q.draft} onChange={(draft_generation) => api.run("Saving", () => studio.change(id, { metadata: { ...state.project.metadata, draft_generation } }))} />
        )}
        <div className="flex justify-between text-sm">
          <span className="text-[var(--st-mute)]">Most it can use</span>
          <span className="st-mono font-semibold">{tokenLabel(q.total_usd)}</span>
        </div>
        {q.remaining_usd !== null && <p className={cn("text-xs", over ? "text-[#e0a0a0]" : "text-[var(--st-mute)]")}>{tokenLabel(q.remaining_usd)} left today.{over ? " Shorten shots or use draft quality." : ""}</p>}
        {possible.length ? (
          <Btn tone="primary" size="lg" className="w-full" disabled={over || !!api.busy} onClick={() => api.run("Starting", () => studio.generate(id, q.total_usd))}>
            {q.simulated ? "Make placeholders" : `Use ${tokenLabel(q.total_usd)} and generate`}
          </Btn>
        ) : (
          <Btn className="w-full" onClick={() => { openDialog(null); openTool("media"); }}>
            Use my own media instead
          </Btn>
        )}
      </Group>
    </>
  );
}
