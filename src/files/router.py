from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import CurrentUser
from src.database import get_db
from src.files.service import delete_file, get_file_bytes, list_files, upload_file

router = APIRouter(prefix="/files", tags=["files"])


@router.post("", status_code=201)
async def upload(
    file: UploadFile,
    user: CurrentUser,
    session_id: str | None = Query(None, alias="sessionId"),
    db: AsyncSession = Depends(get_db),
):
    # Decode filename from latin-1 (multipart encoding) to UTF-8
    filename = file.filename or "upload"
    try:
        filename = filename.encode("latin-1").decode("utf-8")
    except (UnicodeDecodeError, UnicodeEncodeError):
        pass

    content = await file.read()
    record = await upload_file(
        user_id=user.id,
        filename=filename,
        content=content,
        mime_type=file.content_type or "application/octet-stream",
        session_id=session_id,
        db=db,
    )
    return {
        "id": record.id,
        "filename": record.filename,
        "mimeType": record.mime_type,
        "minioKey": record.minio_key,
        "qdrantId": record.qdrant_id,
        "sessionId": record.session_id,
        "userId": record.user_id,
        "summary": record.summary,
        "createdAt": record.created_at,
    }


@router.get("")
async def list_handler(
    user: CurrentUser,
    session_id: str | None = Query(None, alias="sessionId"),
    db: AsyncSession = Depends(get_db),
):
    return await list_files(user.id, db, session_id=session_id)


@router.get("/{file_id}")
async def download(file_id: str, user: CurrentUser, db: AsyncSession = Depends(get_db)):
    record, content = await get_file_bytes(user.id, file_id, db)
    ascii_fallback = record.filename.encode("ascii", "ignore").decode("ascii") or "file"
    encoded = quote(record.filename)
    return Response(
        content=content,
        media_type=record.mime_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}'
            )
        },
    )


@router.delete("/{file_id}", status_code=204)
async def delete(file_id: str, user: CurrentUser, db: AsyncSession = Depends(get_db)):
    await delete_file(user.id, file_id, db)
