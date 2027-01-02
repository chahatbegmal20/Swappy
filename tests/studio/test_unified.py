"""Entitlements, routing, the unified project workflow, AI Help and analysis."""
import json
import re

import pytest
from fastapi import HTTPException

from apps.api.ai import entitlements, google, registry, router as ai_router
from apps.api.core.config import settings
from apps.api.studio import agent, analysis, features, ffmpeg, llm
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioAIOperation
from apps.api.studio.providers import router as models

pytestmark = pytest.mark.anyio


async def plan(studio, name):
    await studio.user.set({"subscription_plan": name})


async def placed(studio, path, role="footage"):
    pid = await studio.project()
    asset = await studio.add(pid, path, role)
    response = await studio.client.post(f"/studio/projects/{pid}/place", json={"asset_ids": [asset["id"]]})
    assert response.status_code == 200, response.text
    return pid, asset, response.json()


@pytest.fixture
def gemini(monkeypatch):
    for name, value in {"GEMINI_API_KEY": "test-key", "STUDIO_PAID_GENERATION": True, "STUDIO_MONTHLY_CAP_USD": 10,
                        "STUDIO_USER_DAILY_CAP_USD": 2}.items():
        monkeypatch.setattr(studio_settings, name, value)
    calls = []

    async def fake(model, prompt, **kw):
        calls.append({"model": model, "prompt": prompt, **kw})
        body = {
            "summary": "A short clip with a slow start.",
            "sections": {"opening": {"score": 40, "text": "Nothing is said on screen at 0:00."}, "story": {"score": 55, "text": "One idea."}},
            "business": {"cta": "No call to action appears before the end."},
            "strengths": [{"text": "Bright, clear frame.", "start": 1}],
            "recommendations": [{"title": "Add an opening line", "detail": "Put a hook on screen at 0:00.", "evidence": "Empty first frame",
                                 "priority": "high", "start": 0, "end": 2, "action": {"type": "add_hook_text", "text": "Watch this"}}],
            "hooks": ["Watch this"], "titles": ["A quick look"], "captions": ["See how it works."],
        }
        return google.Reply(text=json.dumps(body), model=model, input_tokens=1000, output_tokens=500, duration_ms=10)

    monkeypatch.setattr(google, "generate", fake)
    return calls


async def test_free_and_silver_cannot_choose_models(studio, monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "k")
    pid = await studio.project()
    for tier in ("free", "silver"):
        await plan(studio, tier)
        ai = (await studio.client.get("/studio/capabilities")).json()["ai"]
        assert not ai["choose_model"] and ai["chat_models"] == [] and ai["selected_model"] == ""
        response = await studio.client.post(f"/studio/projects/{pid}/messages", json={"text": "hello", "model": "openai/gpt-oss-120b"})
        assert response.status_code == 403
        assert (await studio.client.put("/studio/ai/model", json={"model": "openai/gpt-oss-120b"})).status_code == 403
        with pytest.raises(ai_router.RouteError):
            ai_router.route(studio.user, "content_prediction")


async def test_platinum_choices_and_capability_routing(studio, gemini, monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "k")
    ai = (await studio.client.get("/studio/capabilities")).json()["ai"]
    assert ai["choose_model"]
    assert {m["id"] for m in ai["chat_models"]} == {"openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"}
    chosen = (await studio.client.put("/studio/ai/model", json={"model": "openai/gpt-oss-20b"})).json()
    assert chosen["selected_model"] == "openai/gpt-oss-20b"
    assert ai_router.route(studio.user, "conversation").model.id == "openai/gpt-oss-20b"
    assert ai_router.route(studio.user, "content_prediction", "openai/gpt-oss-20b").model.id == studio_settings.GEMINI_ANALYSIS_MODEL
    assert ai_router.route(studio.user, "video_generation").model.id == "gemini-omni-1.2-flash"
    with pytest.raises(ai_router.RouteError):
        ai_router._gemini("multimodal_analysis", "gemini-omni-1.2-flash", "platinum")
    with pytest.raises(HTTPException):
        entitlements.require_chat_model(studio.user, "made-up-model")
    await plan(studio, "studio")
    assert (await studio.client.get("/studio/capabilities")).json()["ai"]["analysis_depth"] == "business"


async def test_gemini_is_pinned_for_generation(studio, gemini, monkeypatch):
    monkeypatch.setattr(studio_settings, "FAL_KEY", "k")
    options = await models.choose(task="text_to_video", mode="economy", aspect="9:16", seconds=5, width=720, height=1280, references=0)
    assert options and {o.model.provider for o in options} == {"gemini"}
    images = await models.choose(task="text_to_image", mode="economy", aspect="4:5", seconds=3, width=896, height=1120, references=0)
    assert images and images[0].model.provider == "gemini"


