"""Original in-memory fixtures; no copyrighted faculty material or network calls."""

from collections.abc import Callable
from pathlib import Path

import pymupdf
import pytest
from app.api.limits import ask_limiter, login_limiter
from app.config import Settings
from app.ingestion.models import DocumentTags, IngestionResult
from app.retrieval.fake import FakeEmbeddingClient
from docx import Document


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent a developer's .env/environment from changing deterministic fixtures."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    login_limiter.reset()
    ask_limiter.reset()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Use small windows and disable external OCR in deterministic tests."""
    return Settings(
        _env_file=None,
        cache_dir=tmp_path / "cache",
        ocr_enabled=False,
        chunk_size=32,
        chunk_overlap=8,
        embedding_provider="fake",
        embedding_cache_dir=tmp_path / "cache" / "embeddings",
        qdrant_path=tmp_path / "qdrant",
        sqlite_path=tmp_path / "metadata.sqlite3",
        gemini_embedding_dim=64,
        local_embedding_dim=64,
    )


@pytest.fixture
def tags() -> DocumentTags:
    """Return valid sample source metadata."""
    return DocumentTags(subject="Soft Computing", doc_type="notes", year=2026)


@pytest.fixture
def pdf_factory(tmp_path: Path) -> Callable[..., Path]:
    """Create a small PDF with physical pages for extraction tests."""

    def create(pages: list[str], name: str = "notes.pdf") -> Path:
        path = tmp_path / name
        with pymupdf.open() as document:
            for text in pages:
                page = document.new_page()
                page.insert_text((50, 50), text, fontsize=11)
            document.save(path)
        return path

    return create


@pytest.fixture
def docx_factory(tmp_path: Path) -> Callable[..., Path]:
    """Create a DOCX using explicit manual page breaks."""

    def create(pages: list[str], name: str = "notes.docx") -> Path:
        document = Document()
        for index, text in enumerate(pages):
            if index:
                document.add_page_break()
            for line in text.splitlines():
                document.add_paragraph(line)
        path = tmp_path / name
        document.save(path)
        return path

    return create


@pytest.fixture
def fake_client() -> Callable[[int], FakeEmbeddingClient]:
    """Provide a deterministic fake embedding client factory."""
    from app.retrieval.fake import FakeEmbeddingClient

    def create(dimension: int = 64) -> FakeEmbeddingClient:
        return FakeEmbeddingClient(dimension=dimension)

    return create


@pytest.fixture
def make_ingestion_result(tags: DocumentTags) -> Callable[..., IngestionResult]:
    """Helper to synthesize IngestionResult instances with arbitrary chunks."""
    import hashlib

    from app.ingestion.models import Chunk, ChunkMetadata, IngestionResult, SourcePage

    def create(
        texts: list[str],
        source_file: str = "notes.pdf",
        unit: int = 1,
        page: int = 1,
        doc_type: str = "notes",
        subject: str = "Database Management Systems",
    ) -> IngestionResult:
        content_hash = hashlib.sha256("".join(texts).encode("utf-8")).hexdigest()
        doc_id = hashlib.sha256(f"{source_file}:{content_hash}".encode()).hexdigest()
        chunks: list[Chunk] = []
        for idx, text in enumerate(texts):
            meta = ChunkMetadata(
                subject=subject,
                doc_type=doc_type,
                unit=unit,
                year=2026,
                source_file=source_file,
                page=page,
                page_kind="pdf_page",
                extraction="native",
                topic=None,
            )
            cid = hashlib.sha256(f"{doc_id}:{idx}:{text}".encode()).hexdigest()
            chunks.append(
                Chunk(
                    id=cid,
                    document_id=doc_id,
                    text=text,
                    token_count=len(text.split()),
                    metadata=meta,
                )
            )
        pages = [
            SourcePage(page=page, text="\n".join(texts), page_kind="pdf_page", extraction="native")
        ]
        return IngestionResult(
            pipeline_version="1.0.1",
            document_id=doc_id,
            content_sha256=content_hash,
            source_file=source_file,
            pages=pages,
            chunks=chunks,
            warnings=[],
            cache_hit=False,
        )

    return create
