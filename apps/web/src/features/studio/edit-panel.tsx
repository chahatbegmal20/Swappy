"use client";

import { useState } from "react";
import { ArrowLeft, ArrowRight, Scissors, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FIELD, Panel, Select, Slider, Toggle, words } from "./controls";
import type { Capabilities, Grade, Scene, StudioState, TextStyle, Timeline } from "./types";
import type { StudioApi } from "./use-studio";

const list = (ids: string[]) => ids.map((id) => ({ id, label: words(id) }));
const MOTIONS = list(["static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "handheld", "punch_in"]);
const TRANSITIONS = list(["cut", "dissolve", "fade_black", "fade_white", "slide_left", "slide_up", "wipe", "zoom"]);
const TEXT_STYLES = [
  { id: "hook", label: "Hook" },
  { id: "title", label: "Title" },
  { id: "lower_third", label: "Lower third" },
  { id: "cta", label: "Call to action" },
  { id: "label", label: "Label" },
];
const BEDS = ["bed_calm", "bed_cinematic", "bed_upbeat"];
const BASIC: [keyof Grade, string][] = [
  ["exposure", "Brightness"],
  ["warmth", "Warmth"],
  ["contrast", "Contrast"],
  ["saturation", "Colour"],
];
const EXTRA: [keyof Grade, string][] = [
  ["highlights", "Highlights"],
  ["shadows", "Shadows"],
  ["tint", "Tint"],
  ["grain", "Grain"],
  ["vignette", "Vignette"],
  ["sharpen", "Sharpness"],
];
const FROM_ZERO = ["grain", "vignette", "sharpen"];

interface Props {
  state: StudioState;
  api: StudioApi;
  capabilities?: Capabilities;
  scene?: Scene;
  advanced: boolean;
  time: number;
}

export function EditPanel(props: Props) {
  const timeline = props.state.version?.timeline;
  if (!timeline) return <p className="py-10 text-center text-sm text-muted-atelier">Controls appear once there is something to edit.</p>;
  const video = timeline.output === "video";
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <WholePiece {...props} timeline={timeline} />
      <Colour {...props} timeline={timeline} />
      {video && <Sound {...props} timeline={timeline} />}
      <OnScreenText {...props} timeline={timeline} />
      {video && props.advanced && <SceneControls {...props} timeline={timeline} />}
    </div>
  );
}

type Inner = Props & { timeline: Timeline };

function WholePiece({ state, api, capabilities, timeline }: Inner) {
  const [seconds, setSeconds] = useState("");
  const video = timeline.output === "video";
  const off = !!api.busy;
  const look = capabilities?.looks.find((l) => l.id === timeline.look);
  return (
    <Panel title="Whole piece">
      <Select
        label="Look"
        value={timeline.look}
        disabled={off}
        options={capabilities?.looks ?? [{ id: timeline.look, label: words(timeline.look) }]}
        onChange={(value) => api.edit({ op: "set_look", look: value })}
        hint={look && look.id !== "none" ? `${look.description} A simulated look, not footage from that camera.` : undefined}
      />
      <Select
        label="Shape"
        value={timeline.aspect}
        disabled={off}
        options={(capabilities?.aspects ?? []).concat(video ? [] : ["original"]).map((a) => ({ id: a, label: a === "original" ? "Original shape" : a }))}
        onChange={(value) => api.edit({ op: "set_aspect", aspect: value })}
      />
      {video && (
        <>
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              void api.edit({ op: "fit_duration", seconds: Number(seconds) }).then((ok) => ok && setSeconds(""));
            }}
          >
            <label className="flex-1 text-xs text-muted-atelier">
              Length in seconds (now {state.total_seconds.toFixed(1)})
              <input type="number" min={1} max={600} step={0.5} required value={seconds} onChange={(e) => setSeconds(e.target.value)} className={`${FIELD} mt-1.5`} />
            </label>
            <Button size="sm" type="submit" variant="secondary" className="h-9" disabled={off || !seconds}>
              Fit
            </Button>
          </form>
          <Select
            label="Captions"
            value={timeline.captions.enabled ? timeline.captions.style : "off"}
            disabled={off}
            options={[{ id: "off", label: "Off" }, ...list(["highlight", "bold", "clean"])]}
            onChange={(value) =>
              api.edit(value === "off" ? { op: "set_captions", enabled: false } : { op: "set_captions", enabled: true, style: value })
            }
          />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" disabled={off} onClick={() => api.edit({ op: "remove_pauses" })}>
              Cut the pauses
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={off || !timeline.audio.some((a) => a.role === "music")}
              onClick={() => api.edit({ op: "sync_to_beat" })}
            >
              Match cuts to the beat
            </Button>
          </div>
        </>
      )}
    </Panel>
  );
}

