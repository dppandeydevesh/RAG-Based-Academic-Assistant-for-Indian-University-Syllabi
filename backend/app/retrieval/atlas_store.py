"""Atlas-backed durable chunk storage with Qdrant as a rebuildable retrieval cache."""

from collections.abc import Sequence
from pathlib import Path

from pymongo import MongoClient, ReplaceOne

from app.ingestion.models import Chunk
from app.retrieval.base import SearchResult, VectorFilter, VectorStore
from app.retrieval.errors import IndexIncompatibilityError
from app.retrieval.qdrant import QdrantVectorStore


class AtlasBackedVectorStore(VectorStore):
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
        self._restore_cache()

    def _restore_cache(self) -> None:
        """Rehydrate the disposable Qdrant cache from Atlas on process startup."""
        self._store.clear()
        batch: list[Chunk] = []
        vectors: list[list[float]] = []
        for record in self._collection.find(
            {"kind": "chunk"}, {"_id": 1, "chunk": 1, "vector": 1}
        ).batch_size(100):
            chunk_data = record.get("chunk")
            vector = record.get("vector")
            if not isinstance(chunk_data, dict) or not isinstance(vector, list):
                continue
            batch.append(Chunk.model_validate(chunk_data))
            vectors.append([float(value) for value in vector])
            if len(batch) == 100:
                self._store.upsert(batch, vectors)
                batch, vectors = [], []
        if batch:
            self._store.upsert(batch, vectors)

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
        operations = [
            ReplaceOne(
                {"_id": chunk.id},
                {
                    "_id": chunk.id,
                    "kind": "chunk",
                    "chunk": chunk.model_dump(mode="json"),
                    "vector": [float(value) for value in vector],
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
