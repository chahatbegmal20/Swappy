"""Reads an edit request in plain language and returns structured operations.

Rules handle the common requests exactly and for free. The language model is asked
only when some part of the message isn't understood.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, TypeAdapter, ValidationError

from apps.api.studio.patches import Material
from apps.api.studio.planner import aspect_in, look_in, quoted, seconds_in
from apps.api.studio.render import lay_out
from apps.api.studio.schemas import ALL, EditOp, Timeline

ORDINALS = {
    "first": 0, "opening": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "fifth": 4,
    "5th": 4, "sixth": 5, "seventh": 6, "eighth": 7, "last": -1, "final": -1, "closing": -1,
}
_op = TypeAdapter(EditOp)


@dataclass
class Reading:
    ops: list[Any] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)


def scene_in(text: str, timeline: Timeline) -> Optional[str]:
    """The scene a phrase refers to, by number, order or timestamp."""
    count = len(timeline.scenes)
    index: Optional[int] = None
    m = re.search(r"\b(?:scene|shot|clip|slide)\s*#?(\d+)\b", text)
    if m:
        index = int(m.group(1)) - 1
    else:
        m = re.search(rf"\b({'|'.join(ORDINALS)})\s+(?:scene|shot|clip|slide|part)\b", text)
        if m:
            index = ORDINALS[m.group(1)]
            index = count - 1 if index < 0 else index
    if index is None:
        m = re.search(r"\bat\s+(?:(\d+):(\d{2})|(\d+(?:\.\d+)?)\s*(?:s|secs?|seconds?)\b)", text)
        if m:
            at = int(m.group(1)) * 60 + int(m.group(2)) if m.group(1) else float(m.group(3))
            for i, p in enumerate(lay_out(timeline)):
                if p.start / timeline.fps <= at:
                    index = i
    if index is None:
        return None
    return timeline.scenes[index].id if 0 <= index < count else ""


def _clauses(text: str) -> list[str]:
    held: list[str] = []

    def hold(m: re.Match) -> str:
        held.append(m.group(0))
        return f"\x00{len(held) - 1}\x00"

    safe = re.sub(r"[\"\u201c][^\"\u201d]*[\"\u201d]", hold, text)
    parts = re.split(r"[,;\n]|(?<!\d)\.|\.(?!\d)|\b(?:and then|then|and also|but|also)\b|\band\b(?=\s+(?:make|add|remove|change|cut|turn|set|use|put|keep|preserve|replace|swap|speed|slow|trim|delete|give|apply|mute|zoom|crop|stabili[sz]e))", safe, flags=re.I)
    return [re.sub(r"\x00(\d+)\x00", lambda m: held[int(m.group(1))], p).strip() for p in parts if p.strip()]


_KEEP = re.compile(r"\b(preserve|keep|leave|don'?t (?:change|touch)|without changing)\b.*\b(everything|rest|other|same|else|as (?:it )?is)\b|^(please|thanks?( you)?|ok(ay)?|only)$", re.I)
_SCOPE = re.compile(r"^(?:please\s+)?(?:only\s+)?(?:change|edit|update|adjust|fix|touch|in|for|on)\s+(?:only\s+|just\s+)?(?:the\s+)?[\w\s#]*\b(?:scene|shot|clip|slide)\b[\s\d#]*(?:only)?$", re.I)
_MORE = 0.3


def _amount(text: str) -> float:
    if re.search(r"\b(slightly|a (?:little|bit|touch)|subtl[ey]|tad)\b", text):
        return 0.5
    if re.search(r"\b(much|a lot|way|very|really|far)\b", text):
        return 1.7
    return 1.0


_GRADES: list[tuple[str, str, float]] = [
    (r"\bwarm(?:er|th)?\b|golden", "warmth", 1), (r"\b(?:cooler|colder|cool tone|bluer)\b", "warmth", -1),
    (r"\b(?:brighter|brighten|lighter)\b|more light\b", "exposure", 1), (r"\b(?:darker|darken|dimmer|moodier)\b", "exposure", -1),
    (r"(?:less|lower|reduce|soften|softer)(?: the)? contrast", "contrast", -1), (r"contrast|punchier", "contrast", 1),
    (r"less (?:saturat\w+|colou?r\w*)|desaturat\w+|muted colou?rs?|(?:lower|reduce)(?: the)? saturation|too (?:colou?rful|saturated)", "saturation", -1),
    (r"more (?:saturat\w+|colou?r\w*)|\b(?:vivid|vibrant)\b", "saturation", 1),
    (r"(?:less|no|remove(?: the)?) grain", "grain", -1), (r"\bgrain(?:y|ier)?\b", "grain", 1),
    (r"vignette", "vignette", 1), (r"\bsharp(?:er|en)\b", "sharpen", 1),
    (r"(?:lift|open up|brighten)(?: the)? shadows", "shadows", 1), (r"(?:deeper|crush|darker)(?: the)? shadows", "shadows", -1),
    (r"(?:lower|recover|reduce|softer)(?: the)? highlights|blown out", "highlights", -1),
]

_GENERATIVE = re.compile(
    r"\b(wear\w*|jacket|shirt|dress|outfit|hair|background|sky|weather|snow|sunset|beard|car|remove the (?:person|people|man|woman|sign|logo|object)|"
    r"replace the (?!music|song|audio|text|caption|soundtrack)|swap the (?!music|song)|add an? (?!caption|title|text|transition|music|whoosh|hook|sound|vignette|fade)\w+)", re.I,
)
_SOUNDS = [
    (r"whoosh|swoosh", "whoosh"), (r"\bimpact|\bboom\b", "impact"), (r"\briser\b", "riser"), (r"\brain\b", "rain"),
    (r"caf[eé]|coffee shop", "cafe"), (r"(?:city|street|traffic) (?:sound|noise|ambien\w+)", "city_night"), (r"room tone", "room_tone"),
]


def read_rules(text: str, timeline: Timeline, files: dict[str, Material]) -> Reading:
    reading = Reading()
    scope = ALL
    music_files = [f for f in files.values() if f.role == "music"]

    def add(**op: Any) -> None:
        reading.ops.append(_op.validate_python(op))

    for clause in _clauses(text):
        low = clause.lower()
        named = scene_in(low, timeline)
        if named == "":
            reading.missed.append(f"{clause} (there are only {len(timeline.scenes)} scenes)")
            continue
        if named:
            scope = named
        if _KEEP.search(low):
            continue
        if named and _SCOPE.match(low):
            continue
        target = scope
        count = len(reading.ops)
        said = quoted(clause)
        music = re.search(r"\b(music|song|soundtrack|backing track)\b", low)
        off = re.search(r"\b(remove|delete|no|without|drop|get rid of|turn off|take out|lose)\b", low)

        percent = re.search(r"(\d{1,3})\s*(?:%|percent|per cent)", low)
        if percent and re.search(r"audio|sound|volume|music|song|voice|soundtrack", low):
            level = min(1.5, int(percent.group(1)) / 100)
            add(op="set_levels", **({"music": level} if music else {"original": level}))
        elif re.search(r"\b(remove|delete|drop|cut|take out)\b", low) and named and not re.search(r"music|text|caption|pause|sound|second[s]?$|\bto\b", low):
            add(op="remove_scene", scene_id=target)
            scope = ALL
        elif re.search(r"\b(pauses?|silences?|dead air|gaps|ums?)\b", low):
            add(op="remove_pauses", scene_id=target)
        elif re.search(r"caption|subtitle", low):
            style = "bold" if "bold" in low else "clean" if re.search(r"clean|simple|minimal", low) else "highlight"
            add(op="set_captions", enabled=not off, style=style)
        elif music:
            if off:
                add(op="remove_audio", role="music")
            elif re.search(r"\b(quieter|lower|softer|turn down|down|less)\b", low):
                add(op="set_audio_gain", role="music", delta_db=-5 * _amount(low))
            elif re.search(r"\b(louder|raise|turn up|up)\b", low) and not re.search(r"upbeat", low):
                add(op="set_audio_gain", role="music", delta_db=4 * _amount(low))
            elif re.search(r"\b(beat|sync|match)\b", low):
                add(op="sync_to_beat")
            elif music_files and not re.search(r"calm|cinematic|upbeat", low):
                add(op="set_music", asset_id=music_files[-1].id)
            else:
                mood = "bed_upbeat" if re.search(r"upbeat|energetic|fun|fast|happy", low) else "bed_calm" if re.search(r"calm|soft|gentle|relax", low) else "bed_cinematic"
                add(op="set_music", synth=mood)
        elif re.search(r"\b(on|to) the beat\b|beat[- ]?sync", low):
            add(op="sync_to_beat")
        elif off and re.search(r"sound effects?|sfx|whoosh", low):
            add(op="remove_audio", role="sfx")
        elif off and re.search(r"ambien\w+|background (?:sound|noise)", low):
            if any(a.role == "ambience" for a in timeline.audio):
                add(op="remove_audio", role="ambience")
            else:
                add(op="set_scene_audio", scene_id=target, enhance_voice=True)
        elif re.search(r"\bmute\b|(?:remove|no) (?:the )?(?:original )?(?:sound|audio)\b", low):
            add(op="set_scene_audio", scene_id=target, mute=True)
        elif re.search(r"voice|noise|clean(?:er)? (?:up )?(?:the )?(?:audio|sound)", low):
            add(op="set_scene_audio", scene_id=target, enhance_voice=True)
        elif (sound := next((s for p, s in _SOUNDS if re.search(p, low)), None)) and re.search(r"add|put|sound|noise|ambien", low):
            at = seconds_in(low) or 0
            add(op="add_sound", sound=sound, start=at)
        elif off and re.search(r"\b(text|titles?|words)\b", low):
            add(op="remove_text")
        elif said and re.search(r"\b(hook|title|text|say|says|caption|cta|call to action|headline|words?)\b", low):
            style = "hook" if re.search(r"hook|headline", low) else "cta" if re.search(r"cta|call to action", low) else "title"
            home = target if target != ALL else timeline.scenes[-1 if style == "cta" else 0].id
            add(op="add_text", scene_id=home, text=said, style=style)
        elif re.search(r"transition|dissolve|cross ?fade|fade (?:to|between)|hard cuts|straight cuts", low):
            kind = (
                "cut" if off or re.search(r"(?:hard|straight|simple) cuts", low) else "fade_black" if "black" in low else "fade_white" if "white" in low
                else "slide_left" if "slide" in low else "wipe" if "wipe" in low else "zoom" if "zoom" in low else "dissolve"
            )
            add(op="set_transition", scene_id=target, type=kind)
        elif re.search(r"stabili[sz]e|less shaky|steadier|shak(?:y|e|ing)", low) and "add" not in low:
            add(op="set_stabilise", scene_id=target)
        elif re.search(r"green ?screen|blue ?screen|chroma", low):
            behind = next((f.id for f in reversed(list(files.values())) if f.info.kind == "image" and f.role != "reference"), None)
            add(op="set_chroma_key", scene_id=target, enabled=not off, color="#0047BB" if "blue" in low else "#00FF00", background_asset_id=behind)
        elif re.search(r"hand ?held|zoom|push in|pull (?:out|back)|\bpan\b|\btilt\b|dolly|static|lock(?:ed)?[ -]off", low):
            preset = (
                "handheld" if re.search(r"hand ?held", low) else "static" if off or re.search(r"static|lock", low)
                else "pull_out" if re.search(r"zoom out|pull|dolly out", low) else "pan_left" if re.search(r"pan left", low)
                else "pan_right" if "pan" in low else "tilt_up" if "tilt" in low else "push_in"
            )
            add(op="set_motion", scene_id=target, preset=preset, strength=min(1, 0.4 * _amount(low)))
        elif re.search(r"slow ?mo(?:tion)?|slow(?:er)? (?:it |this )?down|half speed", low):
            add(op="set_speed", scene_id=target, speed=0.5)
        elif m := re.search(r"speed(?: it| this)? up|faster|(\d(?:\.\d+)?)\s*x speed", low):
            add(op="set_speed", scene_id=target, speed=min(4, max(0.25, float(m.group(1) or 1.5))))
        elif (length := seconds_in(low)) and re.search(r"\b(cut|make|trim|shorten|down|under|length|extend|longer|shorter|version|to|into)\b", low) and not re.search(r"\bat\b", low):
            if named:
                add(op="trim_scene", scene_id=target, duration=max(0.2, length))
            else:
                add(op="fit_duration", seconds=length)
            if (shape := aspect_in(low)) and shape != timeline.aspect:
                add(op="set_aspect", aspect=shape)
        elif look := look_in(low):
            add(op="set_look", scene_id=target, look=look)
        elif re.search(r"(?:remove|no|reset)(?: the)? (?:look|filter|grade)", low):
            add(op="set_look", scene_id=target, look="none")
        elif shape := aspect_in(low):
            add(op="set_aspect", aspect=shape)
        elif re.search(r"\b(regenerate|try again|redo|remake|another take)\b", low):
            if target != ALL:
                add(op="regenerate", scene_id=target, instruction="again")
        elif _GENERATIVE.search(low) and not re.search(r"\b(lighting|light|colou?rs?|tone)\b", low):
            for scene in timeline.scenes if target == ALL else [timeline.scene(target)]:
                add(op="regenerate", scene_id=scene.id, instruction=clause)
        else:
            found = False
            for pattern, name, sign in _GRADES:
                if re.search(pattern, low):
                    add(op="set_grade", scene_id=target, field=name, delta=round(sign * _MORE * _amount(low), 3))
                    found = True
                    break
            if not found and re.search(r"authentic|less (?:ai|fake|artificial|polished)|more (?:natural|real|realistic)", low):
                add(op="set_grade", scene_id=target, field="saturation", delta=-0.15)
                add(op="set_grade", scene_id=target, field="grain", delta=0.15)
                add(op="set_motion", scene_id=target, preset="handheld", strength=0.3)
        if len(reading.ops) == count:
            reading.missed.append(clause)
    return reading


# -- language model ---------------------------------------------------------


class ModelOp(BaseModel):
    op: Literal[
        "set_grade", "set_look", "remove_scene", "move_scene", "trim_scene", "fit_duration", "set_aspect", "set_transition",
        "set_motion", "set_speed", "set_stabilise", "mute_scene", "enhance_voice", "remove_audio", "set_music", "add_sound",
        "audio_gain", "add_text", "remove_text", "set_captions", "remove_pauses", "add_cutaway", "sync_to_beat", "regenerate",
    ]
    scene_number: int
    option: str
    number: float
    seconds: float
    text: str
    asset_number: int


class ModelReading(BaseModel):
    ops: list[ModelOp]
    not_possible: str


SYSTEM = """You are the editor in Swappy Studio. Turn the user's request into the smallest set of operations that does it.
Change only what is asked. If the request limits itself to one scene, use only that scene_number.
scene_number is 1-based; 0 means the whole piece. Unused fields: 0 or "".

