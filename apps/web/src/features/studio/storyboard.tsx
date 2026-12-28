"use client";

import { useRef, useState } from "react";
import { ImagePlus, RefreshCw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { mediaUrl, studio } from "./client";
import { clock, FIELD, words } from "./controls";
import type { Capabilities, StudioState } from "./types";
import type { StudioApi } from "./use-studio";

interface Props {
  state: StudioState;
  api: StudioApi;
  selected: string | null;
  onSelect: (sceneId: string) => void;
}

/** Scenes to scale, with B-roll, text and sound underneath. Drag a scene to move it. */
export function TimelineStrip({ state, api, selected, onSelect, time }: Props & { time: number }) {
  const [dragging, setDragging] = useState<string | null>(null);
  const timeline = state.version?.timeline;
  const total = state.total_seconds;
  if (!timeline || !total || timeline.output !== "video") return null;
  const place = (start: number, seconds: number) => ({
    left: `${(start / total) * 100}%`,
    width: `${Math.max(0.6, (Math.min(seconds, total - start) / total) * 100)}%`,
  });
  const startOf = (sceneId: string) => state.layout.find((l) => l.scene_id === sceneId)?.start ?? 0;
  const soundName = (a: (typeof timeline.audio)[number]) =>
    a.synth ? words(a.synth.replace("bed_", "")) : (state.assets.find((x) => x.id === a.asset_id)?.filename ?? "Sound");
  const bar = "absolute inset-y-0 truncate rounded border px-1.5 text-left text-[10px] leading-5";

  return (
    <section className="rounded-2xl border border-atelier bg-surface/60 p-4" aria-label="Timeline">
      <div className="mb-2 flex justify-between text-xs tabular-nums text-muted-atelier">
        <span>{clock(Math.min(time, total))}</span>
        <span>{clock(total)}</span>
      </div>
      <div className="relative space-y-1.5">
        <div className="relative h-11">
          {state.layout.map((l, i) => (
            <button
              key={l.scene_id}
              type="button"
              draggable
              onDragStart={() => setDragging(l.scene_id)}
              onDragEnd={() => setDragging(null)}
              onDragOver={(e) => dragging && e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                if (dragging && dragging !== l.scene_id) void api.edit({ op: "move_scene", scene_id: dragging, to_index: i });
                setDragging(null);
              }}
              onClick={() => onSelect(l.scene_id)}
              aria-pressed={selected === l.scene_id}
              title={`${timeline.scenes[i]?.title ?? "Scene"}, ${l.seconds.toFixed(1)} s`}
              style={place(l.start, l.seconds)}
              className={cn(
                "absolute inset-y-0 truncate rounded-md border px-2 text-left text-xs",
                selected === l.scene_id ? "z-10 border-champagne bg-champagne/25 text-pearl" : "border-atelier bg-surface-raised text-muted-atelier hover:text-pearl",
              )}
            >
              {i + 1}
            </button>
          ))}
        </div>
        {timeline.cutaways.length > 0 && (
          <div className="relative h-5">
            {timeline.cutaways.map((c) => (
              <span key={c.id} style={place(c.start, c.duration)} className={cn(bar, "border-steel/40 bg-steel/15 text-pearl")}>
                B-roll
              </span>
            ))}
          </div>
        )}
        {timeline.text.length > 0 && (
          <div className="relative h-5">
            {timeline.text.map((t) => (
              <span key={t.id} style={place(startOf(t.scene_id) + t.offset, t.duration)} className={cn(bar, "border-champagne/30 bg-champagne/10 text-pearl")}>
                {t.text}
              </span>
            ))}
          </div>
        )}
        {timeline.audio.map((a) => (
          <div key={a.id} className="relative h-5">
            <span style={place(a.start, a.duration ?? total)} className={cn(bar, "border-[#6f9b7a]/40 bg-[#6f9b7a]/15 text-pearl")}>
              {soundName(a)}
            </span>
          </div>
        ))}
        <div className="pointer-events-none absolute inset-y-0 z-20 w-px bg-pearl" style={{ left: `${Math.min(100, (time / total) * 100)}%` }} />
      </div>
    </section>
  );
}

