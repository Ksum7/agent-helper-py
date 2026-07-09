from sqlalchemy.ext.asyncio import AsyncSession

from src.memory.vector_memory import MemoryResult, VectorMemoryService, vector_memory_service
from src.models import Memory, MemoryType


class MemoryService:
    def __init__(self, vector_memory: VectorMemoryService) -> None:
        self._vm = vector_memory

    async def remember(
        self, user_id: str, key: str, value: str, type_: MemoryType, db: AsyncSession
    ) -> None:
        await self._vm.remember(user_id, key, value, type_, db)

    async def recall(
        self, user_id: str, query: str, db: AsyncSession, limit: int = 5
    ) -> list[MemoryResult]:
        return await self._vm.recall(user_id, query, db, limit)

    async def forget(self, user_id: str, key: str, db: AsyncSession) -> None:
        await self._vm.forget(user_id, key, db)

    async def list_memories(self, user_id: str, db: AsyncSession) -> list[Memory]:
        return await self._vm.list_memories(user_id, db)


memory_service = MemoryService(vector_memory_service)
