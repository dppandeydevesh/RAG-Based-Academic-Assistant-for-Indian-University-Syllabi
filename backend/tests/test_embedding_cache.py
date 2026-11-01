"""Tests for persistent disk embedding cache and batching logic."""

from pathlib import Path

from app.retrieval.cache import CachedEmbeddingClient, EmbeddingCache
from app.retrieval.fake import FakeEmbeddingClient


def test_embedding_cache_deterministic_key(tmp_path: Path):
    cache = EmbeddingCache(tmp_path)
    k1 = cache.compute_key("gemini", "gemini-embedding-001", "RETRIEVAL_DOCUMENT", 768, "text")
    k2 = cache.compute_key("gemini", "gemini-embedding-001", "RETRIEVAL_DOCUMENT", 768, "text")
    assert k1 == k2

    # Different task
    k_query = cache.compute_key("gemini", "gemini-embedding-001", "RETRIEVAL_QUERY", 768, "text")
    assert k1 != k_query

    # Different model
    k_model = cache.compute_key("gemini", "other-model", "RETRIEVAL_DOCUMENT", 768, "text")
    assert k1 != k_model

    # Different dimension
    k_dim = cache.compute_key("gemini", "gemini-embedding-001", "RETRIEVAL_DOCUMENT", 384, "text")
    assert k1 != k_dim

    # Different text
    k_text = cache.compute_key("gemini", "gemini-embedding-001", "RETRIEVAL_DOCUMENT", 768, "other")
    assert k1 != k_text


def test_embedding_cache_set_and_get(tmp_path: Path):
    cache = EmbeddingCache(tmp_path)
    key = "test_key_123"
    vector = [0.123, -0.456, 0.789]
    cache.set(key, vector)

    retrieved = cache.get(key, expected_dim=3)
    assert retrieved == vector
    assert (tmp_path / f"{key}.json").is_file()


def test_embedding_cache_corrupted_file_recovery(tmp_path: Path):
    cache = EmbeddingCache(tmp_path)
    key = "corrupt_key"
    cache_file = tmp_path / f"{key}.json"
    cache_file.write_text("not-valid-json", encoding="utf-8")

    assert cache.get(key) is None
    # Corrupt file should be removed
    assert not cache_file.exists()


def test_embedding_cache_rejects_non_finite_values(tmp_path: Path):
    cache = EmbeddingCache(tmp_path)
    key = "non_finite"
    cache_file = tmp_path / f"{key}.json"
    cache_file.write_text('{"vector": [NaN, 0.5]}', encoding="utf-8")

    assert cache.get(key, expected_dim=2) is None
    assert not cache_file.exists()


def test_embedding_cache_dimension_mismatch_discarded(tmp_path: Path):
    cache = EmbeddingCache(tmp_path)
    key = "dim_mismatch"
    cache.set(key, [0.1, 0.2, 0.3])
    # Expected dim 4, but stored has 3
    assert cache.get(key, expected_dim=4) is None
    assert not (tmp_path / f"{key}.json").exists()


def test_cached_client_partial_hits_and_batching(tmp_path: Path):
    cache = EmbeddingCache(tmp_path)
    fake = FakeEmbeddingClient(dimension=16)
    cached_client = CachedEmbeddingClient(fake, cache, batch_size=2)

    # First call with 5 texts -> all misses, batch size 2 -> 3 batch calls (2, 2, 1)
    texts = ["apple", "banana", "cherry", "date", "elderberry"]
    results1 = cached_client.embed_texts(texts)
    assert len(results1) == 5
    assert cached_client.misses == 5
    assert cached_client.hits == 0
    assert fake.call_count == 3

    # Second call with 2 existing and 2 new texts
    fake.call_count = 0
    mixed_texts = ["banana", "fig", "cherry", "grape"]
    results2 = cached_client.embed_texts(mixed_texts)
    assert len(results2) == 4
    # "banana" and "cherry" are hits (hits=2)
    # "fig" and "grape" are misses (misses=5+2=7)
    assert cached_client.hits == 2
    assert cached_client.misses == 7
    # 2 misses with batch size 2 -> 1 inner call
    assert fake.call_count == 1
    # Check that "banana" embedding from results2 matches results1[1]
    assert results2[0] == results1[1]
    assert results2[2] == results1[2]


def test_cached_client_empty_and_query(tmp_path: Path):
    cache = EmbeddingCache(tmp_path)
    fake = FakeEmbeddingClient(dimension=16)
    cached_client = CachedEmbeddingClient(fake, cache, batch_size=10)

    assert cached_client.embed_texts([]) == []
    query_vec = cached_client.embed_query("what is a relational schema?")
    assert len(query_vec) == 16
    # Second query call should hit cache
    query_vec2 = cached_client.embed_query("what is a relational schema?")
    assert query_vec == query_vec2
    assert cached_client.hits == 1
