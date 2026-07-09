from langfuse.langchain import CallbackHandler

from src.config import settings


def get_langfuse_handlers() -> list:
    if not settings.LANGFUSE_PUBLIC_KEY:
        return []
    return [CallbackHandler()]
