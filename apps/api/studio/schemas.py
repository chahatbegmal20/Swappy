"""Strict, versioned schemas for everything the Studio stores or executes.

Nothing reaches FFmpeg or a provider unless it has been validated here first.
"""
from __future__ import annotations

import uuid
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = 1
MAX_SCENES = 120
MAX_TIMELINE_SECONDS = 600.0


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


# "original" keeps a photo's own shape. It only applies to image output.
Aspect = Literal["9:16", "16:9", "1:1", "4:5", "original"]
OutputKind = Literal["video", "image", "carousel"]
Mode = Literal["economy", "professional", "cinematic"]
AssetRole = Literal["footage", "product", "character", "reference", "music", "voiceover", "sfx", "generated", "render"]
LookId = Literal[
    "none", "canon_350d", "canon_r5", "sony_a7s3", "sony_fx3", "arri_alexa", "red",
    "fujifilm", "vintage_film", "iphone", "gopro", "drone",
]
ShotType = Literal[
    "establishing", "wide", "medium", "close_up", "extreme_close_up", "macro",
    "over_the_shoulder", "pov", "tracking", "orbit", "aerial",
]
MotionPreset = Literal["static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "handheld", "punch_in"]
TransitionType = Literal["cut", "dissolve", "fade_black", "fade_white", "slide_left", "slide_up", "wipe", "zoom"]
TextStyle = Literal["hook", "title", "lower_third", "cta", "label"]
CaptionStyle = Literal["clean", "bold", "highlight"]
SynthSound = Literal[
    "whoosh", "impact", "riser", "city_night", "rain", "cafe", "room_tone",
    "bed_calm", "bed_cinematic", "bed_upbeat",
]

ASPECT_SIZE: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
}


class Grade(Strict):
    """Creative colour controls. Zero means unchanged for every field."""

    exposure: float = Field(0, ge=-2, le=2, description="Stops")
    contrast: float = Field(0, ge=-1, le=1)
    saturation: float = Field(0, ge=-1, le=1)
    warmth: float = Field(0, ge=-1, le=1)
    tint: float = Field(0, ge=-1, le=1, description="Negative is green, positive is magenta")
    highlights: float = Field(0, ge=-1, le=1)
    shadows: float = Field(0, ge=-1, le=1)
    grain: float = Field(0, ge=0, le=1)
    vignette: float = Field(0, ge=0, le=1)
    sharpen: float = Field(0, ge=0, le=1)


GRADE_FIELDS = tuple(Grade.model_fields)


class Motion(Strict):
    preset: MotionPreset = "static"
    strength: float = Field(0.5, ge=0, le=1)
    focus_x: float = Field(0.5, ge=0, le=1)
    focus_y: float = Field(0.5, ge=0, le=1)


class Transition(Strict):
    type: TransitionType = "cut"
    duration: float = Field(0.4, ge=0.1, le=2)


class ChromaKey(Strict):
    color: str = Field("#00FF00", pattern=r"^#[0-9A-Fa-f]{6}$")
    similarity: float = Field(0.16, ge=0.01, le=0.5)
    background_color: str = Field("#101014", pattern=r"^#[0-9A-Fa-f]{6}$")
    background_asset_id: Optional[str] = None


class SceneAudio(Strict):
    gain_db: float = Field(0, ge=-40, le=12)
    mute: bool = False
    enhance_voice: bool = False


class ShotSpec(Strict):
    """What the shot should look like. Used for planning and for generation prompts."""

    description: str = Field("", max_length=1500)
    shot_type: ShotType = "medium"
    lens_mm: int = Field(35, ge=8, le=400)
    lighting: str = Field("", max_length=300)
    sound: str = Field("", max_length=300)


