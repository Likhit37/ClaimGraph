import pytest
from app.retrieval.search import SearchResult, reciprocal_rank_fusion

# =============================================================================
# Helper
# =============================================================================


def make_hit(chunk_id: int, page: int = 1, score: float = 0.5) -> SearchResult:
    return SearchResult(
        chunk_id=chunk_id,
        document_id=1,
        filename="policy.pdf",
        page=page,
        content=f"Clause text for chunk {chunk_id}",
        score=score,
    )


# =============================================================================
# RRF Tests
# =============================================================================


def test_rrf_boosts_chunks_present_in_both_lists():
    vector_hits = [make_hit(1), make_hit(2), make_hit(3)]
    fts_hits = [make_hit(3), make_hit(4), make_hit(2)]

    merged = reciprocal_rank_fusion(vector_hits, fts_hits, k=60, top_k=3)

    assert [hit.chunk_id for hit in merged] == [3, 2, 1]
    assert merged[0].score > merged[2].score


def test_rrf_respects_top_k_and_handles_empty_list():
    vector_hits = [make_hit(10), make_hit(20), make_hit(30)]

    merged = reciprocal_rank_fusion(vector_hits, [], k=60, top_k=2)

    assert [hit.chunk_id for hit in merged] == [10, 20]

from app.retrieval.embeddings import HTTPCompatibleEmbedder
from app.retrieval.search import SearchResult, reciprocal_rank_fusion

# =============================================================================
# Embedder Config Tests
# =============================================================================


def test_embedder_requires_explicit_provider_config(monkeypatch):
    monkeypatch.delenv("EMBEDDING_BASE_URL", raising=False)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)

    with pytest.raises(ValueError, match="EMBEDDING_BASE_URL"):
        HTTPCompatibleEmbedder()

    with pytest.raises(ValueError, match="EMBEDDING_MODEL"):
        HTTPCompatibleEmbedder(base_url="http://example.com/v1")