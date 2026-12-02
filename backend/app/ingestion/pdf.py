"""Physical-page PDF extraction and bounded Tesseract fallback."""

import math
import time

import pymupdf
import pytesseract
from PIL import Image

from app.config import Settings
from app.ingestion.clean import clean_text
from app.ingestion.errors import IngestionError
from app.ingestion.models import SourcePage


def ocr_page(page: pymupdf.Page, settings: Settings) -> str:
    """Rasterize one page and run Tesseract with a pixel limit and timeout."""
    width = math.ceil(page.rect.width * settings.ocr_dpi / 72)
    height = math.ceil(page.rect.height * settings.ocr_dpi / 72)
    if width * height > settings.max_ocr_pixels:
        raise IngestionError(f"Page {page.number + 1} exceeds MAX_OCR_PIXELS; reduce OCR_DPI.")
    pixmap = page.get_pixmap(dpi=settings.ocr_dpi, colorspace=pymupdf.csRGB, alpha=False)
    with Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples) as image:
        try:
            return pytesseract.image_to_string(
                image, lang=settings.ocr_language, timeout=settings.ocr_timeout_seconds
            )
        except pytesseract.TesseractNotFoundError as exc:
            raise IngestionError(
                "OCR is required but Tesseract is not installed/on PATH. See docs/setup.md."
            ) from exc
        except pytesseract.TesseractError as exc:
            raise IngestionError(
                f"OCR failed on page {page.number + 1}; check Tesseract language data "
                f"for OCR_LANGUAGE={settings.ocr_language}."
            ) from exc
        except RuntimeError as exc:
            raise IngestionError(
                f"OCR timed out on page {page.number + 1}; adjust OCR_TIMEOUT_SECONDS."
            ) from exc


def extract_pdf(content: bytes, settings: Settings) -> tuple[list[SourcePage], list[str]]:
    """Read physical pages; keep empty pages in provenance and warn about skipped text."""
    warnings: list[str] = []
    pages: list[SourcePage] = []
    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if not document.is_pdf:
                raise IngestionError("File content is not a PDF; check its extension.")
            if document.needs_pass:
                raise IngestionError("Password-protected PDF: supply an unlocked authorized copy.")
            if document.page_count > settings.max_pages:
                raise IngestionError("PDF exceeds MAX_PAGES.")
            total_ocr_budget = min(
                settings.ocr_timeout_seconds * max(1, min(document.page_count, 20)),
                300.0,
            )
            ocr_elapsed = 0.0
            for page in document:
                text = clean_text(page.get_text("text", sort=True))
                method = "native"
                if len("".join(text.split())) < settings.ocr_min_characters or not text:
                    if settings.ocr_enabled:
                        if ocr_elapsed >= total_ocr_budget:
                            warnings.append(
                                f"Page {page.number + 1}: total document OCR budget exhausted; "
                                "kept native text."
                            )
                        else:
                            ocr_start = time.monotonic()
                            recovered = clean_text(ocr_page(page, settings))
                            ocr_elapsed += time.monotonic() - ocr_start
                            native_len = len("".join(text.split()))
                            recovered_len = len("".join(recovered.split()))
                            if recovered and (not text or recovered_len > native_len):
                                text, method = recovered, "ocr"
                            elif not recovered and text:
                                warnings.append(
                                    f"Page {page.number + 1}: OCR returned no text; "
                                    "kept native text."
                                )
                            elif text:
                                warnings.append(
                                    f"Page {page.number + 1}: OCR did not improve on native text; "
                                    "kept native text."
                                )
                    else:
                        warnings.append(f"Page {page.number + 1}: low text; OCR is disabled.")
                if not text:
                    warnings.append(f"Page {page.number + 1}: no readable text; no chunks created.")
                pages.append(
                    SourcePage(
                        page=page.number + 1,
                        text=text,
                        page_kind="pdf_page",
                        extraction=method,
                    )
                )
    except IngestionError:
        raise
    except (RuntimeError, ValueError) as exc:
        raise IngestionError("Cannot read this PDF; it may be damaged or mislabeled.") from exc
    return pages, warnings