def test_google_errors_are_clear_and_hide_the_key(monkeypatch):
    import httpx
    monkeypatch.setattr(studio_settings, "GEMINI_API_KEY", "secret-key")
    error = google.error_for(httpx.Response(429, json={"error": {"message": "Quota exceeded, limit: 0 secret-key"}}), "m")
    assert error.code == "billing" and "secret-key" not in str(error)
    assert google.error_for(httpx.Response(404, json={}), "x").code == "model"


async def test_upload_edit_and_recover(studio, files):
    pid, asset, data = await placed(studio, files.talk)
    scene = data["version"]["timeline"]["scenes"][0]
    assert data["version"]["timeline"]["aspect"] == "9:16" and scene["duration"] == pytest.approx(8, abs=0.1)
    song = await studio.add(pid, files.music, "music")
    ops = [{"op": "set_music", "asset_id": song["id"]}, {"op": "set_levels", "original": 0.3, "music": 0.6},
           {"op": "split_scene", "scene_id": scene["id"], "at": 3}]
    assert (await studio.client.post(f"/studio/projects/{pid}/edits", json={"ops": ops})).status_code == 200
    again = (await studio.client.get(f"/studio/projects/{pid}")).json()
    t = again["version"]["timeline"]
    assert t["levels"] == {"original": 0.3, "music": 0.6} and len(t["scenes"]) == 2
    rows = (await studio.client.get("/studio/projects")).json()
    assert rows[0]["status"] == "draft" and rows[0]["thumbnail_url"]


def _loudness(path):
    log = ffmpeg.run([*ffmpeg.input_args(path), "-vn", "-af", "ebur128", "-f", "null", "-"])
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1])


async def test_volume_levels_reach_the_export(studio, files):
    pid, _, _ = await placed(studio, files.talk)
    await studio.work()
    _, _, full = await studio.finished(pid)
    loud = _loudness(full)
    await studio.client.post(f"/studio/projects/{pid}/edits", json={"ops": [{"op": "set_levels", "original": 0.25}]})
    await studio.work()
    _, _, quiet = await studio.finished(pid)
    assert _loudness(quiet) < loud - 8


async def test_ai_create_plans_a_shot_in_the_project(studio, files):
    pid = await studio.project()
    response = await studio.client.post(f"/studio/projects/{pid}/create", json={"kind": "text_to_video", "prompt": "A ceramic mug on a table", "seconds": 4})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["quote"]["lines"] and data["version"]["timeline"]["scenes"][0]["generation"]["status"] == "needed"
    await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": data["quote"]["total_usd"]})
    await studio.work()
    data = (await studio.client.get(f"/studio/projects/{pid}")).json()
    assert data["ready_to_render"] and data["generations"][0]["state"] == "succeeded"
    assert any(o["capability"] == "video_generation" and o["provider"] == "simulated" for o in data["ai_operations"])


async def test_ai_help_runs_tools_and_asks_before_replacing_the_cut(studio, files, transcript):
    pid, _, _ = await placed(studio, files.talk)
    data = await studio.tell(pid, "Reduce the original audio to 30%")
    assert data["version"]["timeline"]["levels"]["original"] == 0.3
    data = await studio.tell(pid, "Create two short clips from this video")
    pending = data["project"]["pending_action"]
    assert pending and len(data["version"]["timeline"]["scenes"]) == 1
    data = (await studio.client.post(f"/studio/projects/{pid}/confirm", json={"id": pending["id"], "accept": True})).json()
    assert len(data["version"]["timeline"]["scenes"]) == 2 and data["project"]["can_undo"]
    data = await studio.tell(pid, "Prepare this video for Instagram Reels")
    assert data["project"]["metadata"]["platform"] == "instagram_reels" and data["version"]["timeline"]["captions"]["enabled"]


async def test_ai_help_uses_validated_model_tool_calls(studio, files, monkeypatch):
    pid, _, _ = await placed(studio, files.talk)

    async def fake(user, system, data, shape, **kw):
        assert data["context"]["timeline"]["scenes"]
        return shape(reply="Adding music.", calls=[agent.Call(tool="add_music", scene=0, file=0, number=0, text="calm")])

    monkeypatch.setattr(llm, "ask", fake)
    data = await studio.tell(pid, "Could you give this a gentler atmosphere underneath?")
    assert data["version"]["timeline"]["audio"][0]["synth"] == "bed_calm"
    # A plain question is answered without changing the edit.
    after = await studio.tell(pid, "What would you change about the atmosphere?")
    assert after["version"]["id"] == data["version"]["id"]


