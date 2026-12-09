"""Centralized, environment-driven Boloy configuration."""

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    environment: str
    google_api_key: str | None
    internal_token: str | None
    default_organization_id: str
    vector_db_path: str
    vector_backend: str
    llm_model: str
    embedding_model: str
    retrieval_k: int
    chunk_size: int
    chunk_overlap: int
    max_document_bytes: int
    log_level: str
    job_backend: str
    redis_url: str | None = None
    stream_timeout_seconds: int = 120
    rate_limit_per_minute: int = 0
    max_upload_files: int = 10
    max_upload_bytes: int = 100 * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def validate_for_startup(self) -> list[str]:
        missing = []
        if self.environment not in {"development", "test", "production"}:
            missing.append("BALOY_ENV must be development, test, or production")
        if not self.google_api_key:
            missing.append("GOOGLE_API_KEY")
        if self.is_production and not self.internal_token:
            missing.append("BALOY_INTERNAL_TOKEN")
        if self.retrieval_k < 1:
            missing.append("BALOY_RETRIEVAL_K must be >= 1")
        if self.chunk_size <= self.chunk_overlap:
            missing.append("BALOY_CHUNK_SIZE must be greater than BALOY_CHUNK_OVERLAP")
        if self.max_document_bytes < 1:
            missing.append("BALOY_MAX_DOCUMENT_BYTES must be >= 1")
        if self.stream_timeout_seconds < 1:
            missing.append("BALOY_STREAM_TIMEOUT_SECONDS must be >= 1")
        if self.rate_limit_per_minute < 0:
            missing.append("BALOY_RATE_LIMIT_PER_MINUTE must be >= 0")
        if self.max_upload_files < 1:
            missing.append("BALOY_MAX_UPLOAD_FILES must be >= 1")
        if self.max_upload_bytes < self.max_document_bytes:
            missing.append("BALOY_MAX_UPLOAD_BYTES must be >= BALOY_MAX_DOCUMENT_BYTES")
        if self.vector_backend != "chroma":
            missing.append("BALOY_VECTOR_BACKEND currently supports only 'chroma'")
        if self.job_backend not in {"memory", "redis"}:
            missing.append("BALOY_JOB_BACKEND must be memory or redis")
        if self.is_production and self.job_backend == "memory":
            missing.append("BALOY_JOB_BACKEND must be redis in production")
        if self.job_backend == "redis" and not self.redis_url:
            missing.append("REDIS_URL is required when BALOY_JOB_BACKEND=redis")
        return missing


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


def load_settings() -> Settings:
    base_dir = Path(__file__).resolve().parent.parent
    return Settings(
        environment=os.getenv("BALOY_ENV", "development").lower(),
        google_api_key=os.getenv("GOOGLE_API_KEY"),
        internal_token=os.getenv("BALOY_INTERNAL_TOKEN"),
        default_organization_id=os.getenv("BALOY_DEFAULT_ORGANIZATION_ID", "collabcircle"),
        vector_db_path=os.getenv("BALOY_VECTOR_DB_PATH", str(base_dir / "chroma_db")),
        vector_backend=os.getenv("BALOY_VECTOR_BACKEND", "chroma").lower(),
        llm_model=os.getenv("BALOY_LLM_MODEL", "gemini-flash-latest"),
        embedding_model=os.getenv("BALOY_EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
        retrieval_k=_int_env("BALOY_RETRIEVAL_K", 5),
        chunk_size=_int_env("BALOY_CHUNK_SIZE", 1000),
        chunk_overlap=_int_env("BALOY_CHUNK_OVERLAP", 200),
        max_document_bytes=_int_env("BALOY_MAX_DOCUMENT_BYTES", 25 * 1024 * 1024),
        log_level=os.getenv("BALOY_LOG_LEVEL", "INFO"),
        job_backend=os.getenv("BALOY_JOB_BACKEND", "memory").lower(),
        redis_url=os.getenv("REDIS_URL"),
        stream_timeout_seconds=_int_env("BALOY_STREAM_TIMEOUT_SECONDS", 120),
        rate_limit_per_minute=_int_env("BALOY_RATE_LIMIT_PER_MINUTE", 0),
        max_upload_files=_int_env("BALOY_MAX_UPLOAD_FILES", 10),
        max_upload_bytes=_int_env("BALOY_MAX_UPLOAD_BYTES", 100 * 1024 * 1024),
    )
