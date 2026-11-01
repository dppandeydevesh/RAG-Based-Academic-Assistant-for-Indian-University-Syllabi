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