function Colour({ api, timeline, scene, advanced }: Inner) {
  const [onlyScene, setOnlyScene] = useState(false);
  const single = timeline.scenes.length === 1;
  const target = onlyScene && scene && !single ? scene : null;
  const grade = target ? target.grade : timeline.grade;
  const number = scene ? timeline.scenes.findIndex((s) => s.id === scene.id) + 1 : 0;
  return (
    <Panel title="Colour and light">
      {!single && (
        <Toggle
          label={scene ? `Only scene ${number}` : "Only the selected scene (choose one first)"}
          checked={!!target}
          disabled={!scene}
          onChange={setOnlyScene}
        />
      )}
      {(advanced ? [...BASIC, ...EXTRA] : BASIC).map(([field, label]) => (
        <Slider
          key={`${target?.id ?? "all"}-${field}`}
          label={label}
          value={grade[field]}
          min={FROM_ZERO.includes(field) ? 0 : -1}
          max={1}
          disabled={!!api.busy}
          onCommit={(value) =>
            api.edit({ op: "set_grade", scene_id: target?.id ?? "all", field, delta: Number((value - grade[field]).toFixed(3)) })
          }
        />
      ))}
    </Panel>
  );
}

function Sound({ state, api, capabilities, timeline, advanced, time }: Inner) {
  const [effect, setEffect] = useState("");
  const music = timeline.audio.find((a) => a.role === "music");
  const tracks = state.assets.filter((a) => a.info.kind === "audio" && a.role !== "reference");
  const label = (id: string) => capabilities?.sounds.find((s) => s.id === id)?.label ?? words(id);
  const effects = (capabilities?.sounds ?? []).filter((s) => !BEDS.includes(s.id));
  const roles = [...new Set(timeline.audio.map((a) => a.role))].filter((r) => r !== "music");
  const off = !!api.busy;
  return (
    <Panel title="Sound" hint="The built-in music and effects are simple sounds made by the Studio. For a finished ad, upload a track you have the rights to.">
      <Select
        label="Music"
        value={music ? (music.asset_id ?? music.synth ?? "") : "none"}
        disabled={off}
        options={[
          { id: "none", label: "No music" },
          ...BEDS.map((id) => ({ id, label: label(id) })),
          ...tracks.map((t) => ({ id: t.id, label: t.filename })),
          // Music can also come from a video's sound track.
          ...(music?.asset_id && !tracks.some((t) => t.id === music.asset_id)
            ? [{ id: music.asset_id, label: state.assets.find((a) => a.id === music.asset_id)?.filename ?? "Uploaded sound" }]
            : []),
        ]}
        onChange={(value) =>
          api.edit(
            value === "none"
              ? { op: "remove_audio", role: "music" }
              : BEDS.includes(value)
                ? { op: "set_music", synth: value }
                : { op: "set_music", asset_id: value },
          )
        }
      />
      {music && (
        <Slider
          label="Music volume"
          value={music.gain_db}
          min={-36}
          max={6}
          step={1}
          unit=" dB"
          disabled={off}
          onCommit={(value) => api.edit({ op: "set_audio_gain", role: "music", delta_db: Math.max(-24, Math.min(24, value - music.gain_db)) })}
        />
      )}
      {roles.map((role) => (
        <div key={role} className="flex items-center justify-between gap-2 text-sm text-pearl">
          <span>
            {role === "sfx" ? "Sound effects" : words(role)} ({timeline.audio.filter((a) => a.role === role).length})
          </span>
          <Button size="sm" variant="ghost" disabled={off} onClick={() => api.edit({ op: "remove_audio", role })}>
            Remove
          </Button>
        </div>
      ))}
      {advanced && effects.length > 0 && (
        <div className="flex items-end gap-2">
          <div className="flex-1">
            <Select
              label={`Add a sound at ${time.toFixed(1)} s (ambience plays throughout)`}
              value={effect || effects[0].id}
              options={effects}
              onChange={setEffect}
            />
          </div>
          <Button
            size="sm"
            variant="secondary"
            className="h-9"
            disabled={off}
            onClick={() => api.edit({ op: "add_sound", sound: effect || effects[0].id, start: Number(time.toFixed(2)) })}
          >
            Add
          </Button>
        </div>
      )}
    </Panel>
  );
}

