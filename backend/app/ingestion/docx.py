"""DOCX body extraction with explicit, non-physical page provenance."""

from io import BytesIO
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError

from app.config import Settings
from app.ingestion.clean import clean_text
from app.ingestion.errors import IngestionError
from app.ingestion.models import SourcePage


def extract_docx(content: bytes, settings: Settings) -> tuple[list[SourcePage], list[str]]:
    """Extract paragraphs/tables in order; explicit breaks define logical pages.

    DOCX has no stable physical pagination without a layout engine. Stored
    lastRenderedPageBreak hints can be stale, so they are intentionally ignored.
    Headers/footers, textboxes, and embedded images are outside this extractor.
    """
    try:
        with ZipFile(BytesIO(content)) as archive:
            members = archive.infolist()
            if len(members) > settings.max_docx_members:
                raise IngestionError("DOCX exceeds MAX_DOCX_MEMBERS.")
            total_uncompressed = sum(item.file_size for item in members)
            total_compressed = sum(max(item.compress_size, 1) for item in members)
            if total_uncompressed > settings.max_docx_uncompressed_mb * 1024**2:
                raise IngestionError("Expanded DOCX exceeds MAX_DOCX_UNCOMPRESSED_MB.")
            if total_uncompressed > 5 * 1024**2 and (total_uncompressed / total_compressed) > 100:
                raise IngestionError("DOCX compression ratio exceeds safe decompression limit.")
            if "word/document.xml" not in archive.namelist():
                raise IngestionError("Not a valid DOCX: missing word/document.xml.")
        document = Document(BytesIO(content))
    except IngestionError:
        raise
    except (BadZipFile, KeyError, ValueError, XMLSyntaxError, OSError) as exc:
        raise IngestionError("Cannot read this DOCX; it may be damaged or mislabeled.") from exc

    warnings = [
        "DOCX page numbers are logical sections separated by explicit page breaks, NOT verified "
        "printed pages. Convert to PDF for exact page citations. "
        "Cached rendered breaks are ignored.",
        "DOCX extraction covers body paragraphs and tables; headers, footers, textboxes, "
        "and text in embedded images are excluded. Use a PDF for complete visual-page extraction.",
    ]
    pages: list[SourcePage] = []
    buffer: list[str] = []

    def finish_page() -> None:
        if len(pages) >= settings.max_pages:
            raise IngestionError("DOCX exceeds MAX_PAGES logical pages.")
        pages.append(
            SourcePage(
                page=len(pages) + 1,
                text=clean_text("".join(buffer)),
                page_kind="docx_logical",
            )
        )
        buffer.clear()

    _EXCLUDED_ANCESTORS = {
        qn("w:txbxContent"),
        qn("w:del"),
        "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback",
        qn("w:moveFrom"),
    }

    def paragraph_text(paragraph: Paragraph) -> None:
        if paragraph.paragraph_format.page_break_before and "".join(buffer).strip():
            finish_page()
        for node in paragraph._p.iter():
            # Descendant text in textboxes, tracked deletions, or MC fallbacks is excluded.
            if any(parent.tag in _EXCLUDED_ANCESTORS for parent in node.iterancestors()):
                continue
            if node.tag == qn("w:t"):
                buffer.append(node.text or "")
            elif node.tag == qn("w:tab"):
                buffer.append("\t")
            elif node.tag == qn("w:br"):
                if node.get(qn("w:type")) == "page":
                    finish_page()
                else:
                    buffer.append("\n")
            elif node.tag == qn("w:cr"):
                buffer.append("\n")
        buffer.append("\n")

    def read_blocks(blocks: DocxDocument | _Cell) -> None:
        # Document and table cells both expose iter_inner_content().
        for block in blocks.iter_inner_content():
            if isinstance(block, Paragraph):
                paragraph_text(block)
            elif isinstance(block, Table):
                seen: set[object] = set()
                for row in block.rows:
                    for cell in row.cells:
                        if cell._tc in seen:  # merged cells must not repeat evidence
                            continue
                        seen.add(cell._tc)
                        read_blocks(cell)

    read_blocks(document)
    if "".join(buffer).strip() or not pages:
        finish_page()
    return pages, warnings
