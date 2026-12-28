"""Durability tests for the Atlas-backed store, using an in-memory stand-in for MongoDB."""

import copy
import logging
import shutil
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from app.api import deps
from app.config import Settings
from app.ingestion.models import DocumentTags, IngestionResult
from app.retrieval import atlas_store
from app.retrieval.base import VectorFilter
from app.retrieval.factory import (
    create_embedding_client,
    create_manifest_store,
    create_vector_store,
)
from app.retrieval.indexer import IndexingResult, IndexPipeline


def _matches(document: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, expected in query.items():
        actual = document.get(key)
        if not isinstance(expected, dict):
            if actual != expected:
                return False
            continue
        for operator, operand in expected.items():
            if operator == "$in":
                if actual not in operand:
                    return False
            elif operator == "$lt":
                if actual is None or not actual < operand:
                    return False
            else:
                raise NotImplementedError(operator)
    return True


class _Cursor(list):
    def batch_size(self, _size: int) -> "_Cursor":
        return self


class FakeCollection:
    """The few MongoDB collection operations that the store relies on."""

    def __init__(self) -> None:
        self.documents: dict[str, dict[str, Any]] = {}
        self.fail_deletes = False
        self.fail_manifest_writes = False

    def find(self, query: dict[str, Any], _projection: Any = None) -> _Cursor:
        return _Cursor(copy.deepcopy(d) for d in self.documents.values() if _matches(d, query))

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        return next(iter(self.find(query)), None)

    def replace_one(self, query: dict[str, Any], document: dict[str, Any], upsert: bool) -> None:
        assert upsert
        if self.fail_manifest_writes and document.get("kind") == "manifest":
            raise ConnectionError("simulated Atlas write failure")
        self.documents[query["_id"]] = copy.deepcopy(document)

    def bulk_write(self, operations: list[Any], ordered: bool) -> None:
        for operation in operations:
            self.replace_one(operation._filter, operation._doc, upsert=True)

    def delete_many(self, query: dict[str, Any]) -> None:
        if self.fail_deletes:
            raise ConnectionError("simulated Atlas delete failure")
        for key in [k for k, d in self.documents.items() if _matches(d, query)]:
            del self.documents[key]

    def count_documents(self, query: dict[str, Any]) -> int:
        return len(self.find(query))

    def texts(self) -> set[str]:
        return {d["chunk"]["text"] for d in self.documents.values() if d.get("kind") == "chunk"}


@pytest.fixture
def collection(monkeypatch: pytest.MonkeyPatch) -> FakeCollection:
    fake = FakeCollection()

    class FakeClient:
        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            self.admin = self

        def command(self, _name: str) -> None:
            return None

        def __getitem__(self, _name: str) -> Any:
            return {"academic_chunks": fake}

        def close(self) -> None:
            return None

    monkeypatch.setattr(atlas_store, "MongoClient", FakeClient)
    return fake


@pytest.fixture
def atlas(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "vector_store_provider": "atlas",
            "mongodb_uri": Settings(
                _env_file=None, mongodb_uri="mongodb://user:secret@db.test/"
            ).mongodb_uri,
        }
    )


class Runtime:
    """One process lifetime of the app's storage objects."""

    def __init__(self, settings: Settings) -> None:
        self.store = create_vector_store(settings)
        self.manifests = create_manifest_store(settings)
        self.client = create_embedding_client(settings, use_cache=False)
        self.pipeline = IndexPipeline(self.store, self.manifests, self.client)

    def index(self, result: IngestionResult) -> IndexingResult:
        return self.pipeline.index_document(result)

    def texts(self, filters: VectorFilter | None = None) -> set[str]:
        return {chunk.text for chunk in self.store.scroll_chunks(filters)}

    def close(self) -> None:
        self.store.close()
        self.manifests.close()
        self.client.close()


@pytest.fixture
def start() -> Iterator[Callable[[Settings], Runtime]]:
    """Start a runtime, closing whichever one was running before."""
    running: list[Runtime] = []

    def _start(settings: Settings) -> Runtime:
        while running:
            running.pop().close()
        running.append(Runtime(settings))
        return running[-1]

    yield _start
    while running:
        running.pop().close()


def wipe_local_disk(settings: Settings) -> None:
    """Do what a Render Free restart does: lose every local file."""
    root = Path(settings.sqlite_path).parent
    for path in root.iterdir():
        shutil.rmtree(path) if path.is_dir() else path.unlink()


def forget_manifests(collection: FakeCollection) -> None:
    """Make Atlas look as it did before file versions were recorded there."""
    for key in [k for k, d in collection.documents.items() if d.get("kind") == "manifest"]:
        del collection.documents[key]
    for document in collection.documents.values():
        document.pop("stored_at", None)