function OnScreenText({ api, timeline, scene }: Inner) {
  const [text, setText] = useState("");
  const [style, setStyle] = useState<TextStyle>("title");
  const target = scene ?? timeline.scenes[0];
  const numberOf = (id: string) => timeline.scenes.findIndex((s) => s.id === id) + 1;
  return (
    <Panel title="Text">
      {timeline.text.map((t) => (
        <form
          key={`${t.id}-${t.text}`}
          className="flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const value = String(new FormData(e.currentTarget).get("text")).trim();
            if (value && value !== t.text) void api.edit({ op: "edit_text", text_id: t.id, text: value });
          }}
        >
          <label className="min-w-0 flex-1 text-xs text-muted-atelier">
            {TEXT_STYLES.find((s) => s.id === t.style)?.label}, scene {numberOf(t.scene_id)}
            <input name="text" defaultValue={t.text} maxLength={240} required className={`${FIELD} mt-1.5`} />
          </label>
          <Button size="sm" type="submit" variant="secondary" className="h-9" disabled={!!api.busy}>
            Save
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className="h-9"
            aria-label={`Remove “${t.text}”`}
            disabled={!!api.busy}
            onClick={() => api.edit({ op: "remove_text", text_id: t.id })}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </form>
      ))}
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          void api.edit({ op: "add_text", scene_id: target.id, text: text.trim(), style }).then((ok) => ok && setText(""));
        }}
      >
        <label className="block text-xs text-muted-atelier">
          Add text to scene {numberOf(target.id)}
          <input value={text} maxLength={240} onChange={(e) => setText(e.target.value)} className={`${FIELD} mt-1.5`} />
        </label>
        <div className="flex items-end gap-2">
          <div className="flex-1">
            <Select label="Style" value={style} options={TEXT_STYLES} onChange={(v) => setStyle(v as TextStyle)} />
          </div>
          <Button size="sm" type="submit" variant="secondary" className="h-9" disabled={!!api.busy || !text.trim()}>
            Add
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function SceneControls({ state, api, capabilities, timeline, scene, time }: Inner) {
  if (!scene) return <Panel title="Scene" hint="Choose a scene in the timeline or storyboard to trim it, split it or change how it moves.">{null}</Panel>;
  const index = timeline.scenes.findIndex((s) => s.id === scene.id);
  const asset = state.assets.find((a) => a.id === scene.asset_id);
  const clip = asset?.info.kind === "video";
  const at = time - (state.layout[index]?.start ?? 0);
  const canSplit = at > 0.2 && at < scene.duration - 0.2;
  const off = !!api.busy;
  const id = scene.id;
  const backgrounds = state.assets.filter((a) => a.info.kind !== "audio" && a.role !== "reference" && a.id !== scene.asset_id);
  return (
    <Panel title={`Scene ${index + 1}`} hint={scene.title}>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" disabled={off || index === 0} onClick={() => api.edit({ op: "move_scene", scene_id: id, to_index: index - 1 })}>
          <ArrowLeft className="h-4 w-4" />
          Earlier
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabled={off || index === timeline.scenes.length - 1}
          onClick={() => api.edit({ op: "move_scene", scene_id: id, to_index: index + 1 })}
        >
          Later
          <ArrowRight className="h-4 w-4" />
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabled={off || !canSplit}
          title={canSplit ? undefined : "Pause the preview inside this scene first"}
          onClick={() => api.edit({ op: "split_scene", scene_id: id, at: Number(at.toFixed(3)) })}
        >
          <Scissors className="h-4 w-4" />
          Split {canSplit ? `at ${at.toFixed(1)} s` : "here"}
        </Button>
        <Button size="sm" variant="ghost" disabled={off || timeline.scenes.length === 1} onClick={() => api.edit({ op: "remove_scene", scene_id: id })}>
          <Trash2 className="h-4 w-4" />
          Remove
        </Button>
      </div>

      <form
        key={`${id}-${scene.source_in}-${scene.duration}`}
        className="flex items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          void api.edit({
            op: "trim_scene",
            scene_id: id,
            duration: Number(form.get("duration")),
            ...(clip ? { source_in: Number(form.get("source_in")) } : {}),
          });
        }}
      >
        {clip && (
          <label className="flex-1 text-xs text-muted-atelier">
            Start in clip (s)
            <input name="source_in" type="number" min={0} max={asset.info.duration} step="any" required defaultValue={scene.source_in} className={`${FIELD} mt-1.5`} />
          </label>
        )}
        <label className="flex-1 text-xs text-muted-atelier">
          Length (s)
          <input name="duration" type="number" min={0.2} max={600} step="any" required defaultValue={scene.duration} className={`${FIELD} mt-1.5`} />
        </label>
        <Button size="sm" type="submit" variant="secondary" className="h-9" disabled={off}>
          Trim
        </Button>
      </form>

      {clip && (
        <Slider label="Speed" value={scene.speed} min={0.25} max={4} step={0.25} unit="x" disabled={off} onCommit={(speed) => api.edit({ op: "set_speed", scene_id: id, speed })} />
      )}
      <Select
        label="Camera movement"
        value={scene.motion.preset}
        options={MOTIONS}
        disabled={off}
        onChange={(preset) => api.edit({ op: "set_motion", scene_id: id, preset, strength: scene.motion.strength })}
      />
      {scene.motion.preset !== "static" && (
        <Slider
          label="Movement amount"
          value={scene.motion.strength}
          min={0}
          max={1}
          disabled={off}
          onCommit={(strength) => api.edit({ op: "set_motion", scene_id: id, preset: scene.motion.preset, strength })}
        />
      )}
      {index < timeline.scenes.length - 1 && (
        <Select
          label="Transition to the next scene"
          value={scene.transition_out.type}
          options={TRANSITIONS}
          disabled={off}
          onChange={(type) => api.edit({ op: "set_transition", scene_id: id, type, duration: scene.transition_out.duration })}
        />
      )}
      <Select
        label="Look for this scene"
        value={scene.look ?? ""}
        options={[{ id: "", label: "Same as the whole piece" }, ...(capabilities?.looks ?? [])]}
        disabled={off}
        onChange={(look) => look && api.edit({ op: "set_look", scene_id: id, look })}
        hint={scene.look ? "To go back, set the look for the whole piece again." : undefined}
      />
      {clip && (
        <>
          <Toggle label="Steady shaky footage" checked={scene.stabilise} disabled={off} onChange={(enabled) => api.edit({ op: "set_stabilise", scene_id: id, enabled })} />
          {asset.info.has_audio && (
            <>
              <Toggle label="Mute this clip" checked={scene.audio.mute} disabled={off} onChange={(mute) => api.edit({ op: "set_scene_audio", scene_id: id, mute })} />
              <Toggle
                label="Clean up the voice"
                checked={scene.audio.enhance_voice}
                disabled={off}
                onChange={(enhance_voice) => api.edit({ op: "set_scene_audio", scene_id: id, enhance_voice })}
              />
              <Slider
                label="Clip volume"
                value={scene.audio.gain_db}
                min={-30}
                max={12}
                step={1}
                unit=" dB"
                disabled={off}
                onCommit={(gain_db) => api.edit({ op: "set_scene_audio", scene_id: id, gain_db })}
              />
            </>
          )}
          <Select
            label="Green screen"
            value={scene.chroma_key ? (scene.chroma_key.background_asset_id ?? "plain") : "off"}
            options={[
              { id: "off", label: "Off" },
              { id: "plain", label: "Replace with a dark background" },
              ...backgrounds.map((b) => ({ id: b.id, label: `Replace with ${b.filename}` })),
            ]}
            disabled={off}
            onChange={(value) =>
              api.edit({
                op: "set_chroma_key",
                scene_id: id,
                enabled: value !== "off",
                ...(value !== "off" && value !== "plain" ? { background_asset_id: value } : {}),
              })
            }
          />
        </>
      )}
    </Panel>
  );
}
