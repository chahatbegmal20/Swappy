"""Ownership, uploads, budget, job recovery and the provider contracts."""
import asyncio
from datetime import timedelta

import httpx
import pytest

from apps.api.models.database import utcnow
from apps.api.studio import budget, generate, jobs, projects
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import StudioGeneration, StudioJob, StudioProject, StudioSpend
from apps.api.studio.providers import fal, gemini, router
from apps.api.studio.providers.base import GenRequest, ProviderError, download
from apps.api.studio.providers.simulated import SimulatedProvider

pytestmark = pytest.mark.anyio


# -- access -----------------------------------------------------------------


async def test_other_users_see_nothing(studio, files):
    pid = await studio.project()
    asset = await studio.add(pid, files.photo)
    data = await studio.tell(pid, "warm this photo up")
    vid = data["version"]["id"]
    studio.user = studio.users["ben"]
    calls = [
        ("GET", f"/studio/projects/{pid}", None), ("PATCH", f"/studio/projects/{pid}", {"title": "x"}), ("DELETE", f"/studio/projects/{pid}", None),
        ("POST", f"/studio/projects/{pid}/messages", {"text": "hi"}), ("POST", f"/studio/projects/{pid}/edits", {"ops": [{"op": "remove_text"}]}),
        ("POST", f"/studio/projects/{pid}/undo", None), ("POST", f"/studio/projects/{pid}/redo", None),
        ("POST", f"/studio/projects/{pid}/versions/{vid}/restore", None), ("POST", f"/studio/projects/{pid}/render", {"quality": "preview"}),
        ("POST", f"/studio/projects/{pid}/generate", {"approve_usd": 0}), ("GET", f"/studio/projects/{pid}/captions.srt", None),
        ("DELETE", f"/studio/projects/{pid}/assets/{asset['id']}", None), ("PATCH", f"/studio/projects/{pid}/assets/{asset['id']}", {"role": "product"}),
        ("POST", f"/studio/projects/{pid}/jobs/{data['jobs'][0]['id']}/cancel", None),
    ]
    for method, url, body in calls:
        assert (await studio.client.request(method, url, json=body)).status_code == 404, (method, url)
    assert (await studio.client.get("/studio/projects")).json() == []
    mine = await studio.project()
    assert (await studio.client.delete(f"/studio/projects/{mine}/assets/{asset['id']}")).status_code == 404


async def test_media_links_are_signed(studio, files):
    asset = await studio.add(await studio.project(), files.photo)
    assert (await studio.client.get(asset["url"])).status_code == 200
    assert (await studio.client.get(asset["poster_url"])).headers["content-type"] == "image/jpeg"
    assert (await studio.client.get(asset["url"][:-4] + "0000")).status_code == 403
    assert (await studio.client.get(asset["url"].replace("e=", "e=9"))).status_code == 403


async def test_no_secrets_in_responses(studio, monkeypatch):
    monkeypatch.setattr(studio_settings, "FAL_KEY", "secret-fal-key")
    monkeypatch.setattr(studio_settings, "STUDIO_PAID_GENERATION", True)
    pid = await studio.project()
    await studio.tell(pid, "Create a 10 second cinematic video of a forest")
    body = (await studio.client.get("/studio/capabilities")).text + (await studio.client.get(f"/studio/projects/{pid}")).text
    assert "secret-fal-key" not in body and "connected" in body


# -- uploads ----------------------------------------------------------------


