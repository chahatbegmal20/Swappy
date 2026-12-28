"""Reading edit requests, and applying them without touching anything else."""
import pytest
from pydantic import ValidationError

from apps.api.studio import edits, planner, policy
from apps.api.studio.patches import EditError, Material, apply_patch
from apps.api.studio.render import lay_out, total_seconds
from apps.api.studio.schemas import (
    AudioItem, Cutaway, EditPatch, GenerationSpec, MediaInfo, Scene, TextItem, Timeline, Transition,
)
from apps.api.studio.text import build_ass, caption_lines, escape
from apps.api.studio.schemas import Captions, Word


def video(id="v", seconds=20.0, role="footage", **info):
    return Material(id, role, f"{id}.mp4", MediaInfo(kind="video", duration=seconds, width=1080, height=1920, fps=30, has_audio=True, **info))


def photo(id="p", role="footage"):
    return Material(id, role, f"{id}.jpg", MediaInfo(kind="image", width=2000, height=3000))


@pytest.fixture
def files():
    return {"v": video(), "p": photo(), "m": Material("m", "music", "m.mp3", MediaInfo(kind="audio", duration=60, has_audio=True))}


@pytest.fixture
def timeline():
    return Timeline(
        scenes=[Scene(id=f"s{i}", asset_id="p", duration=4) for i in range(1, 5)],
        text=[TextItem(id="t1", scene_id="s1", text="Hello", style="hook"), TextItem(id="t3", scene_id="s3", text="Third")],
        audio=[AudioItem(id="a1", role="music", synth="bed_calm", duck=True, loop=True), AudioItem(id="a2", role="sfx", synth="whoosh", start=8.5)],
        cutaways=[Cutaway(id="c1", asset_id="p", start=9, duration=1)],
    )


def run(text, timeline, files):
    reading = edits.read_rules(text, timeline, files)
    return reading, (apply_patch(timeline, EditPatch(ops=reading.ops), files).timeline if reading.ops else timeline)


def test_workflow_e_changes_only_what_was_asked(timeline, files):
    reading, after = run(
        "Change only the second scene, make the lighting warmer, remove the background music and preserve everything else.", timeline, files)
    assert reading.missed == []
    assert after.scenes[1].grade.warmth > 0
    assert [s for i, s in enumerate(after.scenes) if i != 1] == [s for i, s in enumerate(timeline.scenes) if i != 1]
    assert after.scenes[1].model_copy(update={"grade": timeline.scenes[1].grade}) == timeline.scenes[1]
    assert [a.id for a in after.audio] == ["a2"]
    assert (after.text, after.cutaways, after.look, after.grade) == (timeline.text, timeline.cutaways, timeline.look, timeline.grade)


@pytest.mark.parametrize("text, check", [
    ("Make the lighting warmer", lambda t: t.grade.warmth > 0),
    ("make it slightly darker", lambda t: -0.2 < t.grade.exposure < 0),
    ("Give it a Canon 350D look", lambda t: t.look == "canon_350d"),
    ("Remove the third scene", lambda t: [s.id for s in t.scenes] == ["s1", "s2", "s4"]),
    ("Cut it to 10 seconds", lambda t: abs(total_seconds(t) - 10) < 0.1),
    ("Turn this into an Instagram Reel", lambda t: t.aspect == "9:16"),
    ("make it square", lambda t: t.aspect == "1:1"),
    ("Use a handheld camera feel", lambda t: all(s.motion.preset == "handheld" for s in t.scenes)),
    ("Replace the music with something upbeat", lambda t: [a.synth for a in t.audio if a.role == "music"] == ["bed_upbeat"]),
    ("use dissolve transitions", lambda t: [s.transition_out.type for s in t.scenes] == ["dissolve"] * 3 + ["cut"]),
    ("add bold captions", lambda t: t.captions.enabled and t.captions.style == "bold"),
    ('Add the hook "Wait for it"', lambda t: any(x.text == "Wait for it" and x.style == "hook" for x in t.text)),
    ("Make it look more authentic", lambda t: t.grade.grain > 0 and t.grade.saturation < 0),
    ("at 9 seconds make it brighter", lambda t: t.scenes[2].grade.exposure > 0 and t.scenes[1].grade.exposure == 0),
])
def test_common_requests(text, check, timeline, files):
    timeline.aspect = "16:9"
    reading, after = run(text, timeline, files)
    assert reading.missed == [], reading
    assert check(after)


def test_new_pixels_are_the_only_thing_that_asks_for_generation(timeline, files):
    reading, after = run("Give the person in scene 2 a black jacket", timeline, files)
    assert [o.op for o in reading.ops] == ["regenerate"]
    assert after.scenes[1].generation.task == "image_edit" and after.scenes[1].asset_id == "p"
    for text in ("make it warmer", "crop to 1:1", "remove the captions", "cut it to 8 seconds", "remove the music"):
        assert all(o.op != "regenerate" for o in run(text, timeline, files)[0].ops)


def test_unknown_requests_are_reported_not_ignored(timeline, files):
    reading, _ = run("make it warmer and give me three versions", timeline, files)
    assert len(reading.ops) == 1 and "three versions" in reading.missed[0]
    assert "only 4 scenes" in run("remove scene 9", timeline, files)[0].missed[0]


def test_broll_and_effects_follow_their_scene(timeline, files):
    _, after = run("remove the first scene", timeline, files)
    assert after.cutaways[0].start == 5 and [a.start for a in after.audio] == [0, 4.5]
    assert [t.id for t in after.text] == ["t3"]
    _, gone = run("remove the third scene", timeline, files)
    assert gone.cutaways == [] and [a.id for a in gone.audio] == ["a1"]


