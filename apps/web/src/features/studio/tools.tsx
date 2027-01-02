"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Download, Music, Pause, Play, Plus, Search, Trash2, Upload } from "lucide-react";
import { cn } from "@/lib/utils";
import { mediaUrl, studio } from "./client";
import { useEditor } from "./editor-context";
import { dragAsset } from "./timeline";
import type { Asset, CreateRequest, EditOp, Grade, MusicTrack, TextStyle, UploadRole } from "./types";
import { Bar, Btn, Chips, Empty, Field, Group, Modal, nice, opts, Pick, Range, Switch, tc, Text } from "./ui";

export const ROLES: { id: UploadRole; label: string }[] = [
  { id: "footage", label: "My footage or photo" },
  { id: "product", label: "Product to show" },
  { id: "character", label: "Person or character" },
  { id: "reference", label: "Style reference only" },
  { id: "music", label: "Music" },
  { id: "voiceover", label: "Voiceover" },
  { id: "sfx", label: "Sound effect" },
];
const SOUND = ["music", "voiceover", "sfx"];
export const usable = (a: Asset) => a.info.kind !== "audio" && a.role !== "reference" && !SOUND.includes(a.role);

export function Thumb({ asset, className }: { asset?: Asset; className?: string }) {
  return (
    <span className={cn("flex items-center justify-center overflow-hidden bg-[var(--st-raise)] text-[var(--st-mute)]", className)}>
      {asset?.poster_url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={mediaUrl(asset.poster_url)} alt="" loading="lazy" draggable={false} className="h-full w-full object-cover" />
      ) : (
        <Music className="h-4 w-4" />
      )}
    </span>
  );
}

export function MediaPreview({ asset, from = 0, to, onClose }: { asset: Asset; from?: number; to?: number; onClose: () => void }) {
  return (
    <Modal title={asset.filename} onClose={onClose} wide>
      <div className="bg-black p-3">
        {asset.info.kind === "image" ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={mediaUrl(asset.url)} alt={asset.filename} className="mx-auto max-h-[60dvh]" />
        ) : asset.info.kind === "video" ? (
          <video
            src={mediaUrl(asset.url)}
            controls
            autoPlay
            playsInline
            className="mx-auto max-h-[60dvh]"
            onLoadedMetadata={(e) => (e.currentTarget.currentTime = from)}
            onTimeUpdate={(e) => to !== undefined && e.currentTarget.currentTime >= to && e.currentTarget.pause()}
          />
        ) : (
          <audio src={mediaUrl(asset.url)} controls autoPlay className="w-full" />
        )}
      </div>
      <p className="px-5 py-3 text-xs leading-relaxed text-[var(--st-mute)]">
        {[
          asset.info.width ? `${asset.info.width} × ${asset.info.height}` : "",
          asset.info.duration ? `${asset.info.duration.toFixed(1)} s` : "",
          asset.info.fps ? `${Math.round(asset.info.fps)} fps` : "",
          asset.provenance.model ? `Made with ${asset.provenance.model}` : "",
          asset.provenance.licence ? `${asset.provenance.licence}${asset.provenance.creator ? ` · ${asset.provenance.creator}` : ""}` : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
    </Modal>
  );
}

function Uploader({ roles, place = true }: { roles: UploadRole[]; place?: boolean }) {
  const { api, caps, timeline } = useEditor();
  const picker = useRef<HTMLInputElement>(null);
  const [role, setRole] = useState<UploadRole>(roles[0]);
  const [consent, setConsent] = useState(false);
  const [over, setOver] = useState(false);
  const sound = SOUND.includes(role);
  const add = (files: FileList | null) => {
    if (!files?.length) return;
    const auto = place && (!sound || timeline?.output === "video");
    void api.upload([...files], role, consent, undefined, auto);
  };
  return (
    <div
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes("Files")) return;
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        add(e.dataTransfer.files);
      }}
      className={cn("space-y-3 rounded-xl border border-dashed p-3 transition-colors", over ? "border-[var(--st-accent)] bg-[var(--st-accent-wash)]" : "border-[var(--st-line-strong)]")}
    >
      <Pick
        label="Add as"
        value={role}
        options={ROLES.filter((r) => roles.includes(r.id))}
        onChange={(v) => setRole(v as UploadRole)}
        hint={role === "reference" ? "Guides light and pacing only. Its footage is never used." : undefined}
      />
      {!sound && role !== "reference" && <Switch label={<span className="text-xs">I own this and anyone shown agrees to AI changes</span>} checked={consent} onChange={setConsent} />}
      <input
        ref={picker}
        type="file"
        multiple
        hidden
        accept={sound ? "audio/*,video/*" : "image/*,video/*"}
        onChange={(e) => {
          add(e.target.files);
          e.target.value = "";
        }}
      />
      <Btn className="w-full" disabled={!!api.busy} onClick={() => picker.current?.click()}>
        <Upload className="h-3.5 w-3.5" /> Choose files or drop here
      </Btn>
      {api.uploading ? (
        <Bar value={api.uploading.fraction} label={api.uploading.fraction < 1 ? api.uploading.name : `Checking ${api.uploading.name}`} />
      ) : (
        <p className="text-center text-[11px] text-[var(--st-mute)]">Up to {caps?.max_upload_mb ?? 300} MB each</p>
      )}
    </div>
  );
}