@pytest.mark.parametrize("name, data", [
    ("movie.mp4", b"#EXTM3U\nfile:///etc/passwd"), ("x.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
    ("x.jpg", b"MZ\x90\x00" + b"\x00" * 100), ("x.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 200), ("x.txt", b"ffconcat version 1.0\nfile '/etc/passwd'"),
])
async def test_bad_uploads_are_refused(studio, name, data):
    pid = await studio.project()
    response = await studio.client.post(f"/studio/projects/{pid}/assets", files={"file": (name, data, "video/mp4")}, data={"role": "footage"})
    assert response.status_code == 415
    assert (await studio.client.get(f"/studio/projects/{pid}")).json()["assets"] == []


async def test_upload_limits_and_names(studio, files, monkeypatch):
    pid = await studio.project()
    data = files.photo.read_bytes()
    response = await studio.client.post(
        f"/studio/projects/{pid}/assets", files={"file": ("../../evil<b>.jpg", data, "image/jpeg")}, data={"role": "footage"})
    assert response.json()["filename"] == "evilb.jpg"
    again = await studio.add(pid, files.photo)
    assert again["id"] == response.json()["id"], "the same file isn't stored twice"
    monkeypatch.setattr(studio_settings, "STUDIO_USER_STORAGE_MB", 0)
    response = await studio.client.post(f"/studio/projects/{pid}/assets", files={"file": ("b.png", files.product.read_bytes())}, data={"role": "product"})
    assert response.status_code == 413


# -- money ------------------------------------------------------------------


@pytest.fixture
def paid(monkeypatch):
    """fal is 'connected', with its network calls replaced."""
    for name, value in {"FAL_KEY": "k", "STUDIO_PAID_GENERATION": True, "STUDIO_MONTHLY_CAP_USD": 50, "STUDIO_USER_DAILY_CAP_USD": 20}.items():
        monkeypatch.setattr(studio_settings, name, value)
    monkeypatch.setattr(router, "adapter", lambda provider: SimulatedProvider())


async def test_paid_work_needs_the_exact_approval(studio, paid):
    pid = await studio.project()
    data = await studio.tell(pid, "Create a 12 second cinematic video of a beach")
    total = data["quote"]["total_usd"]
    assert total == pytest.approx(sum(x["seconds"] for x in data["quote"]["lines"]) * 0.10) and not data["quote"]["simulated"]
    low = await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": total - 0.1})
    assert low.status_code == 409 and SimulatedProvider.submissions == []
    ok = await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": total})
    assert ok.status_code == 202
    assert (await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": total})).status_code == 409, "a second click can't pay again"
    await studio.work()
    project = await StudioProject.get(pid)
    assert project.committed_usd == pytest.approx(total) and project.committed_usd <= project.approved_budget_usd + 1e-6
    assert {round(s.committed_usd, 4) for s in await StudioSpend.find_all().to_list()} == {round(total, 4)}


async def test_caps_hold_under_parallel_requests(studio, paid, monkeypatch):
    monkeypatch.setattr(studio_settings, "STUDIO_USER_DAILY_CAP_USD", 1.0)
    pid = await studio.project()
    await (await StudioProject.get(pid)).set({"approved_budget_usd": 100})
    results = await asyncio.gather(*(budget.reserve(pid, "u", 0.3) for _ in range(8)), return_exceptions=True)
    held = [r for r in results if isinstance(r, list)]
    assert len(held) == 3 and all(isinstance(r, budget.BudgetError) for r in results if r not in held)
    assert (await StudioProject.get(pid)).committed_usd == pytest.approx(0.9), "refused holds are given back"
    await budget.settle(pid, held[0], 0.3, 0)
    assert (await StudioProject.get(pid)).committed_usd == pytest.approx(0.6)


async def test_generation_is_off_without_the_switch(studio, monkeypatch):
    monkeypatch.setattr(studio_settings, "FAL_KEY", "k")
    monkeypatch.setattr(studio_settings, "STUDIO_SIMULATED_GENERATION", False)
    pid = await studio.project()
    data = await studio.tell(pid, "Create a 12 second cinematic video of a beach")
    assert not data["quote"]["ready"] and "isn't connected" in data["project"]["messages"][-1]["text"]
    assert (await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": 99})).status_code == 503
    with pytest.raises(budget.BudgetError):
        await budget.reserve(pid, "u", 0.01)


async def test_uncharged_failure_is_refunded_and_falls_back(studio, paid):
    pid = await studio.project()
    data = await studio.tell(pid, "A photo of a quiet beach")
    SimulatedProvider.fail_next = [ProviderError("refused")]
    await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": data["quote"]["total_usd"]})
    await studio.work()
    rows = await StudioGeneration.find_all().to_list()
    assert sorted(r.state for r in rows) == ["failed", "succeeded"]
    assert (await StudioProject.get(pid)).committed_usd == pytest.approx(data["quote"]["total_usd"]), "only the shot that worked is counted"


async def test_possibly_charged_failure_is_not_repeated(studio, paid):
    pid = await studio.project()
    data = await studio.tell(pid, "A photo of a quiet beach")
    SimulatedProvider.fail_next = [ProviderError("fal could not be reached.", charged=True)]
    await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": data["quote"]["total_usd"]})
    await studio.work()
    job = (await StudioJob.find_all().to_list())[0]
    assert job.state == "failed" and "may have been billed" in job.error and len(SimulatedProvider.submissions) == 1


async def test_modes_and_circuit_breaker(studio, paid):
    async def pick(mode, **kw):
        options = await router.choose(**{"task": "text_to_video", "mode": mode, "aspect": "9:16", "seconds": 5, "width": 1080, "height": 1920, "references": 0, **kw})
        return options[0] if options else None

    cheap, best = await pick("economy"), await pick("cinematic")
    assert (cheap.model.id, cheap.resolution, cheap.estimate_usd) == ("wan-2.7-text", "720p", 0.5)
    assert (best.model.id, best.resolution, best.estimate_usd) == ("kling-4-text", "1080p", 1.175)
    assert await pick("economy", seconds=40) is None
    for _ in range(3):
        await router.record("wan-2.7-text", False)
    assert (await pick("economy")).model.id == "kling-4-text"
    await router.record("wan-2.7-text", True)
    assert (await pick("economy")).model.id == "wan-2.7-text"


async def test_ai_changes_to_people_need_consent(studio, files):
    pid = await studio.project()
    asset = await studio.add(pid, files.photo)
    await studio.tell(pid, "use this photo")
    await studio.tell(pid, "give her a black jacket")
    blocked = await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": 0})
    assert blocked.status_code == 422 and "agreed" in blocked.json()["detail"]
    await studio.client.patch(f"/studio/projects/{pid}/assets/{asset['id']}", json={"consent_confirmed": True})
    assert (await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": 0})).status_code == 202


# -- jobs -------------------------------------------------------------------


async def test_a_dead_worker_is_replaced_and_nothing_is_paid_twice(studio, paid):
    pid = await studio.project()
    data = await studio.tell(pid, "A photo of a quiet beach")
    await studio.client.post(f"/studio/projects/{pid}/generate", json={"approve_usd": data["quote"]["total_usd"]})
    job = await jobs.claim("crashed")
    version = await projects.head(await StudioProject.get(pid))
    # The first worker got as far as submitting, then died.
    import threading
    scene = version.timeline.scenes[0]
    real = generate._collect

    async def die(*args):
        raise SystemExit

    generate._collect = die
    try:
        with pytest.raises(SystemExit):
            await generate.make_scene(await StudioProject.get(pid), version.timeline, scene, threading.Event())
    finally:
        generate._collect = real
    assert await jobs.claim("other") is None, "the lease protects a job in progress"
    await job.set({"lease_until": utcnow() - timedelta(seconds=1)})
    await studio.work()
    assert (await StudioJob.get(job.id)).state == "succeeded" and len(SimulatedProvider.submissions) == 1


async def test_same_request_makes_one_job(studio, files):
    pid = await studio.project()
    await studio.add(pid, files.photo)
    await studio.tell(pid, "warm this photo up")
    for _ in range(3):
        assert (await studio.client.post(f"/studio/projects/{pid}/render", json={"quality": "preview"})).status_code == 202
    assert await StudioJob.find_all().count() == 1


async def test_cancelling(studio, files):
    pid = await studio.project()
    await studio.add(pid, files.product, "product")
    data = await studio.tell(pid, "30 second product ad")
    data = (await studio.client.post(f"/studio/projects/{pid}/jobs/{data['jobs'][0]['id']}/cancel")).json()
    assert data["jobs"][0]["state"] == "cancelled" and await studio.work() == 0
    await studio.client.post(f"/studio/projects/{pid}/render", json={"quality": "preview"})
    running = asyncio.create_task(jobs.work_once("w"))
    await asyncio.sleep(1)
    await studio.client.post(f"/studio/projects/{pid}/jobs/{data['jobs'][0]['id']}/cancel")
    await asyncio.wait_for(running, 10)
    job = await StudioJob.get(data["jobs"][0]["id"])
    assert job.state == "cancelled" and not (await studio.client.get(f"/studio/projects/{pid}")).json()["renders"]


async def test_poison_jobs_stop(studio, files, monkeypatch):
    pid = await studio.project()
    await studio.add(pid, files.photo)
    await studio.tell(pid, "warm this photo up")

    async def boom(*args):
        raise RuntimeError("internal detail")

    monkeypatch.setattr(jobs, "_render", boom)
    for _ in range(3):
        await studio.db["studio_jobs"].update_many({}, {"$set": {"run_after": utcnow() - timedelta(seconds=1)}})
        await jobs.work_once()
    job = (await StudioJob.find_all().to_list())[0]
    assert job.state == "failed" and job.attempts == 3 and "internal detail" not in job.error


async def test_deleting_a_project_removes_its_files(studio, files):
    pid = await studio.project()
    await studio.add(pid, files.photo)
    await studio.tell(pid, "warm this photo up")
    await studio.work()
    assert any(studio_settings.files_dir.rglob("*.jpg"))
    assert (await studio.client.delete(f"/studio/projects/{pid}")).status_code == 204
    assert not any(studio_settings.files_dir.rglob("*.jpg"))


# -- provider contracts, against recorded shapes from the providers' docs ----


def request(task, refs=()):
    return GenRequest(task=task, prompt="p", width=720, height=1280, aspect="9:16", seconds=5, resolution="720p", seed=7, references=list(refs))


async def test_fal_contract(monkeypatch, files):
    monkeypatch.setattr(studio_settings, "FAL_KEY", "k")
    body = fal.build_input("fal-ai/wan/v2.7/image-to-video", request("image_to_video", [(files.photo, "image/jpeg")]))
    assert body["image_url"].startswith("data:image/jpeg;base64,") and "aspect_ratio" not in body and body["enable_safety_checker"]
    assert "start_image_url" in fal.build_input("kling/v4/image-to-video", request("image_to_video", [(files.photo, "image/jpeg")]))
    assert fal.build_input("fal-ai/flux-2", request("text_to_image"))["image_size"] == {"width": 720, "height": 1280}
    seen = []

    def answer(r: httpx.Request) -> httpx.Response:
        seen.append((r.method, str(r.url), r.headers["authorization"]))
        base = "https://queue.fal.run/kling/v4/requests/1"
        if r.method == "POST":
            return httpx.Response(200, json={"request_id": "1", "status_url": f"{base}/status", "response_url": base, "cancel_url": f"{base}/cancel"})
        if r.url.path.endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED" if len(seen) > 2 else "IN_PROGRESS"})
        return httpx.Response(200, json={"video": {"url": "https://v3.fal.media/files/x.mp4"}})

    real = httpx.AsyncClient
    monkeypatch.setattr(fal.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer)))
    provider = fal.FalProvider()
    ref = await provider.submit("kling/v4/text-to-video", request("text_to_video"))
    assert (await provider.poll(ref)).state == "waiting"
    done = await provider.poll(ref)
    assert done.state == "done" and done.url.endswith("x.mp4") and seen[0][2] == "Key k"
    with pytest.raises(ProviderError):
        await provider.poll({"status_url": "https://evil.example/status"})


async def test_gemini_contract(monkeypatch):
    body = gemini.build_body("gemini-omni-1.2-flash", request("text_to_video"))
    assert body["response_format"] == {"type": "video", "resolution": "720p", "aspect_ratio": "9:16", "duration": "5s"} and body["background"] and body["store"]
    spoken_request = request("text_to_video")
    spoken_request.prompt = 'A presenter says: "Welcome to Melbourne."'
    spoken = gemini.build_body("gemini-omni-1.2-flash", spoken_request)
    assert "No dialogue" not in spoken["input"][-1]["text"]
    silent = gemini.build_body("gemini-omni-1.2-flash", request("text_to_video"))
    assert silent["input"][-1]["text"].endswith("No dialogue.")
    hd = request("text_to_video")
    hd.resolution = "1080p"
    assert gemini.build_body("gemini-omni-1.2-flash", hd)["response_format"]["delivery"] == "uri"
    replies = iter([
        {"id": "v1_a", "status": "in_progress"}, {"id": "v1_a", "status": "in_progress"},
        {"status": "completed", "steps": [{"type": "model_output", "content": [{"type": "video", "data": "AAAA"}]}]}, {"status": "completed", "steps": []},
    ])
    real = httpx.AsyncClient
    monkeypatch.setattr(gemini.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=next(replies)))))
    provider = gemini.GeminiProvider()
    ref = await provider.submit("gemini-omni-1.2-flash", request("text_to_video"))
    assert (await provider.poll(ref)).state == "waiting" and (await provider.poll(ref)).data == b"\x00\x00\x00"
    with pytest.raises(ProviderError):
        await provider.poll(ref)


async def test_results_only_come_from_the_provider(tmp_path):
    for url in ("http://v3.fal.media/x", "https://169.254.169.254/latest", "https://fal.media.evil.com/x", "file:///etc/passwd"):
        with pytest.raises(ProviderError):
            await download(url, tmp_path / "x", fal.HOSTS)


async def test_registry_is_valid():
    assert len({m.id for m in router.registry()}) == len(router.registry())
    assert all(m.docs.startswith("https://") for m in router.registry() if m.provider != "simulated")
