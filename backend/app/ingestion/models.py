"""Serializable boundaries shared by ingestion, later indexing, and evaluation."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentType(StrEnum):
    """The four allowed academic source types."""

    SYLLABUS = "syllabus"
    NOTES = "notes"
    PYQ = "pyq"
    MANUAL = "manual"


class DocumentTags(BaseModel):
    """Uploader-supplied tags; unit is an optional assertion for the whole file."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)
    subject: str = Field(min_length=1, max_length=120)
    doc_type: DocumentType
    unit: int | None = Field(default=None, ge=1, le=99)
    year: int | None = Field(default=None, ge=1900, le=2200)


class SourcePage(BaseModel):
    """One physical PDF page or explicitly labelled DOCX logical page."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    page: int = Field(ge=1)
    text: str
    page_kind: Literal["pdf_page", "docx_logical"]
    extraction: Literal["native", "ocr"] = "native"


class ChunkMetadata(DocumentTags):
    """Source provenance carried unchanged through later retrieval/citations."""

    source_file: str = Field(min_length=1)
    page: int = Field(ge=1)
    page_kind: Literal["pdf_page", "docx_logical"]
    extraction: Literal["native", "ocr"]
    topic: str | None = None

    @field_validator("source_file")
    @classmethod
    def reject_paths(cls, value: str) -> str:
        """Store a display filename, never a local filesystem path."""
        if "/" in value or "\\" in value or value in {".", ".."}:
            raise ValueError("source_file must be a filename, not a path")
        return value


class Chunk(BaseModel):
    """One page/section-bounded text window and its deterministic identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str
    document_id: str
    text: str = Field(min_length=1)
    token_count: int = Field(ge=1)
    metadata: ChunkMetadata


class IngestionResult(BaseModel):
    """Versioned JSON handoff; this contains no embeddings or search results."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    schema_version: int = 1
    pipeline_version: str
    document_id: str
    content_sha256: str
    source_file: str
    tags: DocumentTags | None = None
    pages: list[SourcePage]
    chunks: list[Chunk]
    warnings: list[str]
    cache_hit: bool = False
