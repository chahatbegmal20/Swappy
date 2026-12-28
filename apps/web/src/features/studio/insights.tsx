"use client";

import { useState } from "react";
import { Check, ChevronDown, RefreshCw, ScanSearch, Undo2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { studio } from "./client";
import { useEditor } from "./editor-context";
import { Upgrade } from "./tools";
import { isActive, type Analysis, type Finding, type Recommendation, type Report } from "./types";
import { Bar, BasisTag, Btn, Empty, Group, nice, tc, when } from "./ui";

const DEPTH = {
  basic: ["Basic check", "Measured checks of picture, sound and format, with three suggestions."],
  standard: ["Standard analysis", "Measured checks plus short AI suggestions you can apply."],
  premium: ["Deep analysis", "Gemini watches your content and reviews hook, story, pacing, audio and platform fit."],
  business: ["Business analysis", "Deep analysis plus brand, product, conversion and campaign review."],
} as const;

function useAnalyse() {
  const { api, id, openSide } = useEditor();
  return (basic = false) => api.run("Starting analysis", () => studio.analyse(id, basic)).then((ok) => ok && openSide("insights"));
}

export function AnalysisTool() {
  const { state, api, caps, timeline, openSide, openDialog } = useEditor();
  const analyse = useAnalyse();
  if (!timeline) return <Empty>Add media to analyse it.</Empty>;
  const depth = caps?.ai.analysis_depth ?? "basic";
  const route = caps?.ai.routes.find((r) => r.capability === "content_prediction");
  const latest = state.analyses[0];
  const running = state.jobs.find((j) => j.kind === "analyse" && isActive(j));
  const meta = state.project.metadata;
  return (
    <>
      <Group title={DEPTH[depth][0]}>
        <p className="text-[13px] leading-relaxed text-[var(--st-soft)]">{DEPTH[depth][1]}</p>
        {caps?.ai.premium && route && <p className="text-[11.5px] text-[var(--st-mute)]">{route.status === "available" ? `${route.model_label}. ${route.note}` : route.note}</p>}
        {running ? (
          <Bar value={running.progress} label={running.stage || "Analysing"} />
        ) : (
          <Btn tone="primary" className="w-full" disabled={!state.ready_to_render || !!api.busy} onClick={() => analyse()}>
            <ScanSearch className="h-3.5 w-3.5" /> {latest ? "Reanalyse" : "Analyse content"}
          </Btn>
        )}
        {!state.ready_to_render && <p className="text-[11.5px] text-[var(--st-mute)]">Every clip needs media first.</p>}
        {caps?.ai.premium && !running && (
          <Btn tone="ghost" size="sm" className="w-full" disabled={!state.ready_to_render || !!api.busy} onClick={() => analyse(true)}>
            Run a measured-only check instead
          </Btn>
        )}
        {caps && <p className="text-[11px] text-[var(--st-mute)]">Up to {caps.ai.daily_analyses} analyses a day. Unchanged edits reuse the last result.</p>}
        {caps && !caps.ai.premium && <Upgrade what="Deep multimodal analysis" />}
      </Group>
      <Group title="Context">
        <p className="text-xs text-[var(--st-mute)]">{meta.platform ? `${caps?.platforms.find((p) => p.id === meta.platform)?.label ?? meta.platform}${meta.audience ? ` · ${meta.audience}` : ""}` : "Add a platform and audience for more specific feedback."}</p>
        <Btn size="sm" onClick={() => openDialog("details")}>Edit details</Btn>
      </Group>
      {latest && (
        <Group title="Latest result">
          <button type="button" onClick={() => openSide("insights")} className="w-full rounded-xl border border-[var(--st-line)] p-3 text-left hover:bg-[var(--st-raise)]">
            <span className="st-mono font-display text-2xl">{Math.round(latest.report.readiness)}</span>
            <span className="ml-2 text-xs text-[var(--st-soft)]">{latest.report.readiness_label}</span>
            <span className="mt-1 block text-[11px] text-[var(--st-mute)]">{when(latest.created_at)}{latest.stale ? " · out of date" : ""}</span>
          </button>
        </Group>
      )}
    </>
  );
}

export function Insights() {
  const { state, api, id, caps, timeline } = useEditor();
  const analyse = useAnalyse();
  const [latest, before] = state.analyses;
  const job = state.jobs.find((j) => j.kind === "analyse");
  const running = job && isActive(job) ? job : null;

  if (!timeline) return <Empty>Add media to see insights.</Empty>;
  return (
    <div>
      {running && (
        <Group title="Analysing">
          <Bar value={running.progress} label={running.stage || "Starting"} />
          <Btn size="sm" tone="ghost" onClick={() => api.run("Cancelling", () => studio.cancel(id, running.id))}>Cancel</Btn>
        </Group>
      )}
      {job?.state === "failed" && (
        <Group>
          <p role="alert" className="text-xs text-[#e0a0a0]">{job.error || "The analysis failed."}</p>
          {caps?.ai.premium && <Btn size="sm" onClick={() => analyse(true)}>Run a measured-only check</Btn>}
        </Group>
      )}
      {!latest && !running && (
        <div className="px-6 py-12 text-center">
          <p className="font-display text-lg">See how ready this is</p>
          <p className="mx-auto mt-2 max-w-xs text-[13px] text-[var(--st-mute)]">{DEPTH[caps?.ai.analysis_depth ?? "basic"][1]}</p>
          <Btn tone="primary" className="mt-5" disabled={!state.ready_to_render || !!api.busy} onClick={() => analyse()}>Analyse content</Btn>
        </div>
      )}
      {latest && <ReportView key={latest.id} a={latest} before={before} busy={!!running} onAgain={() => analyse()} />}
    </div>
  );
}

function Stamp({ at }: { at: number | null }) {
  const { jump, timeline } = useEditor();
  if (at === null || at === undefined || timeline?.output !== "video") return null;
  return (
    <button type="button" onClick={() => jump(at)} aria-label={`Jump to ${tc(at)}`} className="st-mono mr-1.5 rounded bg-[var(--st-raise)] px-1.5 py-0.5 text-[11px] text-[var(--st-accent)] hover:bg-[var(--st-hover)]">
      {tc(at)}
    </button>
  );
}

function ReportView({ a, before, busy, onAgain }: { a: Analysis; before?: Analysis; busy: boolean; onAgain: () => void }) {
  const { api, id, state, timeline } = useEditor();
  const r = a.report;
  const [tab, setTab] = useState<"fix" | "detail" | "ideas">("fix");
  const open = r.recommendations.filter((x, i, all) => x.action && !a.applied.includes(x.id) && all.findIndex((y) => y.action?.label === x.action!.label) === i);
  const apply = (ids: string[]) => api.run("Applying", () => studio.apply(id, a.id, ids.slice(0, 12)));
  const delta = before && before.depth === a.depth ? Math.round(r.readiness - before.report.readiness) : null;

  return (
    <div className="st-fade">
      <Group>
        <div className="flex items-center gap-4">
          <Ring value={r.readiness} />
          <div className="min-w-0">
            <p className="st-eyebrow">Readiness</p>
            <p className="font-display text-lg font-medium">{r.readiness_label}</p>
            <p className="text-[11.5px] text-[var(--st-mute)]">
              {r.platform} · {nice(r.confidence)} confidence · v{a.version_number}
            </p>
            {delta !== null && delta !== 0 && <p className={cn("text-xs", delta > 0 ? "text-[#9cc4a5]" : "text-[#e0a0a0]")}>{delta > 0 ? "+" : ""}{delta} since v{before!.version_number}</p>}
          </div>
        </div>
        <p className="text-[13px] leading-relaxed text-[var(--st-soft)]">{r.summary}</p>
        <p className="text-[11.5px] leading-relaxed text-[var(--st-mute)]">{r.coverage_note}</p>
        {a.stale && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg bg-[var(--st-accent-wash)] p-2.5 text-xs">
            <span className="flex-1">The project changed since this analysis.</span>
            {a.applied.length > 0 && state.project.can_undo && a.version_id !== state.version?.id && (
              <Btn size="sm" tone="ghost" onClick={() => api.run("Undoing", () => studio.undo(id))}>
                <Undo2 className="h-3 w-3" /> Undo
              </Btn>
            )}
            <Btn size="sm" tone="primary" disabled={busy || !!api.busy} onClick={onAgain}>
              <RefreshCw className="h-3 w-3" /> Reanalyse
            </Btn>
          </div>
        )}
      </Group>

      {timeline?.output === "video" && r.duration > 0 && <Activity r={r} />}

      <div className="px-4 pt-3">
        <div className="st-seg" role="tablist" aria-label="Report sections">
          {([["fix", "Improve"], ["detail", "Breakdown"], ["ideas", "Ideas"]] as const).map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>
          ))}
        </div>
      </div>

      {tab === "fix" && (
        <>
          <Group title="Recommendations" action={open.length > 1 && <Btn size="sm" disabled={!!api.busy} onClick={() => apply(open.map((x) => x.id))}>Apply all {Math.min(12, open.length)}</Btn>}>
            {!r.recommendations.length && <p className="text-xs text-[var(--st-mute)]">Nothing urgent to change.</p>}
            {r.recommendations.map((x) => (
              <Rec key={x.id} x={x} done={a.applied.includes(x.id)} onApply={() => apply([x.id])} />
            ))}
            {r.depth === "basic" && <p className="text-[11.5px] text-[var(--st-mute)]">One-click fixes start with Silver.</p>}
          </Group>
          <Findings title="Retention risks" items={r.retention_risks} />
          <Findings title="Strengths" items={r.strengths} />
          <Findings title="Weaknesses" items={r.weaknesses} />
        </>
      )}

      {tab === "detail" && (
        <>
          <Group title="Dimensions">
            {r.dimensions.map((d) => {
              const old = before?.report.dimensions.find((o) => o.id === d.id)?.score;
              return (
                <details key={d.id} className="group rounded-lg bg-[var(--st-raise)] px-3 py-2.5">
                  <summary className="flex cursor-pointer list-none items-center gap-2 text-[13px]">
                    <span className="flex-1">{d.label}</span>
                    {d.score !== null && old != null && Math.round(old) !== Math.round(d.score) && <span className="st-mono text-[11px] text-[var(--st-mute)]">{Math.round(old)} →</span>}
                    <span className="st-mono text-xs">{d.score === null ? "—" : Math.round(d.score)}</span>
                    <ChevronDown className="h-3.5 w-3.5 text-[var(--st-mute)] transition-transform group-open:rotate-180" />
                  </summary>
                  {d.score !== null && (
                    <div className="mt-2 h-1 rounded-full bg-black/40">
                      <div className="h-full rounded-full" style={{ width: `${d.score}%`, background: d.score >= 70 ? "var(--success)" : d.score >= 50 ? "var(--champagne)" : "var(--danger)" }} />
                    </div>
                  )}
                  <div className="mt-3 space-y-2">
                    <p className="text-xs leading-relaxed text-[var(--st-soft)]"><BasisTag basis={d.basis} /> {d.summary}</p>
                    {d.metrics.map((m) => (
                      <div key={m.label} className="text-xs">
                        <div className="flex justify-between gap-2"><span>{m.label}</span><span className="st-mono">{m.value}</span></div>
                        <p className="text-[11px] text-[var(--st-mute)]">{m.meaning}</p>
                      </div>
                    ))}
                  </div>
                </details>
              );
            })}
          </Group>
          {r.business.length > 0 && (
            <Group title="Business review">
              {r.business.map((s) => <Prose key={s.id} s={s} />)}
            </Group>
          )}
          {r.sections.length > 0 && (
            <Group title="Content review">
              {r.sections.map((s) => <Prose key={s.id} s={s} />)}
            </Group>
          )}
          {r.transcript.length > 0 && (
            <Group title="Transcript">
              <div className="st-scroll max-h-56 space-y-1.5 overflow-y-auto">
                {r.transcript.map((l, i) => <p key={i} className="text-xs leading-relaxed text-[var(--st-soft)]"><Stamp at={l.start} />{l.text}</p>)}
              </div>
            </Group>
          )}
          <Group title="How this was assessed">
            {r.stages.map((s, i) => <p key={i} className="text-xs text-[var(--st-soft)]">{s.stage}: <span className="text-[var(--st-mute)]">{s.by}</span></p>)}
            {r.missing.length > 0 && <p className="text-xs text-[var(--st-mute)]">Missing context: {r.missing.join(", ")}</p>}
            {r.limitations.map((l) => <p key={l} className="text-[11.5px] leading-relaxed text-[var(--st-mute)]">{l}</p>)}
          </Group>
        </>
      )}

      {tab === "ideas" && <Ideas r={r} />}
    </div>
  );
}