op: how to fill it
- set_grade: option = exposure|contrast|saturation|warmth|tint|highlights|shadows|grain|vignette|sharpen, number = change from -1 to 1 (0.3 is clearly visible)
- set_look: option = one of `looks`
- remove_scene; move_scene: number = new 1-based position; trim_scene: seconds = new length
- fit_duration: seconds = total length; set_aspect: option = 9:16|16:9|1:1|4:5
- set_transition: option = cut|dissolve|fade_black|fade_white|slide_left|slide_up|wipe|zoom (scene_number = the scene it follows)
- set_motion: option = static|push_in|pull_out|pan_left|pan_right|tilt_up|handheld|punch_in, number = strength 0 to 1
- set_speed: number = 0.25 to 4; set_stabilise; mute_scene; enhance_voice
- remove_audio: option = music|sfx|ambience|voiceover; audio_gain: option = same, number = dB
- set_music: asset_number of a music file, or option = bed_calm|bed_cinematic|bed_upbeat
- add_sound: option = whoosh|impact|riser|city_night|rain|cafe|room_tone, seconds = start time
- add_text: option = hook|title|lower_third|cta|label, text = the words; remove_text
- set_captions: option = clean|bold|highlight|off; remove_pauses; sync_to_beat
- add_cutaway: asset_number, seconds = start time, number = length
- regenerate: text = what should look different. This costs money. Use it only when pixels must be invented, such as new
  clothing, a new background or a different action. Never for colour, crop, length, text, captions or sound.