def with_units(result: IngestionResult, units: list[int | None], tag: int | None):
    """Give each chunk its own detected unit, as a multi-unit upload has."""
    chunks = [
        chunk.model_copy(update={"metadata": chunk.metadata.model_copy(update={"unit": unit})})
        for chunk, unit in zip(result.chunks, units, strict=True)
    ]
    first = chunks[0].metadata
    tags = DocumentTags(subject=first.subject, doc_type=first.doc_type, unit=tag, year=first.year)
    return result.model_copy(update={"chunks": chunks, "tags": tags})


def test_replacement_after_restart_removes_old_version(
    atlas, collection, start, make_ingestion_result
):
    start(atlas).index(make_ingestion_result(["old one", "old two"]))
    wipe_local_disk(atlas)

    result = start(atlas).index(make_ingestion_result(["new one"]))

    assert result.status == "replaced"
    assert result.replaced_chunks == 2
    assert collection.texts() == {"new one"}
    wipe_local_disk(atlas)
    assert start(atlas).texts() == {"new one"}


def test_restart_restores_document_records_without_embedding_again(
    atlas, collection, start, make_ingestion_result, monkeypatch
):
    document = make_ingestion_result(["same text"])
    start(atlas).index(document)
    wipe_local_disk(atlas)

    runtime = start(atlas)
    assert [m.source_file for m in runtime.manifests.list_manifests()] == ["notes.pdf"]
    assert runtime.manifests.count_chunks() == 1
    monkeypatch.setattr(runtime.client, "embed_texts", lambda *a, **k: pytest.fail("re-embedded"))
    assert runtime.index(document).status == "unchanged"


def test_connecting_atlas_leaves_the_local_index_alone(
    settings, atlas, collection, start, make_ingestion_result
):
    local_document = make_ingestion_result(["local text"])
    start(settings).index(local_document)

    runtime = start(atlas)
    assert runtime.texts() == set()
    # The local record must not make Atlas skip a file it does not hold.
    assert runtime.index(local_document).status == "indexed"
    runtime.index(make_ingestion_result(["atlas only"]))
    assert collection.texts() == {"atlas only"}

    local = start(settings)
    assert local.texts() == {"local text"}
    assert local.index(local_document).status == "unchanged"


def test_unchanged_requires_the_chunks_to_exist(settings, start, make_ingestion_result):
    document = make_ingestion_result(["some text"])
    start(settings).index(document)
    start(settings).close()
    shutil.rmtree(settings.qdrant_path)

    runtime = start(settings)
    assert runtime.index(document).status != "unchanged"
    assert runtime.texts() == {"some text"}


def test_files_stored_before_versions_were_recorded_are_replaced(
    atlas, collection, start, make_ingestion_result, caplog
):
    runtime = start(atlas)
    runtime.index(make_ingestion_result(["version one"]))
    keep = make_ingestion_result(["other unit"], unit=2)
    runtime.index(keep)
    # Two versions of one file, left behind by an earlier restart.
    second = make_ingestion_result(["version two"])
    vectors = runtime.client.embed_texts([c.text for c in second.chunks])
    runtime.store.upsert(second.chunks, vectors)
    forget_manifests(collection)
    wipe_local_disk(atlas)

    with caplog.at_level(logging.WARNING):
        runtime = start(atlas)
    assert "notes.pdf" in caplog.text
    # Which version is newer is unknown, so nothing is deleted until it is uploaded again.
    assert runtime.texts() == {"version one", "version two", "other unit"}
    assert runtime.index(make_ingestion_result(["version three"])).status == "replaced"
    assert collection.texts() == {"version three", "other unit"}


@pytest.mark.parametrize(
    ("old_units", "new_units", "replaced"),
    [
        ([1, 2], [1, 3], True),
        ([1, 1], [1, 1], True),
        ([None, 1], [None, 2], True),
        ([1, 1], [1, 2], False),
    ],
)
def test_older_multi_unit_files_are_matched_conservatively(
    atlas, collection, start, make_ingestion_result, old_units, new_units, replaced
):
    old = with_units(make_ingestion_result(["old a", "old b"]), old_units, None)
    start(atlas).index(old)
    forget_manifests(collection)
    wipe_local_disk(atlas)

    runtime = start(atlas)
    runtime.index(with_units(make_ingestion_result(["new a", "new b"]), new_units, None))

    kept = set() if replaced else {"old a", "old b"}
    assert collection.texts() == {"new a", "new b"} | kept
    expected = 1 if replaced else 2
    assert len(runtime.manifests.list_manifests()) == expected
    wipe_local_disk(atlas)
    assert len(start(atlas).manifests.list_manifests()) == expected


