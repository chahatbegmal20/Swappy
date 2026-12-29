"use client";

import { useEffect, useRef, useState, type PointerEvent as PE, type ReactNode } from "react";
import { Captions, Copy, Film, Layers, Music2, Scissors, Trash2, Type, ZoomIn, ZoomOut } from "lucide-react";
import { cn } from "@/lib/utils";
import { mediaUrl } from "./client";
import type { Playback } from "./playback";
import { sceneAt } from "./stage";
import type { Scene, StudioState } from "./types";
import { Btn, nice, tc } from "./ui";
import type { StudioApi } from "./use-studio";

export type Selection = { kind: "scene" | "text" | "cutaway" | "audio"; id: string } | null;

const ASSET_DRAG = "application/x-swappy-asset";
export const dragAsset = (e: React.DragEvent, id: string) => {
  e.dataTransfer.setData(ASSET_DRAG, id);
  e.dataTransfer.effectAllowed = "copy";
};

export function splitPoint(state: StudioState, time: number) {
  const i = sceneAt(state, time);
  const scene = state.version?.timeline.scenes[i];
  const at = time - (state.layout[i]?.start ?? 0);
  return scene && at >= 0.2 && at <= scene.duration - 0.2 ? { scene_id: scene.id, at: Number(at.toFixed(3)) } : null;
}

export function removeSelection(state: StudioState, api: StudioApi, sel: Selection) {
  const t = state.version?.timeline;
  if (!t || !sel) return;
  if (sel.kind === "scene" && t.scenes.length > 1) void api.edit({ op: "remove_scene", scene_id: sel.id });
  if (sel.kind === "text") void api.edit({ op: "remove_text", text_id: sel.id });
  if (sel.kind === "cutaway") void api.edit({ op: "remove_cutaway", cutaway_id: sel.id });
  if (sel.kind === "audio") {
    const a = t.audio.find((x) => x.id === sel.id);
    if (a) void api.edit({ op: "remove_audio", role: a.role });
  }
}