export function Storyboard({ state, api, selected, onSelect, capabilities }: Props & { capabilities?: Capabilities }) {
  const timeline = state.version?.timeline;
  if (!timeline) return <p className="py-10 text-center text-sm text-muted-atelier">Describe what you want and the scenes will appear here.</p>;
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {timeline.scenes.map((scene, i) => (
        <SceneCard
          key={scene.id}
          index={i}
          state={state}
          api={api}
          selected={selected === scene.id}
          onSelect={() => onSelect(scene.id)}
          canGenerate={!!capabilities && capabilities.generation !== "off"}
        />
      ))}
    </ul>
  );
}

function SceneCard({
  index,
  state,
  api,
  selected,
  onSelect,
  canGenerate,
}: {
  index: number;
  state: StudioState;
  api: StudioApi;
  selected: boolean;
  onSelect: () => void;
  canGenerate: boolean;
}) {
  const picker = useRef<HTMLInputElement>(null);
  const [remaking, setRemaking] = useState(false);
  const [change, setChange] = useState("");
  const [over, setOver] = useState(false);
  const timeline = state.version!.timeline;
  const scene = timeline.scenes[index];
  const asset = state.assets.find((a) => a.id === scene.asset_id);
  const needed = scene.generation?.status === "needed";
  const own = state.assets.filter((a) => a.info.kind !== "audio" && a.role !== "reference" && a.id !== scene.asset_id);
  const add = (files: FileList | null) => files?.length && api.upload([files[0]], "footage", false, scene.id);

  return (
    <li
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          setOver(true);
        }
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        if (!e.dataTransfer.files.length) return;
        e.preventDefault();
        setOver(false);
        void add(e.dataTransfer.files);
      }}
      className={cn(
        "rounded-xl border bg-surface-raised/50 p-3",
        over ? "border-steel" : selected ? "border-champagne/60" : "border-atelier",
      )}
    >
      <button type="button" onClick={onSelect} className="flex w-full gap-3 text-left">
        <span className="flex h-20 w-20 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-canvas text-xs text-muted-atelier">
          {asset?.poster_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={mediaUrl(asset.poster_url)} alt="" className="h-full w-full object-cover" />
          ) : (
            "No clip"
          )}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center justify-between gap-2 text-sm text-pearl">
            <span className="truncate">
              {index + 1}. {scene.title}
            </span>
            {timeline.output === "video" && <span className="shrink-0 text-xs tabular-nums text-muted-atelier">{scene.duration.toFixed(1)} s</span>}
          </span>
          <span className="mt-1 line-clamp-3 text-xs leading-relaxed text-muted-atelier">{scene.shot.description}</span>
        </span>
      </button>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {needed && <Badge variant="warning">{asset ? "Waiting to be remade" : "Needs a shot"}</Badge>}
        <input
          ref={picker}
          type="file"
          accept="image/*,video/*"
          className="hidden"
          onChange={(e) => {
            void add(e.target.files);
            e.target.value = "";
          }}
        />
        <Button size="sm" variant="secondary" disabled={!!api.busy} onClick={() => picker.current?.click()}>
          <ImagePlus className="h-4 w-4" />
          {asset ? "Replace" : "Add clip or photo"}
        </Button>
        {own.length > 0 && (
          <select
            aria-label={`Use an existing file in scene ${index + 1}`}
            value=""
            disabled={!!api.busy}
            onChange={(e) => api.run("Saving", () => studio.setMedia(state.project.id, scene.id, e.target.value))}
            className={cn(FIELD, "h-8 w-auto max-w-36 py-0 text-xs")}
          >
            <option value="">Use a file…</option>
            {own.map((a) => (
              <option key={a.id} value={a.id}>
                {a.filename}
              </option>
            ))}
          </select>
        )}
        {canGenerate && asset && !needed && (
          <Button size="sm" variant="ghost" aria-expanded={remaking} onClick={() => setRemaking(!remaking)}>
            <RefreshCw className="h-4 w-4" />
            Remake with AI
          </Button>
        )}
      </div>
      {remaking && (
        <form
          className="mt-3 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void api.edit({ op: "regenerate", scene_id: scene.id, instruction: change.trim() || "again" }).then((ok) => {
              if (ok) {
                setRemaking(false);
                setChange("");
              }
            });
          }}
        >
          <input
            className={FIELD}
            value={change}
            maxLength={1000}
            onChange={(e) => setChange(e.target.value)}
            aria-label="What should change"
            placeholder="What should change? Leave empty to try again."
          />
          <Button size="sm" type="submit" className="h-auto" disabled={!!api.busy}>
            Add
          </Button>
        </form>
      )}
    </li>
  );
}
