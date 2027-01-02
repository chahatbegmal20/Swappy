"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertTriangle, Check, Copy, Download, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import { mediaUrl, studio } from "./client";
import { QuoteBody } from "./create-tool";
import { useEditor, type DialogId } from "./editor-context";
import { pickRenders } from "./stage";
import { isActive, type Asset, type Metadata, type Mode } from "./types";
import { Bar, Btn, Group, Modal, nice, Pick, Text, tokenLabel, when } from "./ui";

export function Dialogs({ open }: { open: DialogId }) {
  const { openDialog, api } = useEditor();
  if (!open) return null;
  const close = () => openDialog(null);
  const [title, body, wide] = {
    export: ["Export", <ExportBody key="e" />, false],
    publish: ["Publish", <PublishBody key="p" />, true],
    details: ["Project details", <DetailsBody key="d" />, true],
    generate: ["Generate with AI", <QuoteBody key="g" />, false],
    models: ["AI models and usage", <ModelsBody key="m" />, true],
    save: ["Save this video", <SaveBody key="s" />, false],
  }[open];
  return (
    <Modal title={title as string} onClose={close} wide={wide as boolean}>
      {api.error && <p role="alert" className="border-b border-[var(--st-line)] bg-[rgba(180,90,90,.15)] px-5 py-2.5 text-xs text-[#e0a0a0]">{api.error}</p>}
      {body as React.ReactNode}
    </Modal>
  );
}

function Media({ asset }: { asset: Asset }) {
  return asset.info.kind === "video" ? (
    <video src={mediaUrl(asset.url)} controls playsInline preload="metadata" className="mx-auto max-h-72 rounded-lg bg-black" />
  ) : (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={mediaUrl(asset.url)} alt={asset.filename} className="mx-auto max-h-72 rounded-lg" />
  );
}

