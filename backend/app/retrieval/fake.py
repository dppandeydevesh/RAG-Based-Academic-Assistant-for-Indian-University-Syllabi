"""Deterministic fake embeddings for offline testing without external dependencies."""

import hashlib
import math
from collections.abc import Sequence

from app.retrieval.base import EmbeddingClient, EmbeddingTask
from app.retrieval.errors import EmbeddingProviderError


class FakeEmbeddingClient(EmbeddingClient):
    """Generates deterministic unit-normalized pseudo-embeddings for offline tests."""

    def __init__(
        self,
        dimension: int = 64,
        model_name: str = "fake-embed-v1",
        simulate_error: str | None = None,
    ) -> None:
        self._dimension = dimension
        self._model_name = model_name
        self.simulate_error = simulate_error
        self.call_count = 0

    @property
    def provider(self) -> str:
        return "fake"

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    def _generate_vector(self, text: str, task: EmbeddingTask) -> list[float]:
        # Hash text + task to seed pseudo-random values deterministically
        seed_str = f"{task.value}:{text}"
        digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
        values: list[float] = []
        for i in range(self._dimension):
            byte_val = digest[i % len(digest)]
            # Spread into [-1.0, 1.0] range with position bias
            val = ((byte_val + (i * 17)) % 256) / 128.0 - 1.0
            values.append(val)

        # L2-normalize
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [round(v / norm, 6) for v in values]

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        task: EmbeddingTask = EmbeddingTask.DOCUMENT,
    ) -> list[list[float]]:
        self.call_count += 1
        if self.simulate_error:
            raise EmbeddingProviderError(self.simulate_error)
        return [self._generate_vector(t, task) for t in texts]