class GenerationSpec(Strict):
    """A generative step this scene is waiting for, or was made by."""

    task: Literal["text_to_image", "image_edit", "text_to_video", "image_to_video", "video_edit"]
    prompt: str = Field(min_length=1, max_length=4000)
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=6)
    seed: int = Field(0, ge=0, le=2_147_483_647)
    status: Literal["needed", "done"] = "needed"


class Scene(Strict):
    id: str = Field(default_factory=lambda: new_id("sc"))
    title: str = Field("Scene", max_length=120)
    shot: ShotSpec = Field(default_factory=ShotSpec)
    asset_id: Optional[str] = None
    generation: Optional[GenerationSpec] = None
    source_in: float = Field(0, ge=0)
    duration: float = Field(3, ge=0.2, le=MAX_TIMELINE_SECONDS, description="Seconds on the timeline")
    speed: float = Field(1, ge=0.25, le=4)
    fit: Literal["cover", "blur"] = "cover"
    motion: Motion = Field(default_factory=Motion)
    look: Optional[LookId] = None
    grade: Grade = Field(default_factory=Grade)
    stabilise: bool = False
    chroma_key: Optional[ChromaKey] = None
    audio: SceneAudio = Field(default_factory=SceneAudio)
    transition_out: Transition = Field(default_factory=Transition)

    @property
    def source_duration(self) -> float:
        return self.duration * self.speed


class Cutaway(Strict):
    """B-roll laid over the main track. The main track's sound carries on."""

    id: str = Field(default_factory=lambda: new_id("br"))
    asset_id: str
    start: float = Field(ge=0)
    duration: float = Field(2, ge=0.3, le=30)
    source_in: float = Field(0, ge=0)
    motion: Motion = Field(default_factory=lambda: Motion(preset="push_in", strength=0.3))


class TextItem(Strict):
    """Text is anchored to a scene, so it moves or goes when the scene does."""

    id: str = Field(default_factory=lambda: new_id("tx"))
    scene_id: str
    text: str = Field(min_length=1, max_length=240)
    style: TextStyle = "title"
    offset: float = Field(0, ge=0)
    duration: float = Field(2.5, ge=0.2, le=60)
    # Where the text sits, as fractions of the frame. Unset uses the style's own place.
    x: Optional[float] = Field(None, ge=0.05, le=0.95)
    y: Optional[float] = Field(None, ge=0.05, le=0.95)


class AudioItem(Strict):
    id: str = Field(default_factory=lambda: new_id("au"))
    role: Literal["music", "sfx", "ambience", "voiceover"]
    asset_id: Optional[str] = None
    synth: Optional[SynthSound] = None
    start: float = Field(0, ge=0)
    duration: Optional[float] = Field(None, ge=0.05, le=MAX_TIMELINE_SECONDS)
    source_in: float = Field(0, ge=0)
    gain_db: float = Field(0, ge=-40, le=12)
    fade_in: float = Field(0, ge=0, le=10)
    fade_out: float = Field(0, ge=0, le=10)
    duck: bool = False
    loop: bool = False

    @model_validator(mode="after")
    def one_source(self):
        if bool(self.asset_id) == bool(self.synth):
            raise ValueError("An audio item needs exactly one of asset_id or synth")
        return self


class Captions(Strict):
    enabled: bool = False
    style: CaptionStyle = "highlight"


class Levels(Strict):
    """Independent output levels for the clips' own sound and the music. 1 is unchanged."""

    original: float = Field(1, ge=0, le=1.5)
    music: float = Field(1, ge=0, le=1.5)


