"""Sparse BM25 retrieval for indexed academic chunks using rank-bm25."""

import logging
import math
import re
import threading
from collections.abc import Sequence

from rank_bm25 import BM25Okapi

from app.ingestion.models import Chunk
from app.retrieval.base import SearchResult, VectorFilter

logger = logging.getLogger(__name__)

# Standard English stopwords to prevent ubiquitous function words from generating false matches.
DEFAULT_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "am",
        "an",
        "and",
        "any",
        "are",
        "aren",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "briefly",
        "but",
        "by",
        "calculate",
        "can",
        "compare",
        "contrast",
        "could",
        "define",
        "describe",
        "detail",
        "details",
        "determine",
        "did",
        "differentiate",
        "discuss",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "elaborate",
        "enumerate",
        "example",
        "examples",
        "explain",
        "few",
        "for",
        "from",
        "further",
        "give",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "illustrate",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "justify",
        "list",
        "many",
        "me",
        "mention",
        "more",
        "most",
        "much",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "outline",
        "over",
        "own",
        "same",
        "she",
        "short",
        "should",
        "so",
        "some",
        "state",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "using",
        "very",
        "was",
        "wasn",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "with",
        "would",
        "write",
        "you",
        "your",
    }
)


def tokenize(text: str, *, remove_stopwords: bool = True) -> list[str]:
    """Extract lowercased alphanumeric word tokens with optional stopword filtering.

    If all tokens in the text are stopwords, the original token sequence is retained
    to prevent empty queries from short queries consisting of common terms.
    """
    raw_tokens = [m.group(0).lower() for m in re.finditer(r"\b\w+\b", text)]
    if not remove_stopwords:
        return raw_tokens

    filtered = [t for t in raw_tokens if t not in DEFAULT_STOPWORDS]
    return filtered if filtered else raw_tokens


class SafeBM25Okapi(BM25Okapi):
    """BM25Okapi with non-negative floored IDF for small corpora and common syllabus terms.

    Robertson's original BM25Okapi IDF formula ln((N - n + 0.5) / (n + 0.5)) yields 0.0 or
    negative values when a term appears in >= 50% of the corpus or when N <= 2.
    SafeBM25Okapi computes standard Robertson IDF, but sets a strictly positive floor
    for any term present in the corpus so true lexical matches always receive a positive score.
    """

    def _calc_idf(self, nd: dict[str, int]) -> None:
        super()._calc_idf(nd)
        for word, freq in nd.items():
            if self.idf.get(word, 0.0) <= 0.0:
                self.idf[word] = max(1e-4, math.log((self.corpus_size + 1.0) / (freq + 0.5)))


class BM25Retriever:
    """Sparse lexical candidate retriever for indexed academic chunks."""

    def __init__(
        self,
        chunks: Sequence[Chunk] | None = None,
        *,
        k1: float = 1.5,
        b: float = 0.75,
        epsilon: float = 0.25,
        remove_stopwords: bool = True,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.epsilon = epsilon
        self.remove_stopwords = remove_stopwords
        self._lock = threading.RLock()
        self._chunks: list[Chunk] = []
        self._bm25: SafeBM25Okapi | None = None

        if chunks:
            self.index_chunks(chunks)

    @property
    def corpus_size(self) -> int:
        """Return the number of chunks currently indexed in BM25."""
        with self._lock:
            return len(self._chunks)

    def index_chunks(self, chunks: Sequence[Chunk]) -> int:
        """Build the in-memory BM25 index over the provided academic chunks."""
        with self._lock:
            self._chunks = list(chunks)
            if not self._chunks:
                self._bm25 = None
                return 0

            tokenized_corpus = [
                tokenize(chunk.text, remove_stopwords=self.remove_stopwords)
                for chunk in self._chunks
            ]
            if not any(tokenized_corpus):
                self._bm25 = None
                return len(self._chunks)
            self._bm25 = SafeBM25Okapi(
                tokenized_corpus,
                k1=self.k1,
                b=self.b,
                epsilon=self.epsilon,
            )
            return len(self._chunks)

    @staticmethod
    def _matches_filters(chunk: Chunk, filters: VectorFilter | None) -> bool:
        if filters is None:
            return True
        meta = chunk.metadata
        if filters.subject is not None and meta.subject != filters.subject:
            return False
        if (
            filters.subject is None
            and filters.allowed_subjects is not None
            and meta.subject not in filters.allowed_subjects
        ):
            return False
        if filters.doc_type is not None and meta.doc_type != filters.doc_type:
            return False
        if meta.doc_type in filters.exclude_doc_types:
            return False
        if filters.unit is not None and meta.unit != filters.unit:
            return False
        if filters.year is not None and meta.year != filters.year:
            return False
        if filters.source_file is not None and meta.source_file != filters.source_file:
            return False
        return True

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        filters: VectorFilter | None = None,
    ) -> list[SearchResult]:
        """Retrieve top-k chunks matching the query with strictly positive lexical score.

        Chunks with zero score (no lexical overlap) are excluded to ensure ungrounded
        passages do not pass the lexical evidence gate.
        Preserves exact stored chunk text and metadata provenance.
        """
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        cleaned_query = query.strip()
        if not cleaned_query:
            return []

        query_tokens = tokenize(cleaned_query, remove_stopwords=self.remove_stopwords)
        if not query_tokens:
            return []

        with self._lock:
            if not self._chunks or self._bm25 is None:
                return []
            scores = self._bm25.get_scores(query_tokens)
            candidates: list[tuple[float, str, Chunk]] = []

            for chunk, score in zip(self._chunks, scores, strict=True):
                score_val = float(score)
                # Lexical evidence gate: zero or negative score means no lexical overlap
                if score_val <= 0.0:
                    continue
                if not self._matches_filters(chunk, filters):
                    continue
                # Deterministic ordering tuple: (-score, chunk_id, chunk)
                candidates.append((score_val, chunk.id, chunk))

        # Sort by score descending; break ties deterministically by chunk_id ascending
        candidates.sort(key=lambda item: (-item[0], item[1]))

        results: list[SearchResult] = []
        for score_val, _cid, chunk in candidates[:top_k]:
            results.append(
                SearchResult(
                    chunk_id=chunk.id,
                    document_id=chunk.document_id,
                    score=score_val,
                    text=chunk.text,
                    metadata=chunk.metadata,
                    bm25_score=score_val,
                )
            )

        return results
