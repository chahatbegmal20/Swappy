"""The brief's workflows A to F, through the API, with real FFmpeg output measured afterwards.

Generated shots here come from the simulated provider. These tests prove the pipeline,
not the look of any real model.
"""
import subprocess

import pytest

from apps.api.studio import media
from apps.api.studio.providers.simulated import SimulatedProvider

pytestmark = pytest.mark.anyio


def pixel(path, at, x, y):
    """Average colour of a small area of one frame."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", *(["-ss", str(at)] if at else []), "-i", str(path), "-frames:v", "1", "-vf", f"crop=16:16:{x}:{y},scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
    return tuple(raw[:3])


async def test_a_city_film_from_scratch(studio):
    pid = await studio.project()
    data = await studio.tell(pid, "Create a 20-second cinematic video of Melbourne at night with natural lighting and realistic people")
    timeline = data["version"]["timeline"]
    assert timeline["aspect"] == "16:9" and len(timeline["scenes"]) >= 4
    assert data["total_seconds"] == pytest.approx(20, abs=0.1)
    assert all("Melbourne" in s["generation"]["prompt"] for s in timeline["scenes"])
    assert data["quote"]["simulated"] and data["jobs"] == [], "nothing may start before the user agrees"
    response = await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": 0})
    assert response.status_code == 202, response.text
    await studio.work()
    data, job, path = await studio.finished(pid)
    info = media.inspect(path, "video/mp4")
    assert info.duration == pytest.approx(20, abs=0.15) and info.has_audio and (info.width, info.height) == (960, 540)
    first = job["result"]["report"]["checks"][0]
    assert first["id"] == "simulated" and first["status"] == "fail", "placeholders must never pass as finished work"
    generated = [a for a in data["assets"] if a["role"] == "generated"]
    assert generated and all(a["provenance"]["simulated"] and a["provenance"]["prompt"] for a in generated)


async def test_b_cafe_photo(studio, files):
    pid = await studio.project()
    data = await studio.tell(pid, "A realistic photo of a woman reading in a café, shot like a Canon EOS 350D")
    timeline = data["version"]["timeline"]
    assert timeline["output"] == "image" and timeline["look"] == "canon_350d" and len(timeline["scenes"]) == 1
    prompt = timeline["scenes"][0]["generation"]["prompt"]
    assert "APS-C" in prompt and "pores" in prompt
    await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": 0})
    await studio.work()
    _, _, path = await studio.finished(pid)
    assert path.suffix == ".jpg"

    own = await studio.project()
    await studio.add(own, files.photo)
    data = await studio.tell(own, "Make this photo look like a Canon 350D and a bit warmer")
    assert data["version"]["timeline"]["aspect"] == "original" and data["quote"]["lines"] == []
    await studio.work()
    _, _, path = await studio.finished(own)
    info = media.inspect(path, "image/jpeg")
    assert info.width / info.height == pytest.approx(1.5, abs=0.01)
    red, _, blue = pixel(path, 0, 20, 20)
    assert red - blue > 0x80 - 0xA0 + 5, "warmer means the red-blue balance rises"


async def test_c_product_ad_keeps_the_product(studio, files):
    pid = await studio.project()
    await studio.add(pid, files.product, "product")
    data = await studio.tell(pid, "Turn these product photos into a 12 second cinematic ad")
    timeline = data["version"]["timeline"]
    assert all(s["asset_id"] and not s["generation"] for s in timeline["scenes"]), "the real product photo is used as it is"
    assert data["total_seconds"] == pytest.approx(12, abs=0.1)
    await studio.work()
    _, _, path = await studio.finished(pid)
    info = media.inspect(path, "video/mp4")
    assert info.duration == pytest.approx(12, abs=0.15) and (info.width, info.height) == (540, 960)
    red, green, blue = pixel(path, 1, 262, 472)
    assert abs(red - 0xE0) < 28 and abs(green - 0xC0) < 28 and abs(blue - 0x40) < 40, "product colour is unchanged"


async def test_d_talking_head(studio, files, transcript):
    pid = await studio.project()
    await studio.add(pid, files.talk)
    await studio.add(pid, files.wide)
    data = await studio.tell(pid, "Edit my raw talking video for Instagram: remove pauses, add captions, b-roll and zooms")
    timeline = data["version"]["timeline"]
    assert len(timeline["scenes"]) == 3 and timeline["captions"]["enabled"] and timeline["cutaways"]
    assert timeline["text"][0]["text"] == "Stop scrolling now" and timeline["scenes"][1]["motion"]["preset"] == "punch_in"
    assert data["total_seconds"] == pytest.approx(3 * 1.5 + 0.5, abs=0.35)
    await studio.work()
    _, _, path = await studio.finished(pid)
    after = media.analyse(path, media.inspect(path, "video/mp4"))
    assert after.duration == pytest.approx(data["total_seconds"], abs=0.12)
    assert max([b - a for a, b in after.silences] or [0]) < 0.45, "no long pause is left"
    srt = await studio.client.get(f"/studio/projects/{pid}/captions.srt")
    assert srt.status_code == 200 and "Stop scrolling now." in srt.text


async def test_e_targeted_edit_renders_only_what_changed(studio, files):
    pid = await studio.project()
    await studio.add(pid, files.product, "product")
    await studio.tell(pid, "Make a 9 second product ad")
    await studio.work()
    data = await studio.tell(pid, "Change only the second scene, make the lighting warmer, remove the background music and preserve everything else")
    await studio.work()
    _, job, path = await studio.finished(pid)
    pictures = [x for x in job["result"]["rendered"] if x.startswith("Scene")]
    assert pictures == ["Scene 2"] and "Scene 1" in job["result"]["reused"]
    assert not any(a["role"] == "music" for a in data["version"]["timeline"]["audio"])

    await studio.tell(pid, 'add the hook "Made in Fitzroy"')
    await studio.work()
    _, job, _ = await studio.finished(pid)
    assert job["result"]["rendered"] == ["Picture"], "text is a layer: no scene is rendered again"

    undone = (await studio.client.post(f"/studio/projects/{pid}/undo")).json()
    assert undone["version"]["timeline"] == data["version"]["timeline"] and undone["project"]["can_redo"]
    assert undone["versions"][0]["number"] == 3, "versions are never deleted by undo"
    redone = (await studio.client.post(f"/studio/projects/{pid}/redo")).json()
    assert redone["version"]["number"] == 3


async def test_f_reference_guides_pace_only(studio, files):
    pid = await studio.project()
    product = await studio.add(pid, files.product, "product")
    reference = await studio.add(pid, files.reference, "reference")
    data = await studio.tell(pid, "Make an 8 second product ad with the same feel as my reference video")
    timeline = data["version"]["timeline"]
    assert [s["duration"] for s in timeline["scenes"]] == pytest.approx([2, 4, 2], abs=0.1), "1:2:1 rhythm, scaled"
    assert {s["asset_id"] for s in timeline["scenes"]} == {product["id"]}
    response = await studio.client.put(
        f"/studio/projects/{pid}/scenes/{timeline['scenes'][0]['id']}/media", json={"asset_id": reference["id"]})
    assert response.status_code == 422


async def test_final_export_is_full_size(studio, files):
    pid = await studio.project()
    await studio.add(pid, files.product, "product")
    await studio.tell(pid, "3 second product ad, 1:1")
    await studio.client.post(f"/studio/projects/{pid}/render", json={"quality": "final"})
    await studio.work()
    data = (await studio.client.get(f"/studio/projects/{pid}")).json()
    job = next(j for j in data["jobs"] if j["params"]["quality"] == "final")
    checks = {c["id"]: c for c in job["result"]["report"]["checks"]}
    assert checks["size"]["value"] == "1080 x 1080" and checks["length"]["status"] == "pass"
    render = next(r for r in data["renders"] if r["id"] in job["result"]["asset_ids"])
    video = await studio.client.get(render["url"], headers={"Range": "bytes=0-99"})
    assert video.status_code == 206 and len(video.content) == 100


async def test_editing_during_generation_keeps_the_edit(studio):
    pid = await studio.project()
    await studio.tell(pid, "Create a 12 second cinematic video of a beach")
    await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": 0})
    edited = await studio.tell(pid, "make it warmer and remove the last scene")
    await studio.work()
    data = (await studio.client.get(f"/studio/projects/{pid}")).json()
    assert data["version"]["timeline"]["grade"]["warmth"] > 0
    assert len(data["version"]["timeline"]["scenes"]) == len(edited["version"]["timeline"]["scenes"])
    assert data["ready_to_render"] and len(SimulatedProvider.submissions) == 3
