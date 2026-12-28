"""Qdrant local embedded vector store implementing the VectorStore interface."""

import logging
import threading
import uuid
from collections.abc import Sequence
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointIdsList,
    PointStruct,
    VectorParams,
)

from app.ingestion.models import Chunk, ChunkMetadata
from app.retrieval.base import SearchResult, VectorFilter, VectorStore
from app.retrieval.errors import IndexIncompatibilityError

logger = logging.getLogger(__name__)


def chunk_id_to_point_id(chunk_id: str) -> str:
    """Map a deterministic 64-char SHA chunk ID to a standard RFC 4122 UUID for Qdrant."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"urn:academic-chunk:{chunk_id}"))


class QdrantVectorStore(VectorStore):
    """Local embedded Qdrant store with schema verification and metadata filtering."""

    def __init__(
        self,
        path: Path | str,
        collection_name: str = "academic_chunks",
        dimension: int = 768,
        client: QdrantClient | None = None,
    ) -> None:
        self.path = Path(path) if isinstance(path, str) and path != ":memory:" else path
        self.collection_name = collection_name
        self.dimension = dimension
        self._lock = threading.RLock()
        self._closed = False

        if client is not None:
            self._client = client
        elif self.path == ":memory:":
            self._client = QdrantClient(location=":memory:")
        else:
            assert isinstance(self.path, Path)
            self.path.mkdir(parents=True, exist_ok=True)
            self._client = QdrantClient(path=str(self.path))

        self._ensure_collection()

    def _ensure_collection(self) -> None:
        with self._lock:
            collections = [c.name for c in self._client.get_collections().collections]
            if self.collection_name in collections:
                info = self._client.get_collection(self.collection_name)
                params = info.config.params.vectors
                stored_size = getattr(params, "size", None)
                if stored_size is None and isinstance(params, dict):
                    stored_size = params.get("size")
                if stored_size is not None and stored_size != self.dimension:
                    raise IndexIncompatibilityError(
                        f"Qdrant collection '{self.collection_name}' was configured with dimension "
                        f"{stored_size}, but current settings require {self.dimension}."
                    )
                stored_distance = getattr(params, "distance", None)
                if stored_distance is None and isinstance(params, dict):
                    stored_distance = params.get("distance")
                if stored_distance is not None:
                    normalized_distance = getattr(stored_distance, "value", stored_distance)
                    if str(normalized_distance).casefold() != Distance.COSINE.value.casefold():
                        raise IndexIncompatibilityError(
                            f"Qdrant collection '{self.collection_name}' uses distance metric "
                            f"'{normalized_distance}', but COSINE is required."
                        )
            else:
                self._client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(size=self.dimension, distance=Distance.COSINE),
                )

    def upsert(
        self,
        chunks: Sequence[Chunk],
        vectors: Sequence[Sequence[float]],
    ) -> int:
        if not chunks:
            return 0
        if len(chunks) != len(vectors):
            raise ValueError(f"Mismatched chunks ({len(chunks)}) and vectors ({len(vectors)})")

        points: list[PointStruct] = []
        for chunk, vector in zip(chunks, vectors, strict=True):
            point_id = chunk_id_to_point_id(chunk.id)
            payload = {
                "chunk_id": chunk.id,
                "document_id": chunk.document_id,
                "text": chunk.text,
                "token_count": chunk.token_count,
                "metadata": chunk.metadata.model_dump(mode="json"),
                "subject": chunk.metadata.subject,
                "doc_type": chunk.metadata.doc_type.value,
                "unit": chunk.metadata.unit,
                "year": chunk.metadata.year,
                "source_file": chunk.metadata.source_file,
                "page": chunk.metadata.page,
                "page_kind": chunk.metadata.page_kind,
                "extraction": chunk.metadata.extraction,
            }
            points.append(
                PointStruct(
                    id=point_id,
                    vector=list(vector),
                    payload=payload,
                )
            )

        with self._lock:
            self._client.upsert(collection_name=self.collection_name, points=points)
        return len(points)

    @staticmethod
    def _build_query_filter(filters: VectorFilter | None) -> Filter | None:
        if not filters:
            return None
        conditions: list[FieldCondition] = []
        excluded: list[FieldCondition] = []
        if filters.subject is not None:
            conditions.append(
                FieldCondition(key="subject", match=MatchValue(value=filters.subject))
            )
        elif filters.allowed_subjects:
            conditions.append(
                FieldCondition(
                    key="subject",
                    match=MatchAny(any=list(filters.allowed_subjects)),
                )
            )
        if filters.doc_type is not None:
            conditions.append(
                FieldCondition(key="doc_type", match=MatchValue(value=filters.doc_type.value))
            )
        if filters.exclude_doc_types:
            excluded.extend(
                FieldCondition(key="doc_type", match=MatchValue(value=kind.value))
                for kind in filters.exclude_doc_types
            )
        if filters.unit is not None:
            conditions.append(FieldCondition(key="unit", match=MatchValue(value=filters.unit)))
        if filters.year is not None:
            conditions.append(FieldCondition(key="year", match=MatchValue(value=filters.year)))
        if filters.source_file is not None:
            conditions.append(
                FieldCondition(key="source_file", match=MatchValue(value=filters.source_file))
            )
        if not conditions and not excluded:
            return None
        return Filter(must=conditions or None, must_not=excluded or None)

    def search(
        self,
        query_vector: Sequence[float],
        *,
        top_k: int = 5,
        filters: VectorFilter | None = None,
    ) -> list[SearchResult]:
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")
        if len(query_vector) != self.dimension:
            raise ValueError(
                f"Query vector dimension {len(query_vector)} does not match "
                f"index dimension {self.dimension}"
            )

        query_filter = self._build_query_filter(filters)

        with self._lock:
            response = self._client.query_points(
                collection_name=self.collection_name,
                query=list(query_vector),
                limit=top_k,
                query_filter=query_filter,
                with_payload=True,
            )

        results: list[SearchResult] = []
        for pt in response.points:
            payload = pt.payload or {}
            meta_dict = payload.get("metadata", {})
            results.append(
                SearchResult(
                    chunk_id=payload.get("chunk_id", str(pt.id)),
                    document_id=payload.get("document_id", ""),
                    score=float(pt.score) if pt.score is not None else 0.0,
                    text=payload.get("text", ""),
                    metadata=ChunkMetadata.model_validate(meta_dict),
                )
            )
        return results

    def delete_chunks(self, chunk_ids: Sequence[str]) -> int:
        if not chunk_ids:
            return 0
        point_ids = [chunk_id_to_point_id(cid) for cid in chunk_ids]
        with self._lock:
            self._client.delete(
                collection_name=self.collection_name,
                points_selector=PointIdsList(points=point_ids),
            )
        return len(point_ids)

    def get_chunks(self, chunk_ids: Sequence[str]) -> list[Chunk]:
        if not chunk_ids:
            return []
        point_ids = [chunk_id_to_point_id(cid) for cid in chunk_ids]
        with self._lock:
            records = self._client.retrieve(
                collection_name=self.collection_name,
                ids=point_ids,
                with_payload=True,
            )
        chunks: list[Chunk] = []
        for record in records:
            payload = record.payload or {}
            chunks.append(
                Chunk(
                    id=payload["chunk_id"],
                    document_id=payload["document_id"],
                    text=payload["text"],
                    token_count=payload["token_count"],
                    metadata=ChunkMetadata.model_validate(payload["metadata"]),
                )
            )
        return chunks

    def count(self) -> int:
        with self._lock:
            return self._client.count(collection_name=self.collection_name).count

    def clear(self) -> None:
        """Delete all local points so an external durable store can rebuild this cache."""
        with self._lock:
            self._client.delete_collection(collection_name=self.collection_name)
            self._client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=self.dimension, distance=Distance.COSINE),
            )

    def scroll_chunks(
        self,
        filters: VectorFilter | None = None,
        limit: int | None = None,
    ) -> list[Chunk]:
        query_filter = self._build_query_filter(filters)
        chunks: list[Chunk] = []
        offset = None
        batch_limit = 100 if limit is None else max(1, min(limit, 100))

        with self._lock:
            while True:
                records, next_offset = self._client.scroll(
                    collection_name=self.collection_name,
                    scroll_filter=query_filter,
                    limit=batch_limit,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
                for record in records:
                    payload = record.payload or {}
                    chunks.append(
                        Chunk(
                            id=payload["chunk_id"],
                            document_id=payload["document_id"],
                            text=payload["text"],
                            token_count=payload["token_count"],
                            metadata=ChunkMetadata.model_validate(payload["metadata"]),
                        )
                    )
                    if limit is not None and len(chunks) >= limit:
                        return chunks[:limit]
                if next_offset is None or not records:
                    break
                offset = next_offset

        return chunks

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._client.close()
                self._closed = True
