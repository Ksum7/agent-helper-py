from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from src.config import settings
from src.llm.callbacks import get_langfuse_handlers

THINK_OPEN = "<think>"
THINK_CLOSE = "</think>"


def _strip_thinking(text: str) -> str:
    result = text
    while THINK_OPEN in result:
        start = result.find(THINK_OPEN)
        end = result.find(THINK_CLOSE, start)
        if end == -1:
            result = result[:start]
            break
        result = result[:start] + result[end + len(THINK_CLOSE):]
    return result


class LlmService:
    def __init__(self) -> None:
        self._model = ChatOpenAI(
            model=settings.LLM_MODEL,
            api_key="sk-not-needed",
            base_url=settings.LLM_URL,
            temperature=0.1,
            max_tokens=600,
            callbacks=get_langfuse_handlers(),
        )

    async def summarize(self, text: str, max_words: int = 150) -> str:
        truncated = text[:6000]
        response = await self._model.ainvoke([
            HumanMessage(
                content=(
                    f"/nothink Summarize the following document in {max_words} words or less. "
                    "Focus on the main topic, key facts, and important details. "
                    f"Write in plain text without headers.\n\n{truncated}"
                )
            )
        ])
        raw = response.content if isinstance(response.content, str) else str(response.content)
        return _strip_thinking(raw).strip()

    async def compress_conversation(self, messages: list[dict]) -> str:
        formatted = "\n\n".join(
            f"{'User' if m['role'] == 'user' else 'Assistant'}: {m['content']}"
            for m in messages
        )
        response = await self._model.ainvoke([
            HumanMessage(
                content=(
                    "/nothink Summarize this conversation in 5-7 sentences. "
                    "Preserve: key facts the user mentioned, decisions made, "
                    "tasks discussed, user preferences. "
                    f"Write in third person.\n\n{formatted[:4000]}"
                )
            )
        ])
        raw = response.content if isinstance(response.content, str) else str(response.content)
        return _strip_thinking(raw).strip()


llm_service = LlmService()