def test_removing_pauses_keeps_speech_and_text(files):
    files["v"].info.silences = [(2.0, 4.0), (9.0, 9.2), (12.0, 15.0)]
    before = Timeline(scenes=[Scene(id="s", asset_id="v", duration=20)], text=[TextItem(scene_id="s", text="Late", offset=10)])
    after = apply_patch(before, EditPatch(ops=[{"op": "remove_pauses"}]), files).timeline
    assert [(s.source_in, round(s.source_in + s.duration, 2)) for s in after.scenes] == [(0, 2.1), (3.9, 12.1), (14.9, 20)]
    home = next(s for s in after.scenes if s.id == after.text[0].scene_id)
    assert home.source_in + after.text[0].offset == pytest.approx(10)


def test_references_can_never_be_used_as_footage(timeline, files):
    files["r"] = video("r", role="reference")
    with pytest.raises(EditError):
        apply_patch(timeline, EditPatch(ops=[{"op": "add_cutaway", "asset_id": "r", "start": 1}]), files)
    with pytest.raises(policy.PolicyError):
        policy.check_generation(GenerationSpec(task="image_to_video", prompt="x", reference_asset_ids=["r"]), [files["r"]])


def test_policy():
    for text in ("undress her", "a naked teenager", "make a fake passport"):
        with pytest.raises(policy.PolicyError):
            policy.check_prompt(text)
    policy.check_prompt("a kid kicking a football at sunset")
    with pytest.raises(policy.PolicyError):
        policy.check_generation(GenerationSpec(task="image_edit", prompt="new jacket", reference_asset_ids=["p"]), [photo()])


def test_schemas_reject_anything_unexpected():
    for op in ({"op": "run_shell", "command": "x"}, {"op": "set_look", "look": "none", "filter": "movie=/etc/passwd"},
               {"op": "set_speed", "speed": 100}, {"op": "set_chroma_key", "color": "red,movie=x"}):
        with pytest.raises(ValidationError):
            EditPatch(ops=[op])
    with pytest.raises(ValidationError):
        Timeline(scenes=[Scene(id="a")], text=[TextItem(scene_id="b", text="x")])


def test_model_replies_are_validated(timeline, files):
    def op(**values):
        return edits.ModelOp(**{"scene_number": 0, "option": "", "number": 0, "seconds": 0, "text": "", "asset_number": 0, **values})

    reading = edits.convert(edits.ModelReading(ops=[
        op(op="set_grade", scene_number=2, option="warmth", number=0.3), op(op="set_look", option="../../etc"),
        op(op="remove_scene", scene_number=40), op(op="set_music", asset_number=3),
    ], not_possible=""), timeline, list(files.values()))
    assert [o.op for o in reading.ops] == ["set_grade", "set_music"] and reading.ops[1].asset_id == "m"
    assert len(reading.missed) == 2


def test_layout_is_exact_with_transitions():
    t = Timeline(scenes=[Scene(id="a", duration=2, transition_out=Transition(type="dissolve", duration=0.5)), Scene(id="b", duration=2)])
    assert [(p.start, p.frames, p.overlap) for p in lay_out(t)] == [(0, 60, 15), (45, 60, 0)]
    assert total_seconds(t) == 3.5


def test_user_text_cannot_inject_subtitle_commands():
    assert "{" not in escape("{\\pos(0,0)}hi") and "\\" not in escape("a\\b")
    t = Timeline(scenes=[Scene(id="a")], text=[TextItem(scene_id="a", text="x\nDialogue: 0,0,0,evil")])
    assert build_ass(t, (1080, 1920), {"a": 0}, {"a": 3}, []).count("\nDialogue:") == 1


def test_captions_break_at_pauses_and_never_overlap():
    words = [Word(text=w, start=s, end=s + 0.3) for w, s in [("One", 0), ("two.", 0.4), ("Three", 0.8), ("four", 3.0)]]
    lines = caption_lines(words)
    assert [[w.text for w in x.words] for x in lines] == [["One", "two."], ["Three"], ["four"]]
    assert all(a.end <= b.start for a, b in zip(lines, lines[1:]))
    t = Timeline(scenes=[Scene(id="a")], captions=Captions(enabled=True))
    assert "One" in build_ass(t, (1080, 1920), {"a": 0}, {"a": 3}, words)


@pytest.mark.parametrize("text, seconds, aspect, look", [
    ("Create a 20-second cinematic video of Melbourne at night", 20, None, None),
    ("a fifteen second TikTok shot like a Canon EOS 350D", 15, "9:16", "canon_350d"),
    ("1 minute YouTube video, vintage film", 60, "16:9", "vintage_film"),
])
def test_reading_a_brief(text, seconds, aspect, look):
    assert (planner.seconds_in(text), planner.aspect_in(text), planner.look_in(text)) == (seconds, aspect, look)


def test_intent():
    clip, item = video(), photo(role="product")
    assert planner.intent_of("Create a 20-second cinematic video of Melbourne at night", []) == "cinematic"
    assert planner.intent_of("A realistic photo of a woman in a café, Canon 350D", []) == "photo"
    assert planner.intent_of("Turn these product photos into a cinematic ad", [item]) == "product_ad"
    assert planner.intent_of("Edit my raw talking video for Instagram", [clip]) == "talking_head"
