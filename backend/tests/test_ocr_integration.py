"""A real OCR smoke test: no mocks, downloads, external API, or faculty material."""

import shutil

import pymupdf
import pytest
from app.ingestion.pipeline import ingest_document


@pytest.mark.ocr
def test_real_tesseract_reads_image_only_pdf(tmp_path, settings, tags):
    if shutil.which("tesseract") is None:
        pytest.fail("make test-ocr requires Tesseract and eng language data; see docs/setup.md")
    with pymupdf.open() as original:
        page = original.new_page(width=595, height=842)
        page.insert_text(
            (60, 100), "UNIT 1\nDATABASE SYSTEMS\nA primary key identifies each row.", fontsize=22
        )
        image = page.get_pixmap(dpi=200).tobytes("png")
    path = tmp_path / "scanned.pdf"
    with pymupdf.open() as scanned:
        page = scanned.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=image)
        assert page.get_text() == ""
        scanned.save(path)
    result = ingest_document(path, tags, settings.model_copy(update={"ocr_enabled": True}))
    assert result.pages[0].extraction == "ocr"
    assert "primary key" in result.pages[0].text.lower()
    assert result.chunks[0].metadata.page == 1
    assert result.chunks[0].metadata.unit == 1
