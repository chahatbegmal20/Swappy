"""Studio tests use a real FFmpeg, an in-memory MongoDB and the simulated provider. No network, no spend."""
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from beanie import init_beanie
from fastapi import FastAPI
from mongomock_motor import AsyncMongoMockClient

from apps.api.core.config import settings
from apps.api.core.security import get_current_user
from apps.api.models.database import User
from apps.api.routers import studio as studio_router
from apps.api.studio import jobs, llm
from apps.api.studio.config import studio_settings
from apps.api.studio.documents import STUDIO_DOCUMENTS
from apps.api.studio.providers.simulated import SimulatedProvider

if not shutil.which("ffmpeg"):
    pytest.skip("FFmpeg is needed for Studio tests", allow_module_level=True)


def make(path: Path, *args: str) -> Path:
    if not path.exists():
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args, str(path)], check=True, stdin=subprocess.DEVNULL)
    return path


@pytest.fixture(scope="session")
def files(tmp_path_factory) -> SimpleNamespace:
    """Small media with known properties, so results can be measured against them."""
    root = tmp_path_factory.mktemp("media")
    # Speech stand-in: tone bursts at 0-1.5, 3-4.5 and 6-7.5 seconds, silence between them.
    bursts = "aevalsrc=exprs='0.4*sin(2*PI*320*t)*lt(mod(t,3),1.5)':s=48000:d=8"
    return SimpleNamespace(
        talk=make(root / "talk.mp4", "-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=8", "-f", "lavfi", "-i", bursts,
                  "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"),
        wide=make(root / "wide.mp4", "-f", "lavfi", "-i", "mandelbrot=s=1280x720:r=30", "-t", "4", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"),
        photo=make(root / "photo.jpg", "-f", "lavfi", "-i", "color=c=0x8090A0:s=1500x1000:d=1", "-vf", "drawbox=x=500:y=300:w=500:h=400:c=0xB05030:t=fill", "-frames:v", "1", "-update", "1"),
        product=make(root / "product.png", "-f", "lavfi", "-i", "color=c=0x2060A0:s=1200x1200:d=1", "-vf", "drawbox=x=400:y=200:w=400:h=800:c=0xE0C040:t=fill", "-frames:v", "1", "-update", "1"),
        reference=make(root / "reference.mp4", "-f", "lavfi", "-i", "color=c=red:s=640x360:r=30:d=1", "-f", "lavfi", "-i", "color=c=white:s=640x360:r=30:d=2",
                       "-f", "lavfi", "-i", "color=c=blue:s=640x360:r=30:d=1", "-filter_complex", "[0][1][2]concat=n=3:v=1", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"),
        music=make(root / "music.wav", "-f", "lavfi", "-i", "sine=frequency=220:r=48000:d=6"),
    )


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def studio(tmp_path, monkeypatch):
    """A client for the Studio API, with helpers to switch user and run queued jobs."""
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    for name, value in {
        "STUDIO_DIR": str(tmp_path / "studio"), "STUDIO_WORKER": True, "STUDIO_SIMULATED_GENERATION": True, "STUDIO_PAID_GENERATION": False,
        "FAL_KEY": "", "GEMINI_API_KEY": "", "STUDIO_MONTHLY_CAP_USD": 0, "STUDIO_USER_DAILY_CAP_USD": 0, "STUDIO_MAX_ACTIVE_JOBS": 2,
        "STUDIO_MODEL_DISCOVERY": False, "STUDIO_MUSIC_DISCOVERY": False,
    }.items():
        monkeypatch.setattr(studio_settings, name, value)
    SimulatedProvider.fail_next = []
    SimulatedProvider.submissions = []
    db = AsyncMongoMockClient()["test"]
    await init_beanie(database=db, document_models=[User, *STUDIO_DOCUMENTS])
    users = {}
    for name in ("ana", "ben"):
        users[name] = User(email=f"{name}@example.com", name=name.title(), subscription_plan="platinum")
        await users[name].insert()
    app = FastAPI()
    app.include_router(studio_router.router, prefix="/api/v1")
    state = SimpleNamespace(user=users["ana"], users=users, db=db)
    app.dependency_overrides[get_current_user] = lambda: state.user
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1") as client:

        async def project(mode="economy") -> str:
            return (await client.post("/studio/projects", json={"title": "Test", "mode": mode})).json()["project"]["id"]

        async def add(project_id, path, role="footage", consent=False):
            response = await client.post(
                f"/studio/projects/{project_id}/assets", files={"file": (path.name, path.read_bytes(), "application/octet-stream")},
                data={"role": role, "consent_confirmed": str(consent).lower()})
            assert response.status_code == 201, response.text
            return response.json()

        async def tell(project_id, text):
            response = await client.post(f"/studio/projects/{project_id}/messages", json={"text": text})
            assert response.status_code == 200, response.text
            return response.json()

        async def work(limit=10):
            count = 0
            while count < limit and await jobs.work_once():
                count += 1
            return count

        async def finished(project_id):
            """The latest successful render of the current version, as a local file."""
            data = (await client.get(f"/studio/projects/{project_id}")).json()
            job = next(j for j in data["jobs"] if j["kind"] == "render" and j["version_id"] == data["version"]["id"])
            assert job["state"] == "succeeded", job
            from apps.api.studio import store
            from apps.api.studio.documents import StudioAsset
            return data, job, await store.fetch(await StudioAsset.get(job["result"]["asset_ids"][0]))

        state.client, state.project, state.add, state.tell, state.work, state.finished = client, project, add, tell, work, finished
        yield state


@pytest.fixture
def transcript(monkeypatch):
    """Word timings matching the tone bursts in `talk`. Stands in for Whisper."""
    from apps.api.studio.schemas import Word

    async def fake(user, source):
        said = ["Stop", "scrolling", "now.", "This", "really", "works.", "Try", "it", "today."]
        return [Word(text=w, start=(i // 3) * 3 + (i % 3) * 0.5, end=(i // 3) * 3 + (i % 3) * 0.5 + 0.45) for i, w in enumerate(said)]

    monkeypatch.setattr(llm, "transcribe", fake)
