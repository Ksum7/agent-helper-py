import logging
from collections.abc import AsyncGenerator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.agent.service import StreamEvent, stream_agent
from src.models import Message

logger = logging.getLogger(__name__)


async def stream_chat(
    user_id: str,
    session_id: str,
    content: str,
    db: AsyncSession,
) -> AsyncGenerator[StreamEvent]:
    # Persist user message
    user_msg = Message(user_id=user_id, session_id=session_id, role="user", content=content)
    db.add(user_msg)
    await db.commit()

    # Load last 20 messages as history (includes the just-saved user message)
    result = await db.execute(
        select(Message)
        .where(Message.user_id == user_id, Message.session_id == session_id)
        .order_by(Message.created_at.asc())
        .limit(20)
    )
    history = list(result.scalars().all())

    reply = ""
    events: list[dict] = []

    async for event in stream_agent(user_id, session_id, history, content, db):
        if event.type == "message":
            reply = event.content
        else:
            events.append(
                {
                    "type": event.type,
                    "content": event.content,
                    **({"name": event.name} if event.name else {}),
                    **({"args": event.args} if event.args is not None else {}),
                }
            )
            yield event

    if reply:
        assistant_msg = Message(
            user_id=user_id,
            session_id=session_id,
            role="assistant",
            content=reply,
            events=events,
        )
        db.add(assistant_msg)
        await db.commit()
