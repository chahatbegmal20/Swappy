"""Turns a request and its media into a brief and a first timeline.

The language model, when available, writes the creative draft. Rules write a plainer
one otherwise. Both produce the same `Draft`, and the same code builds the timeline.
"""
from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from apps.api.studio import patches
from apps.api.studio.looks import LOOKS
from apps.api.studio.patches import Material
from apps.api.studio.prompts import shot_prompt
from apps.api.studio.schemas import (
    AudioItem, Brief, Captions, Cutaway, EditPatch, FitDuration, GenerationSpec, LookId, Motion, MotionPreset,
    RemovePauses, Scene, SceneAudio, ShotSpec, ShotType, TextItem, Timeline, Transition, TransitionType,
)

NUMBERS = {"five": 5, "six": 6, "eight": 8, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty-five": 45, "sixty": 60, "ninety": 90}


class DraftScene(BaseModel):
    title: str
    asset_number: int = Field(0, description="1-based uploaded file, or 0 to generate the shot")
    description: str
    shot_type: ShotType
    motion: MotionPreset
    lens_mm: int
    lighting: str
    sound: str
    seconds: float
    on_screen_text: str
    transition: TransitionType


class Draft(BaseModel):
    title: str
    audience: str
    concept: str
    hook: str
    call_to_action: str
    look: LookId
    music: Literal["none", "bed_calm", "bed_cinematic", "bed_upbeat"]
    ambience: Literal["none", "city_night", "rain", "cafe", "room_tone"]
    scenes: list[DraftScene]


SYSTEM = """You are the creative director of Swappy Studio. Turn the request into a shootable plan.
Work like a professional: one clear idea, a first shot that earns attention within two seconds, a reason for every
cut, variety in shot size, and an ending that lands. Describe what the camera sees, in concrete physical detail:
place, people, wardrobe, action, light source, weather, texture. Keep people and places consistent between scenes by
repeating their description in full. Avoid stock phrases, plastic beauty lighting and impossible camera moves.

Rules:
- `scenes` lengths must add up to target_seconds. Most shots run 1.5 to 5 seconds. Generated shots need at least 3.
- Use uploaded files by `asset_number` when `files` is not empty. If can_generate is false, use only those files.
  If can_generate is true you may use 0 for a shot that the files don't cover, but never to show the user's product:
  a product must come from its own file so it stays accurate.
- `on_screen_text` is optional: use an empty string unless it helps. At most six words.
- `hook` is on-screen text for the opening, at most seven words, or empty. `call_to_action` likewise for the end.
- Only state facts given in the request. Use Australian English.
- If `reference_rhythm` is given, match its pace. Never describe or copy the reference's content.
- `look` is the camera feel the request asks for, or "none"."""


# -- reading the request ----------------------------------------------------


def seconds_in(text: str) -> Optional[float]:
    lowered = text.lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*-?\s*(seconds?|secs?|s|minutes?|mins?)\b", lowered)
    if m:
        value = float(m.group(1)) * (60 if m.group(2).startswith("m") else 1)
    else:
        m = re.search(rf"\b({'|'.join(NUMBERS)})[ -]?(second|minute)", lowered)
        if not m:
            return None
        value = NUMBERS[m.group(1)] * (60 if m.group(2) == "minute" else 1)
    return min(600.0, max(1.0, value))


def aspect_in(text: str) -> Optional[str]:
    lowered = text.lower()
    m = re.search(r"\b(9:16|16:9|1:1|4:5)\b", lowered)
    if m:
        return m.group(1)
    if re.search(r"\b(reels?|tiktok|shorts?|story|stories|vertical|portrait video)\b", lowered):
        return "9:16"
    if re.search(r"\b(youtube|landscape|widescreen|horizontal)\b", lowered):
        return "16:9"
    if re.search(r"\bsquare\b", lowered):
        return "1:1"
    if re.search(r"\b(feed post|carousel)\b", lowered):
        return "4:5"
    return None


_LOOK_WORDS: list[tuple[str, str]] = [
    (r"350d", "canon_350d"), (r"\br5\b|canon", "canon_r5"), (r"a7s", "sony_a7s3"), (r"fx3|sony", "sony_fx3"),
    (r"alexa|\barri\b", "arri_alexa"), (r"\bred (?:camera|komodo|look|raptor)", "red"), (r"fuji", "fujifilm"),
    (r"vintage|35 ?mm film|film grain|analog(?:ue)?|super ?8|retro", "vintage_film"), (r"iphone|phone (?:look|camera)", "iphone"),
    (r"gopro|action cam", "gopro"), (r"\bdrone\b", "drone"),
]


def look_in(text: str) -> Optional[str]:
    return next((look for pattern, look in _LOOK_WORDS if re.search(pattern, text, re.I)), None)


def intent_of(text: str, files: list[Material]) -> str:
    lowered = text.lower()
    moving = re.search(r"\b(video|reels?|ads?|advert\w*|commercial|film|clip|tiktok|shorts?|movie|trailer|footage)\b", lowered)
    talking = any(f.info.kind == "video" and f.info.has_audio and f.role == "footage" for f in files)
    if re.search(r"\b(carousel|slides)\b", lowered):
        return "carousel"
    if re.search(r"talking|podcast|interview|pauses|silences|captions?", lowered) and talking:
        return "talking_head"
    if re.search(r"\b(photos?|photographs?|picture|image|portrait|headshot|thumbnail|poster)\b", lowered) and not moving:
        return "photo"
    if re.search(r"\b(ugc|testimonial|creator[- ]style)\b", lowered):
        return "ugc"
    if re.search(r"\b(ads?|advert\w*|commercial|product|promo\w*)\b", lowered) or any(f.role == "product" for f in files):
        return "product_ad"
    if talking and len([f for f in files if f.info.kind == "video"]) == 1:
        return "talking_head"
    if not any(f.role in {"footage", "product"} for f in files):
        return "cinematic"
    return "montage"


def quoted(text: str) -> str:
    m = re.search(r"[\"\u201c]([^\"\u201d]{2,60})[\"\u201d]", text)
    return m.group(1).strip() if m else ""


def _subject(text: str) -> str:
    """The request without the instructions about format, for use inside a shot description."""
    cut = re.sub(r"[\"\u201c][^\"\u201d]*[\"\u201d]", "", text)
    cut = re.sub(r"^\s*(please\s+)?(can you\s+)?(create|make|generate|produce|shoot|give me|turn|design)\s+(me\s+)?(an?|the|these|this|my)?\s*", "", cut, flags=re.I)
    cut = re.sub(r"\b\d+(\.\d+)?\s*-?\s*(seconds?|secs?|s|minutes?|mins?)\b", "", cut, flags=re.I)
    cut = re.sub(r"\b(cinematic|vertical|horizontal|square|instagram|tiktok|youtube|reels?|shorts?|video|photo|photograph|picture|image)\b( of| about| showing)?", "", cut, flags=re.I)
    cut = re.sub(r"\b(9:16|16:9|1:1|4:5)\b", "", cut)
    return re.sub(r"\s+", " ", cut).strip(" ,.;:-")[:600] or "the scene described"


def rhythm(reference: Material | None) -> list[float]:
    """Shot lengths of a reference video. Its pace is used; its pictures are not."""
    if not reference or reference.info.kind != "video":
        return []
    marks = [0.0, *reference.info.cuts, reference.info.duration]
    return [round(b - a, 2) for a, b in zip(marks, marks[1:]) if b - a >= 0.3][:12]


# -- drafts from rules ------------------------------------------------------


def _scale(lengths: list[float], total: float, minimum: float) -> list[float]:
    factor = total / sum(lengths)
    return [round(max(minimum, x * factor), 2) for x in lengths]


def rule_draft(prompt: str, intent: str, files: list[Material], seconds: float, pace: list[float]) -> Draft:
    subject = _subject(prompt)
    lowered = prompt.lower()
    night = bool(re.search(r"night|dark|neon|evening", lowered))
    light = "practical street lights and shop signs, wet reflections, deep shadows" if night else (
        "soft window light from one side" if re.search(r"caf|coffee|indoor|kitchen|home|office", lowered) else "low sun from one side"
    )
    ambience = "rain" if "rain" in lowered else "cafe" if re.search(r"caf|coffee|restaurant|bar\b", lowered) else (
        "city_night" if re.search(r"city|street|melbourne|sydney|urban|night", lowered) else "none"
    )
    visuals = [i for i, f in enumerate(files, 1) if f.role in {"footage", "product", "character", "generated"} and f.info.kind != "audio"]
    scenes: list[DraftScene] = []

    def add(title: str, shot: str, motion: str, lens: int, length: float, detail: str = "", number: int = 0, transition: str = "cut") -> None:
        scenes.append(DraftScene(
            title=title, asset_number=number, description=f"{subject}. {detail}".strip(), shot_type=shot, motion=motion, lens_mm=lens,
            lighting=light, sound="", seconds=length, on_screen_text="", transition=transition,
        ))

    if intent in {"photo", "carousel"}:
        for i, number in enumerate(visuals if intent == "carousel" and visuals else visuals[:1] or [0]):
            add("Photo" if intent == "photo" else f"Slide {i + 1}", "medium", "static", 50, 3, number=number)
    elif visuals:
        beats = [("Opening", "close_up", "push_in"), ("Detail", "macro", "pan_right"), ("Full view", "medium", "pull_out"),
                 ("Texture", "extreme_close_up", "pan_left"), ("Closing", "medium", "push_in")]
        count = len(pace) if pace else max(3, min(12, max(len(visuals), round(seconds / 3))))
        lengths = _scale(pace or [1.0] * count, seconds, 0.6)
        for i in range(count):
            title, shot, motion = beats[-1] if i == count - 1 else beats[i % 4]
            soft = not pace and intent != "ugc" and i % 2 == 1 and i < count - 1
            add(title, shot, motion, 85, lengths[i], number=visuals[i % len(visuals)], transition="dissolve" if soft else "cut")
    else:
        count = len(pace) if pace else max(3, min(8, round(seconds / 4)))
        lengths = _scale(pace or [1.1, 1.0, 0.9, 0.9, 1.1, 1.0, 1.0, 1.0][:count], seconds, 3)
        plan = [
            ("Where we are", "establishing", "push_in", 24, "The place on its own before anyone arrives."),
            ("Moving through", "tracking", "handheld", 35, "A person seen from behind, walking at an easy pace."),
            ("Detail", "close_up", "static", 85, "Hands or an object that says something about the place."),
            ("Face", "medium", "handheld", 50, "The same person pauses and looks off camera, unposed."),
            ("Point of view", "pov", "handheld", 28, "What that person is looking at."),
            ("Texture", "macro", "pan_right", 100, "A small surface detail catching the light."),
            ("Across the way", "wide", "static", 35, "The same person small in the frame."),
            ("Leaving", "wide", "pull_out", 28, "The place carries on as the person walks out of frame."),
        ]
        chosen = plan[: count - 1] + [plan[-1]]
        for (title, shot, motion, lens, detail), length in zip(chosen, lengths):
            add(title, shot, motion, lens, length, detail, transition="cut")
        scenes[-1].transition = "cut"
        if len(scenes) > 2:
            scenes[-2].transition = "dissolve"
    music = "bed_upbeat" if re.search(r"upbeat|energetic|fun|fast", lowered) else "bed_calm" if re.search(r"calm|gentle|cosy|soft", lowered) else "bed_cinematic"
    still = intent in {"photo", "carousel"}
    return Draft(
        title=subject[:60].capitalize(), audience="", concept="", hook="" if still else quoted(prompt), call_to_action="",
        look=look_in(prompt) or ("canon_r5" if intent == "photo" and not visuals else "arri_alexa" if intent == "cinematic" else "none"),
        music="none" if still else music, ambience="none" if still or visuals else ambience, scenes=scenes,
    )


# -- building ---------------------------------------------------------------


def _fits(m: Material, aspect: str) -> bool:
    width, height = {"9:16": (9, 16), "16:9": (16, 9), "1:1": (1, 1), "4:5": (4, 5)}.get(aspect, (m.info.width, m.info.height))
    ratio = (m.info.width / max(1, m.info.height)) / (width / height)
    return 0.55 < ratio < 1.8


def build(draft: Draft, brief: Brief, files: list[Material], aspect: str, *, fresh: bool) -> Timeline:
    """`fresh` means the request itself asks for generated media even though files were uploaded."""
    still = brief.intent in {"photo", "carousel"}
    timeline = Timeline(output="image" if brief.intent == "photo" else "carousel" if brief.intent == "carousel" else "video", aspect=aspect, look=draft.look)
    scenes: list[Scene] = []
    texts: list[TextItem] = []
    seen: dict[str, float] = {}
    for i, d in enumerate(draft.scenes[:40]):
        m = files[d.asset_number - 1] if 0 < d.asset_number <= len(files) else None
        if m and (m.role in {"reference", "music", "sfx", "voiceover"} or m.info.kind == "audio"):
            m = None
        shot = ShotSpec(
            description=d.description[:1500], shot_type=d.shot_type, lens_mm=min(400, max(8, d.lens_mm)),
            lighting=d.lighting[:300], sound=d.sound[:300],
        )
        scene = Scene(
            title=d.title[:120] or f"Scene {i + 1}", shot=shot, duration=round(min(60, max(0.6, d.seconds)), 2),
            motion=Motion(preset="static" if still else d.motion, strength=0.35),
            transition_out=Transition(type=d.transition, duration=0.5),
        )
        if m:
            scene.asset_id = m.id
            scene.fit = "cover" if _fits(m, aspect) else "blur"
            if m.info.kind == "video":
                start = seen.get(m.id, 0.0)
                if start + scene.duration > m.info.duration:
                    start = 0.0
                scene.source_in = round(start, 3)
                scene.duration = round(min(scene.duration, m.info.duration), 3)
                seen[m.id] = start + scene.duration
                scene.motion = Motion()
        if not m or (fresh and m.info.kind == "image"):
            references = [m.id] if m else []
            task = ("image_edit" if m else "text_to_image") if still else ("image_to_video" if m else "text_to_video")
            # The picture moves by itself once it is generated, so no extra digital move.
            scene.motion = Motion() if not still else scene.motion
            if not still:
                scene.duration = max(3.0, scene.duration)
            keep = " Keep the product's shape, colour, label and proportions exactly as shown." if m else ""
            scene.generation = GenerationSpec(
                task=task, prompt=(shot_prompt(shot, draft.look) + keep)[:4000], reference_asset_ids=references, seed=1000 + i * 37,
            )
        scenes.append(scene)
        if d.on_screen_text.strip() and not (i == 0 and draft.hook):
            texts.append(TextItem(scene_id=scene.id, text=d.on_screen_text.strip()[:240], style="title" if still else "lower_third", duration=max(0.5, scene.duration)))
    if draft.hook.strip():
        texts.insert(0, TextItem(scene_id=scenes[0].id, text=draft.hook.strip()[:240], style="hook", duration=min(3.0, scenes[0].duration)))
    if draft.call_to_action.strip() and not still:
        last = scenes[-1]
        texts.append(TextItem(scene_id=last.id, text=draft.call_to_action.strip()[:240], style="cta", offset=min(0.4, last.duration / 4), duration=last.duration))
    timeline.scenes = scenes
    timeline.text = texts
    if not still:
        _add_sound(timeline, draft, files)
    return Timeline.model_validate(timeline.model_dump())


def _add_sound(timeline: Timeline, draft: Draft, files: list[Material]) -> None:
    track = next((f for f in files if f.role == "music"), None)
    items: list[AudioItem] = []
    if track:
        items.append(AudioItem(role="music", asset_id=track.id, gain_db=-8, fade_in=0.2, fade_out=1.5, duck=True, loop=True))
    elif draft.music != "none":
        items.append(AudioItem(role="music", synth=draft.music, gain_db=-12, fade_in=0.4, fade_out=1.5, duck=True, loop=True))
    voice = next((f for f in files if f.role == "voiceover"), None)
    if voice:
        items.append(AudioItem(role="voiceover", asset_id=voice.id))
    if draft.ambience != "none":
        items.append(AudioItem(role="ambience", synth=draft.ambience, gain_db=-16, fade_in=0.5, fade_out=1))
    timeline.audio = items


def talking_head(brief: Brief, files: list[Material], aspect: str, look: str, hook: str) -> tuple[Timeline, list[str]]:
    """Raw speech to a tight edit: pauses out, punch-ins, captions, B-roll with a soft whoosh."""
    main = max((f for f in files if f.info.kind == "video" and f.info.has_audio and f.role == "footage"), key=lambda f: f.info.duration)
    scene = Scene(
        title="Talking", asset_id=main.id, duration=round(main.info.duration, 3), fit="cover" if _fits(main, aspect) else "blur",
        audio=SceneAudio(enhance_voice=True), motion=Motion(focus_y=0.4), shot=ShotSpec(description="Person speaking to camera"),
    )
    timeline = Timeline(aspect=aspect, look=look, scenes=[scene], captions=Captions(enabled=bool(main.words), style="highlight"))
    known = {f.id: f for f in files}
    result = patches.apply_patch(timeline, EditPatch(ops=[RemovePauses(op="remove_pauses")]), known)
    timeline, notes = result.timeline, list(result.changes)
    asked = seconds_in(brief.prompt)
    if asked and asked < sum(x.duration for x in timeline.scenes):
        result = patches.apply_patch(timeline, EditPatch(ops=[FitDuration(op="fit_duration", seconds=asked)]), known)
        timeline, notes = result.timeline, notes + result.notes
    total = sum(x.duration for x in timeline.scenes)
    if hook:
        timeline.text = [TextItem(scene_id=timeline.scenes[0].id, text=hook, style="hook", duration=min(2.6, timeline.scenes[0].duration))]
    extra = [f for f in files if f.id != main.id and f.role in {"footage", "product", "generated"} and f.info.kind != "audio"][:6]
    sounds: list[AudioItem] = []
    for i, f in enumerate(extra):
        # Never over the first moments: viewers need to see who is speaking.
        at = round(max(2.8, total * (i + 1) / (len(extra) + 1)), 2)
        length = min(2.2, total - at - 0.3, f.info.duration or 2.2)
        if length < 0.8:
            continue
        timeline.cutaways = [*timeline.cutaways, Cutaway(asset_id=f.id, start=at, duration=length)]
        sounds.append(AudioItem(role="sfx", synth="whoosh", start=max(0, at - 0.3), gain_db=-16))
    track = next((f for f in files if f.role == "music"), None)
    if track:
        sounds.append(AudioItem(role="music", asset_id=track.id, gain_db=-18, fade_in=0.3, fade_out=1.5, duck=True, loop=True))
    elif re.search(r"\bmusic\b", brief.prompt, re.I) and not re.search(r"\b(no|without|remove)\b[^.]{0,20}\bmusic", brief.prompt, re.I):
        sounds.append(AudioItem(role="music", synth="bed_calm", gain_db=-20, fade_in=0.3, fade_out=1.5, duck=True, loop=True))
    timeline.audio = sounds
    if not main.words:
        notes.append("Captions are off because this clip hasn't been transcribed.")
    if not extra:
        notes.append("Upload a few extra clips or photos and I'll lay them over as B-roll.")
    return Timeline.model_validate(timeline.model_dump()), notes


def first_sentence(m: Material) -> str:
    said: list[str] = []
    for word in m.words[:14]:
        said.append(word.text)
        if word.text[-1:] in ".?!":
            break
    line = " ".join(said).rstrip(".")
    return line if 2 <= len(said) <= 8 else ""


def look_label(look: str) -> str:
    return LOOKS[look].label
