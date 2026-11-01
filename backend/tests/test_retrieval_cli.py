"""Tests for the local indexing and search CLI."""

import json
from pathlib import Path

from app.ingestion.pipeline import write_result
from app.retrieval.cli import main
from app.retrieval.fake import FakeEmbeddingClient


def test_cli_index_search_and_status(tmp_path: Path, make_ingestion_result, monkeypatch, capsys):
    # Route storage to temporary directories
    qdrant_dir = tmp_path / "cli_qdrant"
    sqlite_file = tmp_path / "cli_manifest.sqlite3"
    cache_dir = tmp_path / "cli_cache"

    monkeypatch.setenv("QDRANT_PATH", str(qdrant_dir))
    monkeypatch.setenv("SQLITE_PATH", str(sqlite_file))
    monkeypatch.setenv("EMBEDDING_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("EMBEDDING_PROVIDER", "fake")
    monkeypatch.setenv("GEMINI_EMBEDDING_DIM", "32")

    # Prepare an ingestion result file
    res = make_ingestion_result(["Unit 1: Relational Algebra", "Unit 1: SQL Joins"])
    json_path = tmp_path / "ingested.json"
    write_result(res, json_path)

    # 1. Test CLI index
    code = main(["index", str(json_path)])
    assert code == 0
    captured = capsys.readouterr()
    index_out = json.loads(captured.out)
    assert index_out["status"] == "indexed"
    assert index_out["chunks_indexed"] == 2

    # 2. Test re-index is unchanged
    code_reindex = main(["index", str(json_path)])
    assert code_reindex == 0
    captured_reindex = capsys.readouterr()
    reindex_out = json.loads(captured_reindex.out)
    assert reindex_out["status"] == "unchanged"
    assert reindex_out["chunks_indexed"] == 0

    # 3. Test CLI status
    code_status = main(["status"])
    assert code_status == 0
    captured_status = capsys.readouterr()
    status_out = json.loads(captured_status.out)
    assert status_out["documents_indexed"] == 1
    assert status_out["qdrant_point_count"] == 2

    # 4. Test CLI search
    code_search = main(["search", "Relational Algebra", "--subject", "Database Management Systems"])
    assert code_search == 0
    captured_search = capsys.readouterr()
    search_out = json.loads(captured_search.out)
    assert search_out["total_matches"] > 0
    assert "Relational Algebra" in search_out["matches"][0]["snippet"]

    # 5. Test search with mismatched filter yields 0 matches
    code_empty = main(["search", "Relational Algebra", "--unit", "99"])
    assert code_empty == 0
    search_empty = json.loads(capsys.readouterr().out)
    assert search_empty["total_matches"] == 0


def test_cli_missing_file_returns_exit_2(tmp_path: Path, capsys):
    code = main(["index", str(tmp_path / "nonexistent.json")])
    assert code == 2
    captured = capsys.readouterr()
    assert "Indexing command failed" in captured.err


def test_cli_refuses_search_after_embedding_model_changes(
    tmp_path: Path, make_ingestion_result, monkeypatch, capsys
):
    monkeypatch.setenv("QDRANT_PATH", str(tmp_path / "qdrant"))
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "manifest.sqlite3"))
    monkeypatch.setenv("EMBEDDING_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("EMBEDDING_PROVIDER", "fake")
    monkeypatch.setenv("GEMINI_EMBEDDING_DIM", "32")

    result_path = tmp_path / "ingested.json"
    write_result(make_ingestion_result(["A supported source passage"]), result_path)
    assert main(["index", str(result_path)]) == 0
    capsys.readouterr()

    # Same dimension but a different model must be rejected before querying Qdrant.
    monkeypatch.setattr(
        "app.retrieval.cli.create_embedding_client",
        lambda settings, use_cache=True: FakeEmbeddingClient(
            dimension=32, model_name="different-model"
        ),
    )
    assert main(["search", "supported passage"]) == 2
    assert "different-model" in capsys.readouterr().err

    # Status must enforce the same compatibility check as indexing and searching.
    assert main(["status"]) == 2
    assert "different-model" in capsys.readouterr().err