export function MediaTool() {
  const { state, api, id, timeline, play } = useEditor();
  const [view, setView] = useState<Asset | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <Group>
        <Uploader roles={["footage", "product", "character", "reference"]} />
      </Group>
      <Group title={`Project media · ${state.assets.length}`}>
        {!state.assets.length && <p className="text-xs text-[var(--st-mute)]">Uploads and AI-made media appear here.</p>}
        <ul className="grid grid-cols-2 gap-2">
          {state.assets.map((a) => {
            const canAdd = usable(a) || (SOUND.includes(a.role) && timeline?.output === "video");
            return (
              <li key={a.id} className="group relative" draggable={usable(a)} onDragStart={(e) => dragAsset(e, a.id)}>
                <button type="button" aria-label={`Preview ${a.filename}`} onClick={() => setView(a)} className="block w-full overflow-hidden rounded-lg border border-[var(--st-line)]">
                  <Thumb asset={a} className="aspect-[4/3] w-full" />
                </button>
                {a.info.duration > 0 && <span className="st-mono pointer-events-none absolute bottom-7 left-1 rounded bg-black/70 px-1 text-[10px]">{tc(a.info.duration)}</span>}
                {a.role !== "footage" && <span className="pointer-events-none absolute left-1 top-1 rounded bg-black/70 px-1 text-[10px]">{a.role === "generated" ? "AI" : nice(a.role)}</span>}
                {canAdd && (
                  <button
                    type="button"
                    aria-label={`Add ${a.filename} to the timeline`}
                    disabled={!!api.busy}
                    onClick={() => api.run("Adding", () => studio.place(id, [a.id]))}
                    className="absolute right-1 top-1 flex h-6 w-6 items-center justify-center rounded-full bg-[var(--st-ink)] text-[var(--st-bg)] transition-opacity lg:opacity-0 lg:group-focus-within:opacity-100 lg:group-hover:opacity-100"
                  >
                    <Plus className="h-3.5 w-3.5" />
                  </button>
                )}
                <button type="button" className="mt-1 block w-full truncate text-left text-[11px] text-[var(--st-soft)] hover:text-[var(--st-ink)]" aria-expanded={open === a.id} onClick={() => setOpen(open === a.id ? null : a.id)}>
                  {a.filename}
                </button>
              </li>
            );
          })}
        </ul>
        {state.assets
          .filter((a) => a.id === open)
          .map((a) => (
            <div key={a.id} className="st-fade space-y-2 rounded-lg bg-[var(--st-raise)] p-3">
              <p className="truncate text-xs font-medium">{a.filename}</p>
              {a.role !== "generated" && usable(a) && (
                <Switch label="AI changes allowed" checked={a.consent_confirmed} onChange={(consent_confirmed) => api.run("Saving", () => studio.changeAsset(id, a.id, { consent_confirmed }))} />
              )}
              <div className="flex flex-wrap gap-1.5">
                {usable(a) && timeline?.output === "video" && (
                  <Btn size="sm" onClick={() => api.edit({ op: "add_cutaway", asset_id: a.id, start: Number(play.time.toFixed(2)), duration: 2 })}>
                    Add as overlay
                  </Btn>
                )}
                {a.info.kind === "audio" && timeline?.output === "video" && (
                  <Btn size="sm" onClick={() => api.edit({ op: "set_music", asset_id: a.id })}>
                    Use as music
                  </Btn>
                )}
                <Btn size="sm" tone="ghost" onClick={() => api.run("Deleting", () => studio.deleteAsset(id, a.id))}>
                  <Trash2 className="h-3 w-3" /> Delete
                </Btn>
              </div>
            </div>
          ))}
      </Group>
      {view && <MediaPreview asset={view} onClose={() => setView(null)} />}
    </>
  );
}

