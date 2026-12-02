"""Local orchestration with deterministic IDs and atomic disk caching."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import ValidationError

from app.config import Settings
from app.ingestion.chunk import chunk_pages
from app.ingestion.docx import extract_docx
from app.ingestion.errors import IngestionError
from app.ingestion.models import DocumentTags, IngestionResult
from app.ingestion.pdf import extract_pdf

PIPELINE_VERSION = "1.0.1"


_INGESTION_CACHE_FIELDS = {
    "subjects",
    "chunk_size",
    "chunk_overlap",
    "ocr_enabled",
    "ocr_language",
    "ocr_dpi",
    "ocr_min_characters",
    "ocr_timeout_seconds",
    "max_file_mb",
    "max_pages",
    "max_ocr_pixels",
    "max_docx_uncompressed_mb",
    "max_docx_members",
}


def write_result(result: IngestionResult, destination: Path) -> None:
    """Replace a JSON result atomically, never leaving a partially written file."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, suffix=".tmp", delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(result.model_dump_json(indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def ingest_document(
    path: Path,
    tags: DocumentTags,
    settings: Settings | None = None,
    *,
    use_cache: bool = True,
    force: bool = False,
) -> IngestionResult:
    """Validate, extract, clean, tag, and chunk one PDF/DOCX without network calls.

    Cache keys include bytes, filename, tags, all processing settings, and the
    pipeline version. Force bypasses cache reads; use_cache=False disables both
    reads and writes. Embeddings and vector indexing belong to the next milestone.
    """
    settings = settings or Settings()
    path = Path(path)
    if tags.subject not in settings.subjects:
        raise IngestionError("Unknown subject; choose a name listed in SUBJECTS in .env.")
    if path.suffix.lower() not in {".pdf", ".docx"}:
        raise IngestionError("Only .pdf and .docx documents are supported.")
    if not path.is_file():
        raise IngestionError(f"Source file not found or not a regular file: {path.name}")
    limit = settings.max_file_mb * 1024**2
    if path.stat().st_size > limit:
        raise IngestionError("Source exceeds MAX_FILE_MB.")
    with path.open("rb") as stream:
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise IngestionError("Source exceeds MAX_FILE_MB.")
    if not content:
        raise IngestionError("Source file is empty.")
    if "\\" in path.name:
        raise IngestionError("Rename the file to remove backslashes from its filename.")
    content_hash = hashlib.sha256(content).hexdigest()
    identity = json.dumps(
        {"sha256": content_hash, "source_file": path.name, "tags": tags.model_dump(mode="json")},
        sort_keys=True,
    )
    document_id = hashlib.sha256(identity.encode()).hexdigest()
    cache_identity = json.dumps(
        {
            "identity": identity,
            "pipeline": PIPELINE_VERSION,
            "settings": settings.model_dump(mode="json", include=_INGESTION_CACHE_FIELDS),
        },
        sort_keys=True,
    )
    cache_key = hashlib.sha256(cache_identity.encode()).hexdigest()
    cache_file = settings.cache_dir / f"{cache_key}.json"
    cache_warnings: list[str] = []
    if use_cache and not force and cache_file.is_file():
        try:
            cached = IngestionResult.model_validate_json(cache_file.read_text(encoding="utf-8"))
            if (
                cached.document_id == document_id
                and cached.content_sha256 == content_hash
                and cached.pipeline_version == PIPELINE_VERSION
                and cached.schema_version == 1
                and cached.source_file == path.name
                and cached.chunks
            ):
                return cached.model_copy(update={"cache_hit": True})
            cache_warnings.append("Cached result did not match this document; recomputed.")
        except (OSError, ValueError, ValidationError):
            cache_warnings.append("Cached result was unreadable; recomputed.")
    extractor = extract_pdf if path.suffix.lower() == ".pdf" else extract_docx
    pages, warnings = extractor(content, settings)
    chunks = chunk_pages(pages, tags, path.name, document_id, settings)
    if not chunks:
        raise IngestionError(
            "No readable text found. Check the document, enable OCR for scans, "
            "or export DOCX to PDF."
        )
    if any(chunk.metadata.unit is None for chunk in chunks):
        warnings.append(
            "Some chunks have no unit heading/tag; unit is null. Review tags before indexing."
        )
    result = IngestionResult(
        pipeline_version=PIPELINE_VERSION,
        document_id=document_id,
        content_sha256=content_hash,
        source_file=path.name,
        tags=tags,
        pages=pages,
        chunks=chunks,
        warnings=cache_warnings + warnings,
    )
    if use_cache:
        write_result(result, cache_file)
    return result