function ExportBody() {
  const { state, api, id, caps, timeline, openDialog } = useEditor();
  const { current, finals, older } = pickRenders(state);
  const [compare, setCompare] = useState(false);
  if (!timeline) return <Group><p className="text-sm text-[var(--st-mute)]">Add media before exporting.</p></Group>;
  const job = state.jobs.find((j) => j.kind === "render" && isActive(j));
  const last = state.jobs.find((j) => j.kind === "render" && j.version_id === state.version?.id);
  const report = state.jobs.find((j) => j.kind === "render" && j.state === "succeeded" && j.version_id === state.version?.id)?.result.report;
  const original = timeline.output === "image" ? state.assets.find((a) => a.id === timeline.scenes[0]?.asset_id) : undefined;
  const before = original ?? older;
  const exporting = job?.params.quality === "final";

  return (
    <>
      <Group>
        <p className="text-[13px] text-[var(--st-soft)]">
          {nice(timeline.output)} · {timeline.aspect}
          {timeline.output === "video" && ` · ${state.total_seconds.toFixed(1)} s · ${timeline.fps} fps`} · Version {state.version!.number}
        </p>
        {current[0] &&
          (compare && before ? (
            <div className="grid grid-cols-2 gap-2">
              <figure><figcaption className="mb-1 text-center text-[11px] text-[var(--st-mute)]">{original ? "Original" : "Earlier"}</figcaption><Media asset={before} /></figure>
              <figure><figcaption className="mb-1 text-center text-[11px] text-[var(--st-mute)]">Now</figcaption><Media asset={current[0]} /></figure>
            </div>
          ) : (
            <Media asset={current[0]} />
          ))}
        {before && current[0] && <Btn size="sm" tone="ghost" aria-pressed={compare} onClick={() => setCompare(!compare)}>{compare ? "Stop comparing" : "Compare before and after"}</Btn>}
        {current.some((r) => r.provenance.simulated) && <span className="st-tag st-tag--bad">Contains test placeholders</span>}
        {current.some((r) => r.provenance.contains_ai_media && !r.provenance.simulated) && <span className="st-tag st-tag--ai">Contains AI media</span>}
        {job && (
          <div className="flex items-center gap-2">
            <div className="flex-1"><Bar value={job.progress} label={`${exporting ? "Exporting" : "Rendering preview"}: ${job.stage}`} /></div>
            <Btn size="sm" tone="ghost" onClick={() => api.run("Cancelling", () => studio.cancel(id, job.id))}>Cancel</Btn>
          </div>
        )}
        {!job && last && (last.state === "failed" || last.state === "cancelled") && (
          <div role="alert" className="flex items-center justify-between gap-2 text-xs text-[#e0a0a0]">
            <span>{last.state === "cancelled" ? "This render was cancelled." : last.error}</span>
            <Btn size="sm" onClick={() => api.run("Trying again", () => studio.render(id, last.params.quality ?? "preview"))}>Try again</Btn>
          </div>
        )}
        {finals.length ? (
          <div className="flex flex-wrap gap-2">
            {finals.map((f, i) => (
              <a key={f.id} href={mediaUrl(f.url, true)} className="st-btn st-btn--primary st-btn--lg flex-1">
                <Download className="h-4 w-4" /> {finals.length > 1 ? `Slide ${i + 1}` : "Download"}
              </a>
            ))}
          </div>
        ) : (
          <Btn tone="primary" size="lg" className="w-full" disabled={!state.ready_to_render || !caps?.rendering || exporting || !!api.busy} onClick={() => api.run("Starting export", () => studio.render(id, "final"))}>
            Export full quality
          </Btn>
        )}
        {!state.ready_to_render && <p className="text-xs text-[var(--st-mute)]">Some clips have no media yet.</p>}
        {caps && !caps.rendering && <p className="text-xs text-[var(--st-mute)]">Rendering is switched off on this server.</p>}
        <div className="flex flex-wrap gap-2">
          {timeline.captions.enabled && state.captions.length > 0 && <Btn size="sm" onClick={() => api.run("Saving captions", () => studio.captions(id, state.project.title))}>Download captions</Btn>}
          <Btn size="sm" onClick={() => openDialog("publish")}>Prepare to publish</Btn>
        </div>
      </Group>
      {report && report.checks.length > 0 && (
        <Group title="Quality checks">
          {report.checks.map((c) => (
            <div key={c.id} className="flex gap-2.5 text-xs">
              {c.status === "pass" ? <Check className="h-3.5 w-3.5 shrink-0 text-[#9cc4a5]" aria-label="Good" /> : c.status === "warn" ? <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--st-accent)]" aria-label="Worth a look" /> : <XCircle className="h-3.5 w-3.5 shrink-0 text-[#e0a0a0]" aria-label="Problem" />}
              <div className="min-w-0 flex-1">
                <p>{c.label}: <span className="text-[var(--st-mute)]">{c.value}</span></p>
                {c.advice && <p className="mt-0.5 text-[var(--st-mute)]">{c.advice}</p>}
                {c.fix && <Btn size="sm" className="mt-1.5" onClick={() => c.fix && api.edit(c.fix)}>Fix this</Btn>}
              </div>
            </div>
          ))}
        </Group>
      )}
    </>
  );
}

