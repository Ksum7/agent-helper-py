import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.files.minio_service import minio_service
from src.files.qdrant_service import qdrant_service
from src.files.text_extractor import extract_text, is_supported
from src.llm.service import llm_service
from src.models import FileRecord

logger = logging.getLogger(__name__)


async def upload_file(
    user_id: str,
    filename: str,
    content: bytes,
    mime_type: str,
    session_id: str | None,
    db: AsyncSession,
) -> FileRecord:
    key = f"{user_id}/{uuid.uuid4()}-{filename}"
    await minio_service.upload(key, content, mime_type)

    record = FileRecord(
        user_id=user_id,
        filename=filename,
        mime_type=mime_type,
        minio_key=key,
        session_id=session_id,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)

    if not is_supported(mime_type):
        return record

    text = await extract_text(content, mime_type)

    # Summarization + vectorization are independent — run concurrently
    import asyncio

    summary_task = asyncio.create_task(_generate_summary(text, filename))
    embed_task = asyncio.create_task(
        qdrant_service.upsert(user_id, record.id, filename, text, session_id)
    )

    summary, qdrant_id = await asyncio.gather(summary_task, embed_task)

    record.summary = summary
    record.qdrant_id = qdrant_id
    await db.commit()
    await db.refresh(record)

    return record


async def get_file_bytes(user_id: str, file_id: str, db: AsyncSession) -> tuple[FileRecord, bytes]:
    result = await db.execute(
        select(FileRecord).where(FileRecord.id == file_id, FileRecord.user_id == user_id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    content = await minio_service.get_bytes(record.minio_key)
    return record, content


async def list_files(user_id: str, db: AsyncSession, session_id: str | None = None) -> list[dict]:
    query = select(
        FileRecord.id,
        FileRecord.filename,
        FileRecord.mime_type,
        FileRecord.minio_key,
        FileRecord.qdrant_id,
        FileRecord.session_id,
        FileRecord.summary,
        FileRecord.created_at,
    ).where(FileRecord.user_id == user_id)
    if session_id is not None:
        query = query.where(FileRecord.session_id == session_id)
    result = await db.execute(query.order_by(FileRecord.created_at.desc()))
    rows = result.all()
    return [
        {
            "id": r.id,
            "filename": r.filename,
            "mimeType": r.mime_type,
            "minioKey": r.minio_key,
            "qdrantId": r.qdrant_id,
            "sessionId": r.session_id,
            "userId": user_id,
            "summary": r.summary,
            "createdAt": r.created_at,
        }
        for r in rows
    ]


async def delete_file(user_id: str, file_id: str, db: AsyncSession) -> None:
    result = await db.execute(
        select(FileRecord).where(FileRecord.id == file_id, FileRecord.user_id == user_id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    await minio_service.delete(record.minio_key)
    if record.qdrant_id:
        await qdrant_service.delete_by_file_id(record.id)
    await db.delete(record)
    await db.commit()


async def _generate_summary(text: str, filename: str) -> str | None:
    try:
        return await llm_service.summarize(text, 150)
    except Exception as exc:
        logger.warning('Summary generation failed for "%s": %s', filename, exc)
        return None
