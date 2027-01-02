"use client";

import { useRef, useState, type CSSProperties } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ArrowUp, Clapperboard, Crown, FolderOpen, ImageIcon, LayoutDashboard, MessageSquare, Plus, ScanSearch, Scissors, Settings, Sparkles, Trash2, TrendingUp, Upload, Video, type LucideIcon } from "lucide-react";
import { StudioShell } from "@/components/studio/studio-shell";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { mediaUrl, studio } from "./client";
import "./studio.css";
import type { ProjectRow } from "./types";
import { Bar, Btn, Modal, tc, when } from "./ui";
import { useCapabilities } from "./use-studio";

const STATUS: Record<ProjectRow["status"], [string, string]> = {
  empty: ["Empty", ""],
  draft: ["Draft", ""],
  needs_generation: ["Needs generation", "st-tag--ai"],
  exported: ["Exported", "st-tag--good"],
};
type Intent = "upload" | "clips" | "analyse";
const INTENT: Record<Intent, string> = { upload: "Upload and edit", clips: "Repurpose a video", analyse: "Analyse content" };

export function Library({ start }: { start?: string }) {
  const router = useRouter();
  const client = useQueryClient();
  const { data: caps } = useCapabilities();
  const projects = useQuery({ queryKey: ["studio-projects"], queryFn: studio.list });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [deleting, setDeleting] = useState<ProjectRow | null>(null);
  const [opening, setOpening] = useState<"open" | "help" | null>(start === "help" ? "help" : null);
  const [intent, setIntent] = useState<Intent | null>(start === "upload" || start === "clips" || start === "analyse" ? start : null);
  const [files, setFiles] = useState<File[]>([]);
  const [seen, setSeen] = useState(start);
  if (start !== seen) {
    setSeen(start);
    if (start === "help") setOpening("help");
    if (start === "upload" || start === "clips" || start === "analyse") setIntent(start);
  }
  const [progress, setProgress] = useState<{ name: string; f: number } | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const off = !!busy || (caps ? !caps.storage : false);
  const rows = projects.data ?? [];
  const recent = rows[0];

  async function go(label: string, work: () => Promise<string>) {
    setBusy(label);
    setError("");
    try {
      const href = await work();
      void client.invalidateQueries({ queryKey: ["studio-projects"] });
      router.push(href);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The project couldn't be started.");
      setBusy("");
      setProgress(null);
      void client.invalidateQueries({ queryKey: ["studio-projects"] });
    }
  }
  const fresh = (start?: string) => go(start ?? "new", async () => `/studio/${(await studio.create("economy")).project.id}${start ? `?start=${start}` : ""}`);

  function plan() {
    const prompt = text.trim();
    if (!prompt) return;
    void go("plan", async () => {
      const { project } = await studio.create("economy");
      try {
        await studio.message(project.id, prompt);
      } catch (e) {
        // The project exists either way; keep the words so they can be sent again.
        sessionStorage.setItem(`swappy_draft_${project.id}`, prompt);
        sessionStorage.setItem(`swappy_error_${project.id}`, e instanceof Error ? e.message : "The plan couldn't be started.");
      }
      return `/studio/${project.id}`;
    });
  }

  function close() {
    if (busy) return;
    setIntent(null);
    setOpening(null);
    setError("");
    // Drop the entry point so a refresh doesn't reopen it.
    if (start) window.history.replaceState(null, "", "/studio");
  }

  function choose(i: Intent) {
    setIntent(i);
    setFiles([]);
    setError("");
  }

  function place(target?: string) {
    const i = intent!;
    void go("upload", async () => {
      const pid = target ?? (await studio.create("economy")).project.id;
      const ids: string[] = [];
      try {
        for (const f of files) {
          setProgress({ name: f.name, f: 0 });
          ids.push((await studio.upload(pid, f, "footage", false, (x) => setProgress({ name: f.name, f: x }))).id);
        }
      } catch (e) {
        if (!target && !ids.length) await studio.remove(pid).catch(() => undefined);
        throw e;
      }
      await studio.place(pid, ids.slice(0, 40));
      if (i === "analyse") await studio.analyse(pid).catch((e) => sessionStorage.setItem(`swappy_error_${pid}`, e instanceof Error ? e.message : "Analysis couldn't start."));
      return `/studio/${pid}${i === "upload" ? "" : `?start=${i}`}`;
    });
  }

  const actions: { label: string; icon: LucideIcon; run: () => void; key?: string }[] = [
    { label: "Create with AI", icon: Sparkles, run: () => fresh("create"), key: "create" },
    { label: "Upload and edit", icon: Upload, run: () => choose("upload") },
    { label: "New project", icon: Plus, run: () => fresh(), key: "new" },
    { label: "Open project", icon: FolderOpen, run: () => setOpening("open") },
    { label: "Generate video", icon: Video, run: () => fresh("video"), key: "video" },
    { label: "Generate image", icon: ImageIcon, run: () => fresh("image"), key: "image" },
    { label: "Repurpose", icon: Scissors, run: () => choose("clips") },
    { label: "Analyse", icon: ScanSearch, run: () => choose("analyse") },
    { label: "Ask Studio", icon: MessageSquare, run: () => setOpening("help") },
  ];
  const d = (ms: number) => ({ "--d": `${ms}ms` }) as CSSProperties;

  return (
    <StudioShell title="Studio" bare>
      <div className="st st-home">
        <nav className="st-home-rail" aria-label="Studio">
          <p className="st-eyebrow px-2 pb-2">Studio</p>
          {actions.map((a) => (
            <button key={a.label} type="button" onClick={a.run} disabled={off && a.label !== "Open project"}>
              <a.icon className="h-4 w-4" /> {a.label}
            </button>
          ))}
          <div className="mt-4 border-t border-[var(--st-line)] pt-3">
            {([["/dashboard", "Home", LayoutDashboard], ["/trends", "Trends", TrendingUp], ["/subscriptions", "Plans", Crown], ["/settings", "Settings", Settings]] as const).map(([href, label, Icon]) => (
              <Link key={href} href={href}><Icon className="h-4 w-4" /> {label}</Link>
            ))}
          </div>
        </nav>
        <div className="min-w-0 flex-1">
        <section className="mx-auto max-w-3xl pb-12 pt-2 text-left sm:pt-8">
          <p className="st-eyebrow st-rise">Swappy Studio</p>
          <h1 className="st-rise mt-4 max-w-xl font-display text-[clamp(2.4rem,6vw,4.4rem)] font-medium leading-[0.96] tracking-[-0.04em]" style={d(60)}>
            Make something worth watching.
          </h1>
          <p className="st-rise mt-4 max-w-md text-[15px] leading-relaxed text-[var(--st-mute)]" style={d(120)}>
            Describe an idea or bring your own footage. Edit, refine and publish from one place.
          </p>
          <form
            className="st-glass st-rise mt-8 flex max-w-2xl items-end gap-2 rounded-[22px] p-2 text-left"
            style={d(180)}
            onSubmit={(e) => {
              e.preventDefault();
              plan();
            }}
          >
            <textarea
              aria-label="What do you want to make?"
              rows={2}
              maxLength={4000}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  if (!off) plan();
                }
              }}
              placeholder="A 15-second cinematic video of Melbourne at night"
              className="min-w-0 flex-1 resize-none bg-transparent px-3 py-2 text-[15px] outline-none placeholder:text-[rgba(244,241,236,.4)] focus-visible:!outline-none"
            />
            <Btn tone="primary" icon type="submit" aria-label="Plan it" loading={busy === "plan"} disabled={!text.trim() || off} className="!h-10 !w-10">
              {busy !== "plan" && <ArrowUp className="h-4 w-4" />}
            </Btn>
          </form>
          <div className="mt-5 flex flex-wrap gap-2 lg:hidden">
            {([["/dashboard", "Home"], ["/trends", "Trends"], ["/subscriptions", "Plans"], ["/settings", "Settings"]] as const).map(([href, label]) => (
              <Link key={href} href={href} className="st-chip">{label}</Link>
            ))}
          </div>
          <div className="st-rise mt-6 flex flex-wrap gap-2 lg:hidden" style={d(240)}>
            {actions.map((a) => (
              <Btn key={a.label} onClick={a.run} loading={!!a.key && busy === a.key} disabled={off && a.label !== "Open project"}>
                {!(a.key && busy === a.key) && <a.icon className="h-3.5 w-3.5 text-[var(--st-accent)]" />} {a.label}
              </Btn>
            ))}
          </div>
          {caps && !caps.storage && <p role="status" className="mt-6 text-sm text-[var(--st-accent)]">The Studio isn&apos;t set up on this server yet.</p>}
          {error && !intent && !opening && <p role="alert" className="mt-6 text-sm text-[#e0a0a0]">{error}</p>}
        </section>

        {recent && (
          <Link href={`/studio/${recent.id}`} className="st-rise group mb-10 flex items-center gap-4 rounded-2xl border border-[var(--st-line)] bg-[var(--st-panel)] p-3 transition-colors hover:border-[var(--st-line-strong)]" style={d(300)}>
            <Cover p={recent} className="h-16 w-24 shrink-0 rounded-xl" />
            <span className="min-w-0 flex-1">
              <span className="st-eyebrow block">Continue</span>
              <span className="mt-1 block truncate font-display text-lg">{recent.title}</span>
              <span className="text-xs text-[var(--st-mute)]">Edited {when(recent.updated_at).toLowerCase()}</span>
            </span>
            <ArrowRight className="mr-3 h-5 w-5 text-[var(--st-mute)] transition-transform duration-300 group-hover:translate-x-1 group-hover:text-[var(--st-ink)]" />
          </Link>
        )}

        <section aria-labelledby="recent">
          <div className="mb-4 flex items-baseline justify-between">
            <h2 id="recent" className="font-display text-xl font-medium">Recent projects</h2>
            {rows.length > 0 && <span className="st-mono text-xs text-[var(--st-mute)]">{rows.length}</span>}
          </div>
          {projects.isLoading ? (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-5">{[0, 1, 2, 3, 4].map((i) => <div key={i} className="st-skeleton aspect-[3/4]" />)}</div>
          ) : projects.error ? (
            <div role="alert" className="flex items-center gap-3 text-sm">
              Your projects couldn&apos;t be loaded. <Btn size="sm" onClick={() => projects.refetch()}>Try again</Btn>
            </div>
          ) : !rows.length ? (
            <p className="rounded-2xl border border-dashed border-[var(--st-line-strong)] px-6 py-14 text-center text-sm text-[var(--st-mute)]">Your projects will appear here.</p>
          ) : (
            <ul className="grid grid-cols-2 gap-x-4 gap-y-6 sm:grid-cols-3 xl:grid-cols-5">
              {rows.map((p, i) => (
                <li key={p.id} className="st-rise group relative" style={d(Math.min(i, 8) * 40 + 320)}>
                  <Link href={`/studio/${p.id}`} className="block">
                    <span className="relative block overflow-hidden rounded-2xl border border-[var(--st-line)]">
                      <Cover p={p} className="aspect-[3/4] w-full transition-transform duration-700 ease-[cubic-bezier(.22,1,.36,1)] group-hover:scale-[1.04]" />
                      <span className="absolute inset-x-0 bottom-0 flex items-end justify-between bg-gradient-to-t from-black/80 to-transparent p-2.5 pt-10">
                        <span className={cn("st-tag !bg-black/60", STATUS[p.status][1])}>{STATUS[p.status][0]}</span>
                        {p.seconds > 0 && <span className="st-mono text-[11px]">{tc(p.seconds)}</span>}
                      </span>
                    </span>
                    <span className="mt-2.5 block truncate text-sm font-medium">{p.title}</span>
                    <span className="block text-xs text-[var(--st-mute)]">{[p.output && p.output[0].toUpperCase() + p.output.slice(1), when(p.updated_at)].filter(Boolean).join(" · ")}</span>
                  </Link>
                  <button type="button" aria-label={`Delete ${p.title}`} onClick={() => setDeleting(p)} className="absolute right-2 top-2 flex h-7 w-7 items-center justify-center rounded-full bg-black/60 text-[var(--st-soft)] transition-opacity hover:text-white lg:opacity-0 lg:focus-visible:opacity-100 lg:group-hover:opacity-100">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        {intent && (
          <Modal title={INTENT[intent]} onClose={close}>
            <div className="space-y-4 p-5">
              <input ref={picker} type="file" hidden multiple={intent === "upload"} accept={intent === "clips" ? "video/*" : "image/*,video/*"} onChange={(e) => { setFiles([...(e.target.files ?? [])]); e.target.value = ""; }} />
              <button
                type="button"
                disabled={!!busy}
                onClick={() => picker.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => { e.preventDefault(); setFiles([...e.dataTransfer.files].slice(0, intent === "upload" ? 40 : 1)); }}
                className="flex w-full flex-col items-center gap-2 rounded-xl border border-dashed border-[var(--st-line-strong)] px-4 py-8 text-sm hover:bg-[var(--st-raise)]"
              >
                <Upload className="h-5 w-5 text-[var(--st-accent)]" />
                {files.length ? files.map((f) => f.name).join(", ") : intent === "clips" ? "Choose a video" : "Choose media or drop it here"}
              </button>
              {progress && <Bar value={progress.f} label={progress.f < 1 ? progress.name : `Checking ${progress.name}`} />}
              {error && <p role="alert" className="text-xs text-[#e0a0a0]">{error}</p>}
              {files.length > 0 && (
                <div className="space-y-2">
                  <Btn tone="primary" size="lg" className="w-full" loading={busy === "upload"} onClick={() => place()}>Start a new project</Btn>
                  {rows.length > 0 && (
                    <select aria-label="Add to an existing project" className="st-input" value="" disabled={!!busy} onChange={(e) => e.target.value && place(e.target.value)}>
                      <option value="">Or add to an existing project…</option>
                      {rows.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
                    </select>
                  )}
                </div>
              )}
              {intent !== "clips" && !files.length && rows.some((p) => p.status !== "empty") && (
                <select aria-label={intent === "analyse" ? "Analyse an existing project" : "Edit an existing project"} className="st-input" value="" onChange={(e) => e.target.value && router.push(`/studio/${e.target.value}${intent === "analyse" ? "?start=analyse" : ""}`)}>
                  <option value="">{intent === "analyse" ? "Or analyse an existing project…" : "Or edit an existing project…"}</option>
                  {rows.filter((p) => p.status !== "empty").map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
                </select>
              )}
            </div>
          </Modal>
        )}

        {opening && (
          <Modal title={opening === "help" ? "Ask Studio" : "Open project"} onClose={close}>
            {opening === "help" && (
              <div className="space-y-3 border-b border-[var(--st-line)] p-5">
                <p className="text-sm leading-relaxed text-[var(--st-mute)]">
                  Ask for hooks, captions, ideas or edits.{rows.length > 0 && " Pick a project below to work on it together."}
                </p>
                <Btn tone="primary" className="w-full" loading={busy === "help"} disabled={off} onClick={() => fresh("help")}>Start a new conversation</Btn>
                {error && <p role="alert" className="text-xs text-[#e0a0a0]">{error}</p>}
              </div>
            )}
            {projects.isLoading ? <p className="p-6 text-sm text-[var(--st-mute)]">Loading your projects…</p> : !rows.length ? (opening === "open" && <p className="p-6 text-sm text-[var(--st-mute)]">No projects yet.</p>) : (
              <ul className="p-2">
                {rows.map((p) => (
                  <li key={p.id}>
                    <Link href={`/studio/${p.id}${opening === "help" ? "?start=help" : ""}`} className="flex items-center gap-3 rounded-xl p-2 hover:bg-[var(--st-raise)]">
                      <Cover p={p} className="h-10 w-10 shrink-0 rounded-lg" />
                      <span className="min-w-0 flex-1 truncate text-sm">{p.title}</span>
                      <span className="text-xs text-[var(--st-mute)]">{when(p.updated_at)}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            {opening === "help" && <EarlierChat />}
          </Modal>
        )}

        {deleting && (
          <Modal title="Delete project" onClose={() => setDeleting(null)}>
            <div className="space-y-4 p-5 text-sm">
              <p>“{deleting.title}” and all its files will be deleted permanently.</p>
              <div className="flex justify-end gap-2">
                <Btn tone="ghost" onClick={() => setDeleting(null)}>Keep</Btn>
                <Btn
                  tone="danger"
                  onClick={async () => {
                    try {
                      await studio.remove(deleting.id);
                    } catch (e) {
                      setError(e instanceof Error ? e.message : "The project couldn't be deleted.");
                    }
                    setDeleting(null);
                    void client.invalidateQueries({ queryKey: ["studio-projects"] });
                  }}
                >
                  Delete
                </Btn>
              </div>
            </div>
          </Modal>
        )}
        </div>
      </div>
    </StudioShell>
  );
}

/** The conversation saved by the old AI help page stays readable here. */
function EarlierChat() {
  const client = useQueryClient();
  const thread = useQuery({ queryKey: ["agent-thread"], queryFn: () => api.getAgentThread(), retry: false });
  const [error, setError] = useState("");
  const messages = thread.data?.messages ?? [];
  if (!messages.length) return null;
  const fail = (e: unknown) => setError(e instanceof Error ? e.message : "That didn't work.");
  return (
    <details className="border-t border-[var(--st-line)] px-5 py-4 text-sm">
      <summary className="cursor-pointer text-[var(--st-soft)]">Earlier AI help conversation</summary>
      <div className="mt-3 space-y-3">
        {messages.map((m, i) => (
          <div key={i} className={cn("whitespace-pre-wrap break-words text-[13px] leading-relaxed", m.role === "user" ? "rounded-xl bg-[var(--st-raise)] px-3 py-2" : "text-[var(--st-soft)]")}>
            {m.content}
            {m.file_id && (
              <Btn size="sm" className="mt-2 flex" onClick={() => api.downloadAgentFile(m.file_id || "", m.filename || "upload").catch(fail)}>Download upload</Btn>
            )}
          </div>
        ))}
        {error && <p role="alert" className="text-xs text-[#e0a0a0]">{error}</p>}
        <Btn size="sm" tone="ghost" onClick={() => window.confirm("Clear this earlier conversation?") && api.clearAgentThread().then((t) => client.setQueryData(["agent-thread"], t)).catch(fail)}>Clear</Btn>
      </div>
    </details>
  );
}

function Cover({ p, className }: { p: ProjectRow; className?: string }) {
  return (
    <span className={cn("flex items-center justify-center overflow-hidden bg-[var(--st-raise)] text-[var(--st-mute)]", className)}>
      {p.thumbnail_url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={mediaUrl(p.thumbnail_url)} alt="" loading="lazy" className="h-full w-full object-cover" />
      ) : (
        <Clapperboard className="h-5 w-5 opacity-50" />
      )}
    </span>
  );
}
