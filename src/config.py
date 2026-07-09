from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    APP_PORT: int = 8000
    APP_HOST: str = "0.0.0.0"
    ENVIRONMENT: str = "development"
    CORS_ORIGIN: str = "http://localhost:5173"

    # Database
    DATABASE_URL: str

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str | None = None

    # MinIO
    MINIO_ENDPOINT: str
    MINIO_PORT: int = 9000
    MINIO_ACCESS_KEY: str
    MINIO_SECRET_KEY: str
    MINIO_BUCKET: str = "agent-files"
    MINIO_USE_SSL: bool = False

    # Qdrant
    QDRANT_URL: str

    # LLM (vLLM)
    LLM_URL: str
    LLM_MODEL: str

    # Embeddings
    EMBED_URL: str
    EMBED_MODEL: str

    # Reranker
    RERANK_URL: str
    RERANK_MODEL: str

    # Auth
    JWT_SECRET: str
    JWT_EXPIRES_DAYS: int = 7

    # Sandbox
    SANDBOX_URL: str = ""

    # Web search
    SEARCH_API_KEY: str = ""

    # Langfuse (observability)
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_HOST: str = ""

    @property
    def redis_url(self) -> str:
        auth = f":{self.REDIS_PASSWORD}@" if self.REDIS_PASSWORD else ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}"


settings = Settings()
