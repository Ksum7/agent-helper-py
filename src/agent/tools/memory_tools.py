from typing import Literal

from langchain_core.tools import tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.memory.service import memory_service
from src.models import MemoryType


def build_memory_tools(user_id: str, db: AsyncSession):
    """Return bound memory tools for the given user and db session."""

    @tool
    async def remember_info(
        key: str,
        value: str,
        type: Literal["FACT", "PREFERENCE", "TASK", "EPISODE", "NOTE"] = "FACT",
    ) -> str:
        """Save important information to long-term memory. Use proactively when the user
        shares facts, preferences, tasks, or decisions worth keeping across sessions.

        Args:
            key: Short unique identifier (e.g. "user_name", "project_deadline").
            value: The information to store.
            type: Memory type — FACT (objective info), PREFERENCE (user likes/dislikes),
                  TASK (todo/action item), EPISODE (notable conversation event), NOTE (general).
        """
        memory_type = MemoryType(type)
        await memory_service.remember(user_id, key, value, memory_type, db)
        return f'Remembered [{type}]: "{key}" = "{value}"'

    @tool
    async def recall_info(query: str) -> str:
        """Search long-term memory for previously saved information.
        Use for queries not already answered by injected background memories.

        Args:
            query: Search term or question to look up in memory.
        """
        results = await memory_service.recall(user_id, query, db)
        if not results:
            return "No memories found for that query."
        return "\n".join(
            f"[{int(m.score * 100)}%][{m.type.value}] {m.key}: {m.value}"
            for m in results
        )

    @tool
    async def forget_info(key: str) -> str:
        """Delete a specific memory by its key.
        Use when the user explicitly asks to forget something.

        Args:
            key: Key of the memory to delete.
        """
        try:
            await memory_service.forget(user_id, key, db)
            return f'Forgotten: "{key}"'
        except Exception:
            return f'No memory found with key "{key}"'

    return [remember_info, recall_info, forget_info]
