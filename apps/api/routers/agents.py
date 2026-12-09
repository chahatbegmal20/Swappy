"""Studio Agents HTTP API — shared free Gemini key on the API host."""
from fastapi import APIRouter, Depends

from apps.api.core.security import get_current_user
from apps.api.models.database import User, utcnow
from apps.api.models.schemas import (
    AgentChatRequest,
    AgentChatResponse,
    AgentModelInfo,
    AgentSettingsUpdate,
    AgentStatusResponse,
)
from apps.api.services import agent_service

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("/models", response_model=list[AgentModelInfo])
async def list_models(current_user: User = Depends(get_current_user)):
    _ = current_user
    return [AgentModelInfo(**m) for m in agent_service.list_free_models()]


@router.get("/status", response_model=AgentStatusResponse)
async def agent_status(current_user: User = Depends(get_current_user)):
    return AgentStatusResponse(**agent_service.status_payload(current_user))


@router.put("/settings", response_model=AgentStatusResponse)
async def update_agent_settings(
    body: AgentSettingsUpdate,
    current_user: User = Depends(get_current_user),
):
    if body.preferred_model is not None:
        model = agent_service.resolve_model(body.preferred_model)
        current_user.preferred_agent_model = model
        current_user.updated_at = utcnow()
        await current_user.save()
    return AgentStatusResponse(**agent_service.status_payload(current_user))


@router.post("/chat", response_model=AgentChatResponse)
async def agent_chat(
    body: AgentChatRequest,
    current_user: User = Depends(get_current_user),
):
    result = await agent_service.chat(
        user=current_user,
        message=body.message,
        model=body.model,
        project_id=body.project_id,
        include_trends=body.include_trends,
        thread_id=body.thread_id,
    )
    return AgentChatResponse(**result)
