"use client";

import { useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { Redo2, Undo2, X } from "lucide-react";
import { StudioShell } from "@/components/studio/studio-shell";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { studio } from "./client";
import { Toggle } from "./controls";
import { Conversation } from "./conversation";
import { EditPanel } from "./edit-panel";
import { Preview } from "./preview";
import { ChecksPanel, FilesPanel, HistoryPanel, QuotePanel } from "./side-panels";
import { Storyboard, TimelineStrip } from "./storyboard";
import { useCapabilities, useStudio } from "./use-studio";

const TABS = ["Storyboard", "Edit", "Files", "Checks", "History"] as const;
type Tab = (typeof TABS)[number];

const ADVANCED = "swappy_studio_advanced";
const watchAdvanced = (notify: () => void) => {
  window.addEventListener("storage", notify);
  return () => window.removeEventListener("storage", notify);
};

export function Workspace({ id }: { id: string }) {
  const api = useStudio(id);
  const { data: capabilities } = useCapabilities();
  const player = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0);
  const [picked, setPicked] = useState<string | null>(null);
  // Before there is a plan, adding files is the useful thing to do.
  const [tab, setTab] = useState<Tab | null>(null);
  const advanced = useSyncExternalStore(watchAdvanced, () => localStorage.getItem(ADVANCED) === "1", () => false);
  const { state } = api;

  if (!state) {
    return (
      <StudioShell title="Studio">
        {api.loading ? (
          <p className="text-sm text-muted-atelier">Opening your project…</p>
        ) : (
          <div role="alert" className="space-y-4 text-sm text-pearl">
            <p>{api.loadError instanceof Error ? api.loadError.message : "This project couldn't be opened."}</p>
            <div className="flex items-center gap-4">
              <Button size="sm" variant="secondary" onClick={() => api.reload()}>
                Try again
              </Button>
              <Link href="/studio" className="text-champagne underline">
                All projects
              </Link>
            </div>
          </div>
        )}
      </StudioShell>
    );
  }

  const scene = state.version?.timeline.scenes.find((s) => s.id === picked);
  const open = tab ?? (state.version ? "Storyboard" : "Files");

  function select(sceneId: string) {
    setPicked(sceneId);
    const start = state?.layout.find((l) => l.scene_id === sceneId)?.start;
    if (start !== undefined) {
      setTime(start);
      // Just past the cut, so the picture shown belongs to this scene.
      if (player.current) player.current.currentTime = start + 0.02;
    }
  }

  return (
    <StudioShell
      title={state.project.title}
      actions={
        <>
          <Button size="sm" variant="ghost" disabled={!state.project.can_undo || !!api.busy} onClick={() => api.run("Undoing", () => studio.undo(id))}>
            <Undo2 className="h-4 w-4" />
            Undo
          </Button>
          <Button size="sm" variant="ghost" disabled={!state.project.can_redo || !!api.busy} onClick={() => api.run("Redoing", () => studio.redo(id))}>
            <Redo2 className="h-4 w-4" />
            Redo
          </Button>
          <Link href="/studio" className="px-2 text-sm text-muted-atelier hover:text-pearl">
            All projects
          </Link>
        </>
      }
    >
      {(api.error || api.notes.length > 0) && (
        <div
          role={api.error ? "alert" : "status"}
          className={cn(
            "mb-4 flex items-start justify-between gap-3 rounded-xl border px-4 py-3 text-sm text-pearl",
            api.error ? "border-[#b45a5a]/50 bg-[#b45a5a]/10" : "border-atelier bg-surface",
          )}
        >
          <p>{api.error || api.notes.join(" ")}</p>
          <button type="button" aria-label="Dismiss" onClick={api.dismiss} className="text-muted-atelier hover:text-pearl">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
        <div className="xl:sticky xl:top-20">
          <Conversation state={state} api={api} />
        </div>
        <div className="min-w-0 space-y-4">
          <Preview state={state} api={api} player={player} onTime={setTime} canRender={capabilities?.rendering ?? true} />
          <QuotePanel state={state} api={api} capabilities={capabilities} />
          <TimelineStrip state={state} api={api} selected={picked} onSelect={select} time={time} />

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
            <div role="tablist" aria-label="Project tools" className="flex gap-1 overflow-x-auto">
              {TABS.map((t) => (
                <button
                  key={t}
                  type="button"
                  role="tab"
                  aria-selected={open === t}
                  onClick={() => setTab(t)}
                  className={cn("rounded-lg px-3 py-2 text-sm", open === t ? "bg-surface-raised text-pearl" : "text-muted-atelier hover:text-pearl")}
                >
                  {t}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-4">
              {api.busy && (
                <span role="status" className="text-xs text-muted-atelier">
                  {api.busy}…
                </span>
              )}
              {open === "Edit" && (
                <Toggle
                  label="More controls"
                  checked={advanced}
                  onChange={(on) => {
                    localStorage.setItem(ADVANCED, on ? "1" : "0");
                    // The browser only tells other tabs, so tell this one too.
                    window.dispatchEvent(new Event("storage"));
                  }}
                />
              )}
            </div>
          </div>
          <div role="tabpanel" aria-label={open}>
            {open === "Storyboard" && <Storyboard state={state} api={api} selected={picked} onSelect={select} capabilities={capabilities} />}
            {open === "Edit" && <EditPanel state={state} api={api} capabilities={capabilities} scene={scene} advanced={advanced} time={time} />}
            {open === "Files" && <FilesPanel state={state} api={api} capabilities={capabilities} />}
            {open === "Checks" && <ChecksPanel state={state} api={api} />}
            {open === "History" && <HistoryPanel state={state} api={api} />}
          </div>
        </div>
      </div>
    </StudioShell>
  );
}
