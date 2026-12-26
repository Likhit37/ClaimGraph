import httpx
import pytest

from app.db import session as db_session
from app.retrieval.embeddings import GeminiEmbedder
from app.retrieval.search import (
    MAX_FTS_QUERY_CHARS,
    SearchResult,
    _sanitize_fts_query,
    full_text_search,
    reciprocal_rank_fusion,
)

# =============================================================================
# Helpers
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


def make_response(
    url: str,
    status_code: int,
    json_body: dict,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_body,
        headers=headers,
        request=httpx.Request("POST", url),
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


# =============================================================================
# Gemini Embedder Config Tests
# =============================================================================


def test_embedder_requires_explicit_gemini_config(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_EMBEDDING_MODEL", raising=False)

    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiEmbedder()

    with pytest.raises(ValueError, match="GEMINI_EMBEDDING_MODEL"):
        GeminiEmbedder(api_key="test-key")

    with pytest.raises(ValueError, match="GEMINI_EMBEDDING_MODEL"):
        GeminiEmbedder(api_key="test-key", model="models/   ")


# =============================================================================
# Gemini Batch Request & Retry Tests
# =============================================================================


def test_embedder_sends_gemini_batch_request_with_prefixes(monkeypatch):
    captured: list[dict] = []

    def fake_post(url, headers, json, timeout):
        captured.append({"url": url, "headers": headers, "json": json})
        count = len(json["requests"])
        embeddings = [{"values": [0.1] * 768} for _ in range(count)]
        return make_response(url, 200, {"embeddings": embeddings})

    monkeypatch.setattr("app.retrieval.embeddings.httpx.post", fake_post)

    embedder = GeminiEmbedder(
        api_key="secret-key", model="models/test-embed-model"
    )
    passage_vecs = embedder.embed_texts(["clause one", "clause two"])
    query_vec = embedder.embed_query("drunk driving exclusion")

    expected_url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        "models/test-embed-model:batchEmbedContents"
    )
    expected_query = "task: search result | query: drunk driving exclusion"

    assert len(passage_vecs) == 2
    assert len(passage_vecs[0]) == 768
    assert len(query_vec) == 768

    assert captured[0]["url"] == expected_url
    assert captured[0]["headers"] == {"x-goog-api-key": "secret-key"}
    assert captured[0]["json"] == {
        "requests": [
            {
                "model": "models/test-embed-model",
                "content": {
                    "parts": [{"text": "title: none | text: clause one"}]
                },
                "output_dimensionality": 768,
            },
            {
                "model": "models/test-embed-model",
                "content": {
                    "parts": [{"text": "title: none | text: clause two"}]
                },
                "output_dimensionality": 768,
            },
        ]
    }
    assert captured[1]["json"] == {
        "requests": [
            {
                "model": "models/test-embed-model",
                "content": {"parts": [{"text": expected_query}]},
                "output_dimensionality": 768,
            }
        ]
    }


def test_embedder_retries_on_429_then_succeeds(monkeypatch):
    attempts = 0
    sleeps: list[float] = []

    def fake_post(url, headers, json, timeout):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return make_response(
                url,
                429,
                {"error": {"message": "Quota exceeded"}},
                headers={"Retry-After": "0"},
            )
        return make_response(
            url, 200, {"embeddings": [{"values": [0.2] * 768}]}
        )

    monkeypatch.setattr("app.retrieval.embeddings.httpx.post", fake_post)
    monkeypatch.setattr(
        "app.retrieval.embeddings.time.sleep", lambda s: sleeps.append(s)
    )

    embedder = GeminiEmbedder(
        api_key="secret-key", model="test-embed-model", max_retries=2
    )
    vec = embedder.embed_query("windshield")

    assert attempts == 2
    assert sleeps == [0.0]
    assert len(vec) == 768


def test_embedder_raises_after_max_429_retries(monkeypatch):
    attempts = 0

    def fake_post(url, headers, json, timeout):
        nonlocal attempts
        attempts += 1
        return make_response(url, 429, {"error": {"message": "Too many"}})

    monkeypatch.setattr("app.retrieval.embeddings.httpx.post", fake_post)
    monkeypatch.setattr("app.retrieval.embeddings.time.sleep", lambda _: None)

    embedder = GeminiEmbedder(
        api_key="secret-key",
        model="test-embed-model",
        max_retries=2,
        retry_base_delay=0.0,
    )
    with pytest.raises(httpx.HTTPStatusError):
        embedder.embed_query("collision")

    assert attempts == 3


def test_embedder_rejects_wrong_embedding_dimension(monkeypatch):
    def fake_post(url, headers, json, timeout):
        return make_response(
            url, 200, {"embeddings": [{"values": [0.1] * 3072}]}
        )

    monkeypatch.setattr("app.retrieval.embeddings.httpx.post", fake_post)

    embedder = GeminiEmbedder(api_key="secret-key", model="test-embed-model")
    with pytest.raises(ValueError, match="Expected 768-dim embedding"):
        embedder.embed_query("collision")


# =============================================================================
# Hardening Tests (D9 FTS Query Guard & SQL Parameter Hiding)
# =============================================================================


def test_engine_hides_sql_parameters_in_logs():
    assert db_session.engine.hide_parameters is True


def test_sanitize_fts_query_bounds_and_cleans_text():
    assert _sanitize_fts_query("Rear bumper collision") == "Rear bumper collision"
    assert _sanitize_fts_query("a\x00b \ud800 ok") == "a b ? ok"
    assert _sanitize_fts_query("x" * 50_000) == ""

    many_words = " ".join(f"word{i}" for i in range(1_000))
    bounded = _sanitize_fts_query(many_words)
    assert len(bounded) <= MAX_FTS_QUERY_CHARS
    assert bounded.startswith("word0 word1")


def test_full_text_search_skips_empty_and_truncates_huge_query():
    class _RecordingDB:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        def execute(self, _sql, params):
            self.calls.append(params)

            class _Empty:
                def mappings(self):
                    return []

            return _Empty()

    db = _RecordingDB()
    assert full_text_search(db, "x" * 50_000, "POL-1") == []
    assert db.calls == []

    many_words = " ".join(f"claim{i}" for i in range(1_000))
    assert full_text_search(db, many_words, "POL-1") == []
    assert len(db.calls) == 1
    assert len(db.calls[0]["query"]) <= MAX_FTS_QUERY_CHARS