export function ClipsTool() {
  const { state, api, id, timeline, scene, play } = useEditor();
  const videos = state.assets.filter((a) => a.info.kind === "video" && usable(a));
  const [pick, setPick] = useState("");
  const [count, setCount] = useState(3);
  const [length, setLength] = useState(15);
  const [found, setFound] = useState<{ asset: string; spans: { start: number; end: number }[] } | null>(null);
  const [chosen, setChosen] = useState<number[]>([]);
  const [view, setView] = useState<{ start: number; end: number } | null>(null);
  const [fit, setFit] = useState("");
  const asset = videos.find((v) => v.id === pick) ?? videos.find((v) => v.id === scene?.asset_id) ?? videos[0];
  if (!timeline) return <Empty>Upload a video to cut it into clips.</Empty>;

  async function find() {
    if (!asset) return;
    await api.run("Finding clips", async () => {
      const spans = await studio.clips(id, asset.id, count, length);
      setFound({ asset: asset.id, spans });
      setChosen(spans.map((_, i) => i));
    });
  }
  const spans = found && found.asset === asset?.id ? found.spans : null;
  const picked = spans?.filter((_, i) => chosen.includes(i)) ?? [];

  return (
    <>
      <Group title="Find the best moments">
        {!asset ? (
          <p className="text-xs text-[var(--st-mute)]">Add a video to find clips in it.</p>
        ) : (
          <>
            <Pick label="Source video" value={asset.id} options={videos.map((v) => ({ id: v.id, label: `${v.filename} (${tc(v.info.duration)})` }))} onChange={setPick} />
            <div className="grid grid-cols-2 gap-2">
              <Pick label="How many" value={String(count)} options={[1, 2, 3, 4, 5, 6, 8].map((n) => ({ id: String(n), label: String(n) }))} onChange={(v) => setCount(Number(v))} />
              <Pick label="Each up to" value={String(length)} options={[5, 10, 15, 30, 45, 60, 90].map((n) => ({ id: String(n), label: `${n} s` }))} onChange={(v) => setLength(Number(v))} />
            </div>
            <Btn tone="primary" className="w-full" loading={api.busy === "Finding clips"} onClick={find}>
              Find clips
            </Btn>
            {!asset.has_transcript && asset.info.has_audio && <p className="text-[11.5px] text-[var(--st-mute)]">Turn on captions first so speech is considered too.</p>}
            {spans && !spans.length && <p className="text-xs text-[var(--st-mute)]">This video is too short to cut into clips.</p>}
            {spans && spans.length > 0 && (
              <div className="st-fade space-y-2">
                {spans.map((s, i) => (
                  <div key={s.start} className="flex items-center justify-between rounded-lg bg-[var(--st-raise)] px-2.5 py-2">
                    <Switch label={<span className="st-mono">{tc(s.start)} – {tc(s.end)}</span>} checked={chosen.includes(i)} onChange={(on) => setChosen(on ? [...chosen, i] : chosen.filter((c) => c !== i))} />
                    <Btn icon size="sm" tone="ghost" aria-label={`Preview clip ${i + 1}`} onClick={() => setView(s)}>
                      <Play className="h-3.5 w-3.5" />
                    </Btn>
                  </div>
                ))}
                <Btn className="w-full" disabled={!picked.length || !!api.busy} onClick={() => api.edit({ op: "keep_clips", asset_id: asset.id, spans: picked.map((s) => [s.start, s.end]) }).then((ok) => ok && play.seek(0))}>
                  Use only these clips
                </Btn>
                <Btn tone="ghost" className="w-full" disabled={!picked.length || !!api.busy} onClick={() => api.edit(...picked.map((s, i) => ({ op: "add_scene", asset_id: asset.id, source_in: s.start, duration: Number((s.end - s.start).toFixed(2)), title: `Clip ${i + 1}` })))}>
                  Add to the end
                </Btn>
              </div>
            )}
          </>
        )}
      </Group>
      {timeline.output === "video" && (
        <Group title="Tighten the edit">
          <Btn className="w-full" disabled={!!api.busy} onClick={() => api.edit({ op: "remove_pauses" })}>
            Remove pauses
          </Btn>
          <Btn className="w-full" disabled={!!api.busy || !timeline.audio.some((a) => a.role === "music")} onClick={() => api.edit({ op: "sync_to_beat" })}>
            Match cuts to the beat
          </Btn>
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              void api.edit({ op: "fit_duration", seconds: Number(fit) }).then((ok) => ok && setFit(""));
            }}
          >
            <div className="flex-1">
              <Field label={`Fit to length (now ${state.total_seconds.toFixed(1)} s)`} id="fit-len">
                <input id="fit-len" type="number" min={1} max={600} step={0.5} required className="st-input" value={fit} placeholder="Seconds" onChange={(e) => setFit(e.target.value)} />
              </Field>
            </div>
            <Btn type="submit" disabled={!fit || !!api.busy}>
              Fit
            </Btn>
          </form>
        </Group>
      )}
      {view && asset && <MediaPreview asset={asset} from={view.start} to={view.end} onClose={() => setView(null)} />}
    </>
  );
}