async def test_ai_help_answers_writing_requests_on_an_empty_project(studio, monkeypatch):
    pid = await studio.project()

    async def fake(user, system, data, shape, **kw):
        assert shape is agent.Advice
        return shape(reply="Three hooks for your coffee reel.")

    monkeypatch.setattr(llm, "ask", fake)
    data = await studio.tell(pid, "Write three hooks for my coffee reel")
    assert data["version"] is None
    assert data["project"]["messages"][-1]["text"] == "Three hooks for your coffee reel."
    data = await studio.tell(pid, "Make them shorter")
    assert data["version"] is None
    assert not agent.wants_advice("Make a video about coffee", following=True)
    assert not agent.wants_advice("A 15-second cinematic video of Melbourne at night", following=True)


def test_scene_prompts_do_not_add_people():
    from apps.api.studio.prompts import shot_prompt
    from apps.api.studio.schemas import ShotSpec

    cup = shot_prompt(ShotSpec(description="Steam rising from a coffee cup"))
    assert "people" not in cup and "waist" not in cup
    assert "believable people" in shot_prompt(ShotSpec(description="A woman laughing in a cafe"))


async def analyse(studio, pid, basic=False):
    response = await studio.client.post(f"/studio/projects/{pid}/analyses", json={"basic": basic})
    assert response.status_code == 202, response.text
    await studio.work()
    data = (await studio.client.get(f"/studio/projects/{pid}")).json()
    job = next(j for j in data["jobs"] if j["kind"] == "analyse")
    assert job["state"] == "succeeded", job
    return data["analyses"][0]


async def test_basic_analysis_is_measured_and_content_specific(studio, files):
    await plan(studio, "silver")
    a, _, _ = await placed(studio, files.talk)
    b, _, _ = await placed(studio, files.wide)
    first, second = await analyse(studio, a), await analyse(studio, b)
    assert first["depth"] == "standard" and first["report"]["coverage"] == "measured_only"
    assert "silent" in {r["id"] for r in second["report"]["recommendations"]}
    assert {r["id"] for r in first["report"]["recommendations"]} != {r["id"] for r in second["report"]["recommendations"]}
    assert "Historical performance" in first["report"]["missing"]


async def test_premium_analysis_sends_media_to_gemini_and_applies(studio, files, gemini, transcript):
    pid, _, _ = await placed(studio, files.talk)
    await studio.client.patch(f"/studio/projects/{pid}", json={"metadata": {"platform": "tiktok", "title": "Test"}})
    found = await analyse(studio, pid)
    report = found["report"]
    assert report["depth"] == "premium" and report["coverage"] == "full_media" and report["transcript"]
    assert gemini[0]["media"][0].mime == "video/mp4" and len(gemini[0]["media"][0].data) > 1000
    assert report["stages"][-1]["model"] == studio_settings.GEMINI_ANALYSIS_MODEL
    op = await StudioAIOperation.find_one(StudioAIOperation.capability == "content_prediction")
    assert op.actual_model == studio_settings.GEMINI_ANALYSIS_MODEL and op.cost_usd > 0
    # Unchanged content reuses the stored result.
    await studio.client.post(f"/studio/projects/{pid}/analyses", json={})
    await studio.work()
    assert len(gemini) == 1
    data = (await studio.client.post(f"/studio/projects/{pid}/analyses/{found['id']}/apply", json={"ids": ["ai0"]})).json()
    assert data["version"]["timeline"]["text"][0]["text"] == "Watch this" and data["analyses"][0]["stale"]


async def test_business_analysis_and_no_silent_downgrade(studio, files, gemini, monkeypatch):
    await plan(studio, "studio")
    pid, _, _ = await placed(studio, files.photo)
    found = await analyse(studio, pid)
    assert found["report"]["business"][0]["id"] == "cta"
    monkeypatch.setattr(studio_settings, "GEMINI_API_KEY", "")
    await studio.client.post(f"/studio/projects/{pid}/edits", json={"ops": [{"op": "set_grade", "field": "warmth", "delta": 0.2}]})
    response = await studio.client.post(f"/studio/projects/{pid}/analyses", json={})
    assert response.status_code == 503 and "standard" in response.json()["detail"]


def test_sampling_covers_opening_and_end():
    times = features.sample_times(120, [10, 40, 80], 8)
    assert len(times) == 8 and times[0] < 1 and times[-1] > 119
    assert analysis.speech_facts([], 10) == {"spoken": False}
    assert registry.label("gemini-omni-1.2-flash") == "Gemini Omni 1.2 Flash"
