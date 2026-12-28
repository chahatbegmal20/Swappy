"use client";

import { useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as PE } from "react";
import { Maximize2, Pause, Play, SkipBack, SkipForward, Sparkles, Upload } from "lucide-react";
import { cn } from "@/lib/utils";
import { mediaUrl } from "./client";
import type { Playback } from "./playback";
import { isActive, type Asset, type Capabilities, type Grade, type Scene, type StudioState, type TextItem } from "./types";
import { Btn, tcf } from "./ui";
import type { StudioApi } from "./use-studio";

export type Levels = { original: number; music: number };

export function pickRenders(state: StudioState) {
  const newest = (list: Asset[]) => [...list].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const mine = newest(state.renders.filter((r) => r.provenance.version_id === state.version?.id));
  const finals = mine.filter((r) => r.provenance.quality === "final");
  const current = finals.length ? finals : mine;
  const older = newest(state.renders.filter((r) => r.provenance.version_id !== state.version?.id))[0];
  return { current: [...current].reverse(), finals: [...finals].reverse(), older };
}

export function sceneAt(state: StudioState, t: number) {
  let index = 0;
  state.layout.forEach((l, i) => {
    if (l.start <= t + 1e-4) index = i;
  });
  return index;
}

const RATIO: Record<string, number> = { "9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1, "4:5": 0.8 };

function filterOf(a: Grade, b: Grade) {
  const v = (k: keyof Grade) => a[k] + b[k];
  const warm = v("warmth");
  return [
    `brightness(${(1 + v("exposure") * 0.35).toFixed(3)})`,
    `contrast(${(1 + v("contrast") * 0.4).toFixed(3)})`,
    `saturate(${Math.max(0, 1 + v("saturation") * 0.6).toFixed(3)})`,
    warm > 0 ? `sepia(${(warm * 0.35).toFixed(3)})` : warm < 0 ? `hue-rotate(${(warm * 12).toFixed(1)}deg)` : "",
  ].join(" ");
}

function motionOf(scene: Scene, p: number) {
  const { preset, strength } = scene.motion;
  const k = 0.12 * strength;
  switch (preset) {
    case "push_in":
      return `scale(${1 + k * p})`;
    case "pull_out":
      return `scale(${1 + k * (1 - p)})`;
    case "punch_in":
      return `scale(${1 + k})`;
    case "pan_left":
      return `scale(${1 + k}) translateX(${(0.5 - p) * k * 60}%)`;
    case "pan_right":
      return `scale(${1 + k}) translateX(${(p - 0.5) * k * 60}%)`;
    case "tilt_up":
      return `scale(${1 + k}) translateY(${(p - 0.5) * k * 60}%)`;
    case "handheld":
      return `scale(${1 + k * 0.6}) translate(${Math.sin(p * 9) * k * 8}%, ${Math.cos(p * 7) * k * 8}%)`;
    default:
      return undefined;
  }
}

/** Element volume tops out at 1, so the 0–150% range is mapped onto it. */
const level = (v: number, db = 0) => Math.max(0, Math.min(1, (v / 1.5) * Math.pow(10, db / 20)));

function sync(el: HTMLMediaElement, at: number, playing: boolean, rate = 1) {
  if (el.playbackRate !== rate) el.playbackRate = rate;
  const drift = Math.abs(el.currentTime - at);
  if (playing) {
    if (drift > 0.35 && !el.seeking) el.currentTime = at;
    if (el.paused) void el.play().catch(() => undefined);
  } else {
    if (!el.paused) el.pause();
    if (drift > 0.04 && !el.seeking) el.currentTime = at;
  }
}

function LiveVideo({ asset, at, playing, rate, volume, style }: { asset: Asset; at: number; playing: boolean; rate: number; volume: number; style: CSSProperties }) {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.volume = volume;
  }, [volume]);
  useEffect(() => {
    if (ref.current) sync(ref.current, at, playing, rate);
  }, [at, playing, rate]);
  return (
    <video
      ref={ref}
      src={mediaUrl(asset.url)}
      playsInline
      preload="auto"
      data-live="clip"
      className="absolute inset-0 h-full w-full"
      style={style}
      onLoadedMetadata={(e) => {
        e.currentTarget.volume = volume;
        sync(e.currentTarget, at, playing, rate);
      }}
    />
  );
}