class Timeline(Strict):
    # Edits change several fields in turn, so the whole timeline is validated once at the end.
    model_config = ConfigDict(extra="forbid", validate_assignment=False)

    schema_version: Literal[1] = SCHEMA_VERSION
    output: OutputKind = "video"
    aspect: Aspect = "9:16"
    fps: Literal[24, 25, 30, 50, 60] = 30
    look: LookId = "none"
    grade: Grade = Field(default_factory=Grade)
    scenes: list[Scene] = Field(default_factory=list, max_length=MAX_SCENES)
    cutaways: list[Cutaway] = Field(default_factory=list, max_length=60)
    text: list[TextItem] = Field(default_factory=list, max_length=120)
    audio: list[AudioItem] = Field(default_factory=list, max_length=120)
    captions: Captions = Field(default_factory=Captions)
    levels: Levels = Field(default_factory=Levels)

    @model_validator(mode="after")
    def references_exist(self):
        ids = [s.id for s in self.scenes]
        if len(ids) != len(set(ids)):
            raise ValueError("Scene ids must be unique")
        known = set(ids)
        for item in self.text:
            if item.scene_id not in known:
                raise ValueError(f"Text {item.id} points at a scene that does not exist")
        if sum(s.duration for s in self.scenes) > MAX_TIMELINE_SECONDS:
            raise ValueError(f"A timeline can be at most {int(MAX_TIMELINE_SECONDS)} seconds")
        return self

    @property
    def size(self) -> tuple[int, int]:
        return ASPECT_SIZE.get(self.aspect, (1080, 1080))

    def scene(self, scene_id: str) -> Scene:
        for scene in self.scenes:
            if scene.id == scene_id:
                return scene
        raise KeyError(scene_id)

    def asset_ids(self) -> set[str]:
        ids = {s.asset_id for s in self.scenes} | {c.asset_id for c in self.cutaways}
        ids |= {a.asset_id for a in self.audio}
        for scene in self.scenes:
            if scene.chroma_key:
                ids.add(scene.chroma_key.background_asset_id)
            if scene.generation:
                ids |= set(scene.generation.reference_asset_ids)
        return {i for i in ids if i}


class Brief(Strict):
    """What the user asked for, in structured form."""

    prompt: str = Field(max_length=4000)
    intent: Literal["cinematic", "product_ad", "talking_head", "photo", "carousel", "ugc", "montage"] = "montage"
    title: str = Field("Untitled", max_length=120)
    audience: str = Field("", max_length=300)
    concept: str = Field("", max_length=800)
    hook: str = Field("", max_length=160)
    platform: Literal["instagram", "tiktok", "youtube", "general"] = "general"
    target_seconds: float = Field(15, ge=1, le=MAX_TIMELINE_SECONDS)
    planned_by: Literal["rules", "language_model"] = "rules"
    notes: list[str] = Field(default_factory=list, max_length=20)


Platform = Literal["", "instagram_reels", "youtube_shorts", "youtube", "tiktok", "facebook", "linkedin"]


class Metadata(Strict):
    """Publishing and audience context entered by the owner."""

    title: str = Field("", max_length=160)
    description: str = Field("", max_length=2200)
    hashtags: list[str] = Field(default_factory=list, max_length=30)
    category: str = Field("", max_length=80)
    platform: Platform = ""
    audience: str = Field("", max_length=300)
    region: str = Field("", max_length=80)
    language: str = Field("", max_length=40)
    objective: str = Field("", max_length=300)
    niche: str = Field("", max_length=120)
    brand: str = Field("", max_length=800)
    draft_generation: bool = False

    @model_validator(mode="after")
    def tidy(self):
        tags = [t.strip().lstrip("#")[:60] for t in self.hashtags if t.strip().lstrip("#")]
        object.__setattr__(self, "hashtags", tags)
        return self


# --- Edit operations -------------------------------------------------------
# A conversational request becomes a list of these. Each touches only what it names.

ALL = "all"


class SetGrade(Strict):
    op: Literal["set_grade"]
    scene_id: str = ALL
    field: Literal[GRADE_FIELDS]  # type: ignore[valid-type]
    delta: float = Field(ge=-2, le=2)


class SetLook(Strict):
    op: Literal["set_look"]
    scene_id: str = ALL
    look: LookId


class RemoveScene(Strict):
    op: Literal["remove_scene"]
    scene_id: str


