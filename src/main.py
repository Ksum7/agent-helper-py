import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware

from src.auth.router import router as auth_router
from src.chat.router import router as chat_router
from src.chat.websocket import websocket_handler
from src.config import settings
from src.database import engine
from src.files.minio_service import minio_service
from src.files.qdrant_service import qdrant_service
from src.files.router import router as files_router
from src.memory.vector_memory import vector_memory_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initialising infrastructure...")
    await minio_service.ensure_bucket()
    await qdrant_service.ensure_collection()
    await vector_memory_service.ensure_collection()
    logger.info("Startup complete.")

    try:
        yield
    finally:
        if settings.LANGFUSE_PUBLIC_KEY:
            from langfuse import get_client

            get_client().flush()
        await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Agent Helper",
        description="Personal AI Assistant — FastAPI + LangGraph",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.CORS_ORIGIN],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_router)
    app.include_router(chat_router)
    app.include_router(files_router)

    @app.websocket("/ws")
    async def ws_endpoint(websocket: WebSocket):  # noqa: RUF029
        await websocket_handler(websocket)

    @app.get("/health", tags=["health"])
    async def health():
        return {"status": "ok"}

    return app


app = create_app()
