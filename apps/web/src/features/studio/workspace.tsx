"use client";

import { useCallback, useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft, Blend, Captions, Check, ChevronDown, Clapperboard, Download, Eye, Film, LayoutTemplate, Loader2, MessageSquare, MonitorPlay,
  Music2, Palette, Redo2, ScanSearch, Scissors, Send, SlidersHorizontal, Sparkles, Type, Undo2, X, type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { studio } from "./client";
import { CreateTool } from "./create-tool";
import { Dialogs, History } from "./dialogs";
import { EditorProvider, type DialogId, type Editor, type SideId, type ToolId } from "./editor-context";
import { Help } from "./help";
import { AnalysisTool, Insights } from "./insights";
import { usePlayback } from "./playback";
import { Properties } from "./properties";
import { pickRenders, sceneAt, Stage, type Levels } from "./stage";
import "./studio.css";
import { removeSelection, splitPoint, Timeline, type Selection } from "./timeline";
import { AudioTool, CaptionsTool, ClipsTool, EffectsTool, MediaTool, TemplatesTool, TextTool, TransitionsTool } from "./tools";
import { isActive, type CreateRequest, type StudioState } from "./types";
import { Btn } from "./ui";
import { useCapabilities, useStudio, type StudioApi } from "./use-studio";

const TOOLS: { id: ToolId; label: string; title: string; icon: LucideIcon; body: () => React.JSX.Element }[] = [
  { id: "media", label: "Media", title: "Media", icon: Film, body: MediaTool },
  { id: "create", label: "AI Create", title: "AI Create", icon: Sparkles, body: CreateTool },
  { id: "clips", label: "Clips", title: "Clips", icon: Scissors, body: ClipsTool },
  { id: "audio", label: "Audio", title: "Audio", icon: Music2, body: AudioTool },
  { id: "text", label: "Text", title: "Text", icon: Type, body: TextTool },
  { id: "captions", label: "Captions", title: "Captions", icon: Captions, body: CaptionsTool },
  { id: "transitions", label: "Transitions", title: "Transitions", icon: Blend, body: TransitionsTool },
  { id: "effects", label: "Effects", title: "Effects", icon: Palette, body: EffectsTool },
  { id: "templates", label: "Templates", title: "Templates", icon: LayoutTemplate, body: TemplatesTool },
  { id: "analysis", label: "Analyse", title: "Content analysis", icon: ScanSearch, body: AnalysisTool },
];
const SIDES: { id: SideId; label: string }[] = [
  { id: "help", label: "Ask" },
  { id: "properties", label: "Properties" },
  { id: "insights", label: "Insights" },
  { id: "history", label: "History" },
];
type StudioLayout = { drawer: number; side: number; timeline: number; sideOpen: boolean };

export function Workspace({ id }: { id: string }) {
  const api = useStudio(id);
  if (api.state) return <Loaded api={api} state={api.state} />;
  return (
    <div className="st flex h-dvh flex-col items-center justify-center gap-4 bg-[var(--st-bg)] px-6 text-center">
      {api.loading ? (
        <p role="status" className="flex items-center gap-2 text-sm text-[var(--st-mute)]"><Loader2 className="h-4 w-4 animate-spin" /> Opening your project…</p>
      ) : (
        <div role="alert" className="space-y-4 text-sm">
          <p>{api.loadError instanceof Error ? api.loadError.message : "This project couldn't be opened."}</p>
          <div className="flex justify-center gap-2">
            <Btn onClick={() => api.reload()}>Try again</Btn>
            <Link href="/studio" className="st-btn st-btn--ghost">All projects</Link>
          </div>
        </div>
      )}
    </div>
  );
}

function Loaded({ api, state }: { api: StudioApi; state: StudioState }) {
  const id = state.project.id;
  const router = useRouter();
  const params = useSearchParams();
  const { data: caps } = useCapabilities();
  const projects = useQuery({ queryKey: ["studio-projects"], queryFn: studio.list, staleTime: 30_000 });
  const timeline = state.version?.timeline;
  const play = usePlayback(state.total_seconds);

  const start = params.get("start");
  const [tool, setTool] = useState<ToolId | null>(() => (start === "video" || start === "image" || start === "create" ? "create" : start === "clips" ? "clips" : start === "analyse" ? "analysis" : "media"));
  const [seed, setSeed] = useState<{ n: number; v: Partial<CreateRequest> | null }>(() => ({
    n: 0,
    v: start === "image" ? { kind: "text_to_image", aspect: "4:5" } : start === "video" ? { kind: "text_to_video" } : start === "create" ? { kind: "sequence", seconds: 15 } : null,
  }));
  const [side, setSide] = useState<SideId>(start === "analyse" && (state.analyses.length > 0 || state.jobs.some((j) => j.kind === "analyse")) ? "insights" : "help");
  const [pane, setPane] = useState<"stage" | "tools" | "side">(start === "video" || start === "image" || start === "create" || start === "clips" || start === "analyse" ? "tools" : start === "help" ? "side" : "stage");
  const [dialog, setDialog] = useState<DialogId>(null);
  const [selection, setSelection] = useState<Selection>(null);
  const [mode, setMode] = useState<"live" | "render">("live");
  const [live, setLive] = useState<Partial<Levels>>({});
  const [held, setHeld] = useState<Partial<Levels>>({});
  const [layout, setLayout] = useState<StudioLayout>(() => {
    const fallback: StudioLayout = { drawer: 300, side: 340, timeline: 240, sideOpen: true };
    if (typeof window === "undefined") return fallback;
    try {
      const saved = JSON.parse(localStorage.getItem("swappy_studio_layout") || "null") as Partial<StudioLayout> | null;
      return saved ? { ...fallback, ...saved } : fallback;
    } catch {
      return fallback;
    }
  });
  useEffect(() => { localStorage.setItem("swappy_studio_layout", JSON.stringify(layout)); }, [layout]);
  function resize(part: "drawer" | "side" | "timeline", start: number, axis: "x" | "y", invert = false) {
    return (e: ReactPointerEvent) => {
      e.preventDefault();
      const origin = axis === "x" ? e.clientX : e.clientY;
      const move = (m: PointerEvent) => {
        const delta = ((axis === "x" ? m.clientX : m.clientY) - origin) * (invert ? -1 : 1);
        const next = Math.round(start + delta);
        const limits = part === "timeline" ? [120, 460] : part === "drawer" ? [220, 480] : [260, 560];
        setLayout((cur: StudioLayout) => ({ ...cur, [part]: Math.min(limits[1], Math.max(limits[0], next)) }));
      };
      const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    };
  }
  const picker = useRef<HTMLInputElement>(null);
  const [carried, setCarried] = useState(() => (typeof window === "undefined" ? "" : sessionStorage.getItem(`swappy_error_${id}`) ?? ""));
  useEffect(() => sessionStorage.removeItem(`swappy_error_${id}`), [id]);
  const problem = api.error || carried;
  const dismiss = () => {
    setCarried("");
    api.dismiss();
  };

  const base = timeline?.levels ?? { original: 1, music: 1 };
  const savedLevels = { ...base, ...held };
  const levels = { ...savedLevels, ...live };

  const commitLevel = (k: keyof Levels, v: number) => {
    const value = Math.round(v * 100) / 100;
    setHeld((h) => ({ ...h, [k]: value }));
    setLive((l) => {
      const n = { ...l };
      delete n[k];
      return n;
    });
    void api.edit({ op: "set_levels", [k]: value }).finally(() =>
      setHeld((h) => {
        if (h[k] !== value) return h;
        const n = { ...h };
        delete n[k];
        return n;
      }),
    );
  };

  const openTool = useCallback((t: ToolId) => {
    setTool(t);
    setPane("tools");
  }, []);
  const openSide = useCallback((s: SideId) => {
    setSide(s);
    setPane("side");
  }, []);
  const select = useCallback((s: Selection) => {
    setSelection(s);
    if (s) setSide((cur) => (cur === "insights" ? cur : "properties"));
  }, []);

  // Follow Studio's suggestion once, when a new reply arrives.
  const messages = state.project.messages;
  const seen = useRef(messages.length);
  useEffect(() => {
    if (messages.length <= seen.current) {
      seen.current = messages.length;
      return;
    }
    seen.current = messages.length;
    const last = messages[messages.length - 1];
    if (last?.role !== "studio" || !last.open) return;
    const t = setTimeout(() => {
      if (last.open === "analysis") openSide("insights");
      else if (last.open === "generate") setDialog("generate");
    }, 0);
    return () => clearTimeout(t);
  }, [messages, openSide]);

  const generating = useRef(false);
  useEffect(() => {
    const active = state.jobs.some((j) => j.kind === "generate" && isActive(j));
    const job = state.jobs.find((j) => j.kind === "generate");
    const finished = generating.current && !active && job?.state === "succeeded";
    generating.current = active;
    if (!finished || !job) return;
    const video = job.params.counts_as_video || timeline?.output === "video";
    if (video) setDialog("save");
  }, [state.jobs, timeline?.output]);

  useEffect(() => {
    if (!api.notes.length || api.error) return;
    const t = setTimeout(api.dismiss, 6000);
    return () => clearTimeout(t);
  }, [api.notes, api.error, api.dismiss]);

  const undo = () => api.run("Undoing", () => studio.undo(id));
  const redo = () => api.run("Redoing", () => studio.redo(id));

  const keys = useRef<(e: KeyboardEvent) => void>(() => undefined);
  useEffect(() => {
    keys.current = (e) => {
      const el = e.target as HTMLElement;
      if (dialog || el.closest("input, textarea, select, [contenteditable]")) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey ? state.project.can_redo : state.project.can_undo) void (e.shiftKey ? redo() : undo());
      } else if (mod && e.key.toLowerCase() === "y") {
        e.preventDefault();
        if (state.project.can_redo) void redo();
      } else if (mod || !timeline) return;
      else if (e.key === " " && !el.closest("button, a, [role=button]")) {
        e.preventDefault();
        if (timeline.output === "video") play.toggle();
      } else if (e.key.toLowerCase() === "s" && timeline.output === "video") {
        const p = splitPoint(state, play.time);
        if (p) void api.edit({ op: "split_scene", ...p });
      } else if ((e.key === "Delete" || e.key === "Backspace") && selection) {
        e.preventDefault();
        removeSelection(state, api, selection);
        setSelection(null);
      } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        play.seek(play.time + (e.key === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 1 : 1 / timeline.fps));
      } else if (e.key === "Escape") setSelection(null);
    };
  });
  useEffect(() => {
    const h = (e: KeyboardEvent) => keys.current(e);
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  const scene = (selection?.kind === "scene" && timeline?.scenes.find((s) => s.id === selection.id)) || timeline?.scenes[sceneAt(state, play.time)];
  const editor: Editor = {
    id, state, api, caps, timeline, play, levels, savedLevels, commitLevel, selection, select, scene, openTool, openSide,
    setLevel: (k, v) => {
      setMode("live");
      setLive((l) => ({ ...l, [k]: v }));
    },
    openDialog: (d) => {
      if (d) play.pause();
      setDialog(d);
    },
    createSeed: seed.v,
    startCreate: (v) => {
      setSeed((s) => ({ n: s.n + 1, v }));
      openTool("create");
    },
    jump: (t) => {
      play.pause();
      play.seek(t);
      setPane("stage");
    },
  };

  const current = TOOLS.find((t) => t.id === tool);
  const Body = current?.body;
  const render = pickRenders(state).current[0];
  const waiting = state.quote.lines.length > 0 && !state.jobs.some((j) => j.kind === "generate" && isActive(j));
  const previewing = state.jobs.some((j) => j.kind === "render" && isActive(j));
  const failedRender = !previewing && state.jobs.find((j) => j.kind === "render" && j.version_id === state.version?.id)?.state === "failed";

  return (
    <EditorProvider value={editor}>
      <div className="st st-work" data-pane={pane} style={{ "--st-drawer": `${tool ? layout.drawer : 0}px`, "--st-side": `${layout.sideOpen ? layout.side : 0}px`, "--st-timeline": `${layout.timeline}px` } as CSSProperties}>
        <header className="flex min-w-0 items-center gap-1.5 border-b border-[var(--st-line)] bg-[var(--st-panel)] px-2 sm:px-3">
          <Link href="/studio" aria-label="All projects" className="st-btn st-btn--ghost st-icon"><ArrowLeft className="h-4 w-4" /></Link>
          <Clapperboard className="hidden h-4 w-4 text-[var(--st-accent)] sm:block" aria-hidden />
          <input
            key={state.project.title}
            aria-label="Project name"
            defaultValue={state.project.title}
            maxLength={120}
            onBlur={(e) => {
              const title = e.target.value.trim();
              if (title && title !== state.project.title) void api.run("Saving", () => studio.change(id, { title }));
              else e.target.value = state.project.title;
            }}
            onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
            className="h-8 min-w-16 max-w-32 rounded-lg bg-transparent px-2 text-sm font-medium [field-sizing:content] hover:bg-[var(--st-raise)] focus:bg-[var(--st-raise)] sm:max-w-56"
          />
          <label className="relative hidden sm:block">
            <span className="sr-only">Switch project</span>
            <select
              className="h-8 w-8 cursor-pointer appearance-none rounded-full bg-transparent text-transparent hover:bg-[var(--st-raise)]"
              value={id}
              onChange={(e) => router.push(`/studio/${e.target.value}`)}
            >
              {!projects.data?.some((p) => p.id === id) && <option value={id}>{state.project.title}</option>}
              {projects.data?.map((p) => <option key={p.id} value={p.id} className="bg-[#17171a] text-white">{p.title}</option>)}
            </select>
            <ChevronDown className="pointer-events-none absolute left-2 top-2 h-4 w-4 text-[var(--st-mute)]" />
          </label>
          {caps?.tokens_left != null && <span className="st-mono hidden text-xs text-[var(--st-mute)] lg:inline">{caps.tokens_left} tokens left today</span>}
          <span role="status" className="hidden items-center gap-1.5 text-xs text-[var(--st-mute)] md:flex">
            {api.busy ? <><Loader2 className="h-3 w-3 animate-spin" /> {api.busy}…</> : <><Check className="h-3 w-3" /> Saved</>}
          </span>
          <div className="ml-auto flex items-center gap-1">
            <Btn icon tone="ghost" aria-label="Undo" title="Undo (Ctrl+Z)" disabled={!state.project.can_undo} onClick={undo}><Undo2 className="h-4 w-4" /></Btn>
            <Btn icon tone="ghost" aria-label="Redo" title="Redo (Ctrl+Shift+Z)" disabled={!state.project.can_redo} onClick={redo}><Redo2 className="h-4 w-4" /></Btn>
            {waiting && (
              <Btn className="max-sm:!hidden" onClick={() => editor.openDialog("generate")}><Sparkles className="h-3.5 w-3.5 text-[var(--st-accent)]" /> Generate</Btn>
            )}
            <Btn
              tone="ghost"
              className="max-md:!hidden"
              disabled={!state.ready_to_render || (!render && previewing)}
              onClick={() => {
                setPane("stage");
                if (render) setMode(mode === "render" ? "live" : "render");
                else void api.run("Starting preview", () => studio.render(id, "preview")).then((ok) => ok && setMode("render"));
              }}
            >
              <Eye className="h-3.5 w-3.5" /> {mode === "render" && render ? "Edit" : "Preview"}
            </Btn>
            <Btn disabled={!timeline} onClick={() => editor.openDialog("export")} aria-label="Export"><Download className="h-3.5 w-3.5" /><span className="hidden sm:inline">Export</span></Btn>
            <Btn tone="primary" disabled={!timeline} onClick={() => editor.openDialog("publish")} aria-label="Publish"><Send className="h-3.5 w-3.5" /><span className="hidden sm:inline">Publish</span></Btn>
            <Btn className="max-lg:!hidden" aria-pressed={layout.sideOpen} onClick={() => setLayout((cur: StudioLayout) => ({ ...cur, sideOpen: !cur.sideOpen }))}>{layout.sideOpen ? "Hide panel" : "Show panel"}</Btn>
          </div>
        </header>

        <div className="st-body">
          <nav className="st-rail st-scroll" aria-label="Tools">
            {TOOLS.map((t) => (
              <button key={t.id} type="button" aria-pressed={tool === t.id} onClick={() => (tool === t.id && window.innerWidth >= 1024 ? setTool(null) : openTool(t.id))}>
                <t.icon className="h-[18px] w-[18px]" aria-hidden />
                {t.label}
              </button>
            ))}
            <div className="mt-auto flex flex-col gap-1 border-t border-[var(--st-line)] pt-2">
              {([["/dashboard", "Home"], ["/trends", "Trends"], ["/subscriptions", "Plans"], ["/settings", "Settings"]] as const).map(([href, label]) => (
                <Link key={href} href={href} className="rounded-lg px-1 py-1.5 text-center text-[10.5px] text-[var(--st-mute)] hover:bg-[var(--st-raise)] hover:text-[var(--st-ink)]">{label}</Link>
              ))}
            </div>
          </nav>
          {current && Body ? (
            <aside className="st-drawer" aria-label={current.title}>
              <div className="flex h-11 shrink-0 items-center justify-between border-b border-[var(--st-line)] pl-4 pr-2">
                <h2 className="text-[13px] font-semibold">{current.title}</h2>
                <Btn icon size="sm" tone="ghost" aria-label="Close panel" onClick={() => { if (window.innerWidth < 1024) setPane("stage"); else setTool(null); }}><X className="h-3.5 w-3.5" /></Btn>
              </div>
              <div key={`${current.id}-${current.id === "create" ? seed.n : 0}`} className="st-panel-in st-scroll min-h-0 flex-1 overflow-y-auto">
                <Body />
              </div>
              <button type="button" aria-label="Resize tools panel" className="st-split st-split--drawer" onPointerDown={resize("drawer", layout.drawer, "x")} />
            </aside>
          ) : (
            <div />
          )}

          <div className="relative grid min-h-0 min-w-0">
            <Stage
              state={state}
              api={api}
              play={play}
              levels={levels}
              mode={mode}
              setMode={setMode}
              capabilities={caps}
              selectedText={selection?.kind === "text" ? selection.id : null}
              onSelectText={(t) => select({ kind: "text", id: t })}
              onSelectScene={(s) => select({ kind: "scene", id: s })}
              onUpload={() => picker.current?.click()}
              onCreate={() => editor.startCreate({ kind: "text_to_video" })}
            />
            <input ref={picker} type="file" multiple hidden accept="image/*,video/*" onChange={(e) => { const f = [...(e.target.files ?? [])]; e.target.value = ""; if (f.length) void api.upload(f, "footage", false, undefined, true); }} />
            <div className="pointer-events-none fixed inset-x-0 top-16 z-40 flex justify-center px-4">
              {(problem || api.notes.length > 0 || failedRender || (api.uploading && tool !== "media" && tool !== "audio")) && (
                <div role={problem ? "alert" : "status"} className={cn("st-fade pointer-events-auto flex max-w-md items-start gap-3 rounded-xl border bg-[var(--st-raise)] px-3.5 py-2.5 text-[13px] shadow-2xl", problem ? "border-[rgba(180,90,90,.6)]" : "border-[var(--st-line-strong)]")}>
                  <span className="flex-1">{problem || api.notes.join(" ") || (failedRender ? "The preview couldn't be rendered." : `Uploading ${api.uploading?.name} · ${Math.round((api.uploading?.fraction ?? 0) * 100)}%`)}</span>
                  {failedRender && !problem && !api.notes.length && <button type="button" className="text-[var(--st-accent)]" onClick={() => api.run("Trying again", () => studio.render(id, "preview"))}>Retry</button>}
                  {(problem || api.notes.length > 0) && <button type="button" aria-label="Dismiss" onClick={dismiss}><X className="h-3.5 w-3.5" /></button>}
                </div>
              )}
            </div>
          </div>

          <aside className="st-side" data-wide={side === "insights"} data-closed={!layout.sideOpen} aria-label="Assistant and details">
            <button type="button" aria-label="Resize side panel" className="st-split st-split--side" onPointerDown={resize("side", layout.side, "x", true)} />
            <div role="tablist" aria-label="Side panel" className="flex h-11 shrink-0 items-center gap-0.5 overflow-x-auto border-b border-[var(--st-line)] px-2">
              {SIDES.map((s) => (
                <button key={s.id} type="button" role="tab" aria-selected={side === s.id} onClick={() => setSide(s.id)} className={cn("h-7 shrink-0 rounded-full px-2.5 text-xs font-medium transition-colors", side === s.id ? "bg-[var(--st-hover)] text-[var(--st-ink)]" : "text-[var(--st-mute)] hover:text-[var(--st-ink)]")}>
                  {s.label}
                </button>
              ))}
            </div>
            <div role="tabpanel" key={side} className={cn("st-fade flex min-h-0 flex-1 flex-col", side !== "help" && "st-scroll overflow-y-auto")}>
              {side === "help" && <Help />}
              {side === "properties" && <Properties />}
              {side === "insights" && <Insights />}
              {side === "history" && <History />}
            </div>
          </aside>
        </div>

        <div>
          {timeline && timeline.scenes.length > 0 && state.total_seconds > 0 && (
            <div className={cn(pane !== "stage" && "max-lg:hidden")} style={{ height: layout.timeline }}>
              <button type="button" aria-label="Resize timeline" className="st-split st-split--timeline" onPointerDown={resize("timeline", layout.timeline, "y", true)} />
              <Timeline state={state} api={api} play={play} selection={selection} onSelect={select} onDropAsset={(asset_id, index) => api.edit({ op: "add_scene", asset_id, index })} />
            </div>
          )}
        </div>

        <nav className="st-mobilebar" aria-label="Workspace">
          {([["stage", "Preview", MonitorPlay], ["tools", "Tools", SlidersHorizontal], ["side", "Ask", MessageSquare]] as const).map(([p, label, Icon]) => (
            <button key={p} type="button" aria-pressed={pane === p} onClick={() => { if (p === "tools" && !tool) setTool("media"); setPane(p); }}>
              <Icon className="h-4 w-4" /> {label}
            </button>
          ))}
        </nav>
        <Dialogs open={dialog} />
      </div>
    </EditorProvider>
  );
}
