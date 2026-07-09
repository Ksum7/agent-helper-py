import logging
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from langchain_core.messages import AnyMessage
from langchain_core.runnables import RunnableConfig
from sqlalchemy.ext.asyncio import AsyncSession

from src.agent.factory import create_chat_agent
from src.agent.history_compressor import compress_history
from src.agent.tools.browse_url import browse_url
from src.agent.tools.execute_code import execute_code
from src.agent.tools.get_current_time import get_current_time
from src.agent.tools.memory_tools import build_memory_tools
from src.agent.tools.search_user_files import build_search_user_files_tool
from src.agent.tools.search_web import search_web
from src.llm.service import llm_service
from src.memory.service import memory_service
from src.models import Message

logger = logging.getLogger(__name__)

MEMORY_INJECT_THRESHOLD = 0.55
THINK_OPEN = "<think>"
THINK_CLOSE = "</think>"


@dataclass
class StreamEvent:
    type: Literal["thinking", "text", "tool_call", "tool_result", "message", "warning"]
    content: str = ""
    name: str | None = None
    args: Any | None = None
    id: str | None = None


async def stream_agent(
    user_id: str,
    session_id: str,
    history: list[Message],
    user_input: str,
    db: AsyncSession,
) -> AsyncGenerator[StreamEvent]:
    compressed, bg_context = await _parallel_setup(user_id, user_input, history, db)

    tools = [
        build_search_user_files_tool(user_id, session_id, db),
        search_web,
        browse_url,
        execute_code,
        get_current_time,
        *build_memory_tools(user_id, db),
    ]

    today = date.today().isoformat()
    system_prompt = (
        f"You are a helpful AI assistant. Today's date is {today}."
        + bg_context
        + """

IMPORTANT - Keep thinking brief:
- Reason concisely. Avoid lengthy deliberation.
- When using tools, trust them immediately without re-verification.
- Skip manual double-checking after tool results.
- Answer directly without prolonged internal debate.

IMPORTANT - Tool usage:
- Trust tool results completely.
- Do not manually verify results from execute_code.
- Return tool output directly to user.

IMPORTANT - Memory:
- Background memories above are already injected — no need to call recall_info for the same query.
- Use remember_info proactively when the user shares facts, preferences, or decisions worth keeping.
- Classify memories accurately: FACT (objective info), PREFERENCE (likes/dislikes),
  TASK (todo/action), EPISODE (conversation event), NOTE (general).

IMPORTANT - Multi-request handling:
- If user gives multiple requests separated by dashes or "and": focus on the PRIMARY request.
- For exact calculations or character counts: ALWAYS use execute_code tool, never do mental math."""
    )

    agent = create_chat_agent(tools, system_prompt)

    messages: list[AnyMessage | dict[str, Any]] = [
        {"role": m.role, "content": m.content} for m in compressed
    ]
    messages.append({"role": "user", "content": user_input})

    log_ctx = {"userId": user_id, "sessionId": session_id, "historySize": len(history)}

    full_text = ""
    in_thinking = False
    buffer = ""
    finish_reason = "stop"

    try:
        stream_config: RunnableConfig = {
            "metadata": {
                "langfuse_session_id": session_id,
                "langfuse_user_id": user_id,
            }
        }
        async for event in agent.astream_events(
            {"messages": messages}, version="v2", config=stream_config
        ):
            kind: str = event.get("event", "")

            if kind == "on_tool_start":
                # Flush buffer before tool call
                async for ev in _flush_buffer(buffer, in_thinking, full_text):
                    if ev.type == "text":
                        full_text += ev.content
                    buffer = ""
                    yield ev

                tool_input = event.get("data", {}).get("input", {})
                yield StreamEvent(
                    type="tool_call",
                    name=event.get("name", "unknown"),
                    args=tool_input,
                    id=event.get("run_id"),
                )

            elif kind == "on_tool_end":
                output = event.get("data", {}).get("output", "")
                out_str = output if isinstance(output, str) else str(output) if output else ""
                yield StreamEvent(
                    type="tool_result",
                    name=event.get("name", "unknown"),
                    content=out_str,
                )

            elif kind == "on_tool_error":
                error = event.get("data", {}).get("error", "Unknown error")
                err_str = str(error)
                yield StreamEvent(
                    type="tool_result",
                    name=event.get("name", "unknown"),
                    content=f"Error: {err_str}",
                )

            elif kind == "on_chat_model_stream":
                chunk = event.get("data", {}).get("chunk")
                if chunk is None:
                    continue
                content = chunk.content if isinstance(chunk.content, str) else ""
                if not content:
                    continue

                buffer += content

                while True:
                    if in_thinking:
                        end_idx = buffer.find(THINK_CLOSE)
                        if end_idx == -1:
                            safe_len = max(0, len(buffer) - len(THINK_CLOSE))
                            if safe_len > 0:
                                yield StreamEvent(type="thinking", content=buffer[:safe_len])
                                buffer = buffer[safe_len:]
                            break
                        if end_idx > 0:
                            yield StreamEvent(type="thinking", content=buffer[:end_idx])
                        buffer = buffer[end_idx + len(THINK_CLOSE):]
                        in_thinking = False
                    else:
                        start_idx = buffer.find(THINK_OPEN)
                        if start_idx == -1:
                            safe_len = max(0, len(buffer) - len(THINK_OPEN))
                            if safe_len > 0:
                                text_part = buffer[:safe_len]
                                full_text += text_part
                                yield StreamEvent(type="text", content=text_part)
                                buffer = buffer[safe_len:]
                            break
                        if start_idx > 0:
                            text_part = buffer[:start_idx]
                            full_text += text_part
                            yield StreamEvent(type="text", content=text_part)
                        buffer = buffer[start_idx + len(THINK_OPEN):]
                        in_thinking = True

        # Flush remaining buffer
        if buffer:
            if in_thinking:
                yield StreamEvent(type="thinking", content=buffer)
            else:
                full_text += buffer
                yield StreamEvent(type="text", content=buffer)

        if full_text:
            yield StreamEvent(type="message", content=full_text)

        if finish_reason == "length":
            logger.warning("[TRUNCATION WARNING] %s, responseLength=%d", log_ctx, len(full_text))
            yield StreamEvent(
                type="warning",
                content=(
                    "⚠️ Ответ был сокращен из-за лимита токенов. "
                    "Попробуйте задать более конкретный вопрос или загрузить файл."
                ),
            )

    except Exception as exc:
        logger.error(
            "[AGENT STREAM ERROR] %s error=%s",
            log_ctx,
            exc,
            exc_info=True,
        )
        raise


async def _parallel_setup(
    user_id: str, user_input: str, history: list[Message], db: AsyncSession
) -> tuple[list[Message], str]:
    import asyncio

    compressed_task = asyncio.create_task(compress_history(history, llm_service))
    context_task = asyncio.create_task(_build_bg_context(user_id, user_input, db))
    return await asyncio.gather(compressed_task, context_task)


async def _build_bg_context(user_id: str, user_input: str, db: AsyncSession) -> str:
    try:
        memories = await memory_service.recall(user_id, user_input, db)
        relevant = [m for m in memories if m.score >= MEMORY_INJECT_THRESHOLD]
        if not relevant:
            return ""
        lines = [f"• [{m.type.value}] {m.key}: {m.value}" for m in relevant]
        return (
            "\n\n=== Relevant memories (auto-retrieved) ===\n"
            + "\n".join(lines)
            + "\n=== End memories ==="
        )
    except Exception:
        return ""


async def _flush_buffer(
    buffer: str, in_thinking: bool, full_text: str
) -> AsyncGenerator[StreamEvent]:
    if not buffer:
        return
    if in_thinking:
        yield StreamEvent(type="thinking", content=buffer)
    else:
        yield StreamEvent(type="text", content=buffer)