export function Timeline({
  state,
  api,
  play,
  selection,
  onSelect,
  onDropAsset,
}: {
  state: StudioState;
  api: StudioApi;
  play: Playback;
  selection: Selection;
  onSelect: (s: Selection) => void;
  onDropAsset: (assetId: string, index: number) => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const lanes = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(800);
  const [zoom, setZoom] = useState(1);
  const [drag, setDrag] = useState<string | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const trimming = useRef(false);
  const reorder = useRef<{ id: string; x: number; moved: boolean } | null>(null);
  const skipClick = useRef(false);
  const [trim, setTrim] = useState<{ id: string; delta: number; side: "l" | "r" } | null>(null);

  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(e.contentRect.width));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const t = state.version!.timeline;
  const total = Math.max(0.1, state.total_seconds);
  const pps = (Math.max(200, width - 32) / total) * zoom;
  const video = t.output === "video";

  useEffect(() => {
    const el = scroller.current;
    if (!el || !play.playing || zoom === 1) return;
    const x = play.time * pps;
    if (x > el.scrollLeft + el.clientWidth - 40 || x < el.scrollLeft) el.scrollLeft = x - 40;
  }, [play.time, play.playing, pps, zoom]);

  const timeAt = (clientX: number) => {
    const r = lanes.current!.getBoundingClientRect();
    return Math.max(0, Math.min(total, (clientX - r.left) / pps));
  };
  function scrub(e: PE) {
    play.pause();
    play.seek(timeAt(e.clientX));
    const move = (m: PointerEvent) => play.seek(timeAt(m.clientX));
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  function startTrim(e: PE, scene: Scene, side: "l" | "r") {
    e.stopPropagation();
    e.preventDefault();
    trimming.current = true;
    onSelect({ kind: "scene", id: scene.id });
    const asset = state.assets.find((a) => a.id === scene.asset_id);
    const clip = asset?.info.kind === "video";
    const x0 = e.clientX;
    let delta = 0;
    const move = (m: PointerEvent) => {
      delta = (m.clientX - x0) / pps;
      if (side === "r") {
        const max = clip ? (asset.info.duration - scene.source_in) / scene.speed : 600;
        delta = Math.max(0.2 - scene.duration, Math.min(max - scene.duration, delta));
      } else {
        const min = clip ? -scene.source_in / scene.speed : -10;
        delta = Math.max(min, Math.min(scene.duration - 0.2, delta));
      }
      setTrim({ id: scene.id, delta, side });
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      trimming.current = false;
      if (Math.abs(delta) < 0.05) return setTrim(null);
      const op =
        side === "r"
          ? { op: "trim_scene", scene_id: scene.id, duration: Number((scene.duration + delta).toFixed(2)) }
          : {
              op: "trim_scene",
              scene_id: scene.id,
              duration: Number((scene.duration - delta).toFixed(2)),
              ...(clip ? { source_in: Number(Math.max(0, scene.source_in + delta * scene.speed).toFixed(2)) } : {}),
            };
      void api.edit(op).finally(() => setTrim(null));
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  const pos = (start: number, len: number) => ({ left: start * pps, width: Math.max(4, Math.min(len, total - start) * pps - 2) });
  const isSel = (kind: NonNullable<Selection>["kind"], id: string) => selection?.kind === kind && selection.id === id;
  const split = video ? splitPoint(state, play.time) : null;
  const selScene = selection?.kind === "scene" ? t.scenes.find((s) => s.id === selection.id) : undefined;
  const canRemove = !!selection && !(selection.kind === "scene" && t.scenes.length < 2);
  const tick = [0.5, 1, 2, 5, 10, 15, 30, 60, 120].find((s) => s * pps >= 64) ?? 300;
  const ticks = Array.from({ length: Math.floor(total / tick) + 1 }, (_, i) => i * tick);
  const startOf = (id: string) => state.layout.find((l) => l.scene_id === id);
  const audioRows = (["music", "voiceover", "ambience", "sfx"] as const).filter((r) => t.audio.some((a) => a.role === r));
  const captions = t.captions.enabled ? state.captions : [];

  const rows: { key: string; label: string; icon: ReactNode; h: number; body: ReactNode }[] = [];
  if (t.text.length)
    rows.push({
      key: "text",
      label: "Text",
      icon: <Type className="h-3.5 w-3.5" />,
      h: 30,
      body: t.text.map((x) => {
        const l = startOf(x.scene_id);
        if (!l) return null;
        const len = Math.min(x.duration, l.seconds - x.offset);
        return (
          <Clip key={x.id} label={x.text} color="var(--st-text)" style={pos(l.start + x.offset, len)} selected={isSel("text", x.id)} onClick={() => { onSelect({ kind: "text", id: x.id }); play.seek(l.start + x.offset + 0.02); }} />
        );
      }),
    });
  if (captions.length)
    rows.push({
      key: "cap",
      label: "Captions",
      icon: <Captions className="h-3.5 w-3.5" />,
      h: 28,
      body: captions.map((c, i) => <Clip key={i} label={c.text} color="var(--st-caption)" style={pos(c.start, c.end - c.start)} onClick={() => play.seek(c.start + 0.01)} />),
    });
  if (t.cutaways.length)
    rows.push({
      key: "cut",
      label: "Overlay",
      icon: <Layers className="h-3.5 w-3.5" />,
      h: 30,
      body: t.cutaways.map((c) => (
        <Clip key={c.id} label={state.assets.find((a) => a.id === c.asset_id)?.filename ?? "Overlay"} color="var(--st-video)" style={pos(c.start, c.duration)} selected={isSel("cutaway", c.id)} onClick={() => { onSelect({ kind: "cutaway", id: c.id }); play.seek(c.start + 0.02); }} />
      )),
    });
  rows.push({
    key: "main",
    label: video ? "Video" : "Images",
    icon: <Film className="h-3.5 w-3.5" />,
    h: 60,
    body: (
      <div
        className="absolute inset-0"
        onDragOver={(e) => {
          if (!e.dataTransfer.types.includes(ASSET_DRAG)) return;
          e.preventDefault();
          const i = sceneAt(state, timeAt(e.clientX));
          setOver((cur) => (cur === i ? cur : i));
        }}
        onDragLeave={() => setOver(null)}
        onDrop={(e) => {
          e.preventDefault();
          const at = timeAt(e.clientX);
          const i = sceneAt(state, at);
          const asset = e.dataTransfer.getData(ASSET_DRAG);
          if (asset) {
            const l = state.layout[i];
            onDropAsset(asset, l && at > l.start + l.seconds / 2 ? i + 1 : i);
          }
          setOver(null);
        }}
      >
        {state.layout.map((l, i) => {
          const s = t.scenes[i];
          if (!s) return null;
          const a = state.assets.find((x) => x.id === s.asset_id);
          const tr = trim?.id === s.id ? trim : null;
          const start = tr?.side === "l" ? l.start + tr.delta : l.start;
          const len = tr ? (tr.side === "l" ? l.seconds - tr.delta : l.seconds + tr.delta) : l.seconds;
          return (
            <div
              key={s.id}
              role="button"
              tabIndex={0}
              aria-pressed={isSel("scene", s.id)}
              aria-label={`Clip ${i + 1}: ${s.title}, ${s.duration.toFixed(1)} seconds`}
              className={cn("st-clip", over === i && drag !== s.id && "ring-2 ring-white/50")}
              style={{ left: start * pps, width: Math.max(6, len * pps - 2), background: a ? "var(--st-video)" : "repeating-linear-gradient(135deg,#1c1c1f 0 8px,#232328 8px 16px)" }}
              onPointerDown={(e) => {
                if (e.button !== 0 || trimming.current || (e.target as HTMLElement).closest(".st-handle")) return;
                reorder.current = { id: s.id, x: e.clientX, moved: false };
                e.currentTarget.setPointerCapture(e.pointerId);
              }}
              onPointerMove={(e) => {
                const hold = reorder.current;
                if (!hold || hold.id !== s.id) return;
                if (!hold.moved && Math.abs(e.clientX - hold.x) < 6) return;
                hold.moved = true;
                setDrag(hold.id);
                const box = scroller.current?.getBoundingClientRect();
                if (box && scroller.current) {
                  if (e.clientX > box.right - 28) scroller.current.scrollLeft += 14;
                  else if (e.clientX < box.left + 28) scroller.current.scrollLeft -= 14;
                }
                const i = sceneAt(state, timeAt(e.clientX));
                setOver((cur) => (cur === i ? cur : i));
              }}
              onPointerUp={(e) => {
                const hold = reorder.current;
                reorder.current = null;
                if (!hold?.moved) return;
                skipClick.current = true;
                const i = sceneAt(state, timeAt(e.clientX));
                if (state.layout[i] && state.layout[i].scene_id !== hold.id) void api.edit({ op: "move_scene", scene_id: hold.id, to_index: i });
                setDrag(null);
                setOver(null);
              }}
              onPointerCancel={() => {
                reorder.current = null;
                setDrag(null);
                setOver(null);
              }}
              onClick={(e) => {
                if (skipClick.current) {
                  skipClick.current = false;
                  return;
                }
                onSelect({ kind: "scene", id: s.id });
                play.seek(video ? timeAt(e.clientX) : l.start);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  e.stopPropagation();
                  onSelect({ kind: "scene", id: s.id });
                  play.seek(l.start + 0.01);
                }
                if (e.altKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
                  e.preventDefault();
                  e.stopPropagation();
                  const to = i + (e.key === "ArrowLeft" ? -1 : 1);
                  if (to >= 0 && to < t.scenes.length) void api.edit({ op: "move_scene", scene_id: s.id, to_index: to });
                }
              }}
            >
              {a?.poster_url && <div className="absolute inset-0 opacity-80" style={{ backgroundImage: `url("${mediaUrl(a.poster_url)}")`, backgroundSize: "auto 100%", backgroundRepeat: "repeat-x" }} />}
              <span className="absolute inset-x-0 bottom-0 truncate bg-gradient-to-t from-black/80 to-transparent px-2.5 pb-1 pt-3">
                {s.title} {video && <span className="st-mono opacity-70">{(tr ? len : s.duration).toFixed(1)}s</span>}
              </span>
              {s.generation?.status === "needed" && <span className="absolute right-2 top-1 text-[10px] text-[var(--st-accent)]">AI pending</span>}
              {video && s.transition_out.type !== "cut" && i < t.scenes.length - 1 && (
                <span title={nice(s.transition_out.type)} className="absolute right-1 top-1/2 h-2.5 w-2.5 -translate-y-1/2 rotate-45 rounded-[2px] bg-[var(--st-accent)]" />
              )}
              {video && (
                <>
                  <span className="st-handle left-0" onPointerDown={(e) => startTrim(e, s, "l")} onClick={(e) => e.stopPropagation()} />
                  <span className="st-handle right-0" onPointerDown={(e) => startTrim(e, s, "r")} onClick={(e) => e.stopPropagation()} />
                </>
              )}
            </div>
          );
        })}
      </div>
    ),
  });
  for (const role of audioRows) {
    rows.push({
      key: role,
      label: role === "sfx" ? "Effects" : nice(role),
      icon: <Music2 className="h-3.5 w-3.5" />,
      h: 30,
      body: t.audio
        .filter((a) => a.role === role)
        .map((a) => {
          const src = state.assets.find((x) => x.id === a.asset_id);
          const len = a.duration ?? (a.loop || !src ? total - a.start : src.info.duration);
          return <Clip key={a.id} label={a.synth ? nice(a.synth.replace("bed_", "")) : src?.filename ?? "Sound"} color="var(--st-audio)" style={pos(a.start, len)} selected={isSel("audio", a.id)} onClick={() => onSelect({ kind: "audio", id: a.id })} />;
        }),
    });
  }

  return (
    <section aria-label="Timeline" className="flex h-[calc(100%-8px)] flex-col border-t border-[var(--st-line)] bg-[var(--st-panel)]">
      <div className="flex h-10 items-center gap-1 px-2">
        {video && (
          <Btn size="sm" tone="ghost" disabled={!split || !!api.busy} onClick={() => split && api.edit({ op: "split_scene", ...split })} title="Split at the playhead (S)">
            <Scissors className="h-3.5 w-3.5" /> Split
          </Btn>
        )}
        <Btn size="sm" tone="ghost" disabled={!selScene || !!api.busy} onClick={() => selScene && api.edit({ op: "duplicate_scene", scene_id: selScene.id })}>
          <Copy className="h-3.5 w-3.5" /> <span className="hidden sm:inline">Duplicate</span>
        </Btn>
        <Btn size="sm" tone="ghost" disabled={!canRemove || !!api.busy} onClick={() => { removeSelection(state, api, selection); onSelect(null); }} title="Delete (Del)">
          <Trash2 className="h-3.5 w-3.5" /> <span className="hidden sm:inline">Delete</span>
        </Btn>
        <span className="ml-auto hidden text-[11px] text-[var(--st-mute)] md:block">Drag a clip to move it · drag an edge to trim</span>
        <div className="ml-auto flex items-center gap-1 md:ml-3">
          <Btn icon size="sm" tone="ghost" aria-label="Zoom out" disabled={zoom <= 1} onClick={() => setZoom((z) => Math.max(1, z / 1.5))}>
            <ZoomOut className="h-3.5 w-3.5" />
          </Btn>
          <input type="range" aria-label="Timeline zoom" className="st-range !w-20" min={1} max={8} step={0.1} value={zoom} onChange={(e) => setZoom(Number(e.target.value))} />
          <Btn icon size="sm" tone="ghost" aria-label="Zoom in" disabled={zoom >= 8} onClick={() => setZoom((z) => Math.min(8, z * 1.5))}>
            <ZoomIn className="h-3.5 w-3.5" />
          </Btn>
        </div>
      </div>
      <div className="st-scroll flex min-h-0 flex-1 overflow-y-auto border-t border-[var(--st-line)]">
        <div className="w-10 shrink-0 border-r border-[var(--st-line)] sm:w-24">
          <div className="h-6" />
          {rows.map((r) => (
            <div key={r.key} className="flex items-center gap-2 px-3 text-[11px] text-[var(--st-mute)]" style={{ height: r.h }} title={r.label}>
              {r.icon}
              <span className="hidden truncate sm:inline">{r.label}</span>
            </div>
          ))}
        </div>
        <div ref={scroller} className={cn("st-scroll min-w-0 flex-1 overflow-y-hidden pb-1", zoom > 1 ? "overflow-x-auto" : "overflow-x-hidden")}>
          <div ref={lanes} className="relative ml-2" style={{ width: total * pps + 12 }}>
            <div
              className="relative h-6 cursor-ew-resize touch-none select-none"
              role="slider"
              tabIndex={0}
              aria-label="Playhead"
              aria-valuemin={0}
              aria-valuemax={Number(total.toFixed(1))}
              aria-valuenow={Number(play.time.toFixed(1))}
              aria-valuetext={tc(play.time)}
              onPointerDown={scrub}
              onKeyDown={(e) => {
                if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                  e.preventDefault();
                  e.stopPropagation();
                  play.seek(play.time + (e.key === "ArrowLeft" ? -0.5 : 0.5));
                }
              }}
            >
              {ticks.map((s) => (
                <span key={s} className="st-mono absolute top-0 h-full border-l border-[var(--st-line-strong)] pl-1 pt-1 text-[10px] text-[var(--st-mute)]" style={{ left: s * pps }}>
                  {tick < 1 ? s.toFixed(1) : tc(s)}
                </span>
              ))}
            </div>
            {rows.map((r) => (
              <div key={r.key} className="relative border-t border-[var(--st-line)]" style={{ height: r.h }} onPointerDown={(e) => e.target === e.currentTarget && scrub(e)}>
                {r.body}
              </div>
            ))}
            <div className="pointer-events-none absolute inset-y-0 z-10 w-px bg-[var(--st-ink)]" style={{ left: play.time * pps }}>
              <span className="absolute -left-[5px] top-0 h-3 w-[11px] rounded-b-sm bg-[var(--st-ink)]" />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

function Clip({ label, color, style, selected, onClick }: { label: string; color: string; style: React.CSSProperties; selected?: boolean; onClick: () => void }) {
  return (
    <button type="button" className="st-clip truncate px-2 text-left" style={{ ...style, background: color }} aria-pressed={selected} title={label} onClick={onClick}>
      {label}
    </button>
  );
}
