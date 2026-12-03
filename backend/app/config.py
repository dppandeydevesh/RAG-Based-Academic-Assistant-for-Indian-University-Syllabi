"""Validated, environment-driven configuration for the ingestion milestone."""

from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

SUBJECT_ALIASES: dict[str, str] = {
    "industrial training": "Industrial Management",
}


def normalize_subject(subject: str, allowed_subjects: Sequence[str]) -> str | None:
    """Resolve aliases/case and return the configured subject name, or None."""
    cleaned = subject.strip()
    if not cleaned:
        return None
    canonical = SUBJECT_ALIASES.get(cleaned.casefold(), cleaned)
    return next(
        (
            configured
            for configured in allowed_subjects
            if configured.casefold() == canonical.casefold()
        ),
        None,
    )


class Settings(BaseSettings):
    """Load ingestion settings from the environment or repository-root .env."""

    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore", frozen=True)

    subjects: tuple[str, ...] = (
        "Soft Computing",
        "Agile Software Development",
        "Industrial Management",
        "Cryptography",
    )
    cors_allowed_origins: tuple[str, ...] = ()
    chunk_size: int = Field(default=450, ge=16, le=4096)
    chunk_overlap: int = Field(default=60, ge=0)
    ocr_enabled: bool = True
    ocr_language: str = Field(default="eng", pattern=r"^[A-Za-z0-9_+]+$")
    ocr_dpi: int = Field(default=200, ge=72, le=400)
    ocr_min_characters: int = Field(default=40, ge=0)
    ocr_timeout_seconds: float = Field(default=30, gt=0, le=300)
    max_file_mb: int = Field(default=20, ge=1, le=200)
    max_pages: int = Field(default=300, ge=1, le=2000)
    max_ocr_pixels: int = Field(default=25_000_000, ge=1)
    max_docx_uncompressed_mb: int = Field(default=100, ge=1, le=500)
    max_docx_members: int = Field(default=2000, ge=1)
    cache_dir: Path = ROOT / "data/cache/ingestion"
    gemini_api_key: str | None = None
    embedding_provider: str = Field(default="gemini", pattern=r"^(gemini|bge|fake)$")
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dim: int = Field(default=768, ge=16, le=4096)
    local_embedding_model: str = "BAAI/bge-small-en-v1.5"
    local_embedding_dim: int = Field(default=384, ge=16, le=4096)
    embedding_cache_dir: Path = ROOT / "data/cache/embeddings"
    embedding_batch_size: int = Field(default=32, ge=1, le=100)
    embedding_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    embedding_max_retries: int = Field(default=3, ge=0, le=10)
    qdrant_path: Path = ROOT / "data/qdrant"
    qdrant_collection: str = "academic_chunks"
    sqlite_path: Path = ROOT / "data/metadata.sqlite3"
    retrieval_top_k: int = Field(default=5, ge=1, le=50)
    retrieval_rrf_k: int = Field(default=60, ge=1, le=1000)
    bm25_k1: float = Field(default=1.5, ge=0.1, le=10.0)
    bm25_b: float = Field(default=0.75, ge=0.0, le=1.0)
    enable_reranker: bool = True
    # Uncalibrated provisional evidence threshold; score >= 0 is not enough evidence.
    # Only real reviewed evaluation can calibrate this; tests assert gating behavior.
    retrieval_score_threshold: float = Field(
        default=0.35,
        ge=-1.0,
        le=1.0,
        description="Uncalibrated provisional threshold; only evaluation can calibrate it.",
    )
    generation_provider: str = Field(default="gemini", pattern=r"^(gemini|fake)$")
    gemini_generation_model: str = "gemini-3.8-flash"
    generation_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    generation_max_retries: int = Field(default=3, ge=0, le=10)
    jwt_secret: str | None = None
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_expire_minutes: int = Field(default=60, ge=1, le=10080)
    demo_student_username: str | None = Field(default=None, min_length=1, max_length=100)
    demo_student_password: SecretStr | None = None

    @field_validator("subjects")
    @classmethod
    def validate_subjects(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        """Keep the demo limited to three or four distinct named subjects."""
        names = tuple(name.strip() for name in value)
        if not 3 <= len(names) <= 4 or any(not name for name in names):
            raise ValueError("SUBJECTS must contain three or four nonempty names")
        if len(set(name.casefold() for name in names)) != len(names):
            raise ValueError("SUBJECTS must be unique")
        return names

    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, value: str | None) -> str | None:
        """Strip whitespace and normalize empty secret strings to None."""
        if value is None:
            return None
        stripped = value.strip()
        if stripped and len(stripped.encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 UTF-8 bytes")
        return stripped if stripped else None

    @field_validator("cache_dir", "embedding_cache_dir", "qdrant_path", "sqlite_path")
    @classmethod
    def resolve_paths(cls, value: Path) -> Path:
        """Resolve relative storage paths against the repository, not the shell cwd."""
        return value if value.is_absolute() else ROOT / value

    @model_validator(mode="after")
    def validate_overlap(self) -> "Settings":
        """Prevent non-advancing chunk windows."""
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return self

    @model_validator(mode="after")
    def validate_demo_student(self) -> "Settings":
        """Require both demo student credentials and a nontrivial password together."""
        if (self.demo_student_username is None) != (self.demo_student_password is None):
            raise ValueError(
                "DEMO_STUDENT_USERNAME and DEMO_STUDENT_PASSWORD must be set together"
            )
        if (
            self.demo_student_password is not None
            and len(self.demo_student_password.get_secret_value()) < 12
        ):
            raise ValueError("DEMO_STUDENT_PASSWORD must be at least 12 characters long")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
