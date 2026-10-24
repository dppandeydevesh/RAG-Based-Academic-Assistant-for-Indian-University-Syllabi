import json

import pytest
from app.ingestion.cli import main
from app.ingestion.errors import IngestionError
from app.ingestion.models import DocumentTags, IngestionResult
from app.ingestion.pipeline import ingest_document, write_result


def test_full_pdf_ingestion_metadata_and_cache_hit(pdf_factory, settings, tags, monkeypatch):
    path = pdf_factory(["UNIT I: Keys\nA key uniquely identifies a tuple."])
    result = ingest_document(path, tags, settings)
    assert result.chunks[0].metadata.source_file == "notes.pdf"
    assert result.chunks[0].metadata.unit == 1
    assert not result.cache_hit

    def unexpected(*args):
        raise AssertionError("unchanged source should not be extracted again")

    monkeypatch.setattr("app.ingestion.pipeline.extract_pdf", unexpected)
    reused = ingest_document(path, tags, settings)
    assert reused.cache_hit
    assert reused.chunks == result.chunks
    assert len(list(settings.cache_dir.glob("*.json"))) == 1


def test_cache_changes_for_tags_configuration_bytes_and_filename(pdf_factory, settings, tags):
    path = pdf_factory(["Unit I\nSample notes for cache invalidation."])
    original = ingest_document(path, tags, settings)
    retagged = ingest_document(path, tags.model_copy(update={"year": 2025}), settings)
    rechunked = ingest_document(path, tags, settings.model_copy(update={"chunk_size": 40}))
    renamed_path = path.with_name("renamed.pdf")
    renamed_path.write_bytes(path.read_bytes())
    renamed = ingest_document(renamed_path, tags, settings)
    pdf_factory(["Unit II\nDifferent document bytes."], name=path.name)
    changed = ingest_document(path, tags, settings)
    assert len({result.document_id for result in [original, retagged, renamed, changed]}) == 4
    assert rechunked.document_id == original.document_id
    assert all(not result.cache_hit for result in [retagged, rechunked, renamed, changed])
    assert len(list(settings.cache_dir.glob("*.json"))) == 5


def test_cache_corruption_recovers(pdf_factory, settings, tags):
    path = pdf_factory(["Unit I\nSome text."])
    ingest_document(path, tags, settings)
    cache_path = next(settings.cache_dir.glob("*.json"))
    cache_path.write_text("{truncated", encoding="utf-8")
    result = ingest_document(path, tags, settings)
    assert not result.cache_hit
    assert any("unreadable" in warning for warning in result.warnings)
    assert IngestionResult.model_validate_json(cache_path.read_text()).chunks == result.chunks


def test_force_reprocesses_and_no_cache_creates_no_cache_files(pdf_factory, settings, tags):
    path = pdf_factory(["Unit I\nSome text."])
    ingest_document(path, tags, settings, use_cache=False)
    assert not settings.cache_dir.exists()
    ingest_document(path, tags, settings)
    assert not ingest_document(path, tags, settings, force=True).cache_hit


def test_docx_pipeline_preserves_logical_provenance(docx_factory, settings, tags):
    path = docx_factory(["UNIT I\nFirst notes", "UNIT II\nSecond notes"])
    result = ingest_document(path, tags, settings)
    assert [chunk.metadata.page for chunk in result.chunks] == [1, 2]
    assert [chunk.metadata.unit for chunk in result.chunks] == [1, 2]
    assert all(chunk.metadata.page_kind == "docx_logical" for chunk in result.chunks)


def test_missing_unit_warning_and_atomic_json_roundtrip(pdf_factory, settings, tags, tmp_path):
    path = pdf_factory(["General notes without a heading."])
    result = ingest_document(path, tags, settings)
    assert any("unit is null" in warning for warning in result.warnings)
    output = tmp_path / "nested" / "output.json"
    write_result(result, output)
    assert IngestionResult.model_validate_json(output.read_text()) == result
    assert not list(output.parent.glob("*.tmp"))


@pytest.mark.parametrize(
    "filename, content, message",
    [
        ("empty.pdf", b"", "empty"),
        ("notes.txt", b"text", "Only .pdf and .docx"),
        ("large.pdf", b"x" * (1024**2 + 1), "MAX_FILE_MB"),
    ],
)
def test_invalid_files_are_rejected(tmp_path, settings, tags, filename, content, message):
    path = tmp_path / filename
    path.write_bytes(content)
    with pytest.raises(IngestionError, match=message):
        ingest_document(path, tags, settings.model_copy(update={"max_file_mb": 1}))
    assert not settings.cache_dir.exists()


def test_missing_file_is_actionable(tmp_path, settings, tags):
    with pytest.raises(IngestionError, match="not found"):
        ingest_document(tmp_path / "missing.pdf", tags, settings)


def test_unapproved_subject_is_rejected(pdf_factory, settings):
    path = pdf_factory(["notes"])
    with pytest.raises(IngestionError, match="Unknown subject"):
        ingest_document(path, DocumentTags(subject="Unapproved", doc_type="notes"), settings)


def test_wholly_empty_source_is_not_cached(pdf_factory, settings, tags):
    with pytest.raises(IngestionError, match="No readable text"):
        ingest_document(pdf_factory([""]), tags, settings)
    assert not settings.cache_dir.exists()


def test_cli_success_and_error_exit_codes(pdf_factory, settings, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("app.ingestion.cli.Settings", lambda: settings)
    path = pdf_factory(["Unit I\nPrimary keys."])
    output = tmp_path / "result.json"
    args = [
        str(path),
        "--subject",
        "Database Management Systems",
        "--doc-type",
        "notes",
        "--output",
        str(output),
    ]
    assert main(args) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["chunks"] == 1
    assert output.exists()
    assert main(args[:-1] + [str(path)]) == 2
    assert "overwrite" in capsys.readouterr().err


def test_cli_errors_do_not_create_output(tmp_path, settings, monkeypatch, capsys):
    monkeypatch.setattr("app.ingestion.cli.Settings", lambda: settings)
    output = tmp_path / "out.json"
    args = [
        str(tmp_path / "missing.pdf"),
        "--subject",
        "Database Management Systems",
        "--doc-type",
        "notes",
        "--output",
        str(output),
    ]
    assert main(args) == 2
    assert "not found" in capsys.readouterr().err
    assert not output.exists()