function LiveAudio({ asset, at, playing, volume, loop, role }: { asset: Asset; at: number; playing: boolean; volume: number; loop: boolean; role: string }) {
  const ref = useRef<HTMLAudioElement>(null);
  const len = asset.info.duration || 1;
  const inside = loop ? at % len : at;
  const on = at >= 0 && (loop || at < len);
  useEffect(() => {
    if (ref.current) ref.current.volume = volume;
  }, [volume]);
  useEffect(() => {
    if (ref.current) sync(ref.current, Math.max(0, inside), playing && on);
  }, [inside, playing, on]);
  return <audio ref={ref} src={mediaUrl(asset.url)} preload="auto" loop={loop} data-live={role} />;
}

const TEXT_LOOK: Record<string, { y: number; size: number; cls: string }> = {
  hook: { y: 0.2, size: 0.1, cls: "font-display font-extrabold uppercase leading-[0.95] text-white" },
  title: { y: 0.5, size: 0.085, cls: "font-serif text-white" },
  lower_third: { y: 0.66, size: 0.042, cls: "font-semibold text-white" },
  cta: { y: 0.5, size: 0.05, cls: "rounded-md bg-[#e0d6c8] px-[0.5em] py-[0.2em] font-bold text-black" },
  label: { y: 0.08, size: 0.032, cls: "font-semibold text-white" },
};