function Prose({ s }: { s: Report["sections"][number] }) {
  return (
    <div>
      <p className="mb-1 flex items-center gap-2 text-[13px] font-medium">{s.label} <BasisTag basis={s.basis} /></p>
      <p className="text-xs leading-relaxed text-[var(--st-soft)]">{s.text}</p>
    </div>
  );
}

function Findings({ title, items }: { title: string; items: Finding[] }) {
  if (!items.length) return null;
  return (
    <Group title={title}>
      {items.map((f, i) => (
        <p key={i} className="text-[13px] leading-relaxed text-[var(--st-soft)]">
          <Stamp at={f.start} />
          {f.text} <BasisTag basis={f.basis} />
        </p>
      ))}
    </Group>
  );
}

function Rec({ x, done, onApply }: { x: Recommendation; done: boolean; onApply: () => void }) {
  const { api } = useEditor();
  return (
    <article className={cn("rounded-xl border border-[var(--st-line)] p-3", done && "opacity-60")}>
      <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
        <span className={cn("st-tag", x.priority === "high" && "st-tag--bad")}>{nice(x.priority)}</span>
        <BasisTag basis={x.basis} />
        <Stamp at={x.start} />
      </div>
      <h4 className="text-[13px] font-semibold">{x.title}</h4>
      <p className="mt-1 text-xs leading-relaxed text-[var(--st-soft)]">{x.detail}</p>
      {(x.evidence || x.why) && (
        <details className="mt-1.5 text-[11.5px] text-[var(--st-mute)]">
          <summary className="cursor-pointer">Why</summary>
          {x.evidence && <p className="mt-1">Evidence: {x.evidence}</p>}
          {x.why && <p className="mt-1">{x.why}</p>}
        </details>
      )}
      {x.action && (
        <div className="mt-2.5">
          {done ? (
            <span className="st-tag st-tag--good"><Check className="h-3 w-3" /> Applied</span>
          ) : (
            <Btn size="sm" disabled={!!api.busy} onClick={onApply}>{x.action.label}</Btn>
          )}
        </div>
      )}
    </article>
  );
}

