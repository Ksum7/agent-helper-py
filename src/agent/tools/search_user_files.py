from typing import Literal

from langchain_core.tools import tool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.files.qdrant_service import qdrant_service
from src.models import FileRecord


def build_search_user_files_tool(user_id: str, session_id: str, db: AsyncSession):
    @tool
    async def search_user_files(
        query: str,
        limit: int = 5,
        scope: Literal["session", "all"] = "session",
    ) -> str:
        """Search through uploaded files using hybrid semantic + keyword search.
        Automatically expands to all user files if nothing found in the current session.
        Use scope="all" to search all files immediately.

        Args:
            query: Search query to find relevant content in files.
            limit: Max results (1-10, default 5).
            scope: "session" (default, auto-expands) or "all" to skip session filter.
        """
        limit = max(1, min(10, limit))
        explicit_all = scope == "all"
        search_session_id = None if explicit_all else session_id

        results = await _hybrid_search(query, limit, search_session_id, db)
        if results:
            return _format_results(results)

        if not explicit_all:
            expanded = await _hybrid_search(query, limit, None, db)
            if expanded:
                return (
                    "No results in the current session. Found in other sessions:\n\n"
                    + _format_results(expanded)
                )

        return await _no_results_hint(search_session_id, explicit_all, db)

    async def _hybrid_search(
        q: str, lim: int, sid: str | None, session: AsyncSession
    ) -> list[dict]:
        semantic_points, filename_rows = await _parallel_search(q, lim, sid, session)

        semantic = [
            {
                "file_id": str(p["payload"].get("fileId", "")),
                "filename": str(p["payload"].get("filename", "unknown")),
                "text": str(p["payload"].get("text", "")),
                "score": float(p["score"]),
            }
            for p in semantic_points
        ]

        by_name = [
            {
                "file_id": row.id,
                "filename": row.filename,
                "text": f"[Matched by filename: {row.filename}]",
                "score": 1.0,
            }
            for row in filename_rows
        ]

        return _merge_and_sort(semantic, by_name)

    async def _parallel_search(q: str, lim: int, sid: str | None, session: AsyncSession):
        import asyncio

        sem_task = asyncio.create_task(qdrant_service.search(user_id, q, lim, sid))
        name_task = asyncio.create_task(
            session.execute(
                select(FileRecord.id, FileRecord.filename)
                .where(
                    FileRecord.user_id == user_id,
                    *(([FileRecord.session_id == sid]) if sid else []),
                    FileRecord.filename.ilike(f"%{q}%"),
                )
                .limit(lim)
            )
        )
        sem_results, name_result = await asyncio.gather(sem_task, name_task)
        return sem_results, name_result.all()

    async def _no_results_hint(sid: str | None, all_scope: bool, session: AsyncSession) -> str:
        where = [FileRecord.user_id == user_id]
        if sid and not all_scope:
            where.append(FileRecord.session_id == sid)
        result = await session.execute(
            select(FileRecord.filename)
            .where(*where)
            .order_by(FileRecord.created_at.desc())
            .limit(10)
        )
        files = result.scalars().all()
        if not files:
            return "No files uploaded." if all_scope else "No files uploaded in this session."
        file_list = "\n".join(f"• {f}" for f in files)
        return f"No matching content found. Available files:\n{file_list}"

    return search_user_files


def _merge_and_sort(
    a: list[dict], b: list[dict]
) -> list[dict]:
    seen: set[str] = set()
    merged: list[dict] = []
    for item in [*b, *a]:
        key = f"{item['file_id']}::{item['text'][:80]}"
        if key not in seen:
            seen.add(key)
            merged.append(item)
    return sorted(merged, key=lambda x: x["score"], reverse=True)


def _format_results(results: list[dict]) -> str:
    return "\n\n".join(
        f"[{i + 1}] {r['filename']}\n{r['text']}" for i, r in enumerate(results)
    )
