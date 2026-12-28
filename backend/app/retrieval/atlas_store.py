"""Atlas-backed durable chunk storage with Qdrant as a rebuildable retrieval cache.

A document record is the commit marker for a file version. It is written after the
version's chunks, so a restart can tell current chunks from obsolete or partial ones.
"""

import logging
import threading
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pymongo import MongoClient, ReplaceOne

from app.ingestion.models import Chunk, DocumentTags
from app.retrieval.base import SearchResult, VectorFilter, VectorStore
from app.retrieval.errors import IndexIncompatibilityError
from app.retrieval.manifest import DocumentManifest, DurableManifestSource, ManifestStore
from app.retrieval.qdrant import QdrantVectorStore

logger = logging.getLogger(__name__)

# During a deploy, the outgoing instance may still be uploading while the new one starts.
_UNCOMMITTED_GRACE = timedelta(days=1)


class AtlasBackedVectorStore(VectorStore, DurableManifestSource):
    """Persist chunk text, provenance, and embeddings in Atlas; search with local Qdrant."""

    def __init__(
        self,
        *,
        uri: str,
        database: str,
        collection: str,
        qdrant_path: Path | str,
        qdrant_collection: str,
        dimension: int,
        embedding_provider: str,
        embedding_model: str,
    ) -> None:
        self._client = MongoClient(uri, serverSelectionTimeoutMS=7000, connectTimeoutMS=7000)
        self._client.admin.command("ping")
        self._collection = self._client[database][collection]
        self._index_config = self._collection.find_one({"_id": "__index_config__"})
        expected_config = {
            "embedding_provider": embedding_provider,
            "embedding_model": embedding_model,
            "dimension": dimension,
        }
        if self._index_config is not None and any(
            self._index_config.get(key) != value for key, value in expected_config.items()
        ):
            self._client.close()
            raise IndexIncompatibilityError(
                "The Atlas index uses a different embedding provider, model, or dimension. "
                "Re-index the approved source files with the configured embedding model."
            )
        self._expected_config = expected_config
        self._store = QdrantVectorStore(
            path=qdrant_path,
            collection_name=qdrant_collection,
            dimension=dimension,
        )
        self._manifest_lock = threading.Lock()
        self._manifests: dict[str, DocumentManifest] = {}
        try:
            self._restore_cache()
        except Exception:
            self.close()
            raise

    def _load_manifests(self) -> set[str]:
        """Load document records, finish old cleanups, and return the chunk IDs to serve."""
        # Chunks stored before versions were recorded have no timestamp.
        stored_at = {
            record["_id"]: record.get("stored_at")
            for record in self._collection.find({"kind": "chunk"}, {"_id": 1, "stored_at": 1})
        }
        incomplete: set[str] = set()
        for record in self._collection.find({"kind": "manifest"}):
            manifest = DocumentManifest.model_validate(record["manifest"])
            if stored_at.keys() >= set(manifest.chunk_ids):
                self._manifests[manifest.replacement_key] = manifest
            else:
                logger.warning("Atlas is missing chunks of %s.", manifest.source_file)
                incomplete.update(manifest.chunk_ids, manifest.pending_delete_ids)

        current = {cid for m in self._manifests.values() for cid in m.chunk_ids}
        pending = {cid for m in self._manifests.values() for cid in m.pending_delete_ids} - current
        if pending:
            self._collection.delete_many({"_id": {"$in": list(pending)}})
        for manifest in list(self._manifests.values()):
            if manifest.pending_delete_ids:
                self._write_manifest(
                    manifest.model_copy(update={"pending_delete_ids": [], "status": "indexed"})
                )

        others = stored_at.keys() - current - pending
        untracked = {cid for cid in others if stored_at[cid] is None or cid in incomplete}
        if others - untracked:
            # Left by uploads that never finished. They are not served, and are deleted later.
            self._collection.delete_many(
                {
                    "_id": {"$in": list(others - untracked)},
                    "stored_at": {"$lt": datetime.now(UTC) - _UNCOMMITTED_GRACE},
                }
            )
        return current | untracked

    def _adopt_untracked(self, chunks: Sequence[Chunk]) -> None:
        """Rebuild records for files that have none, so uploading them again replaces them."""
        documents: dict[str, list[Chunk]] = {}
        for chunk in chunks:
            documents.setdefault(chunk.document_id, []).append(chunk)
        versions: dict[str, int] = {}
        for document_id, members in documents.items():
            first = members[0].metadata
            units = {chunk.metadata.unit for chunk in members}
            tags = DocumentTags(
                subject=first.subject,
                doc_type=first.doc_type,
                unit=units.pop() if len(units) == 1 else None,
                year=first.year,
            )
            key = ManifestStore.compute_replacement_key(first.source_file, tags)
            versions[key] = versions.get(key, 0) + 1
            known = self._manifests.get(key)
            if known is not None:
                versions[key] = max(versions[key], 2)
            chunk_ids = [*(known.chunk_ids if known else []), *(chunk.id for chunk in members)]
            self._manifests[key] = DocumentManifest(
                replacement_key=key,
                source_file=first.source_file,
                **tags.model_dump(),
                document_id=document_id,
                # Unknown content: an empty hash never counts as unchanged.
                content_sha256="",
                chunk_ids=chunk_ids,
                chunk_count=len(chunk_ids),
                indexed_at="",
                embedding_provider=self._expected_config["embedding_provider"],
                embedding_model=self._expected_config["embedding_model"],
                embedding_dimension=self._expected_config["dimension"],
            )
        for key, count in versions.items():
            if count > 1:
                logger.warning(
                    "Atlas holds more than one version of %s (%s). Upload it again to keep only "
                    "the current one.",
                    self._manifests[key].source_file,
                    self._manifests[key].subject,
                )

    def _restore_cache(self) -> None:
        """Rehydrate the disposable Qdrant cache from Atlas on process startup."""
        served = self._load_manifests()
        tracked = {cid for m in self._manifests.values() for cid in m.chunk_ids}
        untracked: list[Chunk] = []
        self._store.clear()
        batch: list[Chunk] = []
        vectors: list[list[float]] = []
        for record in self._collection.find(
            {"kind": "chunk"}, {"_id": 1, "chunk": 1, "vector": 1}
        ).batch_size(100):
            if record["_id"] not in served:
                continue
            chunk_data = record.get("chunk")
            vector = record.get("vector")
            if not isinstance(chunk_data, dict) or not isinstance(vector, list):
                continue
            batch.append(Chunk.model_validate(chunk_data))
            vectors.append([float(value) for value in vector])
            if record["_id"] not in tracked:
                untracked.append(batch[-1])
            if len(batch) == 100:
                self._store.upsert(batch, vectors)
                batch, vectors = [], []
        if batch:
            self._store.upsert(batch, vectors)
        self._adopt_untracked(untracked)

    def _write_manifest(self, manifest: DocumentManifest) -> None:
        record_id = f"manifest:{manifest.replacement_key}"
        self._collection.replace_one(
            {"_id": record_id},
            {"_id": record_id, "kind": "manifest", "manifest": manifest.model_dump(mode="json")},
            upsert=True,
        )
        self._manifests[manifest.replacement_key] = manifest

    def manifests(self) -> dict[str, DocumentManifest]:
        with self._manifest_lock:
            return dict(self._manifests)

    def save_manifest(self, manifest: DocumentManifest, *, supersedes: str | None = None) -> None:
        with self._manifest_lock:
            self._write_manifest(manifest)
            if supersedes is not None:
                self._manifests.pop(supersedes, None)

    def upsert(
        self,
        chunks: Sequence[Chunk],
        vectors: Sequence[Sequence[float]],
    ) -> int:
        """Write the durable copy first, then update the query cache."""
        if len(chunks) != len(vectors):
            raise ValueError(f"Mismatched chunks ({len(chunks)}) and vectors ({len(vectors)})")
        if not chunks:
            return 0
        stored_at = datetime.now(UTC)
        operations = [
            ReplaceOne(
                {"_id": chunk.id},
                {
                    "_id": chunk.id,
                    "kind": "chunk",
                    "chunk": chunk.model_dump(mode="json"),
                    "vector": [float(value) for value in vector],
                    "stored_at": stored_at,
                },
                upsert=True,
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        self._collection.replace_one(
            {"_id": "__index_config__"},
            {"_id": "__index_config__", **self._expected_config},
            upsert=True,
        )
        self._collection.bulk_write(operations, ordered=False)
        return self._store.upsert(chunks, vectors)

    def search(
        self,
        query_vector: Sequence[float],
        *,
        top_k: int = 5,
        filters: VectorFilter | None = None,
    ) -> list[SearchResult]:
        return self._store.search(query_vector, top_k=top_k, filters=filters)

    def delete_chunks(self, chunk_ids: Sequence[str]) -> int:
        if not chunk_ids:
            return 0
        self._collection.delete_many({"_id": {"$in": list(chunk_ids)}})
        return self._store.delete_chunks(chunk_ids)

    def get_chunks(self, chunk_ids: Sequence[str]) -> list[Chunk]:
        return self._store.get_chunks(chunk_ids)

    def count(self) -> int:
        return self._store.count()

    def durable_count(self) -> int:
        """Return the number of chunks currently stored in Atlas."""
        return int(self._collection.count_documents({"kind": "chunk"}))

    def check_connection(self) -> None:
        """Raise when Atlas is unavailable instead of silently falling back to local-only data."""
        self._client.admin.command("ping")

    def scroll_chunks(
        self,
        filters: VectorFilter | None = None,
        limit: int | None = None,
    ) -> list[Chunk]:
        return self._store.scroll_chunks(filters=filters, limit=limit)

    def close(self) -> None:
        self._store.close()
        self._client.close()