function Ideas({ r }: { r: Report }) {
  const { api, id, state, timeline } = useEditor();
  const meta = state.project.metadata;
  const save = (patch: Partial<typeof meta>) => api.run("Saving", () => studio.change(id, { metadata: { ...meta, ...patch } }));
  const list = (title: string, items: string[], label: string, use: (v: string) => void) =>
    items.length > 0 && (
      <Group title={title}>
        {items.map((v) => (
          <div key={v} className="flex items-start gap-2">
            <p className="flex-1 text-[13px] leading-relaxed text-[var(--st-soft)]">{v}</p>
            <Btn size="sm" disabled={!!api.busy} onClick={() => use(v)}>{label}</Btn>
          </div>
        ))}
      </Group>
    );
  const none = !r.hooks.length && !r.titles.length && !r.captions.length && !r.plan.length;
  if (none) return <Empty>No extra ideas in this report.</Empty>;
  return (
    <>
      {list("Hooks", r.hooks, "Add", (v) => api.edit({ op: "add_text", scene_id: timeline!.scenes[0].id, text: v.slice(0, 240), style: "hook" }))}
      {list("Titles", r.titles, "Use", (v) => save({ title: v.slice(0, 160) }))}
      {list("Post captions", r.captions, "Use", (v) => save({ description: v.slice(0, 2200) }))}
      {r.plan.length > 0 && (
        <Group title="Plan">
          <ol className="list-decimal space-y-1 pl-4 text-[13px] text-[var(--st-soft)]">{r.plan.map((p) => <li key={p}>{p}</li>)}</ol>
        </Group>
      )}
    </>
  );
}

