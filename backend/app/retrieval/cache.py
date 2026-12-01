"""Persistent disk caching and batching for embedding requests."""

import hashlib
import json
import logging
import math
import os
from collections.abc import Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.retrieval.base import EmbeddingClient, EmbeddingTask
from app.retrieval.errors import EmbeddingProviderError

logger = logging.getLogger(__name__)


class EmbeddingCache:
    """Content-addressed disk cache storing computed embedding vectors atomically."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def compute_key(provider: str, model: str, task: str, dimension: int, text: str) -> str:
        """Derive a deterministic SHA-256 key from all output-affecting parameters."""
        identity = json.dumps(
            {
                "dim": dimension,
                "model": model,
                "provider": provider,
                "task": task,
                "text": text,
            },
            sort_keys=True,
        )
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()

    def get(self, key: str, expected_dim: int | None = None) -> list[float] | None:
        """Retrieve a cached vector by its key, or None if missing or unreadable."""
        target = self.cache_dir / f"{key}.json"
        if not target.is_file():
            return None
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                logger.warning("Corrupted JSON payload in cache %s; discarding.", key)
                target.unlink(missing_ok=True)
                return None
            vector = data.get("vector")
            if not isinstance(vector, list) or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                for v in vector
            ):
                logger.warning("Corrupted vector format in cache %s; discarding.", key)
                target.unlink(missing_ok=True)
                return None
            vector_float = [float(v) for v in vector]
            if expected_dim is not None and len(vector_float) != expected_dim:
                logger.warning(
                    "Cached vector dimension mismatch (%d vs expected %d); discarding.",
                    len(vector_float),
                    expected_dim,
                )
                target.unlink(missing_ok=True)
                return None
            return vector_float
        except (OSError, ValueError, TypeError, OverflowError) as exc:
            logger.warning("Failed to read cache file %s: %s; discarding.", target.name, exc)
            target.unlink(missing_ok=True)
            return None

    def set(self, key: str, vector: list[float]) -> None:
        """Write a vector atomically using a temporary file and atomic rename."""
        target = self.cache_dir / f"{key}.json"
        temporary: Path | None = None
        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.cache_dir,
                suffix=".tmp",
                delete=False,
            ) as stream:
                temporary = Path(stream.name)
                json.dump({"key": key, "vector": vector}, stream)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(target)
        except OSError as exc:
            logger.warning("Failed to write embedding cache %s: %s", key, exc)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink(missing_ok=True)


class CachedEmbeddingClient(EmbeddingClient):
    """Decorator that wraps an EmbeddingClient with disk caching and batching."""

    def __init__(
        self,
        inner: EmbeddingClient,
        cache: EmbeddingCache,
        batch_size: int = 32,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self._inner = inner
        self._cache = cache
        self._batch_size = batch_size
        self.hits: int = 0
        self.misses: int = 0

    @property
    def provider(self) -> str:
        return self._inner.provider

    @property
    def model_name(self) -> str:
        return self._inner.model_name

    @property
    def dimension(self) -> int:
        return self._inner.dimension

    @property
    def inner(self) -> EmbeddingClient:
        return self._inner

    @property
    def cache(self) -> EmbeddingCache:
        return self._cache

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        task: EmbeddingTask = EmbeddingTask.DOCUMENT,
    ) -> list[list[float]]:
        """Batch and embed texts, consulting the disk cache first."""
        if not texts:
            return []

        results: list[list[float] | None] = [None] * len(texts)
        missing_indices: list[int] = []
        keys: list[str] = []

        for i, text in enumerate(texts):
            key = self._cache.compute_key(
                provider=self.provider,
                model=self.model_name,
                task=task.value,
                dimension=self.dimension,
                text=text,
            )
            keys.append(key)
            cached = self._cache.get(key, expected_dim=self.dimension)
            if cached is not None:
                results[i] = cached
                self.hits += 1
            else:
                missing_indices.append(i)
                self.misses += 1

        if missing_indices:
            for start in range(0, len(missing_indices), self._batch_size):
                batch_indices = missing_indices[start : start + self._batch_size]
                batch_texts = [texts[idx] for idx in batch_indices]
                batch_vectors = self._inner.embed_texts(batch_texts, task=task)
                if len(batch_vectors) != len(batch_texts):
                    raise EmbeddingProviderError(
                        f"Provider {self.provider} returned {len(batch_vectors)} vectors "
                        f"for {len(batch_texts)} texts."
                    )
                for idx, vec in zip(batch_indices, batch_vectors, strict=True):
                    if len(vec) != self.dimension:
                        raise EmbeddingProviderError(
                            f"Vector dimension {len(vec)} does not match expected {self.dimension}."
                        )
                    results[idx] = vec
                    self._cache.set(keys[idx], vec)

        return [v for v in results if v is not None]

    def close(self) -> None:
        """Release resources owned by the wrapped embedding provider."""
        self._inner.close()