class MoveScene(Strict):
    op: Literal["move_scene"]
    scene_id: str
    to_index: int = Field(ge=0, le=MAX_SCENES)


class TrimScene(Strict):
    op: Literal["trim_scene"]
    scene_id: str
    source_in: Optional[float] = Field(None, ge=0)
    duration: Optional[float] = Field(None, ge=0.2, le=MAX_TIMELINE_SECONDS)


class SplitScene(Strict):
    op: Literal["split_scene"]
    scene_id: str
    at: float = Field(gt=0)


class FitDuration(Strict):
    op: Literal["fit_duration"]
    seconds: float = Field(ge=1, le=MAX_TIMELINE_SECONDS)


class SetAspect(Strict):
    op: Literal["set_aspect"]
    aspect: Aspect


class SetTransition(Strict):
    op: Literal["set_transition"]
    scene_id: str = ALL
    type: TransitionType
    duration: float = Field(0.4, ge=0.1, le=2)


class SetMotion(Strict):
    op: Literal["set_motion"]
    scene_id: str = ALL
    preset: MotionPreset
    strength: float = Field(0.5, ge=0, le=1)


class SetSpeed(Strict):
    op: Literal["set_speed"]
    scene_id: str = ALL
    speed: float = Field(ge=0.25, le=4)


class SetStabilise(Strict):
    op: Literal["set_stabilise"]
    scene_id: str = ALL
    enabled: bool = True


class SetSceneAudio(Strict):
    op: Literal["set_scene_audio"]
    scene_id: str = ALL
    gain_db: Optional[float] = Field(None, ge=-40, le=12)
    mute: Optional[bool] = None
    enhance_voice: Optional[bool] = None


class SetChromaKey(Strict):
    op: Literal["set_chroma_key"]
    scene_id: str = ALL
    enabled: bool = True
    color: str = Field("#00FF00", pattern=r"^#[0-9A-Fa-f]{6}$")
    background_asset_id: Optional[str] = None


class RemoveAudio(Strict):
    op: Literal["remove_audio"]
    role: Literal["music", "sfx", "ambience", "voiceover"]


class SetMusic(Strict):
    op: Literal["set_music"]
    asset_id: Optional[str] = None
    synth: Optional[Literal["bed_calm", "bed_cinematic", "bed_upbeat"]] = None
    gain_db: float = Field(-12, ge=-40, le=6)


class AddSound(Strict):
    op: Literal["add_sound"]
    sound: SynthSound
    start: float = Field(0, ge=0)
    gain_db: float = Field(-10, ge=-40, le=6)


class SetAudioGain(Strict):
    op: Literal["set_audio_gain"]
    role: Literal["music", "sfx", "ambience", "voiceover"]
    delta_db: float = Field(ge=-24, le=24)


class AddText(Strict):
    op: Literal["add_text"]
    scene_id: str
    text: str = Field(min_length=1, max_length=240)
    style: TextStyle = "title"


class EditText(Strict):
    op: Literal["edit_text"]
    text_id: str
    text: str = Field(min_length=1, max_length=240)


class RemoveText(Strict):
    op: Literal["remove_text"]
    text_id: str = ALL


class SetCaptions(Strict):
    op: Literal["set_captions"]
    enabled: bool = True
    style: CaptionStyle = "highlight"


class RemovePauses(Strict):
    op: Literal["remove_pauses"]
    scene_id: str = ALL
    min_pause: float = Field(0.45, ge=0.2, le=3)


class AddCutaway(Strict):
    op: Literal["add_cutaway"]
    asset_id: str
    start: float = Field(ge=0)
    duration: float = Field(2, ge=0.3, le=30)


class SyncToBeat(Strict):
    op: Literal["sync_to_beat"]


class Regenerate(Strict):
    """Generative change. Costs money with a real provider, so it is never implicit."""

    op: Literal["regenerate"]
    scene_id: str
    instruction: str = Field(min_length=1, max_length=1000)