function Ring({ value }: { value: number }) {
  const v = Math.max(0, Math.min(100, value));
  const c = 2 * Math.PI * 30;
  return (
    <div className="relative h-[72px] w-[72px] shrink-0" role="img" aria-label={`Readiness ${Math.round(v)} out of 100`}>
      <svg viewBox="0 0 72 72" className="h-full w-full -rotate-90">
        <circle cx="36" cy="36" r="30" fill="none" stroke="var(--st-hover)" strokeWidth="5" />
        <circle cx="36" cy="36" r="30" fill="none" stroke="var(--st-accent)" strokeWidth="5" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - v / 100)} />
      </svg>
      <span className="st-mono absolute inset-0 flex items-center justify-center font-display text-xl">{Math.round(v)}</span>
    </div>
  );
}

function Activity({ r }: { r: Report }) {
  const { play, jump } = useEditor();
  const peak = Math.max(0.1, ...r.activity);
  const marks = [...r.recommendations.filter((x) => x.start !== null).map((x) => ({ at: x.start!, label: x.title })), ...r.retention_risks.filter((x) => x.start !== null).map((x) => ({ at: x.start!, label: x.text }))];
  return (
    <Group title="Timeline">
      <div className="relative h-16">
        <button
          type="button"
          aria-label="Seek through the analysed video"
          className="absolute inset-0 flex items-end gap-px rounded-md bg-[var(--st-raise)] p-1"
          onClick={(e) => {
            const b = e.currentTarget.getBoundingClientRect();
            jump(e.detail === 0 ? 0 : ((e.clientX - b.left) / b.width) * r.duration);
          }}
        >
          {r.activity.map((v, i) => <span key={i} className="flex-1 rounded-sm bg-[rgba(91,143,168,.55)]" style={{ height: `${Math.max(4, (v / peak) * 100)}%` }} />)}
        </button>
        {marks.map((m, i) => (
          <button key={i} type="button" title={`${tc(m.at)} · ${m.label}`} aria-label={`${tc(m.at)}: ${m.label}`} onClick={() => jump(m.at)} className="absolute -top-1 h-3 w-3 -translate-x-1/2 rounded-full border-2 border-[var(--st-panel)] bg-[var(--st-accent)]" style={{ left: `${Math.min(100, (m.at / r.duration) * 100)}%` }} />
        ))}
        <span className="pointer-events-none absolute inset-y-0 w-px bg-[var(--st-ink)]" style={{ left: `${Math.min(100, (play.time / r.duration) * 100)}%` }} />
      </div>
      <p className="text-[11px] text-[var(--st-mute)]">Bars show measured visual activity. Dots mark moments to review.</p>
    </Group>
  );
}
