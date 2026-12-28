"""Studio Agents HTTP API — shared free Groq key on the API host."""
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response

from apps.api.ai import entitlements, router as ai_router
from apps.api.core.config import settings
from apps.api.core.security import get_current_user
from apps.api.models.database import User, utcnow
from apps.api.models.schemas import (
    AgentChatRequest,
    AgentChatResponse,
    AgentModelInfo,
    AgentSettingsUpdate,
    AgentStatusResponse,
    AgentThreadResponse,
)
from apps.api.services.file_store import content_disposition
from apps.api.services import agent_service

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("/models", response_model=list[AgentModelInfo])
async def list_models(current_user: User = Depends(get_current_user)):
    ent = entitlements.for_user(current_user)
    if not ent.choose_model:
        return []
    seen = await ai_router.available_ids("groq")
    return [
        AgentModelInfo(id=m.id, label=m.label, best_for=m.note)
        for m in entitlements.chat_models(ent) if seen is None or m.id in seen
    ]


@router.get("/status", response_model=AgentStatusResponse)
async def agent_status(current_user: User = Depends(get_current_user)):
    return AgentStatusResponse(**agent_service.status_payload(current_user))


@router.put("/settings", response_model=AgentStatusResponse)
async def update_agent_settings(
    body: AgentSettingsUpdate,
    current_user: User = Depends(get_current_user),
):
    if body.preferred_model is not None:
        if not entitlements.for_user(current_user).choose_model:
            raise HTTPException(status_code=403, detail="Choosing an AI model needs Platinum or above.")
        model = entitlements.require_chat_model(current_user, body.preferred_model).id
        await current_user.set({"preferred_agent_model": model, "updated_at": utcnow()})
    return AgentStatusResponse(**agent_service.status_payload(current_user))


@router.get("/thread", response_model=AgentThreadResponse)
async def current_thread(current_user: User = Depends(get_current_user)):
    return AgentThreadResponse(**await agent_service.current_thread_payload(current_user))


@router.post("/thread/clear", response_model=AgentThreadResponse)
async def clear_thread(current_user: User = Depends(get_current_user)):
    await agent_service.clear_current_thread(current_user)
    return AgentThreadResponse(thread_id=None, project_id=None, messages=[])


@router.get("/files/{file_id}")
async def download_agent_file(
    file_id: str,
    current_user: User = Depends(get_current_user),
):
    data, mime, filename = await agent_service.read_agent_file(current_user, file_id)
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": content_disposition(filename)},
    )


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


async def _read_upload(upload: UploadFile | None, limit: int) -> bytes | None:
    if upload is None:
        return None
    data = await upload.read(limit + 1)
    if not data:
        return None
    if len(data) > limit:
        return None
    return data


@router.post("/chat/media", response_model=AgentChatResponse)
async def agent_chat_media(
    message: str = Form("Look at this media and tell me the next change."),
    project_id: Optional[str] = Form(None),
    model: Optional[str] = Form(None),
    thread_id: Optional[str] = Form(None),
    include_trends: bool = Form(True),
    filename: str = Form(""),
    mime: str = Form(""),
    duration_seconds: Optional[float] = Form(None),
    file: Optional[UploadFile] = File(None),
    still: Optional[UploadFile] = File(None),
    current_user: User = Depends(get_current_user),
):
    """Chat about a video, movie, audio file, or image using free Groq models."""
    entitlements.require_chat_model(current_user, model or None)
    api_key = settings.resolve_agent_api_key()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Studio Agents is not configured. Set GROQ_API_KEY on the API "
                "(free key from https://console.groq.com/keys)."
            ),
        )
    spoken_name = filename or (file.filename if file else "") or "media"
    file_bytes = await _read_upload(file, int(settings.AGENT_MEDIA_MAX_BYTES))
    still_bytes = await _read_upload(still, 4 * 1024 * 1024)
    note, image, image_mime, forced = await agent_service.prepare_media_turn(
        api_key,
        filename=spoken_name,
        mime=mime or (file.content_type if file else "") or "",
        file_bytes=file_bytes,
        still_bytes=still_bytes,
        duration_seconds=duration_seconds,
    )
    if file is not None and file_bytes is None:
        note = f"{note}; file was over 25 MB and was not sent to the model"
    attachment = None
    if file_bytes:
        attachment = (spoken_name, mime or (file.content_type if file else "") or "", file_bytes)
    result = await agent_service.chat(
        user=current_user,
        message=(message or "").strip() or "Look at this media and tell me the next change.",
        model=model,
        project_id=project_id or None,
        include_trends=include_trends,
        thread_id=thread_id or None,
        media_note=note,
        image_bytes=image,
        image_mime=image_mime,
        force_model=forced,
        attachment=attachment,
    )
    return AgentChatResponse(**result)
