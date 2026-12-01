"""Explainable section-aware windows with a model-independent token approximation."""

import hashlib
import re
from collections.abc import Iterator

from app.config import Settings
from app.ingestion.errors import IngestionError
from app.ingestion.models import Chunk, ChunkMetadata, DocumentTags, SourcePage

TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)
UNIT = re.compile(
    r"^(?:unit|module)\s*[-:]?\s*"
    r"(\d+|\|(?=\s|$)|(?-i:I|II|III|IV|V|VI|VII|VIII|IX|X)(?=\s*[:.\-–—]|\s+[A-Z]|$)|"
    r"(?-i:[IVXLCDM]+)(?=\s*[:.\-–—]|$))"
    r"\s*[:.\-–—]?\s*(.*)$",
    re.I,
)
TOPIC = re.compile(r"^topic\s*[:\-–—]\s*(.+)$", re.I)
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
_BANNER_LINE_RE = re.compile(
    r"^(?:GLA\s+UNIVERSITY\b|B\.?\s*Tech\b|Roll\s*No\b|Course\s*Code\b|Subject\s*Code\b|"
    r"End\s+Term\b|Mid\s+Term\b|Time\s*:|Max(?:imum)?\.?\s*Marks\b|P\.?T\.?O\.?|"
    r"Page\s+\d+\s+of\s+\d+\b|Total\s+No\.?\s+of\s+(?:Pages|Questions)\b)",
    re.I,
)


def count_tokens(text: str) -> int:
    """Count words/punctuation, not Gemini or BGE model tokens."""
    return len(TOKEN.findall(text))


def _is_institutional_banner(lines: list[str]) -> bool:
    """Detect short administrative exam/page header preambles before the first Unit heading."""
    non_empty = [line.strip() for line in lines if line.strip()]
    if not non_empty or len(non_empty) > 6:
        return False
    return count_tokens("\n".join(non_empty)) <= 35 and all(
        _BANNER_LINE_RE.match(line) for line in non_empty
    )


def _sections(
    pages: list[SourcePage],
    tags: DocumentTags,
) -> Iterator[tuple[SourcePage, int | None, str | None, str]]:
    unit, topic = tags.unit, None
    for page in pages:
        lines: list[str] = []
        for line in page.text.splitlines():
            unit_match, topic_match = UNIT.fullmatch(line.strip()), TOPIC.fullmatch(line.strip())
            detected = None
            if unit_match:
                label = unit_match[1]
                detected = int(label) if label.isdigit() else ROMAN.get(label.upper())
            if unit_match:
                if detected is not None and not 1 <= detected <= 99:
                    raise IngestionError(f"Page {page.page}: unit number must be between 1 and 99.")
                if lines and not _is_institutional_banner(lines):
                    yield page, unit, topic, "\n".join(lines)
                lines.clear()
                if tags.unit is not None and detected is not None and detected != tags.unit:
                    raise IngestionError(
                        f"Page {page.page}: detected unit {detected} conflicts with supplied "
                        f"unit {tags.unit}. Remove --unit for a multi-unit document."
                    )
                # Never carry a previous unit through an unreadable/new unit heading.
                unit = detected if detected is not None else tags.unit
                topic = unit_match[2].strip() or None
            elif topic_match:
                # A unit heading immediately followed by its first topic belongs together.
                if any(item.strip() and not UNIT.fullmatch(item.strip()) for item in lines):
                    yield page, unit, topic, "\n".join(lines)
                    lines.clear()
                topic = topic_match[1].strip()
            lines.append(line)
        if lines:
            yield page, unit, topic, "\n".join(lines)


def chunk_pages(
    pages: list[SourcePage],
    tags: DocumentTags,
    source_file: str,
    document_id: str,
    settings: Settings,
) -> list[Chunk]:
    """Split on page/unit/topic boundaries and overlap only within each section.

    Detected units/topics carry forward onto subsequent pages. A supplied unit
    must agree with explicit headings, preventing silent metadata mislabelling.
    """
    chunks: list[Chunk] = []
    for page, unit, topic, section in _sections(pages, tags):
        metadata = ChunkMetadata(
            **tags.model_dump(exclude={"unit"}),
            unit=unit,
            topic=topic,
            source_file=source_file,
            page=page.page,
            page_kind=page.page_kind,
            extraction=page.extraction,
        )
        matches = list(TOKEN.finditer(section))
        for start in range(0, len(matches), settings.chunk_size - settings.chunk_overlap):
            end = min(start + settings.chunk_size, len(matches))
            text = section[matches[start].start() : matches[end - 1].end()]
            identity = f"{document_id}:{len(chunks)}:{metadata.model_dump_json()}:{text}"
            chunks.append(
                Chunk(
                    id=hashlib.sha256(identity.encode()).hexdigest(),
                    document_id=document_id,
                    text=text,
                    token_count=end - start,
                    metadata=metadata,
                )
            )
            if end == len(matches):
                break
    return chunks
