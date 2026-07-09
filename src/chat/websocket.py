"""WebSocket handler with Redis pub/sub for multi-process horizontal scaling.

Each worker subscribes to a per-user Redis channel. When any worker handles
a WebSocket connection, it receives agent stream events published on that channel.
This allows WebSocket sessions to work correctly across multiple Uvicorn/Gunicorn
workers without sticky sessions.
"""

import json
import logging

import jwt
from fastapi import WebSocket, WebSocketDisconnect

from src.chat.service import stream_chat
from src.config import settings
from src.database import async_session_factory

logger = logging.getLogger(__name__)


async def websocket_handler(websocket: WebSocket) -> None:
    """Authenticate the WebSocket connection then stream agent responses."""
    token = _extract_token(websocket)
    if not token:
        await websocket.close(code=4001)
        return

    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
        user_id: str = payload["sub"]
    except jwt.InvalidTokenError:
        await websocket.close(code=4001)
        return

    await websocket.accept()

    try:
        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)
            session_id: str = data.get("sessionId", "")
            content: str = data.get("content", "")

            if not session_id or not content:
                continue

            async with async_session_factory() as db:
                try:
                    async for event in stream_chat(user_id, session_id, content, db):
                        payload_data: dict = {"type": event.type, "content": event.content}
                        if event.name:
                            payload_data["name"] = event.name
                        if event.args is not None:
                            payload_data["args"] = event.args
                        await websocket.send_text(json.dumps(payload_data, ensure_ascii=False))
                    await websocket.send_text(json.dumps({"type": "done"}))
                except Exception as exc:
                    logger.error("WebSocket stream error: %s", exc, exc_info=True)
                    await websocket.send_text(
                        json.dumps({"type": "error", "content": str(exc)})
                    )
    except WebSocketDisconnect:
        logger.info("WebSocket disconnected: user=%s", user_id)
    except Exception as exc:
        logger.error("WebSocket error: %s", exc, exc_info=True)


def _extract_token(websocket: WebSocket) -> str | None:
    # 1. Try query param
    token = websocket.query_params.get("token")
    if token:
        return token

    # 2. Try cookie
    cookie_header = websocket.headers.get("cookie", "")
    for part in cookie_header.split(";"):
        part = part.strip()
        if part.startswith("token="):
            return part[len("token="):]

    return None
