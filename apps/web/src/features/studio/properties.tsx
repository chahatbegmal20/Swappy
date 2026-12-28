"use client";

import { useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Sparkles, Trash2 } from "lucide-react";
import { studio } from "./client";
import { useEditor } from "./editor-context";
import { LevelSliders, MOTIONS, TEXT_STYLES, Thumb, TRANSITIONS, usable } from "./tools";
import type { Scene, TextItem } from "./types";
import { Btn, Chips, Empty, Field, Group, nice, Pick, Range, Switch } from "./ui";

export function Properties() {
  const { selection, timeline, state, api, select, openTool } = useEditor();
  if (!timeline) return <Empty>Select a clip or text on the timeline to adjust it.</Empty>;
  if (selection?.kind === "text") {
    const item = timeline.text.find((x) => x.id === selection.id);
    if (item) return <TextProps key={item.id} item={item} />;
  }
  if (selection?.kind === "cutaway") {
    const c = timeline.cutaways.find((x) => x.id === selection.id);
    if (c)
      return (
        <Group title="Overlay">
          <Thumb asset={state.assets.find((a) => a.id === c.asset_id)} className="aspect-video w-full rounded-lg" />
          <p className="text-xs text-[var(--st-mute)]">Starts at {c.start.toFixed(1)} s for {c.duration.toFixed(1)} s.</p>
          <Btn size="sm" tone="ghost" onClick={() => { void api.edit({ op: "remove_cutaway", cutaway_id: c.id }); select(null); }}>
            <Trash2 className="h-3 w-3" /> Remove overlay
          </Btn>
        </Group>
      );
  }
  if (selection?.kind === "audio") {
    const a = timeline.audio.find((x) => x.id === selection.id);
    if (a)
      return (
        <Group title={nice(a.role)}>
          <p className="text-[13px]">{a.synth ? nice(a.synth) : state.assets.find((x) => x.id === a.asset_id)?.filename}</p>
          <LevelSliders />
          <div className="flex gap-2">
            <Btn size="sm" onClick={() => openTool("audio")}>Open audio</Btn>
            <Btn size="sm" tone="ghost" onClick={() => { void api.edit({ op: "remove_audio", role: a.role }); select(null); }}>Remove</Btn>
          </div>
        </Group>
      );
  }
  const scene = selection?.kind === "scene" ? timeline.scenes.find((s) => s.id === selection.id) : undefined;
  if (scene) return <SceneProps key={scene.id} scene={scene} />;
  return (
    <>
      <Empty>Select a clip or text on the timeline to adjust it.</Empty>
      {timeline.output === "video" && (
        <Group title="Project volume">
          <LevelSliders />
        </Group>
      )}
    </>
  );
}

function TextProps({ item }: { item: TextItem }) {
  const { api, timeline, select } = useEditor();
  const [value, setValue] = useState(item.text);
  const scene = timeline!.scenes.find((s) => s.id === item.scene_id)!;
  const save = () => value.trim() && value.trim() !== item.text && api.edit({ op: "edit_text", text_id: item.id, text: value.trim() });
  return (
    <Group title="Text">
      <Field label="Text" id="tp-text">
        <textarea id="tp-text" rows={3} maxLength={240} className="st-input resize-none" value={value} onChange={(e) => setValue(e.target.value)} onBlur={save} />
      </Field>
      <Pick label="Style" value={item.style} options={TEXT_STYLES} onChange={(style) => api.edit({ op: "place_text", text_id: item.id, style })} />
      {timeline!.output === "video" && (
        <>
          <Range label="Appears at" value={item.offset} min={0} max={Math.max(0.1, scene.duration - 0.2)} step={0.1} format={(v) => `${v.toFixed(1)} s`} onCommit={(offset) => api.edit({ op: "place_text", text_id: item.id, offset })} />
          <Range label="Stays for" value={item.duration} min={0.2} max={Math.min(60, Math.max(0.3, scene.duration))} step={0.1} format={(v) => `${v.toFixed(1)} s`} onCommit={(duration) => api.edit({ op: "place_text", text_id: item.id, duration })} />
        </>
      )}
      <p className="text-[11.5px] text-[var(--st-mute)]">Drag the text on the preview, or focus it and use the arrow keys.</p>
      <Btn size="sm" tone="ghost" onClick={() => { void api.edit({ op: "remove_text", text_id: item.id }); select(null); }}>
        <Trash2 className="h-3 w-3" /> Remove text
      </Btn>
    </Group>
  );
}

