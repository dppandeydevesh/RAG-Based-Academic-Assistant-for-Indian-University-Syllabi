"""Validated, environment-driven configuration for the ingestion milestone."""

import hashlib
import os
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
    persistent_data_dir: Path | None = None
    require_persistent_storage: bool = False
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
    vector_store_provider: str = Field(default="qdrant", pattern=r"^(qdrant|atlas)$")
    mongodb_uri: SecretStr | None = None
    mongodb_database: str = "g62_academic_assistant"
    mongodb_collection: str = "academic_chunks"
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
    login_max_failures_per_ip: int = Field(default=50, ge=1, le=10_000)
    login_max_failures_per_user: int = Field(default=100, ge=1, le=10_000)
    client_ip_header: str | None = Field(default=None, pattern=r"^[A-Za-z0-9-]+$")
    ask_max_per_minute: int = Field(default=20, ge=1, le=1000)
    ask_max_per_day: int = Field(default=300, ge=1, le=100_000)
    ask_max_concurrent: int = Field(default=8, ge=1, le=32)
    demo_student_username: str | None = Field(default=None, min_length=1, max_length=100)
    demo_student_password: SecretStr | None = None
    demo_admin_username: str | None = Field(default=None, min_length=1, max_length=100)
    demo_admin_password: SecretStr | None = None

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

    @field_validator(
        "cache_dir",
        "embedding_cache_dir",
        "qdrant_path",
        "sqlite_path",
        "persistent_data_dir",
    )
    @classmethod
    def resolve_paths(cls, value: Path | None) -> Path | None:
        """Resolve relative storage paths against the repository, not the shell cwd."""
        if value is None:
            return None
        return value if value.is_absolute() else ROOT / value

    @property
    def embedding_identity(self) -> tuple[str, str, int]:
        """Return the provider, model, and dimension that index vectors must share."""
        if self.embedding_provider == "bge":
            return ("bge", self.local_embedding_model, self.local_embedding_dim)
        model = (
            "fake-embed-v1" if self.embedding_provider == "fake" else self.gemini_embedding_model
        )
        return (self.embedding_provider, model, self.gemini_embedding_dim)

    def _index_file(self, path: Path) -> Path:
        """Keep the Atlas cache apart from local index files, which have no other copy."""
        if self.vector_store_provider != "atlas" or self.mongodb_uri is None:
            return path
        if str(path) == ":memory:":
            return path
        # Leave credentials out, so rotating the password keeps the same cache.
        address = self.mongodb_uri.get_secret_value().rpartition("@")[2]
        identity = (address, self.mongodb_database, self.mongodb_collection)
        digest = hashlib.sha256(repr((identity, self.embedding_identity)).encode()).hexdigest()
        return path.with_name(f"{path.stem}-atlas-{digest[:12]}{path.suffix}")

    @property
    def index_qdrant_path(self) -> Path:
        """Where the active provider keeps its Qdrant files."""
        return self._index_file(self.qdrant_path)

    @property
    def index_manifest_path(self) -> Path:
        """Where the active provider keeps its document records."""
        return self._index_file(self.sqlite_path)

    @model_validator(mode="after")
    def validate_overlap(self) -> "Settings":
        """Prevent non-advancing chunk windows."""
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return self

    @model_validator(mode="after")
    def validate_vector_store(self) -> "Settings":
        """Require Atlas connection details when Atlas is selected for durable storage."""
        if self.vector_store_provider == "atlas" and self.mongodb_uri is None:
            raise ValueError("MONGODB_URI is required when VECTOR_STORE_PROVIDER=atlas")
        return self

    @model_validator(mode="after")
    def validate_demo_student(self) -> "Settings":
        """Require both demo student credentials and a nontrivial password together."""
        if (self.demo_student_username is None) != (self.demo_student_password is None):
            raise ValueError("DEMO_STUDENT_USERNAME and DEMO_STUDENT_PASSWORD must be set together")
        if (
            self.demo_student_password is not None
            and len(self.demo_student_password.get_secret_value()) < 12
        ):
            raise ValueError("DEMO_STUDENT_PASSWORD must be at least 12 characters long")
        return self

    @model_validator(mode="after")
    def validate_demo_admin(self) -> "Settings":
        """Require complete, strong credentials for optional admin account provisioning."""
        if (self.demo_admin_username is None) != (self.demo_admin_password is None):
            raise ValueError("DEMO_ADMIN_USERNAME and DEMO_ADMIN_PASSWORD must be set together")
        if (
            self.demo_admin_password is not None
            and len(self.demo_admin_password.get_secret_value()) < 16
        ):
            raise ValueError("DEMO_ADMIN_PASSWORD must be at least 16 characters long")
        return self

    @model_validator(mode="after")
    def validate_persistent_storage(self) -> "Settings":
        """Fail startup rather than silently using ephemeral paths for required data."""
        if not self.require_persistent_storage:
            return self

        data_dir = self.persistent_data_dir
        if data_dir is None:
            raise ValueError("PERSISTENT_DATA_DIR is required when REQUIRE_PERSISTENT_STORAGE=true")
        resolved_root = data_dir.resolve()
        if not resolved_root.is_dir() or not os.path.ismount(resolved_root):
            raise ValueError(f"PERSISTENT_DATA_DIR '{resolved_root}' is not an active mounted disk")

        for name, path in (("QDRANT_PATH", self.qdrant_path), ("SQLITE_PATH", self.sqlite_path)):
            if not path.resolve().is_relative_to(resolved_root):
                raise ValueError(
                    f"{name} must be located under PERSISTENT_DATA_DIR '{resolved_root}' "
                    "when persistent storage is required"
                )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
