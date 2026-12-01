from io import BytesIO
from zipfile import ZipFile

import pymupdf
import pytesseract
import pytest
from app.ingestion.docx import extract_docx
from app.ingestion.errors import IngestionError
from app.ingestion.pdf import extract_pdf, ocr_page
from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement


def test_pdf_preserves_physical_pages_including_blank(pdf_factory, settings):
    path = pdf_factory(["Unit I\nA relation consists of tuples.", "", "Unit II\nAtomicity notes."])
    pages, warnings = extract_pdf(path.read_bytes(), settings)
    assert [page.page for page in pages] == [1, 2, 3]
    assert pages[1].text == ""
    assert pages[2].text.startswith("Unit II")
    assert all(page.page_kind == "pdf_page" for page in pages)
    assert any("Page 2: no readable text" in warning for warning in warnings)


def test_bad_pdf_has_actionable_error(settings):
    with pytest.raises(IngestionError, match="Cannot read this PDF"):
        extract_pdf(b"not a PDF", settings)


def test_encrypted_pdf_is_rejected(settings):
    with pymupdf.open() as doc:
        doc.new_page()
        content = doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="test", owner_pw="owner"
        )
    with pytest.raises(IngestionError, match="Password-protected"):
        extract_pdf(content, settings)


def test_pdf_page_limit(pdf_factory, settings):
    path = pdf_factory(["one", "two"])
    with pytest.raises(IngestionError, match="MAX_PAGES"):
        extract_pdf(path.read_bytes(), settings.model_copy(update={"max_pages": 1}))


def test_ocr_runs_only_on_low_text_pages(pdf_factory, settings, monkeypatch):
    calls = []

    def fake_ocr(page, settings):
        calls.append(page.number)
        return "Unit II\nRecovered scan text"

    monkeypatch.setattr("app.ingestion.pdf.ocr_page", fake_ocr)
    path = pdf_factory(
        ["This native text is long enough to skip OCR and retain source spelling.", ""]
    )
    pages, _ = extract_pdf(path.read_bytes(), settings.model_copy(update={"ocr_enabled": True}))
    assert calls == [1]
    assert pages[0].extraction == "native"
    assert pages[1].extraction == "ocr"
    assert "Recovered" in pages[1].text


def test_empty_ocr_warns_and_preserves_sparse_native_text(pdf_factory, settings, monkeypatch):
    monkeypatch.setattr("app.ingestion.pdf.ocr_page", lambda page, settings: "")
    path = pdf_factory(["Short title", ""])
    pages, warnings = extract_pdf(
        path.read_bytes(), settings.model_copy(update={"ocr_enabled": True})
    )
    assert pages[0].text == "Short title"
    assert any("OCR returned no text" in warning for warning in warnings)
    assert any("no readable text" in warning for warning in warnings)


@pytest.mark.parametrize(
    "error, message",
    [
        (pytesseract.TesseractNotFoundError(), "Tesseract is not installed"),
        (pytesseract.TesseractError(1, "missing language"), "language data"),
        (RuntimeError("timeout"), "timed out"),
    ],
)
def test_ocr_errors_are_actionable(error, message, settings, monkeypatch):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(pytesseract, "image_to_string", fail)
    with pymupdf.open() as doc:
        page = doc.new_page(width=72, height=72)
        with pytest.raises(IngestionError, match=message):
            ocr_page(page, settings)


def test_ocr_pixel_limit_is_checked_before_rendering(settings):
    with pymupdf.open() as doc:
        page = doc.new_page(width=1000, height=1000)
        with pytest.raises(IngestionError, match="MAX_OCR_PIXELS"):
            ocr_page(page, settings.model_copy(update={"max_ocr_pixels": 100}))


