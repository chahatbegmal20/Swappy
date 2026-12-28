"""Free-prompt quota: undo cannot skip the limit, and a prompt is reserved before the model runs."""
import asyncio

import pytest
from fastapi import HTTPException

from apps.api.core.config import settings
from apps.api.models.database import User, utcnow
from apps.api.services import subscription_service
from apps.api.studio import llm

pytestmark = pytest.mark.anyio


async def _free_user(studio, uses=0):
    user = User(
        email=f"free-{uses}-{utcnow().timestamp()}@example.com",
        name="Free",
        subscription_plan="free",
        agent_trial_uses=uses,
        agent_trial_started_at=utcnow(),
    )
    await user.insert()
    studio.user = user
    return user


async def test_undo_on_an_empty_project_does_not_plan(studio):
    user = await _free_user(studio, uses=2)
    pid = await studio.project()
    response = await studio.client.post(f"/studio/projects/{pid}/messages", json={"text": "undo"})
    assert response.status_code == 409
    state = (await studio.client.get(f"/studio/projects/{pid}")).json()
    assert state["version"] is None
    stored = await User.get(user.id)
    assert stored.agent_trial_uses == 2


async def test_a_real_undo_does_not_spend_a_prompt(studio, files):
    user = await _free_user(studio)
    pid = await studio.project()
    await studio.add(pid, files.photo, "product")
    await studio.tell(pid, "Make a photo post from this product")
    await studio.tell(pid, "make it warmer")
    undone = await studio.client.post(f"/studio/projects/{pid}/messages", json={"text": "undo"})
    assert undone.status_code == 200, undone.text
    stored = await User.get(user.id)
    assert stored.agent_trial_uses == 2


async def test_parallel_reservations_cannot_exceed_the_free_prompts(studio):
    user = await _free_user(studio, uses=1)
    first = User.model_validate(user.model_dump())
    second = User.model_validate(user.model_dump())

    async def hold(who):
        try:
            return await subscription_service.reserve_trial_prompt(who)
        except HTTPException as exc:
            return exc.status_code

    results = await asyncio.gather(hold(first), hold(second))
    assert results.count(True) == 1 and results.count(402) == 1
    stored = await User.get(user.id)
    assert stored.agent_trial_uses == 2


async def test_the_last_reserved_prompt_can_still_use_the_model(studio, monkeypatch):
    user = await _free_user(studio, uses=1)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "test-key")
    assert await subscription_service.reserve_trial_prompt(user) is True
    assert subscription_service.groq_access(user) == "locked"
    assert llm.allowed(user) is True


async def test_caption_transcription_spends_a_free_prompt(studio, files, transcript, monkeypatch):
    user = await _free_user(studio)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "test-key")
    pid = await studio.project()
    await studio.add(pid, files.talk)
    planned = await studio.tell(pid, "Make a 6 second video from this clip")
    assert planned["version"]["timeline"]["scenes"]
    from apps.api.studio.documents import StudioAsset
    asset_id = planned["version"]["timeline"]["scenes"][0]["asset_id"]
    asset = await StudioAsset.get(asset_id)
    await asset.set({"transcript": None})
    edited = await studio.client.post(
        f"/studio/projects/{pid}/edits",
        json={"ops": [{"op": "set_captions", "enabled": True, "style": "clean"}]},
    )
    assert edited.status_code == 200, edited.text
    stored = await User.get(user.id)
    assert stored.agent_trial_uses == 2
    blocked = await studio.client.post(f"/studio/projects/{pid}/messages", json={"text": "make it warmer"})
    assert blocked.status_code == 402
