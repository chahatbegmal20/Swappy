"""Measured checks on colour, sound and timing."""
import subprocess

import pytest

from apps.api.studio import media
from apps.api.studio.looks import LOOKS, colour_chain
from apps.api.studio.render import Renderer, Source
from apps.api.studio.schemas import AudioItem, Grade, MediaInfo, Motion, Scene, SceneAudio, Timeline, Transition


def grey(chain: str, level: int = 0x80) -> tuple[int, ...]:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x{level:02X}{level:02X}{level:02X}:s=320x320:d=0.1", "-filter_complex",
         f"[0:v]{chain},crop=40:40,scale=1:1", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
    return tuple(raw[:3])


def test_grades_move_the_right_way_by_a_visible_amount():
    red, green, blue = grey("null")
    r, g, b = grey(colour_chain("none", Grade(warmth=0.3), (320, 320)))
    assert (r - b) - (red - blue) >= 12
    r, g, b = grey(colour_chain("none", Grade(warmth=-0.3), (320, 320)))
    assert (r - b) - (red - blue) <= -12
    assert grey(colour_chain("none", Grade(exposure=0.3), (320, 320)))[1] >= green + 10
    assert grey(colour_chain("none", Grade(exposure=-0.3), (320, 320)))[1] <= green - 10
    assert grey(colour_chain("none", Grade(shadows=0.5), (320, 320)), 0x40)[1] > grey("null", 0x40)[1] + 8


@pytest.mark.parametrize("look", LOOKS)
def test_every_look_renders_and_keeps_greys_believable(look):
    r, g, b = grey(colour_chain(look, Grade(), (320, 320)))
    assert max(r, g, b) - min(r, g, b) < 40 and 85 < g < 175


def source(path, mime):
    return Source(path, path.name, media.analyse(path, media.inspect(path, mime)))


@pytest.fixture
def folder(tmp_path, monkeypatch):
    from apps.api.studio.config import studio_settings
    monkeypatch.setattr(studio_settings, "STUDIO_DIR", str(tmp_path))
    return tmp_path


def test_every_transition_and_movement_keeps_exact_length(files, folder):
    kinds = ["dissolve", "fade_black", "fade_white", "slide_left", "slide_up", "wipe", "zoom", "cut"]
    moves = ["static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "handheld", "punch_in"]
    t = Timeline(aspect="1:1", scenes=[
        Scene(asset_id="p", duration=1, motion=Motion(preset=m), transition_out=Transition(type=k, duration=0.3)) for k, m in zip(kinds, moves)])
    result = Renderer(t, {"p": source(files.photo, "image/jpeg")}).render(folder / "out")
    # Seven overlaps of 0.3 seconds.
    assert media.inspect(result.path, "video/mp4").duration == pytest.approx(8 - 7 * 0.3, abs=0.05)


def test_speed_key_stabilise_and_blur_fit(files, folder):
    from apps.api.studio.schemas import ChromaKey
    t = Timeline(aspect="9:16", scenes=[
        Scene(asset_id="w", duration=1, speed=2, stabilise=True), Scene(asset_id="w", duration=1, speed=0.5, fit="blur"),
        Scene(asset_id="r", duration=1, chroma_key=ChromaKey(color="#FF0000", background_color="#0000FF")),
    ])
    red = files.reference
    result = Renderer(t, {"w": source(files.wide, "video/mp4"), "r": source(red, "video/mp4")}).render(folder / "out")
    assert media.inspect(result.path, "video/mp4").duration == pytest.approx(3, abs=0.05)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "2.4", "-i", str(result.path), "-frames:v", "1", "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
    assert raw[2] > 180 and raw[0] < 70, "the red was replaced by blue"


def test_mix_is_level_and_music_ducks_under_speech(files, folder):
    talk = source(files.talk, "video/mp4")
    t = Timeline(scenes=[Scene(asset_id="t", duration=8, audio=SceneAudio(enhance_voice=True))],
                 audio=[AudioItem(role="music", asset_id="m", gain_db=-6, duck=True, loop=True)])
    result = Renderer(t, {"t": talk, "m": source(files.music, "audio/wav")}).render(folder / "out")
    info = media.analyse(result.path, media.inspect(result.path, "video/mp4"))
    assert info.loudness_lufs == pytest.approx(-14, abs=2.5) and info.duration == pytest.approx(8, abs=0.05)

    def level(start):
        """Loudness of the 220 Hz music alone, away from the 320 Hz speech stand-in."""
        log = subprocess.run(["ffmpeg", "-hide_banner", "-ss", str(start), "-t", "0.8", "-i", str(result.path), "-af", "bandpass=f=220:width_type=h:w=12,bandpass=f=220:width_type=h:w=12,volumedetect", "-f", "null", "-"],
                             capture_output=True, text=True, stdin=subprocess.DEVNULL).stderr
        return float(log.split("mean_volume:")[1].split("dB")[0])

    assert level(0.5) < level(2.1) - 3, "music is quieter while someone is speaking"


def test_speech_spans():
    info = MediaInfo(kind="video", duration=10, has_audio=True, silences=[(0, 1), (3, 5), (6, 6.2), (9, 10)])
    assert media.speech_spans(info, 0, 10, 0.45) == [(0.9, 3.1), (4.9, 9.1)]
    assert media.speech_spans(info, 0, 10, 3) == [(0, 10)]


def test_reference_cuts_are_found(files):
    info = media.analyse(files.reference, media.inspect(files.reference, "video/mp4"))
    assert info.cuts == pytest.approx([1, 3], abs=0.05)