function SceneProps({ scene }: { scene: Scene }) {
  const { state, api, id, timeline, caps, startCreate, openDialog } = useEditor();
  const picker = useRef<HTMLInputElement>(null);
  const t = timeline!;
  const index = t.scenes.findIndex((s) => s.id === scene.id);
  const asset = state.assets.find((a) => a.id === scene.asset_id);
  const clip = asset?.info.kind === "video";
  const video = t.output === "video";
  const sid = scene.id;
  const others = state.assets.filter((a) => usable(a) && a.id !== scene.asset_id);
  const needed = scene.generation?.status === "needed";
  const edit = (op: string, rest: Record<string, unknown> = {}) => api.edit({ op, scene_id: sid, ...rest });

  return (
    <>
      <Group title={`Clip ${index + 1} of ${t.scenes.length}`}>
        <div className="flex gap-3">
          <Thumb asset={asset} className="h-16 w-16 shrink-0 rounded-lg" />
          <div className="min-w-0">
            <p className="truncate text-[13px] font-medium">{scene.title}</p>
            {asset?.provenance.model && <p className="text-[11px] text-[var(--st-accent)]">Made with {asset.provenance.model}</p>}
            {scene.shot.description && <p className="mt-0.5 line-clamp-2 text-[11.5px] text-[var(--st-mute)]">{scene.shot.description}</p>}
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Btn icon size="sm" aria-label="Move earlier" disabled={index === 0} onClick={() => edit("move_scene", { to_index: index - 1 })}>
            <ArrowLeft className="h-3.5 w-3.5" />
          </Btn>
          <Btn icon size="sm" aria-label="Move later" disabled={index === t.scenes.length - 1} onClick={() => edit("move_scene", { to_index: index + 1 })}>
            <ArrowRight className="h-3.5 w-3.5" />
          </Btn>
          <input ref={picker} type="file" hidden accept="image/*,video/*" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void api.upload([f], "footage", false, sid); }} />
          <Btn size="sm" onClick={() => picker.current?.click()}>{asset ? "Replace" : "Upload media"}</Btn>
          {needed ? (
            <Btn size="sm" tone="primary" onClick={() => openDialog("generate")}>Generate</Btn>
          ) : (
            asset && caps?.generation !== "off" && (
              <Btn size="sm" onClick={() => startCreate({ kind: clip ? "video_edit" : "image_edit", reference_ids: [asset.id], scene_id: sid, seconds: Math.max(3, Math.min(10, Math.round(scene.duration))) })}>
                <Sparkles className="h-3 w-3" /> AI edit
              </Btn>
            )
          )}
          {asset && !clip && !needed && caps?.generation !== "off" && (
            <Btn size="sm" onClick={() => startCreate({ kind: "image_to_video", reference_ids: [asset.id], scene_id: video ? sid : null, prompt: "Bring this photo to life with natural motion" })}>
              Animate
            </Btn>
          )}
          {asset && scene.generation?.status === "done" && (
            <Btn size="sm" tone="ghost" onClick={() => edit("regenerate", { instruction: "again" }).then((ok) => ok && openDialog("generate"))}>
              Remake
            </Btn>
          )}
        </div>
        {others.length > 0 && <Pick label="Swap for" value="" options={[{ id: "", label: "Choose media…" }, ...others.map((a) => ({ id: a.id, label: a.filename }))]} onChange={(v) => v && api.run("Saving", () => studio.setMedia(id, sid, v))} />}
      </Group>

      {video && (
        <Group title="Timing">
          <form
            key={`${scene.source_in}-${scene.duration}`}
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              void edit("trim_scene", { duration: Number(f.get("duration")), ...(clip ? { source_in: Number(f.get("source_in")) } : {}) });
            }}
          >
            {clip && (
              <Field label="Start (s)" id="sp-in">
                <input id="sp-in" name="source_in" type="number" min={0} max={asset.info.duration} step="any" required defaultValue={scene.source_in} className="st-input" />
              </Field>
            )}
            <Field label="Length (s)" id="sp-len">
              <input id="sp-len" name="duration" type="number" min={0.2} max={600} step="any" required defaultValue={scene.duration} className="st-input" />
            </Field>
            <Btn type="submit">Trim</Btn>
          </form>
          {clip && <Range label="Speed" value={scene.speed} min={0.25} max={4} step={0.25} format={(v) => `${v}×`} onCommit={(speed) => edit("set_speed", { speed })} />}
          <Pick label="Camera motion" value={scene.motion.preset} options={MOTIONS} onChange={(preset) => edit("set_motion", { preset, strength: scene.motion.strength })} />
          {index < t.scenes.length - 1 && <Pick label="Transition out" value={scene.transition_out.type} options={TRANSITIONS} onChange={(type) => edit("set_transition", { type, duration: scene.transition_out.duration })} />}
        </Group>
      )}

      <Group title="Framing">
        <Chips label="Fit" value={scene.fit} options={[{ id: "cover", label: "Fill frame" }, { id: "blur", label: "Fit with blur" }]} onChange={(fit) => edit("set_frame", { fit })} />
        {scene.fit === "cover" && (
          <>
            <Range label="Horizontal focus" value={scene.motion.focus_x} min={0} max={1} onCommit={(focus_x) => edit("set_frame", { focus_x })} />
            <Range label="Vertical focus" value={scene.motion.focus_y} min={0} max={1} onCommit={(focus_y) => edit("set_frame", { focus_y })} />
          </>
        )}
        <Pick label="Look" value={scene.look ?? ""} options={[{ id: "", label: "Same as project" }, ...(caps?.looks ?? [])]} onChange={(look) => look && edit("set_look", { look })} />
      </Group>

      {clip && video && (
        <Group title="Clip sound and cleanup">
          {asset.info.has_audio && (
            <>
              <Switch label="Mute this clip" checked={scene.audio.mute} onChange={(mute) => edit("set_scene_audio", { mute })} />
              <Switch label="Clean up the voice" checked={scene.audio.enhance_voice} onChange={(enhance_voice) => edit("set_scene_audio", { enhance_voice })} />
              <Range label="Clip gain" value={scene.audio.gain_db} min={-30} max={12} step={1} format={(v) => `${v} dB`} onCommit={(gain_db) => edit("set_scene_audio", { gain_db })} />
            </>
          )}
          <Switch label="Stabilise footage" checked={scene.stabilise} onChange={(enabled) => edit("set_stabilise", { enabled })} />
          <Pick
            label="Green screen"
            value={scene.chroma_key ? (scene.chroma_key.background_asset_id ?? "plain") : "off"}
            options={[{ id: "off", label: "Off" }, { id: "plain", label: "Dark background" }, ...others.map((b) => ({ id: b.id, label: `Background: ${b.filename}` }))]}
            onChange={(v) => edit("set_chroma_key", { enabled: v !== "off", ...(v !== "off" && v !== "plain" ? { background_asset_id: v } : {}) })}
          />
        </Group>
      )}
    </>
  );
}