def test_docx_paragraph_table_order_and_logical_pages(tmp_path, settings):
    document = Document()
    document.add_paragraph("Unit I")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "primary key"
    table.cell(0, 1).text = "unique identifier"
    document.add_page_break()
    document.add_paragraph("Unit II")
    document.add_paragraph("Transactions")
    path = tmp_path / "notes.docx"
    document.save(path)
    pages, warnings = extract_docx(path.read_bytes(), settings)
    assert len(pages) == 2
    assert pages[0].text.index("Unit I") < pages[0].text.index("primary key")
    assert pages[0].text.index("primary key") < pages[0].text.index("unique identifier")
    assert pages[1].text.startswith("Unit II")
    assert all(page.page_kind == "docx_logical" for page in pages)
    assert "NOT verified" in warnings[0]


def test_docx_manual_break_mid_paragraph_and_cached_break_not_double_counted(settings):
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("first page")
    paragraph.add_run().add_break(WD_BREAK.PAGE)
    run = paragraph.add_run("second page")
    run._r.insert(0, OxmlElement("w:lastRenderedPageBreak"))
    stream = BytesIO()
    document.save(stream)
    pages, _ = extract_docx(stream.getvalue(), settings)
    assert [page.text for page in pages] == ["first page", "second page"]


def test_docx_page_break_before_and_merged_cells(settings):
    document = Document()
    document.add_paragraph("before")
    paragraph = document.add_paragraph("after")
    paragraph.paragraph_format.page_break_before = True
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "merged evidence"
    stream = BytesIO()
    document.save(stream)
    pages, _ = extract_docx(stream.getvalue(), settings)
    assert len(pages) == 2
    assert pages[1].text.count("merged evidence") == 1


@pytest.mark.parametrize("content", [b"not a zip", b""])
def test_bad_docx_has_actionable_error(content, settings):
    with pytest.raises(IngestionError, match="Cannot read this DOCX"):
        extract_docx(content, settings)


def test_docx_expanded_size_limit(settings):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("word/document.xml", b"x" * (1024**2 + 1))
    with pytest.raises(IngestionError, match="MAX_DOCX_UNCOMPRESSED_MB"):
        extract_docx(stream.getvalue(), settings.model_copy(update={"max_docx_uncompressed_mb": 1}))


def test_docx_member_limit(docx_factory, settings):
    path = docx_factory(["notes"])
    with pytest.raises(IngestionError, match="MAX_DOCX_MEMBERS"):
        extract_docx(path.read_bytes(), settings.model_copy(update={"max_docx_members": 1}))


def test_docx_page_limit(docx_factory, settings):
    path = docx_factory(["first", "second"])
    with pytest.raises(IngestionError, match="MAX_PAGES"):
        extract_docx(path.read_bytes(), settings.model_copy(update={"max_pages": 1}))


def test_docx_excludes_tracked_deletions(settings):
    document = Document()
    paragraph = document.add_paragraph("Kept syllabus line")
    deleted = OxmlElement("w:del")
    deleted_run = OxmlElement("w:r")
    deleted_text = OxmlElement("w:delText")
    deleted_text.text = "Deleted obsolete phrase"
    deleted_run.append(deleted_text)
    deleted.append(deleted_run)
    paragraph._p.append(deleted)
    stream = BytesIO()
    document.save(stream)
    pages, _ = extract_docx(stream.getvalue(), settings)
    assert "Kept syllabus line" in pages[0].text
    assert "Deleted obsolete phrase" not in pages[0].text


def test_pdf_preserves_native_text_when_ocr_is_shorter(pdf_factory, settings, monkeypatch):
    monkeypatch.setattr("app.ingestion.pdf.ocr_page", lambda page, settings: "x")
    path = pdf_factory(["AES Cipher", ""])
    pages, warnings = extract_pdf(
        path.read_bytes(), settings.model_copy(update={"ocr_enabled": True})
    )
    assert pages[0].text == "AES Cipher"
    assert pages[0].extraction == "native"
    assert any("did not improve" in w for w in warnings)