function useMeta() {
  const { state, api, id } = useEditor();
  const [m, setM] = useState<Metadata>(state.project.metadata);
  const [tags, setTags] = useState(state.project.metadata.hashtags.map((h) => `#${h}`).join(" "));
  const set = (k: keyof Metadata) => (v: string) => setM((p) => ({ ...p, [k]: v }));
  const value = (): Metadata => ({ ...m, hashtags: tags.split(/[\s,]+/).map((t) => t.replace(/^#/, "")).filter(Boolean).slice(0, 30) });
  const save = () => api.run("Saving", () => studio.change(id, { metadata: value() }));
  return { m, set, setM, tags, setTags, save, value };
}

function DetailsBody() {
  const { caps, openDialog, api } = useEditor();
  const f = useMeta();
  return (
    <form onSubmit={(e) => { e.preventDefault(); void f.save().then((ok) => ok && openDialog(null)); }}>
      <Group>
        <div className="grid gap-3 sm:grid-cols-2">
          <Pick label="Platform" value={f.m.platform} options={[{ id: "", label: "Not set" }, ...(caps?.platforms ?? [])]} onChange={f.set("platform")} />
          <Text label="Category" max={80} value={f.m.category} onChange={f.set("category")} />
          <Text label="Audience" max={300} value={f.m.audience} onChange={f.set("audience")} />
          <Text label="Objective" max={300} value={f.m.objective} onChange={f.set("objective")} />
          <Text label="Niche" max={120} value={f.m.niche} onChange={f.set("niche")} />
          <Text label="Region" max={80} value={f.m.region} onChange={f.set("region")} />
          <Text label="Language" max={40} value={f.m.language} onChange={f.set("language")} />
        </div>
        <Text label="Brand" rows={2} max={800} value={f.m.brand} onChange={f.set("brand")} />
        <Btn type="submit" tone="primary" disabled={!!api.busy}>Save details</Btn>
      </Group>
    </form>
  );
}

function PublishBody() {
  const { state, api, caps, timeline, openDialog, id } = useEditor();
  const f = useMeta();
  const [copied, setCopied] = useState(false);
  const platform = caps?.platforms.find((p) => p.id === f.m.platform);
  const report = state.analyses[0]?.report;
  const { finals } = pickRenders(state);
  const video = timeline?.output === "video";
  const wrongShape = video && platform && platform.aspects.length > 0 && !platform.aspects.includes(timeline.aspect);
  const tooLong = video && platform && platform.max_seconds > 0 && state.total_seconds > platform.max_seconds;

  return (
    <div className="grid md:grid-cols-[1fr_240px]">
      <Group title="Post details">
        <Pick label="Platform" value={f.m.platform} options={[{ id: "", label: "Choose a platform" }, ...(caps?.platforms ?? [])]} onChange={f.set("platform")} hint={platform?.notes} />
        <Text label="Title" max={160} value={f.m.title} onChange={f.set("title")} />
        <Text label="Description" rows={4} max={2200} value={f.m.description} onChange={f.set("description")} />
        <Text label="Hashtags" max={1800} value={f.tags} onChange={f.setTags} placeholder="#coffee #melbourne" />
        <div className="grid gap-3 sm:grid-cols-2">
          <Text label="Audience" max={300} value={f.m.audience} onChange={f.set("audience")} />
          <Text label="Objective" max={300} value={f.m.objective} onChange={f.set("objective")} />
        </div>
        <div className="flex flex-wrap gap-2">
          <Btn tone="primary" disabled={!!api.busy} onClick={f.save}>Save</Btn>
          <Btn
            onClick={async () => {
              const v = f.value();
              await navigator.clipboard.writeText([v.title, v.description, v.hashtags.map((h) => `#${h}`).join(" ")].filter(Boolean).join("\n\n"));
              setCopied(true);
              setTimeout(() => setCopied(false), 1600);
            }}
          >
            {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />} {copied ? "Copied" : "Copy post"}
          </Btn>
          {report && (report.titles.length > 0 || report.captions.length > 0) && (
            <Btn tone="ghost" onClick={() => f.setM((p) => ({ ...p, title: p.title || report.titles[0]?.slice(0, 160) || "", description: p.description || report.captions[0]?.slice(0, 2200) || "" }))}>
              Fill from analysis
            </Btn>
          )}
        </div>
      </Group>
      <div className="space-y-3 border-t border-[var(--st-line)] p-4 md:border-l md:border-t-0">
        <h3 className="st-eyebrow">Ready to post</h3>
        {platform && timeline && (
          <div className="space-y-2 text-xs">
            {wrongShape ? (
              <Btn size="sm" className="w-full" onClick={() => api.edit({ op: "set_aspect", aspect: platform.aspects[0] })}>Reframe to {platform.aspects[0]}</Btn>
            ) : (
              <p className="text-[#9cc4a5]">Format fits {platform.label}</p>
            )}
            {tooLong && <Btn size="sm" className="w-full" onClick={() => api.edit({ op: "fit_duration", seconds: platform.max_seconds })}>Trim to {platform.max_seconds} s</Btn>}
          </div>
        )}
        {finals[0] ? (
          <a href={mediaUrl(finals[0].url, true)} className="st-btn w-full"><Download className="h-3.5 w-3.5" /> Download file</a>
        ) : (
          <Btn className="w-full" onClick={() => openDialog("export")}>Export file</Btn>
        )}
        {platform && timeline && (
          <Btn
            tone="ghost"
            className="w-full"
            disabled={!!api.busy}
            onClick={async () => {
              if (await f.save()) {
                openDialog(null);
                void api.run("AI Help", () => studio.message(id, `Prepare it for ${platform.label}`));
              }
            }}
          >
            Ask AI Help to prepare
          </Btn>
        )}
        <p className="text-[11.5px] leading-relaxed text-[var(--st-mute)]">{caps?.publishing.note}</p>
      </div>
    </div>
  );
}

function ModelsBody() {
  const { caps, state } = useEditor();
  const ai = caps?.ai;
  return (
    <>
      {ai && (
        <Group title={`${ai.tier_label} plan`} action={!ai.premium && <Link href="/subscriptions" className="text-xs text-[var(--st-accent)] underline">Upgrade</Link>}>
          {ai.routes.map((r) => (
            <div key={r.capability} className="flex items-start justify-between gap-3 text-[13px]">
              <div className="min-w-0">
                <p>{r.label}</p>
                <p className="text-xs text-[var(--st-mute)]">{[r.model_label, r.provider].filter(Boolean).join(" · ")}</p>
                {r.note && <p className="text-[11px] text-[var(--st-mute)]">{r.note}</p>}
              </div>
              <span className={cn("st-tag", r.status === "available" ? "st-tag--good" : "st-tag--bad")}>{nice(r.status)}</span>
            </div>
          ))}
        </Group>
      )}
      <Group title="Recent AI activity">
        {!state.ai_operations.length && <p className="text-xs text-[var(--st-mute)]">No AI activity on this project yet.</p>}
        {state.ai_operations.map((o) => (
          <div key={o.id} className="rounded-lg bg-[var(--st-raise)] p-2.5 text-xs">
            <div className="flex justify-between gap-2">
              <span className="font-medium">{o.stage || nice(o.capability)}</span>
              <span className={cn("st-tag", o.status === "succeeded" ? "st-tag--good" : "st-tag--bad")}>{nice(o.status)}</span>
            </div>
            <p className="mt-1 text-[var(--st-soft)]">{o.model_label || o.actual_model || o.resolved_model || o.requested_model} {o.provider_label && `· ${o.provider_label}`}</p>
            <p className="st-mono text-[11px] text-[var(--st-mute)]">
              {[o.actual_model, o.duration_ms ? `${(o.duration_ms / 1000).toFixed(1)} s` : "", o.input_tokens + o.output_tokens ? `${o.input_tokens + o.output_tokens} tokens` : "", o.cost_usd ? tokenLabel(o.cost_usd) : "", when(o.created_at)].filter(Boolean).join(" · ")}
            </p>
            {o.requested_model && o.resolved_model && o.requested_model !== o.resolved_model && <p className="text-[11px] text-[var(--st-mute)]">Requested {o.requested_model}</p>}
            {o.fallback_reason && <p className="mt-1 text-[11px] text-[var(--st-accent)]">{o.fallback_reason}</p>}
            {o.error && <p className="mt-1 text-[11px] text-[#e0a0a0]">{o.error}</p>}
          </div>
        ))}
      </Group>
    </>
  );
}

export function History() {
  const { state, api, id, openDialog } = useEditor();
  const exports = state.renders.filter((r) => r.provenance.quality === "final").sort((a, b) => b.created_at.localeCompare(a.created_at));
  return (
    <>
      <Group title="Versions">
        {!state.versions.length && <p className="text-xs text-[var(--st-mute)]">No versions yet.</p>}
        <ol className="st-scroll max-h-80 space-y-2 overflow-y-auto">
          {state.versions.map((v) => (
            <li key={v.id} className="flex items-start justify-between gap-2 text-xs">
              <div className="min-w-0">
                <p className="text-[var(--st-soft)]">{v.number}. {v.summary}</p>
                <p className="text-[10.5px] text-[var(--st-mute)]">{when(v.created_at)}</p>
              </div>
              {v.current ? <span className="st-tag st-tag--good">Current</span> : <Btn size="sm" tone="ghost" disabled={!!api.busy} onClick={() => api.run("Restoring", () => studio.restore(id, v.id))}>Restore</Btn>}
            </li>
          ))}
        </ol>
      </Group>
      {exports.length > 0 && (
        <Group title="Exports">
          {exports.map((e) => (
            <a key={e.id} href={mediaUrl(e.url, true)} className="flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-[var(--st-raise)]">
              <span className="truncate">{e.filename} <span className="text-[var(--st-mute)]">· {when(e.created_at)}</span></span>
              <Download className="h-3.5 w-3.5 shrink-0" />
            </a>
          ))}
        </Group>
      )}
      {state.generations.length > 0 && (
        <Group title="Generations">
          {state.generations.map((g) => (
            <div key={g.id} className="text-xs">
              <p className="flex justify-between gap-2"><span>{nice(g.task)}</span><span className="st-mono">{tokenLabel(g.cost_usd)}</span></p>
              <p className="text-[11px] text-[var(--st-mute)]">{g.model} · {nice(g.state)} · {when(g.created_at)}</p>
              {g.error && <p className="text-[11px] text-[#e0a0a0]">{g.error}</p>}
            </div>
          ))}
        </Group>
      )}
      <Group title="Project">
        <Pick label="AI generation quality" value={state.project.mode} options={[{ id: "economy", label: "Economy" }, { id: "professional", label: "Professional" }, { id: "cinematic", label: "Cinematic" }]} onChange={(mode) => api.run("Saving", () => studio.change(id, { mode: mode as Mode }))} />
        <div className="flex flex-wrap gap-2">
          <Btn size="sm" onClick={() => openDialog("details")}>Details</Btn>
          <Btn size="sm" onClick={() => openDialog("models")}>AI usage</Btn>
        </div>
      </Group>
    </>
  );
}

function SaveBody() {
  const { state, api, id, openDialog } = useEditor();
  const current = state.project.title.trim();
  const fresh = !current || current.toLowerCase() === "untitled";
  const [title, setTitle] = useState(fresh ? "" : current);
  const name = title.trim();

  async function save() {
    if (!name) return;
    const ok = await api.run("Saving", () => studio.change(id, { title: name }));
    if (ok) openDialog(null);
  }

  return (
    <Group>
      <p className="text-sm leading-relaxed text-[var(--st-soft)]">
        {fresh
          ? "The video is ready. Name this project and save it."
          : `The video is ready. Save the update under ${current}?`}
      </p>
      {fresh && <Text label="Project name" value={title} onChange={setTitle} max={120} placeholder="Project name" />}
      <div className="flex flex-wrap gap-2">
        <Btn tone="primary" disabled={!name || !!api.busy} onClick={() => void save()}>
          {fresh ? "Save project" : `Update ${current}`}
        </Btn>
        <Btn tone="ghost" disabled={!!api.busy} onClick={() => openDialog(null)}>Not now</Btn>
      </div>
    </Group>
  );
}
