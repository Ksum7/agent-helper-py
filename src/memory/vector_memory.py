import logging
import uuid
from dataclasses import dataclass

import httpx
from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models as qdrant_models
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.files.sparse_encoder import build_sparse_vector
from src.files.text_chunker import chunk_text
from src.models import Memory, MemoryType

logger = logging.getLogger(__name__)

COLLECTION = "user_memories"
DENSE_SIZE = 384
CANDIDATE_MULTIPLIER = 3


@dataclass
class MemoryResult:
    id: str
    key: str
    value: str
    type: MemoryType
    score: float


class VectorMemoryService:
    def __init__(self) -> None:
        self._client = AsyncQdrantClient(url=settings.QDRANT_URL)

    async def ensure_collection(self) -> None:
        collections = await self._client.get_collections()
        existing = next(
            (c for c in collections.collections if c.name == COLLECTION), None
        )
        if existing:
            info = await self._client.get_collection(COLLECTION)
            # Check if collection has named dense vector (hybrid schema)
            vectors_cfg = info.config and info.config.params and info.config.params.vectors
            has_named_dense = isinstance(vectors_cfg, dict) and "dense" in vectors_cfg
            if not has_named_dense:
                logger.warning(
                    'Collection "%s" uses legacy schema — recreating for hybrid search. '
                    "Existing memories will be lost; the agent will rebuild over time.",
                    COLLECTION,
                )
                await self._client.delete_collection(COLLECTION)
                await self._create_collection()
            return
        await self._create_collection()

    async def remember(
        self, user_id: str, key: str, value: str, type_: MemoryType, db: AsyncSession
    ) -> None:
        chunks = chunk_text(value, 300, 48)
        points: list[qdrant_models.PointStruct] = []

        for chunk in chunks:
            dense = await self._embed(chunk)
            sparse = build_sparse_vector(chunk)
            points.append(
                qdrant_models.PointStruct(
                    id=str(uuid.uuid4()),
                    vector={
                        "dense": dense,
                        "sparse": qdrant_models.SparseVector(
                            indices=sparse.indices, values=sparse.values
                        ),
                    },
                    payload={
                        "userId": user_id,
                        "key": key,
                        "value": chunk[:1000],
                        "type": type_.value,
                    },
                )
            )

        await self._client.upsert(collection_name=COLLECTION, points=points)

        # Upsert into PostgreSQL
        result = await db.execute(
            select(Memory).where(Memory.user_id == user_id, Memory.key == key)
        )
        existing = result.scalar_one_or_none()
        if existing:
            existing.value = value
            existing.type = type_
        else:
            db.add(Memory(user_id=user_id, key=key, value=value, type=type_))
        await db.commit()

    async def recall(
        self, user_id: str, query: str, db: AsyncSession, limit: int = 5
    ) -> list[MemoryResult]:
        dense = await self._embed(query)
        sparse = build_sparse_vector(query)

        user_filter = qdrant_models.Filter(
            must=[
                qdrant_models.FieldCondition(
                    key="userId", match=qdrant_models.MatchValue(value=user_id)
                )
            ]
        )
        candidate_limit = limit * CANDIDATE_MULTIPLIER

        results = await self._client.query_points(
            collection_name=COLLECTION,
            prefetch=[
                qdrant_models.Prefetch(
                    query=dense,
                    using="dense",
                    limit=candidate_limit,
                    filter=user_filter,
                ),
                qdrant_models.Prefetch(
                    query=qdrant_models.SparseVector(
                        indices=sparse.indices, values=sparse.values
                    ),
                    using="sparse",
                    limit=candidate_limit,
                    filter=user_filter,
                ),
            ],
            query=qdrant_models.FusionQuery(fusion=qdrant_models.Fusion.RRF),
            limit=limit * 2,
            with_payload=True,
        )

        if not results.points:
            return []

        candidates = [
            {
                "id": str(p.id),
                "key": str((p.payload or {}).get("key", "")),
                "value": str((p.payload or {}).get("value", "")),
                "type": MemoryType((p.payload or {}).get("type", "FACT")),
                "rrf_score": p.score,
            }
            for p in results.points
        ]

        return await self._rerank(query, candidates, limit)

    async def forget(self, user_id: str, key: str, db: AsyncSession) -> None:
        await self._client.delete(
            collection_name=COLLECTION,
            points_selector=qdrant_models.FilterSelector(
                filter=qdrant_models.Filter(
                    must=[
                        qdrant_models.FieldCondition(
                            key="userId", match=qdrant_models.MatchValue(value=user_id)
                        ),
                        qdrant_models.FieldCondition(
                            key="key", match=qdrant_models.MatchValue(value=key)
                        ),
                    ]
                )
            ),
        )

        result = await db.execute(
            select(Memory).where(Memory.user_id == user_id, Memory.key == key)
        )
        memory = result.scalar_one_or_none()
        if memory:
            await db.delete(memory)
            await db.commit()

    async def list_memories(self, user_id: str, db: AsyncSession) -> list[Memory]:
        result = await db.execute(
            select(Memory)
            .where(Memory.user_id == user_id)
            .order_by(Memory.created_at.desc())
        )
        return list(result.scalars().all())

    # ---------------------------------------------------------------------------

    async def _rerank(
        self, query: str, candidates: list[dict], limit: int
    ) -> list[MemoryResult]:
        if not candidates:
            return []

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{settings.RERANK_URL}/rerank",
                    json={
                        "model": settings.RERANK_MODEL,
                        "query": query,
                        "documents": [
                            f"{c['key']}: {c['value']}" for c in candidates
                        ],
                    },
                )
                response.raise_for_status()
                data = response.json()

            ranked = sorted(data["data"], key=lambda x: x["score"], reverse=True)[:limit]
            return [
                MemoryResult(
                    id=candidates[r["index"]]["id"],
                    key=candidates[r["index"]]["key"],
                    value=candidates[r["index"]]["value"],
                    type=candidates[r["index"]]["type"],
                    score=r["score"],
                )
                for r in ranked
            ]
        except Exception as exc:
            logger.warning("Reranker failed, using RRF scores: %s", exc)
            sorted_candidates = sorted(
                candidates, key=lambda c: c["rrf_score"], reverse=True
            )[:limit]
            return [
                MemoryResult(
                    id=c["id"],
                    key=c["key"],
                    value=c["value"],
                    type=c["type"],
                    score=c["rrf_score"],
                )
                for c in sorted_candidates
            ]

    async def _embed(self, text: str) -> list[float]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{settings.EMBED_URL}/embeddings",
                json={
                    "model": settings.EMBED_MODEL,
                    "input": text,
                    "truncate_prompt_tokens": 512,
                },
            )
            response.raise_for_status()
            data = response.json()
            return data["data"][0]["embedding"]

    async def _create_collection(self) -> None:
        await self._client.create_collection(
            collection_name=COLLECTION,
            vectors_config={
                "dense": qdrant_models.VectorParams(
                    size=DENSE_SIZE, distance=qdrant_models.Distance.COSINE
                )
            },
            sparse_vectors_config={
                "sparse": qdrant_models.SparseVectorParams(
                    modifier=qdrant_models.Modifier.IDF
                )
            },
        )
        logger.info(
            'Created Qdrant collection "%s" with dense+sparse hybrid support', COLLECTION
        )


vector_memory_service = VectorMemoryService()
