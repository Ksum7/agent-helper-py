import io
import logging

from minio import Minio
from minio.error import S3Error

from src.config import settings

logger = logging.getLogger(__name__)


class MinioService:
    def __init__(self) -> None:
        self._client = Minio(
            f"{settings.MINIO_ENDPOINT}:{settings.MINIO_PORT}",
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_USE_SSL,
        )
        self._bucket = settings.MINIO_BUCKET

    async def ensure_bucket(self) -> None:
        try:
            if not self._client.bucket_exists(self._bucket):
                self._client.make_bucket(self._bucket)
                logger.info("Created MinIO bucket: %s", self._bucket)
        except S3Error as exc:
            logger.error("MinIO bucket init error: %s", exc)
            raise

    def upload(self, key: str, content: bytes, mime_type: str) -> str:
        self._client.put_object(
            self._bucket,
            key,
            io.BytesIO(content),
            length=len(content),
            content_type=mime_type,
        )
        return key

    def get_bytes(self, key: str) -> bytes:
        response = self._client.get_object(self._bucket, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def get_content_type(self, key: str) -> str:
        stat = self._client.stat_object(self._bucket, key)
        return stat.content_type or "application/octet-stream"

    def delete(self, key: str) -> None:
        self._client.remove_object(self._bucket, key)


minio_service = MinioService()
