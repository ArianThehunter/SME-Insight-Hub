"""
Application configuration via environment variables.
Uses Pydantic BaseSettings for validation and type coercion.
"""

from functools import lru_cache
from typing import Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Published in this repository, so anyone could sign valid tokens with them
PUBLIC_JWT_SECRETS = {
    "change-this-in-production-use-a-long-random-string",
    "dev-secret-key-change-in-production",
    "dev-secret-key-change-in-production-use-openssl-rand-hex-32",
}
MIN_JWT_SECRET_LENGTH = 32


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,  # a failed validation must not print secrets
    )

    # ── Application ──────────────────────────────────────────────
    APP_NAME: str = "SME Insight Hub"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    ENVIRONMENT: str = "development"
    API_PREFIX: str = "/api/v1"

    # ── Server ───────────────────────────────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # ── Database ─────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://sme_user:sme_password@localhost:5432/sme_insight_hub"
    DATABASE_ECHO: bool = False
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 10

    # ── Authentication ───────────────────────────────────────────
    JWT_SECRET_KEY: str = "change-this-in-production-use-a-long-random-string"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── CORS ─────────────────────────────────────────────────────
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]
    CORS_ALLOW_CREDENTIALS: bool = True

    # ── File Uploads ─────────────────────────────────────────────
    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE_MB: int = 50
    MAX_XLSX_UNPACKED_MB: int = 100
    MAX_IMPORT_ROWS: int = 10_000
    ALLOWED_FILE_TYPES: list[str] = [
        "application/pdf",
        "image/png",
        "image/jpeg",
        "text/csv",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ]

    # ── Redis (Upstash or local) ─────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"

    # ── Supabase Storage (optional — falls back to local uploads) ─
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: str = ""
    SUPABASE_STORAGE_BUCKET: str = "sme-documents"

    # ── OCR ──────────────────────────────────────────────────────
    TESSERACT_CMD: str = "tesseract"
    OCR_LANGUAGE: str = "eng+ben"


    # ── Rate Limiting ────────────────────────────────────────────
    RATE_LIMIT_DEFAULT: str = "100/minute"
    RATE_LIMIT_AUTH: str = "10/minute"

    # ── Logging & Error Tracking ─────────────────────────────────
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"
    SENTRY_DSN: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float = 0.1

    @model_validator(mode="after")
    def _require_private_jwt_secret(self) -> Self:
        if self.ENVIRONMENT.lower() in ("development", "testing"):
            return self
        if self.JWT_SECRET_KEY in PUBLIC_JWT_SECRETS or len(self.JWT_SECRET_KEY) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(
                f"JWT_SECRET_KEY must be a private value of at least {MIN_JWT_SECRET_LENGTH} characters "
                f"when ENVIRONMENT={self.ENVIRONMENT}. Generate one with: openssl rand -hex 32"
            )
        return self

    @property
    def database_url_sync(self) -> str:
        """Synchronous database URL for Alembic."""
        return self.DATABASE_URL.replace("+asyncpg", "+psycopg2")


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
