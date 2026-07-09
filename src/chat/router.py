import json
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import CurrentUser
from src.chat.service import stream_chat
from src.database import get_db
from src.models import ChatSession, Message

router = APIRouter(prefix="/chat", tags=["chat"])
logger = logging.getLogger(__name__)


class CreateSessionDto(BaseModel):
    title: str


class UpdateSessionDto(BaseModel):
    title: str


class SendMessageDto(BaseModel):
    content: str


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


@router.post("/sessions", status_code=201)
async def create_session(
    dto: CreateSessionDto, user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    session = ChatSession(user_id=user.id, title=dto.title)
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return {
        "id": session.id,
        "title": session.title,
        "userId": session.user_id,
        "createdAt": session.created_at,
    }


@router.get("/sessions")
async def get_sessions(user: CurrentUser, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ChatSession)
        .where(ChatSession.user_id == user.id)
        .order_by(ChatSession.created_at.desc())
    )
    sessions = result.scalars().all()
    return [
        {
            "id": s.id,
            "title": s.title,
            "userId": s.user_id,
            "createdAt": s.created_at,
        }
        for s in sessions
    ]


@router.get("/sessions/{session_id}")
async def get_session(session_id: str, user: CurrentUser, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == user.id
        )
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return {
        "id": session.id,
        "title": session.title,
        "userId": session.user_id,
        "createdAt": session.created_at,
    }


@router.patch("/sessions/{session_id}")
async def update_session(
    session_id: str,
    dto: UpdateSessionDto,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == user.id
        )
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    session.title = dto.title
    await db.commit()
    await db.refresh(session)
    return {
        "id": session.id,
        "title": session.title,
        "userId": session.user_id,
        "createdAt": session.created_at,
    }


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(
    session_id: str, user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == user.id
        )
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    # Delete messages, then session
    msgs = await db.execute(
        select(Message).where(
            Message.session_id == session_id, Message.user_id == user.id
        )
    )
    for msg in msgs.scalars().all():
        await db.delete(msg)

    await db.delete(session)
    await db.commit()


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


@router.get("/sessions/{session_id}/messages")
async def get_messages(
    session_id: str, user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    session_result = await db.execute(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == user.id
        )
    )
    if not session_result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    result = await db.execute(
        select(Message)
        .where(Message.session_id == session_id, Message.user_id == user.id)
        .order_by(Message.created_at.asc())
    )
    messages = result.scalars().all()
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "events": m.events,
            "sessionId": m.session_id,
            "userId": m.user_id,
            "createdAt": m.created_at,
        }
        for m in messages
    ]


@router.post("/sessions/{session_id}/messages")
async def send_message(
    session_id: str,
    dto: SendMessageDto,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    session_result = await db.execute(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == user.id
        )
    )
    if not session_result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    async def event_generator():
        try:
            async for event in stream_chat(user.id, session_id, dto.content, db):
                payload = {"type": event.type, "content": event.content}
                if event.name:
                    payload["name"] = event.name
                if event.args is not None:
                    payload["args"] = event.args
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as exc:
            logger.error("SSE stream error: %s", exc, exc_info=True)
            error_payload = {"type": "error", "content": str(exc)}
            yield f"data: {json.dumps(error_payload)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