Put anything you can't do with these operations in not_possible, in one short plain sentence. Otherwise leave it empty."""


def convert(reading: ModelReading, timeline: Timeline, files: list[Material]) -> Reading:
    """Model output to validated operations. Anything out of range is dropped, not guessed at."""
    out = Reading(missed=[reading.not_possible] if reading.not_possible.strip() else [])
    for m in reading.ops[:20]:
        if m.scene_number < 0 or m.scene_number > len(timeline.scenes):
            out.missed.append(f"Scene {m.scene_number} doesn't exist")
            continue
        scene = ALL if m.scene_number == 0 else timeline.scenes[m.scene_number - 1].id
        one = scene if scene != ALL else timeline.scenes[-1 if m.option == "cta" else 0].id
        asset = files[m.asset_number - 1].id if 0 < m.asset_number <= len(files) else None
        build: dict[str, Callable[[], dict[str, Any]]] = {
            "set_grade": lambda: {"op": "set_grade", "scene_id": scene, "field": m.option, "delta": m.number},
            "set_look": lambda: {"op": "set_look", "scene_id": scene, "look": m.option},
            "remove_scene": lambda: {"op": "remove_scene", "scene_id": scene},
            "move_scene": lambda: {"op": "move_scene", "scene_id": scene, "to_index": max(0, int(m.number) - 1)},
            "trim_scene": lambda: {"op": "trim_scene", "scene_id": scene, "duration": m.seconds},
            "fit_duration": lambda: {"op": "fit_duration", "seconds": m.seconds},
            "set_aspect": lambda: {"op": "set_aspect", "aspect": m.option},
            "set_transition": lambda: {"op": "set_transition", "scene_id": scene, "type": m.option},
            "set_motion": lambda: {"op": "set_motion", "scene_id": scene, "preset": m.option, "strength": min(1, max(0, m.number or 0.4))},
            "set_speed": lambda: {"op": "set_speed", "scene_id": scene, "speed": m.number},
            "set_stabilise": lambda: {"op": "set_stabilise", "scene_id": scene},
            "mute_scene": lambda: {"op": "set_scene_audio", "scene_id": scene, "mute": True},
            "enhance_voice": lambda: {"op": "set_scene_audio", "scene_id": scene, "enhance_voice": True},
            "remove_audio": lambda: {"op": "remove_audio", "role": m.option},
            "audio_gain": lambda: {"op": "set_audio_gain", "role": m.option, "delta_db": m.number},
            "set_music": lambda: {"op": "set_music", "asset_id": asset} if asset else {"op": "set_music", "synth": m.option},
            "add_sound": lambda: {"op": "add_sound", "sound": m.option, "start": max(0, m.seconds)},
            "add_text": lambda: {"op": "add_text", "scene_id": one, "text": m.text, "style": m.option},
            "remove_text": lambda: {"op": "remove_text"},
            "set_captions": lambda: {"op": "set_captions", "enabled": m.option != "off", "style": "highlight" if m.option == "off" else m.option},
            "remove_pauses": lambda: {"op": "remove_pauses", "scene_id": scene},
            "add_cutaway": lambda: {"op": "add_cutaway", "asset_id": asset or "", "start": max(0, m.seconds), "duration": m.number or 2},
            "sync_to_beat": lambda: {"op": "sync_to_beat"},
            "regenerate": lambda: {"op": "regenerate", "scene_id": one, "instruction": m.text},
        }
        try:
            out.ops.append(_op.validate_python(build[m.op]()))
        except ValidationError:
            out.missed.append(m.op.replace("_", " "))
    return out
