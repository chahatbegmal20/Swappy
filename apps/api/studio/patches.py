"""Applies structured edits to a timeline.

A patch is applied to a copy. Scenes, text and sound that an operation doesn't name
come out byte-for-byte the same, so their cached renders are reused.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from apps.api.studio import media, schemas as s
from apps.api.studio.looks import LOOKS
from apps.api.studio.prompts import NATURAL, shot_prompt
from apps.api.studio.render import lay_out, total_seconds
from apps.api.studio.schemas import ALL, AudioItem, Cutaway, EditPatch, MediaInfo, Motion, Scene, TextItem, Timeline, Transition, Word

SYNTH_BEAT = {"bed_calm": 4.0, "bed_cinematic": 2.0, "bed_upbeat": 0.5}


class EditError(ValueError):
    """The edit can't be done. The message is shown to the user."""


@dataclass
class Material:
    """What the editor needs to know about an uploaded or generated file."""

    id: str
    role: str
    filename: str
    info: MediaInfo
    words: list[Word] = field(default_factory=list)
    path: Optional[Path] = None
    generated: bool = False
    consent: bool = False


@dataclass
class Outcome:
    timeline: Timeline
    changes: list[str]
    notes: list[str]


class _Editor:
    def __init__(self, timeline: Timeline, materials: dict[str, Material], beats: Callable[[Path], list[float]]):
        self.t = timeline.model_copy(deep=True)
        self.materials = materials
        self.beats = beats
        self.changes: list[str] = []
        self.notes: list[str] = []

    # -- helpers --

    def name(self, scene_id: str) -> str:
        if scene_id == ALL:
            return "the whole piece"
        for i, scene in enumerate(self.t.scenes, 1):
            if scene.id == scene_id:
                return f"scene {i}"
        raise EditError("That scene doesn't exist.")

    def targets(self, scene_id: str) -> list[Scene]:
        self.name(scene_id)
        return [x for x in self.t.scenes if scene_id in (ALL, x.id)]

    def index(self, scene_id: str) -> int:
        self.name(scene_id)
        return next(i for i, x in enumerate(self.t.scenes) if x.id == scene_id)

    def material(self, asset_id: str | None, *kinds: str) -> Material:
        found = self.materials.get(asset_id or "")
        if not found:
            raise EditError("That file isn't in this project.")
        if found.role == "reference":
            raise EditError("A reference can guide the style, but its footage can't be used in your video.")
        if kinds and found.info.kind not in kinds:
            raise EditError(f"{found.filename} can't be used for that.")
        return found

    def speech(self, scene: Scene) -> bool:
        m = self.materials.get(scene.asset_id or "")
        return bool(m and m.info.has_audio and not scene.audio.mute and (m.words or len(m.info.silences) > 1))

    def restructure(self, change: Callable[[], None]) -> None:
        """Run a change to scene order or length, then keep B-roll and effects on the same moments."""
        before = self.t.model_copy(deep=True)
        change()
        if not self.t.scenes:
            raise EditError("That would leave nothing in the project.")
        known = {x.id for x in self.t.scenes}
        self.t.text = [x for x in self.t.text if x.scene_id in known]
        places = lay_out(before)
        after = lay_out(self.t)
        fps = self.t.fps

        def follow(at: float) -> float | None:
            old = next((p for p in reversed(places) if p.start / fps <= at + 1e-6), None)
            if old is None:
                return None
            offset = at - old.start / fps
            moment = old.scene.source_in + offset * old.scene.speed
            # The same scene, or the piece of the same clip that now holds this moment.
            # Photos have no moments, so another scene using the same photo doesn't count.
            m = self.materials.get(old.scene.asset_id or "")
            clip = m is not None and m.info.kind == "video"
            same = [p for p in after if p.scene.id == old.scene.id]
            others = [p for p in after if clip and p.scene.id != old.scene.id and p.scene.asset_id == old.scene.asset_id]
            for p in [*same, *others]:
                if p.scene.source_in - 1e-6 <= moment < p.scene.source_in + p.scene.source_duration:
                    return p.start / fps + (moment - p.scene.source_in) / p.scene.speed
            return None

        kept: list[Cutaway] = []
        for cut in self.t.cutaways:
            at = follow(cut.start)
            if at is not None:
                kept.append(cut.model_copy(update={"start": round(at, 3)}))
        self.t.cutaways = kept
        sounds: list[AudioItem] = []
        for item in self.t.audio:
            at = 0.0 if item.start == 0 else follow(item.start)
            if at is not None:
                sounds.append(item.model_copy(update={"start": round(at, 3)}))
        self.t.audio = sounds

    # -- operations --

    def set_grade(self, op: s.SetGrade) -> None:
        grades = [self.t.grade] if op.scene_id == ALL else [x.grade for x in self.targets(op.scene_id)]
        for grade in grades:
            info = s.Grade.model_fields[op.field]
            low = next(m.ge for m in info.metadata if hasattr(m, "ge"))
            high = next(m.le for m in info.metadata if hasattr(m, "le"))
            setattr(grade, op.field, round(min(high, max(low, getattr(grade, op.field) + op.delta)), 3))
        words = {
            "warmth": ("warmer", "cooler"), "exposure": ("brighter", "darker"), "contrast": ("more contrast", "less contrast"),
            "saturation": ("more colour", "less colour"), "shadows": ("lifted shadows", "deeper shadows"),
            "highlights": ("brighter highlights", "softer highlights"), "grain": ("more grain", "less grain"),
            "vignette": ("more vignette", "less vignette"), "sharpen": ("sharper", "softer"), "tint": ("more magenta", "more green"),
        }[op.field]
        phrase = words[0] if op.delta > 0 else words[1]
        self.changes.append(f"{'Gave' if ' ' in phrase else 'Made'} {self.name(op.scene_id)} {phrase}")

    def set_look(self, op: s.SetLook) -> None:
        if op.scene_id == ALL:
            self.t.look = op.look
            for scene in self.t.scenes:
                scene.look = None
        else:
            for scene in self.targets(op.scene_id):
                scene.look = op.look
        self.changes.append(f"Applied {LOOKS[op.look].label} to {self.name(op.scene_id)}")

    def remove_scene(self, op: s.RemoveScene) -> None:
        name = self.name(op.scene_id)
        self.restructure(lambda: setattr(self.t, "scenes", [x for x in self.t.scenes if x.id != op.scene_id]) if len(self.t.scenes) > 1 else self._empty())
        self.changes.append(f"Removed {name}")

    def _empty(self) -> None:
        raise EditError("This is the only scene, so it can't be removed.")

    def move_scene(self, op: s.MoveScene) -> None:
        name = self.name(op.scene_id)

        def change() -> None:
            scenes = list(self.t.scenes)
            scene = scenes.pop(self.index(op.scene_id))
            scenes.insert(min(op.to_index, len(scenes)), scene)
            self.t.scenes = scenes

        self.restructure(change)
        self.changes.append(f"Moved {name} to position {min(op.to_index, len(self.t.scenes) - 1) + 1}")

    def trim_scene(self, op: s.TrimScene) -> None:
        def change() -> None:
            scene = self.targets(op.scene_id)[0]
            m = self.materials.get(scene.asset_id or "")
            start = scene.source_in if op.source_in is None else op.source_in
            length = scene.duration if op.duration is None else op.duration
            if m and m.info.kind == "video":
                if start > m.info.duration - 0.2:
                    raise EditError(f"That clip is only {m.info.duration:.1f} seconds long.")
                available = (m.info.duration - start) / scene.speed
                if length > available + 0.05:
                    self.notes.append(f"{self.name(scene.id).capitalize()} has only {available:.1f} seconds of footage from that point.")
                    length = available
            scene.source_in, scene.duration = round(start, 3), round(length, 3)

        self.restructure(change)
        self.changes.append(f"Trimmed {self.name(op.scene_id)} to {self.t.scene(op.scene_id).duration:.1f} seconds")

    def split_scene(self, op: s.SplitScene) -> None:
        name = self.name(op.scene_id)

        def change() -> None:
            i = self.index(op.scene_id)
            scene = self.t.scenes[i]
            if not 0.2 <= op.at <= scene.duration - 0.2:
                raise EditError("Choose a split point inside the scene, at least 0.2 seconds from either end.")
            second = scene.model_copy(deep=True, update={
                "id": s.new_id("sc"), "source_in": round(scene.source_in + op.at * scene.speed, 3),
                "duration": round(scene.duration - op.at, 3),
            })
            scene.duration, scene.transition_out = round(op.at, 3), Transition()
            self.t.scenes = [*self.t.scenes[: i + 1], second, *self.t.scenes[i + 1:]]

        self.restructure(change)
        self.changes.append(f"Split {name}")

    def fit_duration(self, op: s.FitDuration) -> None:
        def change() -> None:
            goal = op.seconds
            if any(self.speech(x) for x in self.t.scenes) and total_seconds(self.t) > goal:
                # Speeding speech up or trimming every sentence would garble it, so cut from the end.
                while len(self.t.scenes) > 1 and total_seconds(self.t) - self.t.scenes[-1].duration >= goal - 0.2:
                    self.t.scenes = self.t.scenes[:-1]
                    known = {x.id for x in self.t.scenes}
                    self.t.text = [x for x in self.t.text if x.scene_id in known]
                over = total_seconds(self.t) - goal
                if over > 0:
                    last = self.t.scenes[-1]
                    last.duration = round(max(0.3, last.duration - over), 3)
                self.notes.append("I shortened it by cutting from the end. Tell me if another part should go instead.")
                return
            for _ in range(8):
                gap = goal - total_seconds(self.t)
                if abs(gap) < 0.5 / self.t.fps:
                    return
                room: list[tuple[Scene, float]] = []
                for scene in self.t.scenes:
                    m = self.materials.get(scene.asset_id or "")
                    if gap > 0:
                        limit = (m.info.duration - scene.source_in) / scene.speed if m and m.info.kind == "video" else 60.0
                        room.append((scene, max(0.0, limit - scene.duration)))
                    else:
                        room.append((scene, max(0.0, scene.duration - 0.6)))
                able = sum(scene.duration for scene, r in room if r > 0.01)
                if not able:
                    break
                for scene, r in room:
                    if r > 0.01:
                        share = min(r, abs(gap) * scene.duration / able)
                        scene.duration = round(scene.duration + (share if gap > 0 else -share), 4)
            total = total_seconds(self.t)
            if total < goal - 0.1:
                self.notes.append(f"There is only {total:.1f} seconds of footage to work with.")
            elif total > goal + 0.1:
                self.notes.append("There are too many scenes to go that short. Remove one or two first.")

        self.restructure(change)
        self.changes.append(f"Set the length to {total_seconds(self.t):.1f} seconds")

    def set_aspect(self, op: s.SetAspect) -> None:
        if op.aspect == "original" and self.t.output == "video":
            raise EditError("Video needs a fixed shape such as 9:16 or 16:9.")
        self.t.aspect = op.aspect
        self.changes.append(f"Reframed to {op.aspect}")
        if any(x.generation and x.asset_id for x in self.t.scenes):
            self.notes.append("Generated shots are cropped to the new shape, not made again.")

    def set_transition(self, op: s.SetTransition) -> None:
        def change() -> None:
            chosen = self.targets(op.scene_id)
            for scene in chosen[:-1] if op.scene_id == ALL else chosen:
                scene.transition_out = Transition(type=op.type, duration=op.duration)

        self.restructure(change)
        self.changes.append(f"Set {'transitions' if op.scene_id == ALL else 'the transition after ' + self.name(op.scene_id)} to {op.type.replace('_', ' ')}")

    def set_motion(self, op: s.SetMotion) -> None:
        for scene in self.targets(op.scene_id):
            scene.motion = scene.motion.model_copy(update={"preset": op.preset, "strength": op.strength})
        self.changes.append(f"Set {op.preset.replace('_', ' ')} camera movement on {self.name(op.scene_id)}")

    def set_speed(self, op: s.SetSpeed) -> None:
        def change() -> None:
            for scene in self.targets(op.scene_id):
                m = self.materials.get(scene.asset_id or "")
                if m and m.info.kind == "video":
                    scene.duration = round(max(0.2, scene.source_duration / op.speed), 3)
                    scene.speed = op.speed

        self.restructure(change)
        self.changes.append(f"Set {self.name(op.scene_id)} to {op.speed:g}x speed")

    def set_stabilise(self, op: s.SetStabilise) -> None:
        for scene in self.targets(op.scene_id):
            m = self.materials.get(scene.asset_id or "")
            scene.stabilise = op.enabled and bool(m and m.info.kind == "video")
        self.changes.append(f"{'Stabilised' if op.enabled else 'Turned stabilising off for'} {self.name(op.scene_id)}")

    def set_scene_audio(self, op: s.SetSceneAudio) -> None:
        said = []
        for scene in self.targets(op.scene_id):
            for name in ("gain_db", "mute", "enhance_voice"):
                if getattr(op, name) is not None:
                    setattr(scene.audio, name, getattr(op, name))
        if op.mute is not None:
            said.append("muted the original sound" if op.mute else "brought the original sound back")
        if op.enhance_voice is not None:
            said.append("cleaned up the voice" if op.enhance_voice else "removed voice clean-up")
        if op.gain_db is not None:
            said.append(f"set the original sound to {op.gain_db:+g} dB")
        self.changes.append(f"{' and '.join(said) or 'Checked sound'} on {self.name(op.scene_id)}".capitalize())

    def set_chroma_key(self, op: s.SetChromaKey) -> None:
        if op.background_asset_id:
            self.material(op.background_asset_id, "image", "video")
        for scene in self.targets(op.scene_id):
            scene.chroma_key = s.ChromaKey(color=op.color, background_asset_id=op.background_asset_id) if op.enabled else None
        self.changes.append(f"{'Keyed out the background' if op.enabled else 'Removed the colour key'} on {self.name(op.scene_id)}")

    def remove_audio(self, op: s.RemoveAudio) -> None:
        kept = [a for a in self.t.audio if a.role != op.role]
        label = {"music": "music", "sfx": "sound effects", "ambience": "ambience", "voiceover": "voiceover"}[op.role]
        if len(kept) == len(self.t.audio):
            self.notes.append(f"There is no {label} to remove.")
            return
        self.t.audio = kept
        self.changes.append(f"Removed the {label}")

    def set_music(self, op: s.SetMusic) -> None:
        if op.asset_id:
            self.material(op.asset_id, "audio", "video")
        elif not op.synth:
            raise EditError("Upload a track, or choose a calm, cinematic or upbeat bed.")
        self.t.audio = [a for a in self.t.audio if a.role != "music"] + [AudioItem(
            role="music", asset_id=op.asset_id, synth=None if op.asset_id else op.synth, gain_db=op.gain_db,
            fade_in=0.3, fade_out=1.5, duck=True, loop=True,
        )]
        self.changes.append("Set the music" if op.asset_id else f"Added a synthesised {op.synth.split('_')[1]} music bed")

    def add_sound(self, op: s.AddSound) -> None:
        ambient = op.sound in {"city_night", "rain", "cafe", "room_tone"}
        self.t.audio = [*self.t.audio, AudioItem(
            role="ambience" if ambient else "sfx", synth=op.sound, start=0 if ambient else op.start, gain_db=op.gain_db,
            fade_in=0.5 if ambient else 0, fade_out=0.8 if ambient else 0,
        )]
        self.changes.append(f"Added {op.sound.replace('_', ' ')} sound")

    def set_audio_gain(self, op: s.SetAudioGain) -> None:
        items = [a for a in self.t.audio if a.role == op.role]
        if not items:
            self.notes.append(f"There is no {op.role} to adjust.")
            return
        for item in items:
            item.gain_db = min(12, max(-40, item.gain_db + op.delta_db))
        self.changes.append(f"Turned the {op.role} {'up' if op.delta_db > 0 else 'down'}")

    def add_text(self, op: s.AddText) -> None:
        scene = self.targets(op.scene_id)[0]
        self.t.text = [x for x in self.t.text if not (x.scene_id == scene.id and x.style == op.style)] + [
            TextItem(scene_id=scene.id, text=op.text, style=op.style, duration=max(0.2, min(scene.duration, 3.5)))
        ]
        self.changes.append(f"Added \u201c{op.text}\u201d to {self.name(op.scene_id)}")

    def edit_text(self, op: s.EditText) -> None:
        for item in self.t.text:
            if item.id == op.text_id:
                item.text = op.text
                self.changes.append(f"Changed the text to \u201c{op.text}\u201d")
                return
        raise EditError("That text isn't in the project any more.")

    def remove_text(self, op: s.RemoveText) -> None:
        kept = [x for x in self.t.text if op.text_id not in (ALL, x.id)]
        if len(kept) == len(self.t.text):
            self.notes.append("There is no text to remove.")
            return
        self.t.text = kept
        self.changes.append("Removed the on-screen text")

    def set_captions(self, op: s.SetCaptions) -> None:
        self.t.captions = s.Captions(enabled=op.enabled, style=op.style)
        self.changes.append(f"Turned captions on ({op.style})" if op.enabled else "Turned captions off")
        voiced = [x.asset_id for x in self.t.scenes] + [a.asset_id for a in self.t.audio if a.role == "voiceover"]
        if op.enabled and not any(self.materials[i].words for i in voiced if i in self.materials):
            self.notes.append("No speech has been transcribed in these clips yet, so there is nothing to caption.")

    def remove_pauses(self, op: s.RemovePauses) -> None:
        before = total_seconds(self.t)
        self.name(op.scene_id)

        def change() -> None:
            out: list[Scene] = []
            moved: list[TextItem] = []
            for scene in self.t.scenes:
                m = self.materials.get(scene.asset_id or "")
                items = [x for x in self.t.text if x.scene_id == scene.id]
                spans = []
                if op.scene_id in (ALL, scene.id) and m and m.info.has_audio and m.info.kind == "video":
                    spans = media.speech_spans(m.info, scene.source_in, scene.source_in + scene.source_duration, op.min_pause)
                if not spans:
                    out.append(scene)
                    moved += items
                    continue
                pieces = []
                for i, (a, b) in enumerate(spans):
                    piece = scene.model_copy(deep=True, update={
                        "id": scene.id if i == 0 else s.new_id("sc"), "source_in": a, "duration": round((b - a) / scene.speed, 3),
                        "title": scene.title if len(spans) == 1 else f"{scene.title} {i + 1}"[:120],
                    })
                    if i < len(spans) - 1:
                        piece.transition_out = Transition()
                    # A slight punch-in on every other piece hides the jump cut.
                    if i % 2 and scene.motion.preset == "static":
                        piece.motion = Motion(preset="punch_in", strength=0.2, focus_x=scene.motion.focus_x, focus_y=0.35)
                    pieces.append(piece)
                for item in items:
                    moment = scene.source_in + item.offset * scene.speed
                    home = next((p for p in pieces if moment < p.source_in + p.source_duration), pieces[-1])
                    moved.append(item.model_copy(update={
                        "scene_id": home.id, "offset": round(max(0, (moment - home.source_in) / home.speed), 3),
                    }))
                out += pieces
            if len(out) > s.MAX_SCENES:
                raise EditError("There are too many pauses to cut in one go. Trim the clip first, or raise the minimum pause.")
            self.t.scenes = out
            self.t.text = moved

        self.restructure(change)
        saved = before - total_seconds(self.t)
        if saved < 0.05:
            self.notes.append("I didn't find any pauses long enough to cut.")
        else:
            self.changes.append(f"Cut {saved:.1f} seconds of pauses")

    def add_cutaway(self, op: s.AddCutaway) -> None:
        m = self.material(op.asset_id, "image", "video")
        total = total_seconds(self.t)
        if op.start >= total - 0.3:
            raise EditError(f"The video ends at {total:.1f} seconds.")
        length = min(op.duration, total - op.start, m.info.duration or 30)
        self.t.cutaways = [*self.t.cutaways, Cutaway(asset_id=m.id, start=op.start, duration=round(max(0.3, length), 3))]
        self.changes.append(f"Put {m.filename} over {op.start:.1f}\u2013{op.start + length:.1f} seconds")

    def sync_to_beat(self, op: s.SyncToBeat) -> None:
        music = next((a for a in self.t.audio if a.role == "music"), None)
        if not music:
            raise EditError("Add music first, then I can match the cuts to it.")
        total = total_seconds(self.t)
        if music.synth:
            step = SYNTH_BEAT.get(music.synth, 1.0)
            times = [i * step for i in range(1, int(total / step) + 2)]
        else:
            m = self.material(music.asset_id)
            times = [b - music.source_in for b in self.beats(m.path)] if m.path else []
        if len(times) < 2:
            raise EditError("I couldn't find a clear beat in that track.")

        def change() -> None:
            shift = 0.0
            for scene, p in list(zip(self.t.scenes, lay_out(self.t)))[:-1]:
                end = (p.start + p.frames - p.overlap) / self.t.fps + shift
                target = min(times, key=lambda b: abs(b - end))
                m = self.materials.get(scene.asset_id or "")
                limit = (m.info.duration - scene.source_in) / scene.speed if m and m.info.kind == "video" else 60
                length = scene.duration + target - end
                if abs(target - end) <= 0.4 * scene.duration and 0.4 <= length <= limit:
                    scene.duration = round(length, 4)
                    shift += target - end

        self.restructure(change)
        self.changes.append("Matched the cuts to the beat")

    def set_levels(self, op: s.SetLevels) -> None:
        said = []
        if op.original is not None:
            self.t.levels.original = round(op.original, 2)
            said.append(f"original sound to {round(op.original * 100)}%")
        if op.music is not None:
            self.t.levels.music = round(op.music, 2)
            said.append(f"music to {round(op.music * 100)}%")
        if said:
            self.changes.append(f"Set {' and '.join(said)}")

    def _new_scene(self, m: Material, source_in: float, duration: float | None, title: str) -> Scene:
        if m.info.kind == "video":
            if source_in > m.info.duration - 0.2:
                raise EditError(f"That clip is only {m.info.duration:.1f} seconds long.")
            length = min(duration or m.info.duration - source_in, m.info.duration - source_in, s.MAX_TIMELINE_SECONDS)
        else:
            source_in, length = 0.0, duration or 3.0
        width, height = self.t.size
        ratio = (m.info.width / max(1, m.info.height)) / (width / height)
        return Scene(
            title=(title or m.filename.rsplit(".", 1)[0])[:120], asset_id=m.id, source_in=round(source_in, 3),
            duration=round(max(0.2, length), 3), fit="cover" if self.t.aspect == "original" or 0.55 < ratio < 1.8 else "blur",
            shot=s.ShotSpec(description=m.filename),
        )

    def _room(self, seconds: float) -> None:
        if len(self.t.scenes) >= s.MAX_SCENES or sum(x.duration for x in self.t.scenes) + seconds > s.MAX_TIMELINE_SECONDS:
            raise EditError("The timeline is full. Trim or remove a clip first.")

    def add_scene(self, op: s.AddScene) -> None:
        m = self.material(op.asset_id, "image", "video")
        scene = self._new_scene(m, op.source_in, op.duration, op.title)
        self._room(scene.duration)
        if self.t.output != "video" and m.info.kind == "video":
            self.t.output = "video"
            self.t.aspect = "9:16" if self.t.aspect == "original" else self.t.aspect
        elif self.t.output == "image" and self.t.scenes:
            self.t.output = "carousel"

        def change() -> None:
            scenes = list(self.t.scenes)
            scenes.insert(len(scenes) if op.index is None else min(op.index, len(scenes)), scene)
            self.t.scenes = scenes

        self.restructure(change)
        self.changes.append(f"Added {scene.title} to the timeline")

    def duplicate_scene(self, op: s.DuplicateScene) -> None:
        name = self.name(op.scene_id)
        source = self.targets(op.scene_id)[0]
        self._room(source.duration)
        copy = source.model_copy(deep=True, update={"id": s.new_id("sc")})

        def change() -> None:
            i = self.index(op.scene_id)
            self.t.scenes = [*self.t.scenes[: i + 1], copy, *self.t.scenes[i + 1:]]

        self.restructure(change)
        self.changes.append(f"Duplicated {name}")

    def set_frame(self, op: s.SetFrame) -> None:
        for scene in self.targets(op.scene_id):
            if op.fit:
                scene.fit = op.fit
            update = {k: getattr(op, k) for k in ("focus_x", "focus_y") if getattr(op, k) is not None}
            if update:
                scene.motion = scene.motion.model_copy(update=update)
        self.changes.append(f"Reframed {self.name(op.scene_id)}")

    def place_text(self, op: s.PlaceText) -> None:
        for item in self.t.text:
            if item.id == op.text_id:
                for k in ("x", "y", "offset", "duration", "style"):
                    if getattr(op, k) is not None:
                        setattr(item, k, getattr(op, k))
                self.changes.append(f"Adjusted \u201c{item.text}\u201d")
                return
        raise EditError("That text isn't in the project any more.")

    def remove_cutaway(self, op: s.RemoveCutaway) -> None:
        kept = [c for c in self.t.cutaways if c.id != op.cutaway_id]
        if len(kept) == len(self.t.cutaways):
            raise EditError("That overlay isn't in the project any more.")
        self.t.cutaways = kept
        self.changes.append("Removed an overlay")

    def add_audio(self, op: s.AddAudio) -> None:
        m = self.material(op.asset_id, "audio", "video")
        if not m.info.has_audio:
            raise EditError(f"{m.filename} has no sound in it.")
        kept = [a for a in self.t.audio if not (op.role == "voiceover" and a.role == "voiceover")]
        self.t.audio = [*kept, AudioItem(role=op.role, asset_id=m.id, start=op.start, gain_db=0 if op.role == "voiceover" else -8)]
        self.changes.append(f"Added {m.filename} as {'a voiceover' if op.role == 'voiceover' else 'a sound effect'}")

    def keep_clips(self, op: s.KeepClips) -> None:
        m = self.material(op.asset_id, "video")
        scenes = []
        for i, (start, end) in enumerate(op.spans, 1):
            start, end = max(0.0, start), min(m.info.duration, end)
            if end - start < 0.5:
                raise EditError("Each clip needs to be at least half a second long.")
            scenes.append(self._new_scene(m, start, end - start, f"Clip {i}"))
        self.t.output = "video"
        if self.t.aspect == "original":
            self.t.aspect = "9:16"
        self.t.scenes = scenes
        self.t.text = []
        self.t.cutaways = []
        self.t.audio = [a.model_copy(update={"start": 0}) for a in self.t.audio if a.role in {"music", "ambience"}]
        self.changes.append(f"Cut {len(scenes)} {'clip' if len(scenes) == 1 else 'clips'} from {m.filename}")

    def regenerate(self, op: s.Regenerate) -> None:
        scene = self.targets(op.scene_id)[0]
        m = self.materials.get(scene.asset_id or "")
        again = op.instruction.strip().lower() in {"again", "try again", "regenerate"}
        old = scene.generation
        seed = ((old.seed if old else 0) + 7919) % 2_147_483_647
        if m and not again:
            if not m.generated and not m.consent:
                self.notes.append("Confirm you have permission from anyone shown in this file before it is changed by AI.")
            task = "image_edit" if m.info.kind == "image" else "video_edit"
            prompt = f"{op.instruction.strip().rstrip('.')}. Keep everything else the same."
            refs = [m.id]
        elif old:
            task, refs = old.task, old.reference_asset_ids
            prompt = old.prompt if again else f"{old.prompt} {op.instruction.strip()}"
        else:
            still = self.t.output != "video"
            task, refs = ("text_to_image" if still else "text_to_video"), []
            prompt = shot_prompt(scene.shot, scene.look or self.t.look) + f" {op.instruction} {NATURAL}"
        scene.generation = s.GenerationSpec(task=task, prompt=prompt[:4000], reference_asset_ids=refs, seed=seed)
        self.changes.append(f"Set {self.name(op.scene_id)} to be remade: {op.instruction.strip()}")


def apply_patch(
    timeline: Timeline,
    patch: EditPatch,
    materials: dict[str, Material],
    beats: Callable[[Path], list[float]] = media.beats,
) -> Outcome:
    editor = _Editor(timeline, materials, beats)
    for op in patch.ops:
        getattr(editor, op.op)(op)
    # Round-trip through validation: nothing invalid is ever stored.
    return Outcome(Timeline.model_validate(editor.t.model_dump()), editor.changes, editor.notes)
