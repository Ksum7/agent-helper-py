import logging
import uuid

import httpx
from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models as qdrant_models

from src.config import settings
from src.files.sparse_encoder import build_sparse_vector
from src.files.text_chunker import chunk_text

logger = logging.getLogger(__name__)

COLLECTION = "user_files"
DENSE_SIZE = 384
CANDIDATE_MULTIPLIER = 3


class QdrantService:
    def __init__(self) -> None:
        self._client = AsyncQdrantClient(url=settings.QDRANT_URL)

    async def ensure_collection(self) -> None:
        collections = await self._client.get_collections()
        exists = any(c.name == COLLECTION for c in collections.collections)
        if not exists:
            await self._create_collection()

    async def upsert(
        self,
        user_id: str,
        file_id: str,
        filename: str,
        text: str,
        session_id: str | None = None,
    ) -> str:
        chunks = chunk_text(text, 300, 48)
        points: list[qdrant_models.PointStruct] = []

        for chunk in chunks:
            dense, sparse = await self._embed(chunk), build_sparse_vector(chunk)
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
                        "fileId": file_id,
                        "filename": filename,
                        "sessionId": session_id,
                        "text": chunk[:600],
                    },
                )
            )

        await self._client.upsert(collection_name=COLLECTION, points=points)
        return points[0].id if points else ""

    async def search(
        self,
        user_id: str,
        query: str,
        limit: int = 5,
        session_id: str | None = None,
    ) -> list[dict]:
        dense = await self._embed(query)
        sparse = build_sparse_vector(query)

        must_filters = [
            qdrant_models.FieldCondition(
                key="userId", match=qdrant_models.MatchValue(value=user_id)
            )
        ]
        if session_id:
            must_filters.append(
                qdrant_models.FieldCondition(
                    key="sessionId", match=qdrant_models.MatchValue(value=session_id)
                )
            )

        user_filter = qdrant_models.Filter(must=must_filters)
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
            limit=limit,
            with_payload=True,
        )

        return [
            {
                "id": str(p.id),
                "score": p.score,
                "payload": p.payload or {},
            }
            for p in results.points
        ]

    async def delete_by_file_id(self, file_id: str) -> None:
        await self._client.delete(
            collection_name=COLLECTION,
            points_selector=qdrant_models.FilterSelector(
                filter=qdrant_models.Filter(
                    must=[
                        qdrant_models.FieldCondition(
                            key="fileId", match=qdrant_models.MatchValue(value=file_id)
                        )
                    ]
                )
            ),
        )

    # ---------------------------------------------------------------------------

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
        logger.info('Created Qdrant collection "%s" with dense+sparse hybrid support', COLLECTION)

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


qdrant_service = QdrantService()
