from src.llm.service import LlmService
from src.models import Message

KEEP_RECENT = 8
COMPRESS_THRESHOLD = 15


async def compress_history(
    messages: list[Message], llm: LlmService
) -> list[Message]:
    """Compress old conversation history into a summary when it exceeds the threshold.

    The most recent KEEP_RECENT messages are always kept verbatim; older ones are
    replaced with an LLM-generated summary injected as a leading pseudo-system message.
    """
    if len(messages) <= COMPRESS_THRESHOLD:
        return messages

    to_summarize = messages[:-KEEP_RECENT]
    recent = messages[-KEEP_RECENT:]

    summary = await llm.compress_conversation(
        [{"role": m.role, "content": m.content} for m in to_summarize]
    )

    # Fabricate a pseudo-system Message (not persisted) to carry the summary
    summary_msg = Message(
        id="summary",
        role="system",
        content=f"[Earlier conversation summary]\n{summary}",
        session_id=to_summarize[0].session_id,
        user_id=to_summarize[0].user_id,
    )

    return [summary_msg, *recent]
