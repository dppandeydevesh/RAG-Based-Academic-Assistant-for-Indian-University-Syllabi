"""Request and response schemas for the public API."""

from pydantic import BaseModel, ConfigDict, Field

from app.ingestion.models import DocumentType


class AskRequest(BaseModel):
    """User request payload for the /ask endpoint."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Academic question or query to be answered from course material.",
    )
    subject: str | None = Field(
        default=None,
        description="Optional subject filter; must match configured subjects if provided.",
    )
    unit: int | None = Field(
        default=None,
        ge=1,
        le=99,
        description="Optional syllabus unit filter (1-99).",
    )
    doc_type: DocumentType | None = Field(
        default=None,
        description="Optional document type filter (syllabus, notes, pyq, manual).",
    )
    year: int | None = Field(
        default=None,
        ge=1900,
        le=2200,
        description="Optional examination year filter.",
    )
    top_k: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description="Optional override for maximum retrieved passages.",
    )
    score_threshold: float | None = Field(
        default=None,
        ge=-1.0,
        le=1.0,
        allow_inf_nan=False,
        description=(
            "Optional stricter evidence threshold. The configured server minimum "
            "cannot be lowered; "
            "the uncalibrated default is 0.35."
        ),
    )


class SubjectsResponse(BaseModel):
    """List of active academic subjects configured in the assistant."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    subjects: list[str]


class IngestResponse(BaseModel):
    """Response returned upon successful document ingestion and indexing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: str = Field(description="Indexing status: 'indexed', 'replaced', or 'unchanged'.")
    source_file: str = Field(description="Sanitized display filename.")
    document_id: str = Field(description="Deterministic document SHA-256 identifier.")
    chunks_indexed: int = Field(
        description="Number of chunks embedded and indexed in this operation."
    )
    chunks_total: int = Field(description="Total number of chunks in the document.")
    replaced_chunks: int = Field(
        default=0,
        description="Number of obsolete chunks removed during replacement.",
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Ingestion or extraction warnings.",
    )