class SetLevels(Strict):
    op: Literal["set_levels"]
    original: Optional[float] = Field(None, ge=0, le=1.5)
    music: Optional[float] = Field(None, ge=0, le=1.5)


class AddScene(Strict):
    """Put a file on the timeline, optionally only part of it."""

    op: Literal["add_scene"]
    asset_id: str
    index: Optional[int] = Field(None, ge=0, le=MAX_SCENES)
    source_in: float = Field(0, ge=0)
    duration: Optional[float] = Field(None, ge=0.2, le=MAX_TIMELINE_SECONDS)
    title: str = Field("", max_length=120)


class DuplicateScene(Strict):
    op: Literal["duplicate_scene"]
    scene_id: str


class SetFrame(Strict):
    op: Literal["set_frame"]
    scene_id: str = ALL
    fit: Optional[Literal["cover", "blur"]] = None
    focus_x: Optional[float] = Field(None, ge=0, le=1)
    focus_y: Optional[float] = Field(None, ge=0, le=1)


class PlaceText(Strict):
    op: Literal["place_text"]
    text_id: str
    x: Optional[float] = Field(None, ge=0.05, le=0.95)
    y: Optional[float] = Field(None, ge=0.05, le=0.95)
    offset: Optional[float] = Field(None, ge=0)
    duration: Optional[float] = Field(None, ge=0.2, le=60)
    style: Optional[TextStyle] = None


class RemoveCutaway(Strict):
    op: Literal["remove_cutaway"]
    cutaway_id: str


class AddAudio(Strict):
    op: Literal["add_audio"]
    asset_id: str
    role: Literal["voiceover", "sfx"] = "voiceover"
    start: float = Field(0, ge=0)


class KeepClips(Strict):
    """Replace the cut with chosen moments of one clip."""

    op: Literal["keep_clips"]
    asset_id: str
    spans: list[tuple[float, float]] = Field(min_length=1, max_length=12)


EditOp = Annotated[
    Union[
        SetLevels, AddScene, DuplicateScene, SetFrame, PlaceText, RemoveCutaway, AddAudio, KeepClips,
        SetGrade, SetLook, RemoveScene, MoveScene, TrimScene, SplitScene, FitDuration, SetAspect,
        SetTransition, SetMotion, SetSpeed, SetStabilise, SetSceneAudio, SetChromaKey, RemoveAudio,
        SetMusic, AddSound, SetAudioGain, AddText, EditText, RemoveText, SetCaptions, RemovePauses,
        AddCutaway, SyncToBeat, Regenerate,
    ],
    Field(discriminator="op"),
]


class EditPatch(Strict):
    ops: list[EditOp] = Field(min_length=1, max_length=40)


# --- Media facts -----------------------------------------------------------


class Word(Strict):
    text: str
    start: float
    end: float


class MediaInfo(Strict):
    """Measured with ffprobe/FFmpeg. Nothing in here is estimated by a model."""

    kind: Literal["video", "image", "audio"]
    duration: float = 0
    width: int = 0
    height: int = 0
    fps: float = 0
    has_audio: bool = False
    video_codec: str = ""
    audio_codec: str = ""
    hdr: bool = False
    silences: list[tuple[float, float]] = Field(default_factory=list)
    cuts: list[float] = Field(default_factory=list)
    loudness_lufs: Optional[float] = None
    brightness: Optional[float] = None


class Check(Strict):
    """One line of the quality report. `basis` says where the verdict comes from."""

    id: str
    label: str
    basis: Literal["measured", "guideline", "model_opinion"]
    status: Literal["pass", "warn", "fail"]
    value: str
    advice: str = ""
    fix: Optional[EditOp] = None


class QualityReport(Strict):
    checks: list[Check] = Field(default_factory=list)
    prediction_note: str = ""

    @property
    def passed(self) -> bool:
        return all(c.status != "fail" for c in self.checks)
