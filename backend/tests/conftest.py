"""Original in-memory fixtures; no copyrighted faculty material or network calls."""

from collections.abc import Callable
from pathlib import Path

import pymupdf
import pytest
from app.config import Settings
from app.ingestion.models import DocumentTags
from docx import Document


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent a developer's .env/environment from changing deterministic fixtures."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Use small windows and disable external OCR in deterministic tests."""
    return Settings(
        _env_file=None,
        cache_dir=tmp_path / "cache",
        ocr_enabled=False,
        chunk_size=32,
        chunk_overlap=8,
    )


@pytest.fixture
def tags() -> DocumentTags:
    """Return valid sample source metadata."""
    return DocumentTags(subject="Database Management Systems", doc_type="notes", year=2026)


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
