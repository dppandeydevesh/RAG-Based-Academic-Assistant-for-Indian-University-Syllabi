import pytest
from app.config import Settings
from app.ingestion.chunk import chunk_pages, count_tokens
from app.ingestion.clean import clean_text
from app.ingestion.errors import IngestionError
from app.ingestion.models import SourcePage
from pydantic import ValidationError


def page(text, number=1):
    return SourcePage(page=number, text=text, page_kind="pdf_page")


def test_cleaning_preserves_headings_mathematical_meaning_and_hyphens():
    raw = "  Unit I\r\nTopic:\t Keys\r\n\r\n\r\n x² + y² = z²\x00 \nforeign-\nkey  "
    assert clean_text(raw) == "Unit I\nTopic: Keys\n\nx² + y² = z²\nforeign-\nkey"
    assert clean_text("cafe\u0301\u00a0 notes") == "café notes"
    assert clean_text(clean_text(raw)) == clean_text(raw)


@pytest.mark.parametrize("size", [256, 512, 1024])
def test_windows_bound_size_preserve_coverage_and_exact_overlap(settings, tags, size):
    settings = Settings(**(settings.model_dump() | {"chunk_size": size, "chunk_overlap": 32}))
    words = [f"token{i}" for i in range(size * 2 + 79)]
    chunks = chunk_pages([page(" ".join(words))], tags, "notes.pdf", "doc", settings)
    assert all(0 < c.token_count <= size for c in chunks)
    recovered = chunks[0].text.split()
    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert previous.text.split()[-32:] == current.text.split()[:32]
        recovered.extend(current.text.split()[32:])
    assert recovered == words
    assert all(count_tokens(c.text) == c.token_count for c in chunks)


def test_unit_topic_and_page_boundaries_do_not_share_overlap(settings, tags):
    pages = [
        page("UNIT I: Keys\nalpha\nTopic: Foreign keys\nbeta\nUNIT II: Relations\ngamma"),
        page("continued relation notes", 2),
    ]
    chunks = chunk_pages(pages, tags, "notes.pdf", "doc", settings)
    assert [c.metadata.unit for c in chunks] == [1, 1, 2, 2]
    assert [c.metadata.topic for c in chunks] == ["Keys", "Foreign keys", "Relations", "Relations"]
    assert [c.metadata.page for c in chunks] == [1, 1, 1, 2]
    assert "alpha" not in chunks[1].text
    assert "beta" not in chunks[2].text
    assert "gamma" not in chunks[3].text
    assert all(c.metadata.subject == tags.subject and c.metadata.year == 2026 for c in chunks)


def test_supplied_unit_must_agree_with_headings(settings, tags):
    with pytest.raises(IngestionError, match="conflicts"):
        chunk_pages(
            [page("Unit II: Transactions")],
            tags.model_copy(update={"unit": 1}),
            "notes.pdf",
            "doc",
            settings,
        )


def test_empty_pages_do_not_change_page_numbers_or_ids(settings, tags):
    pages = [page(""), page("Module 3\nserial execution", 2)]
    first = chunk_pages(pages, tags, "notes.pdf", "doc", settings)
    assert first == chunk_pages(pages, tags, "notes.pdf", "doc", settings)
    assert first[0].metadata.page == 2
    assert first[0].metadata.unit == 3


def test_unknown_unit_is_null_instead_of_guessed(settings, tags):
    chunks = chunk_pages([page("General introduction")], tags, "notes.pdf", "doc", settings)
    assert chunks[0].metadata.unit is None


@pytest.mark.parametrize("heading", ["UNIT |", "UNIT XI"])
def test_unrecognized_heading_does_not_inherit_previous_unit(settings, tags, heading):
    chunks = chunk_pages(
        [page(f"UNIT 2\nEarlier notes\n{heading}\nNew notes")],
        tags,
        "notes.pdf",
        "doc",
        settings,
    )
    assert chunks[0].metadata.unit == 2
    assert chunks[1].metadata.unit is None


def test_consecutive_unit_topic_headings_stay_with_content(settings, tags):
    chunks = chunk_pages(
        [page("UNIT I: Keys\nTopic: Primary keys\nA key identifies a row.")],
        tags,
        "notes.pdf",
        "doc",
        settings,
    )
    assert len(chunks) == 1
    assert chunks[0].metadata.topic == "Primary keys"
    assert "UNIT I" in chunks[0].text


@pytest.mark.parametrize("unit", [0, 100])
def test_out_of_range_unit_heading_is_rejected(settings, tags, unit):
    with pytest.raises(IngestionError, match="between 1 and 99"):
        chunk_pages([page(f"UNIT {unit}\nNotes")], tags, "notes.pdf", "doc", settings)


@pytest.mark.parametrize("overlap", [32, 33])
def test_non_advancing_windows_are_rejected(overlap):
    with pytest.raises(ValidationError, match="CHUNK_OVERLAP"):
        Settings(_env_file=None, chunk_size=32, chunk_overlap=overlap)


@pytest.mark.parametrize("subjects", [["Only one"], ["A", "a", "B"], ["A", "B", " "]])
def test_invalid_subject_scope_is_rejected(subjects):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, subjects=subjects)


def test_prose_module_c_keeps_unit_and_banner_is_skipped(settings, tags):
    text = (
        "GLA UNIVERSITY, MATHURA\n"
        "End Term Examination 2025\n"
        "Time: 3 Hours\n"
        "UNIT 2: Neural Models\n"
        "Module C discusses memory retention cleanly.\n"
        "Real body notes stay attached to Unit 2."
    )
    chunks = chunk_pages([page(text)], tags, "notes.pdf", "doc", settings)
    assert len(chunks) == 1
    assert chunks[0].metadata.unit == 2
    assert "Module C discusses memory retention" in chunks[0].text
    assert "GLA UNIVERSITY" not in chunks[0].text