const BEDS = ["bed_calm", "bed_cinematic", "bed_upbeat"];
const pct = (v: number) => `${Math.round(v * 100)}%`;

export function LevelSliders() {
  const { savedLevels: levels, setLevel, commitLevel, timeline } = useEditor();
  const music = timeline?.audio.find((a) => a.role === "music");
  return (
    <div className="space-y-3">
      <Range label="Original audio" value={levels.original} min={0} max={1.5} step={0.01} format={pct} onLive={(v) => setLevel("original", v)} onCommit={(v) => commitLevel("original", v)} />
      <Range label="Music" value={levels.music} min={0} max={1.5} step={0.01} format={pct} onLive={(v) => setLevel("music", v)} onCommit={(v) => commitLevel("music", v)} />
      {!music && <p className="text-[11.5px] text-[var(--st-mute)]">No music on the timeline yet.</p>}
      {music?.synth && <p className="text-[11.5px] text-[var(--st-mute)]">Built-in music is heard in the Rendered preview.</p>}
    </div>
  );
}

export function AudioTool() {
  const { state, api, id, caps, timeline, play } = useEditor();
  const [q, setQ] = useState("");
  const [tracks, setTracks] = useState<MusicTrack[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [problem, setProblem] = useState("");
  const [listening, setListening] = useState<string | null>(null);
  const preview = useRef<HTMLAudioElement>(null);
  const [voiceText, setVoiceText] = useState("");
  const [voice, setVoice] = useState("Kore");
  const [askVoice, setAskVoice] = useState(false);
  const [effect, setEffect] = useState("");

  useEffect(() => {
    const el = preview.current;
    return () => el?.pause();
  }, []);

  if (timeline?.output !== "video") return <Empty>Audio is available on video projects.</Empty>;
  const music = timeline.audio.find((a) => a.role === "music");
  const own = state.assets.filter((a) => a.info.kind === "audio" && a.role !== "reference");
  const label = (s: string) => caps?.sounds.find((x) => x.id === s)?.label ?? nice(s);
  const effects = (caps?.sounds ?? []).filter((s) => !BEDS.includes(s.id));
  const others = [...new Set(timeline.audio.map((a) => a.role))].filter((r) => r !== "music");
  const tts = caps?.ai.routes.find((r) => r.capability === "speech_generation");

  async function search(term: string) {
    setQ(term);
    setSearching(true);
    setProblem("");
    try {
      setTracks(await studio.findMusic(term));
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Music search isn't available right now.");
    } finally {
      setSearching(false);
    }
  }
  function listen(t: MusicTrack) {
    const el = preview.current!;
    if (listening === t.id) {
      el.pause();
      return setListening(null);
    }
    play.pause();
    el.src = t.preview_url;
    void el.play().catch(() => setListening(null));
    setListening(t.id);
  }

  return (
    <>
      <audio ref={preview} onEnded={() => setListening(null)} />
      <Group title="Volume">
        <LevelSliders />
      </Group>
      <Group title="Music">
        <Pick
          label="Track"
          value={music ? (music.asset_id ?? music.synth ?? "") : "none"}
          options={[
            { id: "none", label: "No music" },
            ...own.map((a) => ({ id: a.id, label: a.filename })),
            ...(music?.asset_id && !own.some((a) => a.id === music.asset_id) ? [{ id: music.asset_id, label: state.assets.find((a) => a.id === music.asset_id)?.filename ?? "Uploaded sound" }] : []),
            ...BEDS.map((b) => ({ id: b, label: `${label(b)} (built-in)` })),
          ]}
          onChange={(v) => api.edit(v === "none" ? { op: "remove_audio", role: "music" } : BEDS.includes(v) ? { op: "set_music", synth: v } : { op: "set_music", asset_id: v })}
        />
        {caps?.music_discovery && (
          <div className="space-y-2">
            <form
              className="flex gap-1.5"
              onSubmit={(e) => {
                e.preventDefault();
                void search(q.trim());
              }}
            >
              <input aria-label="Search music" className="st-input" maxLength={80} placeholder="Search free music" value={q} onChange={(e) => setQ(e.target.value)} />
              <Btn icon type="submit" aria-label="Search" loading={searching} className="!h-[34px] !w-[34px]">
                {!searching && <Search className="h-3.5 w-3.5" />}
              </Btn>
            </form>
            <div className="flex flex-wrap gap-1.5">
              {["pop", "hip hop", "electronic", "rock", "acoustic", "cinematic"].map((m) => (
                <button key={m} type="button" className="st-chip" onClick={() => search(m)}>
                  {nice(m)}
                </button>
              ))}
            </div>
            {problem && <p role="alert" className="text-xs text-[#e0a0a0]">{problem}</p>}
            {tracks && !tracks.length && <p className="text-xs text-[var(--st-mute)]">No tracks found. Try another word.</p>}
            {tracks && tracks.length > 0 && (
              <ul className="st-scroll max-h-72 space-y-1 overflow-y-auto">
                {tracks.map((t) => (
                  <li key={t.id} className="flex items-center gap-2 rounded-lg p-1.5 hover:bg-[var(--st-raise)]">
                    <Btn icon size="sm" aria-label={listening === t.id ? `Stop ${t.title}` : `Listen to ${t.title}`} onClick={() => listen(t)}>
                      {listening === t.id ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
                    </Btn>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-xs">{t.title}</p>
                      <p className="truncate text-[10.5px] text-[var(--st-mute)]">
                        {tc(t.seconds)} · {t.licence}{t.credit ? " · credit the artist" : ""} {t.creator && `· ${t.creator}`}
                      </p>
                    </div>
                    <Btn
                      size="sm"
                      disabled={!!api.busy}
                      onClick={() => {
                        preview.current?.pause();
                        setListening(null);
                        void api.run("Adding music", () => studio.addMusic(id, t.id));
                      }}
                    >
                      Add
                    </Btn>
                  </li>
                ))}
              </ul>
            )}
            <p className="text-[11px] leading-relaxed text-[var(--st-mute)]">Songs you can reuse, from Openverse. Commercial catalogues such as Spotify can&apos;t be copied into a video. Credit the artist when the licence asks for it.</p>
          </div>
        )}
        <Uploader roles={["music", "voiceover", "sfx"]} />
      </Group>

      <Group title="AI voiceover">
        {caps?.ai.voiceover ? (
          <>
            <Text label="Script" rows={3} max={1200} value={voiceText} onChange={setVoiceText} placeholder="What should the narrator say?" />
            <Pick label="Voice" value={voice} options={["Kore", "Puck", "Charon", "Aoede", "Fenrir"].map((v) => ({ id: v, label: v }))} onChange={setVoice} />
            {askVoice ? (
              <div className="space-y-2 rounded-lg bg-[var(--st-accent-wash)] p-3 text-xs">
                <p>Generate with {tts?.model_label || "Gemini"}? This uses your tokens.</p>
                <div className="flex gap-2">
                  <Btn
                    size="sm"
                    tone="primary"
                    loading={api.busy === "Recording voiceover"}
                    onClick={() =>
                      api.run("Recording voiceover", () => studio.voiceover(id, voiceText.trim(), voice)).then((ok) => {
                        setAskVoice(false);
                        if (ok) setVoiceText("");
                      })
                    }
                  >
                    Generate
                  </Btn>
                  <Btn size="sm" tone="ghost" onClick={() => setAskVoice(false)}>
                    Cancel
                  </Btn>
                </div>
              </div>
            ) : (
              <Btn className="w-full" disabled={voiceText.trim().length < 2 || tts?.status !== "available"} onClick={() => setAskVoice(true)}>
                Create voiceover
              </Btn>
            )}
            {tts && tts.status !== "available" && <p className="text-[11.5px] text-[var(--st-mute)]">{tts.note || "Voiceover isn't available right now."}</p>}
          </>
        ) : (
          <Upgrade what="AI voiceover" />
        )}
      </Group>

      <Group title="Sound effects">
        {effects.length > 0 && (
          <div className="flex items-end gap-2">
            <div className="min-w-0 flex-1">
              <Pick label={`Add at ${tc(play.time)}`} value={effect || effects[0].id} options={effects} onChange={setEffect} />
            </div>
            <Btn disabled={!!api.busy} onClick={() => api.edit({ op: "add_sound", sound: effect || effects[0].id, start: Number(play.time.toFixed(2)) })}>
              Add
            </Btn>
          </div>
        )}
        {others.map((role) => {
          const gain = timeline.audio.find((a) => a.role === role)!.gain_db;
          return (
            <div key={role} className="space-y-1 rounded-lg bg-[var(--st-raise)] p-2.5">
              <Range label={role === "sfx" ? "Sound effects" : nice(role)} value={gain} min={-36} max={6} step={1} format={(v) => `${v} dB`} onCommit={(v) => api.edit({ op: "set_audio_gain", role, delta_db: Math.max(-24, Math.min(24, v - gain)) })} />
              <Btn size="sm" tone="ghost" onClick={() => api.edit({ op: "remove_audio", role })}>
                <Trash2 className="h-3 w-3" /> Remove
              </Btn>
            </div>
          );
        })}
      </Group>
    </>
  );
}

export function Upgrade({ what }: { what: string }) {
  return (
    <p className="text-xs leading-relaxed text-[var(--st-mute)]">
      {what} is included with Platinum and above.{" "}
      <Link href="/subscriptions" className="text-[var(--st-accent)] underline underline-offset-2">
        See plans
      </Link>
    </p>
  );
}

export const TEXT_STYLES: { id: TextStyle; label: string }[] = [
  { id: "hook", label: "Hook" },
  { id: "title", label: "Title" },
  { id: "lower_third", label: "Lower third" },
  { id: "cta", label: "Call to action" },
  { id: "label", label: "Label" },
];

export function TextTool() {
  const { api, timeline, scene, select, selection, state, play } = useEditor();
  const [text, setText] = useState("");
  const [style, setStyle] = useState<TextStyle>("title");
  if (!timeline || !scene) return <Empty>Add media first, then put text on it.</Empty>;
  const n = (sid: string) => timeline.scenes.findIndex((s) => s.id === sid) + 1;
  const replaces = timeline.text.some((x) => x.scene_id === scene.id && x.style === style);
  return (
    <>
      <Group title={`Add to clip ${n(scene.id)}`}>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            void api.edit({ op: "add_text", scene_id: scene.id, text: text.trim(), style }).then((ok) => {
              if (!ok) return;
              setText("");
              const l = state.layout.find((x) => x.scene_id === scene.id);
              if (l && (play.time < l.start || play.time > l.start + 3)) play.seek(l.start + 0.05);
            });
          }}
        >
          <Text label="Text" value={text} max={240} onChange={setText} placeholder="Say it in a few words" />
          <Chips label="Text style" value={style} options={TEXT_STYLES} onChange={(v) => setStyle(v as TextStyle)} />
          <Btn type="submit" tone="primary" className="w-full" disabled={!text.trim() || !!api.busy}>
            {replaces ? "Replace text" : "Add text"}
          </Btn>
        </form>
      </Group>
      {timeline.text.length > 0 && (
        <Group title="On this project">
          <ul className="space-y-1">
            {timeline.text.map((x) => (
              <li key={x.id}>
                <button
                  type="button"
                  onClick={() => {
                    select({ kind: "text", id: x.id });
                    play.seek((state.layout.find((l) => l.scene_id === x.scene_id)?.start ?? 0) + x.offset + 0.02);
                  }}
                  className={cn("w-full rounded-lg px-2.5 py-2 text-left hover:bg-[var(--st-raise)]", selection?.id === x.id && "bg-[var(--st-accent-wash)]")}
                >
                  <span className="block truncate text-[13px]">{x.text}</span>
                  <span className="text-[11px] text-[var(--st-mute)]">
                    {TEXT_STYLES.find((s) => s.id === x.style)?.label} · clip {n(x.scene_id)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <p className="text-[11.5px] text-[var(--st-mute)]">Drag text on the preview to move it.</p>
        </Group>
      )}
    </>
  );
}

export function CaptionsTool() {
  const { api, timeline, state, id, play } = useEditor();
  if (timeline?.output !== "video") return <Empty>Captions are available on video projects.</Empty>;
  const { enabled, style } = timeline.captions;
  return (
    <>
      <Group title="Captions">
        {!enabled ? (
          <Btn tone="primary" className="w-full" loading={api.busy === "Saving"} onClick={() => api.edit({ op: "set_captions", enabled: true, style })}>
            Generate captions
          </Btn>
        ) : (
          <>
            <Chips label="Caption style" value={style} options={opts(["highlight", "bold", "clean"])} onChange={(s) => api.edit({ op: "set_captions", enabled: true, style: s })} />
            <div className="flex gap-2">
              <Btn size="sm" disabled={!state.captions.length} onClick={() => api.run("Saving captions", () => studio.captions(id, state.project.title))}>
                <Download className="h-3 w-3" /> SRT
              </Btn>
              <Btn size="sm" tone="ghost" onClick={() => api.edit({ op: "set_captions", enabled: false, style })}>
                Turn off
              </Btn>
            </div>
          </>
        )}
      </Group>
      {enabled && (
        <Group title="Lines">
          {!state.captions.length ? (
            <p className="text-xs text-[var(--st-mute)]">No speech was found in these clips.</p>
          ) : (
            <ul className="space-y-0.5">
              {state.captions.map((c, i) => (
                <li key={i}>
                  <button type="button" onClick={() => play.seek(c.start + 0.01)} className={cn("flex w-full gap-2 rounded-md px-2 py-1.5 text-left text-xs hover:bg-[var(--st-raise)]", play.time >= c.start && play.time < c.end && "bg-[var(--st-accent-wash)]")}>
                    <span className="st-mono text-[var(--st-mute)]">{tc(c.start)}</span>
                    <span>{c.text}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Group>
      )}
    </>
  );
}

export const TRANSITIONS = opts(["cut", "dissolve", "fade_black", "fade_white", "slide_left", "slide_up", "wipe", "zoom"]);
export const MOTIONS = opts(["static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "handheld", "punch_in"]);

export function TransitionsTool() {
  const { api, timeline, scene } = useEditor();
  const [all, setAll] = useState(true);
  if (timeline?.output !== "video" || !scene) return <Empty>Transitions are available on video projects.</Empty>;
  const target = all ? "all" : scene.id;
  const current = scene.transition_out;
  return (
    <Group title="Transition">
      <Chips label="Apply to" value={all ? "all" : "one"} options={[{ id: "all", label: "Every cut" }, { id: "one", label: `After clip ${timeline.scenes.indexOf(scene) + 1}` }]} onChange={(v) => setAll(v === "all")} />
      <div className="grid grid-cols-2 gap-1.5">
        {TRANSITIONS.map((t) => (
          <button key={t.id} type="button" aria-pressed={current.type === t.id} className="st-chip justify-center" disabled={!!api.busy} onClick={() => api.edit({ op: "set_transition", scene_id: target, type: t.id, duration: current.duration })}>
            {t.label}
          </button>
        ))}
      </div>
      {current.type !== "cut" && <Range label="Length" value={current.duration} min={0.1} max={2} step={0.1} format={(v) => `${v.toFixed(1)} s`} onCommit={(duration) => api.edit({ op: "set_transition", scene_id: target, type: current.type, duration })} />}
      <p className="text-[11.5px] text-[var(--st-mute)]">Switch the preview to Rendered to see transitions.</p>
    </Group>
  );
}

const GRADES: [keyof Grade, string][] = [
  ["exposure", "Brightness"],
  ["contrast", "Contrast"],
  ["saturation", "Saturation"],
  ["warmth", "Warmth"],
  ["highlights", "Highlights"],
  ["shadows", "Shadows"],
  ["tint", "Tint"],
  ["grain", "Grain"],
  ["vignette", "Vignette"],
  ["sharpen", "Sharpness"],
];

export function EffectsTool() {
  const { api, caps, timeline, scene } = useEditor();
  const [one, setOne] = useState(false);
  if (!timeline) return <Empty>Add media to apply looks and colour.</Empty>;
  const target = one && scene && timeline.scenes.length > 1 ? scene : null;
  const grade = target ? target.grade : timeline.grade;
  const lookId = target ? (target.look ?? timeline.look) : timeline.look;
  const look = caps?.looks.find((l) => l.id === lookId);
  const sid = target?.id ?? "all";
  return (
    <>
      {timeline.scenes.length > 1 && scene && (
        <Group>
          <Chips label="Apply to" value={one ? "one" : "all"} options={[{ id: "all", label: "Whole project" }, { id: "one", label: `Clip ${timeline.scenes.indexOf(scene) + 1}` }]} onChange={(v) => setOne(v === "one")} />
        </Group>
      )}
      <Group title="Look">
        <Pick label="Camera look" value={lookId} options={caps?.looks ?? [{ id: lookId, label: nice(lookId) }]} onChange={(look) => api.edit({ op: "set_look", scene_id: sid, look })} hint={look && look.id !== "none" ? `${look.description} Simulated look, shown in the Rendered preview.` : undefined} />
      </Group>
      <Group title="Colour">
        {GRADES.map(([field, label]) => (
          <Range key={`${sid}-${field}`} label={label} value={grade[field]} min={["grain", "vignette", "sharpen"].includes(field) ? 0 : -1} max={1} onCommit={(v) => api.edit({ op: "set_grade", scene_id: sid, field, delta: Number((v - grade[field]).toFixed(3)) })} />
        ))}
      </Group>
      {timeline.output === "video" && scene && (
        <Group title="Camera motion">
          <Pick label="Movement" value={scene.motion.preset} options={MOTIONS} onChange={(preset) => api.edit({ op: "set_motion", scene_id: sid, preset, strength: scene.motion.strength })} />
          {scene.motion.preset !== "static" && <Range label="Amount" value={scene.motion.strength} min={0} max={1} format={pct} onCommit={(strength) => api.edit({ op: "set_motion", scene_id: sid, preset: scene.motion.preset, strength })} />}
        </Group>
      )}
    </>
  );
}

const TEMPLATES: { name: string; note: string; ops: (first: string, last: string) => EditOp[]; seed: Partial<CreateRequest> }[] = [
  {
    name: "Reel",
    note: "9:16, bold captions, upbeat music",
    ops: () => [{ op: "set_aspect", aspect: "9:16" }, { op: "set_captions", enabled: true, style: "highlight" }, { op: "set_music", synth: "bed_upbeat" }, { op: "set_transition", type: "cut" }],
    seed: { kind: "sequence", preset: "social", aspect: "9:16", seconds: 15, rhythm: "fast" },
  },
  {
    name: "Cinematic short",
    note: "16:9, film look, slow dissolves",
    ops: () => [{ op: "set_aspect", aspect: "16:9" }, { op: "set_look", look: "arri_alexa" }, { op: "set_transition", type: "dissolve", duration: 0.6 }, { op: "set_music", synth: "bed_cinematic" }, { op: "set_motion", preset: "push_in", strength: 0.3 }],
    seed: { kind: "sequence", preset: "cinematic", aspect: "16:9", seconds: 20, rhythm: "slow", look: "arri_alexa" },
  },
  {
    name: "Product ad",
    note: "4:5, clean grade, call to action",
    ops: (_, last) => [{ op: "set_aspect", aspect: "4:5" }, { op: "set_look", look: "canon_r5" }, { op: "set_motion", preset: "push_in", strength: 0.4 }, { op: "add_text", scene_id: last, text: "Shop now", style: "cta" }],
    seed: { kind: "sequence", preset: "product_ad", aspect: "4:5", seconds: 15, look: "canon_r5" },
  },
  {
    name: "Talking head",
    note: "9:16, pauses removed, captions, clean voice",
    ops: () => [{ op: "set_aspect", aspect: "9:16" }, { op: "set_captions", enabled: true, style: "clean" }, { op: "set_scene_audio", enhance_voice: true }, { op: "remove_pauses" }],
    seed: { kind: "sequence", preset: "ugc", aspect: "9:16", seconds: 20, movement: "handheld" },
  },
  {
    name: "Vintage memory",
    note: "Warm film, grain, calm music",
    ops: () => [{ op: "set_look", look: "vintage_film" }, { op: "set_grade", field: "grain", delta: 0.3 }, { op: "set_music", synth: "bed_calm" }, { op: "set_transition", type: "fade_black" }],
    seed: { kind: "sequence", preset: "cinematic", look: "vintage_film", rhythm: "slow", seconds: 15 },
  },
];

export function TemplatesTool() {
  const { api, timeline, startCreate } = useEditor();
  const video = timeline?.output === "video" && timeline.scenes.length > 0;
  return (
    <Group title="Templates">
      <p className="text-xs text-[var(--st-mute)]">{video ? "Apply a style to this edit. You can undo it." : "Start an AI sequence in this style."}</p>
      <ul className="space-y-1.5">
        {TEMPLATES.map((t) => (
          <li key={t.name}>
            <button
              type="button"
              disabled={!!api.busy}
              onClick={() => {
                if (!video) return startCreate(t.seed);
                const hasMusic = timeline.audio.some((a) => a.role === "music" && a.asset_id);
                void api.edit(...t.ops(timeline.scenes[0].id, timeline.scenes[timeline.scenes.length - 1].id).filter((o) => !(hasMusic && o.op === "set_music")));
              }}
              className="w-full rounded-xl border border-[var(--st-line)] px-3 py-2.5 text-left transition-colors hover:border-[var(--st-line-strong)] hover:bg-[var(--st-raise)]"
            >
              <span className="block text-[13px] font-medium">{t.name}</span>
              <span className="text-[11.5px] text-[var(--st-mute)]">{t.note}</span>
            </button>
          </li>
        ))}
      </ul>
    </Group>
  );
}
