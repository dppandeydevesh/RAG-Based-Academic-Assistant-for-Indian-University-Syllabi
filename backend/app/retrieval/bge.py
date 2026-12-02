"""Local BGE embeddings via optional sentence-transformers dependency."""

import logging
import math
import threading
from collections.abc import Sequence
from typing import Any

from app.retrieval.base import EmbeddingClient, EmbeddingTask
from app.retrieval.errors import EmbeddingProviderError

logger = logging.getLogger(__name__)

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
_MODEL_CACHE_LOCK = threading.Lock()
_MODEL_CACHE: dict[str, Any] = {}


class BGEEmbeddingClient(EmbeddingClient):
    """Generates embeddings using BAAI/bge-small-en-v1.5 or compatible checkpoints."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        dimension: int = 384,
        model_instance: Any = None,
    ) -> None:
        self._model_name = model_name
        self._dimension = dimension
        self._model = model_instance

    @property
    def provider(self) -> str:
        return "bge"

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        with _MODEL_CACHE_LOCK:
            cached = _MODEL_CACHE.get(self._model_name)
            if cached is not None:
                self._model = cached
                return self._model
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise EmbeddingProviderError(
                    "BGE embeddings require 'sentence-transformers'. "
                    "Install with: uv sync --extra bge"
                ) from exc

            logger.info("Loading sentence-transformers model: %s", self._model_name)
            self._model = SentenceTransformer(self._model_name)
            _MODEL_CACHE[self._model_name] = self._model
            return self._model

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        task: EmbeddingTask = EmbeddingTask.DOCUMENT,
    ) -> list[list[float]]:
        """Encode texts with query prefixing if task is QUERY."""
        if not texts:
            return []
        model = self._ensure_model()

        # Apply BGE instruction prefix only to queries
        if task == EmbeddingTask.QUERY:
            prepared_texts = [f"{BGE_QUERY_PREFIX}{t}" for t in texts]
        else:
            prepared_texts = list(texts)

        try:
            embeddings = model.encode(
                prepared_texts,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            # embeddings can be numpy array or list of arrays
            results: list[list[float]] = []
            for emb in embeddings:
                vector = [float(x) for x in emb]
                if len(vector) != self.dimension or not all(math.isfinite(x) for x in vector):
                    raise EmbeddingProviderError(
                        f"BGE returned an invalid vector; expected {self.dimension} finite values."
                    )
                results.append(vector)
            return results
        except EmbeddingProviderError:
            raise
        except Exception as exc:
            raise EmbeddingProviderError(f"Failed to generate BGE embeddings: {exc}") from exc