def test_cleanup_interrupted_by_a_restart_is_finished(
    atlas, collection, start, make_ingestion_result
):
    runtime = start(atlas)
    runtime.index(make_ingestion_result(["old"]))
    collection.fail_deletes = True
    with pytest.raises(ConnectionError):
        runtime.index(make_ingestion_result(["new"]))
    assert collection.texts() == {"old", "new"}
    collection.fail_deletes = False
    wipe_local_disk(atlas)

    runtime = start(atlas)
    assert runtime.texts() == collection.texts() == {"new"}
    assert [m.status for m in runtime.manifests.list_manifests()] == ["indexed"]


def test_failed_commit_keeps_the_previous_version(atlas, collection, start, make_ingestion_result):
    runtime = start(atlas)
    old = make_ingestion_result(["old"])
    runtime.index(old)
    collection.fail_manifest_writes = True
    with pytest.raises(ConnectionError):
        runtime.index(make_ingestion_result(["new"]))
    collection.fail_manifest_writes = False

    assert runtime.texts() == collection.texts() == {"old"}
    assert runtime.manifests.list_manifests()[0].document_id == old.document_id
    wipe_local_disk(atlas)
    assert start(atlas).texts() == {"old"}


def test_partly_uploaded_version_is_not_served(atlas, collection, start, make_ingestion_result):
    runtime = start(atlas)
    runtime.index(make_ingestion_result(["old"]))
    partial = make_ingestion_result(["partial"])
    vectors = runtime.client.embed_texts(["partial"])
    runtime.store.upsert(partial.chunks, vectors)  # The process stops before the commit.
    wipe_local_disk(atlas)

    # A recent one may belong to an upload still running in the outgoing instance.
    assert start(atlas).texts() == {"old"}
    assert collection.texts() == {"old", "partial"}
    collection.documents[partial.chunks[0].id]["stored_at"] = datetime.now(UTC) - timedelta(days=2)
    assert start(atlas).texts() == {"old"}
    assert collection.texts() == {"old"}


def test_record_without_its_chunks_never_deletes_the_older_version(
    atlas, collection, start, make_ingestion_result
):
    runtime = start(atlas)
    old, new = make_ingestion_result(["old"]), make_ingestion_result(["new"])
    runtime.index(old)
    collection.fail_deletes = True
    with pytest.raises(ConnectionError):
        runtime.index(new)
    collection.fail_deletes = False
    del collection.documents[new.chunks[0].id]
    wipe_local_disk(atlas)

    assert start(atlas).texts() == {"old"}
    assert collection.texts() == {"old"}


def test_recovered_cleanup_also_updates_keyword_search(
    atlas, collection, make_ingestion_result, monkeypatch
):
    refreshed: list[bool] = []
    monkeypatch.setattr(deps, "refresh_runtime_bm25", lambda _settings: refreshed.append(True))
    deps.set_runtime_lifespan(True)
    try:
        for text in ("old", "new"):
            collection.fail_deletes = text == "new"
            pipeline = deps.get_index_pipeline(atlas)
            try:
                next(pipeline).index_document(make_ingestion_result([text]))
            except ConnectionError:
                assert text == "new"
            pipeline.close()
        collection.fail_deletes = False
        assert refreshed == []
        pipeline = deps.get_index_pipeline(atlas)
        assert next(pipeline).vector_store.count() == 1
        pipeline.close()
        assert refreshed == [True]
    finally:
        deps.set_runtime_lifespan(False)


def test_atlas_cache_paths_ignore_credentials_but_not_the_database(settings, atlas):
    rotated = atlas.model_copy(
        update={
            "mongodb_uri": Settings(
                _env_file=None, mongodb_uri="mongodb://user:rotated@db.test/"
            ).mongodb_uri
        }
    )
    other = atlas.model_copy(update={"mongodb_database": "other"})
    assert settings.index_qdrant_path == settings.qdrant_path
    assert settings.index_manifest_path == settings.sqlite_path
    assert atlas.index_qdrant_path == rotated.index_qdrant_path != settings.qdrant_path
    assert atlas.index_manifest_path not in {other.index_manifest_path, settings.sqlite_path}


def test_readiness_counts_documents_before_the_first_question(
    atlas, collection, start, make_ingestion_result
):
    start(atlas).index(make_ingestion_result(["one", "two"]))
    start(atlas).close()
    wipe_local_disk(atlas)

    status = deps.inspect_index_storage(atlas)

    assert status["indexed_documents"] == 1
    assert status["indexed_chunks"] == status["durable_chunks"] == 2