function Overlay({ item, box, unit, selected, onSelect, onMove }: { item: TextItem; box: React.RefObject<HTMLDivElement | null>; unit: number; selected: boolean; onSelect: () => void; onMove: (x: number, y: number) => void }) {
  const look = TEXT_LOOK[item.style];
  const [drag, setDrag] = useState<{ x: number; y: number } | null>(null);
  const x = drag?.x ?? item.x ?? 0.5;
  const y = drag?.y ?? item.y ?? look.y;
  function down(e: PE<HTMLButtonElement>) {
    e.stopPropagation();
    onSelect();
    const rect = box.current?.getBoundingClientRect();
    if (!rect) return;
    const sx = e.clientX, sy = e.clientY, ox = x, oy = y;
    let last: { x: number; y: number } | null = null;
    const move = (m: PointerEvent) => {
      if (!last && Math.hypot(m.clientX - sx, m.clientY - sy) < 4) return;
      last = {
        x: Math.min(0.95, Math.max(0.05, ox + (m.clientX - sx) / rect.width)),
        y: Math.min(0.95, Math.max(0.05, oy + (m.clientY - sy) / rect.height)),
      };
      setDrag(last);
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (last) onMove(Number(last.x.toFixed(3)), Number(last.y.toFixed(3)));
      setTimeout(() => setDrag(null), 400);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }
  return (
    <button
      type="button"
      aria-label={`Text: ${item.text}. Drag to move.`}
      onPointerDown={down}
      onKeyDown={(e) => {
        const d = { ArrowLeft: [-0.02, 0], ArrowRight: [0.02, 0], ArrowUp: [0, -0.02], ArrowDown: [0, 0.02] }[e.key];
        if (!d) return;
        e.preventDefault();
        e.stopPropagation();
        onMove(Math.min(0.95, Math.max(0.05, x + d[0])), Math.min(0.95, Math.max(0.05, y + d[1])));
      }}
      className={cn("absolute z-10 w-max max-w-[84%] -translate-x-1/2 -translate-y-1/2 cursor-move touch-none text-center", selected && "outline-2 outline-offset-4 outline-[#e0d6c8]")}
      style={{ left: `${x * 100}%`, top: `${y * 100}%`, fontSize: Math.max(8, unit * look.size) }}
    >
      <span className={cn("inline-block", look.cls)} style={item.style === "cta" ? undefined : { textShadow: "0 2px 6px rgba(0,0,0,.75), 0 0 2px #000" }}>
        {item.text}
      </span>
    </button>
  );
}

export function Stage({
  state,
  api,
  play,
  levels,
  mode,
  setMode,
  capabilities,
  selectedText,
  onSelectText,
  onSelectScene,
  onUpload,
  onCreate,
}: {
  state: StudioState;
  api: StudioApi;
  play: Playback;
  levels: Levels;
  mode: "live" | "render";
  setMode: (m: "live" | "render") => void;
  capabilities?: Capabilities;
  selectedText: string | null;
  onSelectText: (id: string) => void;
  onSelectScene: (id: string) => void;
  onUpload: () => void;
  onCreate: () => void;
}) {
  const area = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const rendered = useRef<HTMLVideoElement>(null);
  const [room, setRoom] = useState({ w: 0, h: 0 });
  const t = state.version?.timeline;
  const assets = useMemo(() => new Map(state.assets.map((a) => [a.id, a])), [state.assets]);
  const { current } = pickRenders(state);
  const render = current[0];
  const showRender = mode === "render" && !!render;

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setRoom({ w: e.contentRect.width, h: e.contentRect.height }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (showRender && rendered.current) sync(rendered.current, play.time, play.playing);
  }, [showRender, play.time, play.playing]);

  const index = t ? sceneAt(state, play.time) : 0;
  const scene = t?.scenes[index];
  const asset = scene?.asset_id ? assets.get(scene.asset_id) : undefined;
  const first = t?.scenes[0]?.asset_id ? assets.get(t.scenes[0].asset_id) : undefined;
  const ratio = t ? RATIO[t.aspect] ?? (first?.info.height ? first.info.width / first.info.height : 0.8) : 9 / 16;
  const w = Math.max(0, Math.min(room.w, room.h * ratio));
  const h = w / ratio;
  const unit = Math.min(w, h);
  const video = t?.output === "video";
  const place = state.layout[index];
  const local = place ? Math.max(0, play.time - place.start) : 0;
  const job = state.jobs.find((j) => isActive(j) && j.kind !== "analyse");

  const cut = video ? t?.cutaways.find((c) => play.time >= c.start && play.time < c.start + c.duration) : undefined;
  const cutAsset = cut ? assets.get(cut.asset_id) : undefined;
  const caption = video && t?.captions.enabled ? state.captions.find((c) => play.time >= c.start && play.time < c.end) : undefined;
  const texts = t && scene ? t.text.filter((x) => x.scene_id === scene.id && (!video || (local >= x.offset && local < x.offset + x.duration))) : [];

  function step(dir: number) {
    const starts = state.layout.map((l) => l.start);
    const target = dir > 0 ? starts.find((s) => s > play.time + 0.05) ?? state.total_seconds : [...starts].reverse().find((s) => s < play.time - 0.3) ?? 0;
    play.seek(target);
  }

  return (
    <section aria-label="Preview" className="flex min-h-0 min-w-0 flex-col bg-[var(--st-bg)]">
      {t && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 pt-3">
          <div className="st-seg" role="radiogroup" aria-label="Aspect ratio">
            {[...(capabilities?.aspects ?? Object.keys(RATIO)), ...(video ? [] : ["original"])].map((a) => (
              <button key={a} type="button" role="radio" aria-checked={t.aspect === a} disabled={!!api.busy} onClick={() => t.aspect !== a && api.edit({ op: "set_aspect", aspect: a })}>
                {a === "original" ? "Original" : a}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2">
            {job && (
              <span role="status" className="hidden items-center gap-2 text-xs text-[var(--st-mute)] sm:flex">
                <span className="st-dots" aria-hidden><span /><span /><span /></span>
                {job.kind === "generate" ? "Generating" : job.params.quality === "final" ? "Exporting" : "Rendering preview"} {Math.round(job.progress * 100)}%
              </span>
            )}
            <div className="st-seg" role="radiogroup" aria-label="Preview mode">
              <button type="button" role="radio" aria-checked={!showRender} onClick={() => setMode("live")} title="Edit directly on the canvas">
                Edit
              </button>
              <button type="button" role="radio" aria-checked={showRender} disabled={!render} onClick={() => setMode("render")} title={render ? "The rendered result" : "The rendered preview isn't ready yet"}>
                Rendered
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="min-h-0 flex-1 p-3 sm:p-5">
        <div ref={area} className="flex h-full w-full items-center justify-center">
          {!t || !scene ? (
            <div className="st-rise max-w-sm text-center">
              <h2 className="font-display text-2xl font-medium tracking-tight">Start this project</h2>
              <p className="mt-2 text-sm leading-relaxed text-[var(--st-mute)]">Bring in your own footage or photos, or describe what you want and let AI make it.</p>
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                <Btn tone="primary" size="lg" onClick={onUpload}>
                  <Upload className="h-4 w-4" /> Upload media
                </Btn>
                <Btn size="lg" onClick={onCreate}>
                  <Sparkles className="h-4 w-4" /> Create with AI
                </Btn>
              </div>
            </div>
          ) : (
            <div ref={box} className="relative overflow-hidden rounded-lg bg-black shadow-[0_20px_60px_-20px_rgba(0,0,0,.8)] ring-1 ring-white/10" style={{ width: w, height: h }}>
              {showRender ? (
                render.info.kind === "video" ? (
                  <video key={render.id} ref={rendered} src={mediaUrl(render.url)} playsInline preload="auto" className="h-full w-full" onClick={play.toggle} onLoadedMetadata={(e) => sync(e.currentTarget, play.time, play.playing)} />
                ) : (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={mediaUrl((current[index] ?? render).url)} alt="Rendered preview" className="h-full w-full object-contain" />
                )
              ) : (
                <>
                  <div className="absolute inset-0 overflow-hidden" onClick={() => onSelectScene(scene.id)}>
                    {asset ? (
                      <>
                        {scene.fit === "blur" && asset.poster_url && (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img src={mediaUrl(asset.poster_url)} alt="" className="absolute inset-0 h-full w-full scale-110 object-cover opacity-70 blur-xl" />
                        )}
                        {(() => {
                          const style: CSSProperties = {
                            objectFit: scene.fit === "blur" ? "contain" : "cover",
                            objectPosition: `${scene.motion.focus_x * 100}% ${scene.motion.focus_y * 100}%`,
                            filter: filterOf(t.grade, scene.grade),
                            transform: video ? motionOf(scene, Math.min(1, local / scene.duration)) : undefined,
                          };
                          return asset.info.kind === "video" ? (
                            <LiveVideo
                              key={asset.id}
                              asset={asset}
                              at={scene.source_in + local * scene.speed}
                              playing={play.playing}
                              rate={scene.speed}
                              volume={scene.audio.mute ? 0 : level(levels.original, scene.audio.gain_db)}
                              style={style}
                            />
                          ) : (
                            // eslint-disable-next-line @next/next/no-img-element
                            <img key={asset.id} src={mediaUrl(asset.url)} alt={scene.title} className="absolute inset-0 h-full w-full" style={style} draggable={false} />
                          );
                        })()}
                      </>
                    ) : (
                      <div className="flex h-full flex-col items-center justify-center gap-2 bg-[var(--st-raise)] p-6 text-center">
                        <Sparkles className="h-5 w-5 text-[var(--st-accent)]" />
                        <p className="text-sm font-medium">{scene.title}</p>
                        <p className="line-clamp-4 max-w-xs text-xs leading-relaxed text-[var(--st-mute)]">{scene.shot.description || "Waiting to be generated."}</p>
                      </div>
                    )}
                    {cut && cutAsset &&
                      (cutAsset.info.kind === "video" ? (
                        <LiveVideo key={cut.id} asset={cutAsset} at={play.time - cut.start} playing={play.playing} rate={1} volume={0} style={{ objectFit: "cover" }} />
                      ) : (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={mediaUrl(cutAsset.url)} alt="" className="absolute inset-0 h-full w-full object-cover" />
                      ))}
                    {t.grade.vignette + scene.grade.vignette > 0 && (
                      <div className="pointer-events-none absolute inset-0" style={{ background: `radial-gradient(ellipse, transparent 55%, rgba(0,0,0,${Math.min(0.8, (t.grade.vignette + scene.grade.vignette) * 0.7)}))` }} />
                    )}
                  </div>
                  {texts.map((x) => (
                    <Overlay key={x.id} item={x} box={box} unit={unit} selected={selectedText === x.id} onSelect={() => onSelectText(x.id)} onMove={(nx, ny) => api.edit({ op: "place_text", text_id: x.id, x: nx, y: ny })} />
                  ))}
                  {caption && (
                    <p
                      className={cn("pointer-events-none absolute inset-x-[8%] text-center font-bold leading-tight text-white", t.captions.style === "bold" && "font-display uppercase")}
                      style={{ bottom: ratio < 0.77 ? "21%" : "8%", fontSize: Math.max(9, unit * 0.06), textShadow: "0 2px 4px #000, 0 0 2px #000" }}
                    >
                      {t.captions.style === "highlight" ? (
                        <>
                          <span className="text-[#e0d6c8]">{caption.text.split(" ")[0]}</span> {caption.text.split(" ").slice(1).join(" ")}
                        </>
                      ) : (
                        caption.text
                      )}
                    </p>
                  )}
                  {asset?.provenance.simulated && <span className="st-tag st-tag--bad absolute left-2 top-2">Test placeholder</span>}
                </>
              )}
            </div>
          )}
        </div>
      </div>

      {video &&
        !showRender &&
        t.audio.map((a) => {
          const src = a.asset_id ? assets.get(a.asset_id) : undefined;
          if (!src) return null;
          const vol = a.role === "music" ? level(levels.music, a.gain_db + 6) : level(1, a.gain_db);
          return <LiveAudio key={a.id} asset={src} role={a.role} at={play.time - a.start + a.source_in} playing={play.playing && play.time >= a.start} volume={vol} loop={a.loop} />;
        })}

      {t && (
        <div className="flex items-center justify-center gap-1 px-3 pb-3">
          <span className="st-mono w-28 text-xs text-[var(--st-mute)]">
            {video ? (
              <>
                <span className="text-[var(--st-ink)]">{tcf(play.time)}</span> / {tcf(state.total_seconds)}
              </>
            ) : (
              t.output === "carousel" ? `Slide ${index + 1} of ${t.scenes.length}` : "Image"
            )}
          </span>
          <Btn icon tone="ghost" aria-label="Previous clip" onClick={() => step(-1)}>
            <SkipBack className="h-4 w-4" />
          </Btn>
          {video && (
            <Btn icon tone="primary" aria-label={play.playing ? "Pause" : "Play"} onClick={play.toggle} className="!h-10 !w-10">
              {play.playing ? <Pause className="h-4 w-4" /> : <Play className="ml-0.5 h-4 w-4" />}
            </Btn>
          )}
          <Btn icon tone="ghost" aria-label="Next clip" onClick={() => step(1)}>
            <SkipForward className="h-4 w-4" />
          </Btn>
          <span className="flex w-28 justify-end">
            <Btn icon tone="ghost" aria-label="Full screen" onClick={() => box.current?.requestFullscreen?.()}>
              <Maximize2 className="h-4 w-4" />
            </Btn>
          </span>
        </div>
      )}
    </section>
  );
}
