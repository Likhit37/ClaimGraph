from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

# =============================================================================
# Search Result Structure
# =============================================================================


@dataclass(frozen=True)
class SearchResult:
    chunk_id: int
    document_id: int
    filename: str
    page: int
    content: str
    score: float


# =============================================================================
# Reciprocal Rank Fusion
# =============================================================================


def reciprocal_rank_fusion(
    vector_results: list[SearchResult],
    fts_results: list[SearchResult],
    k: int = 60,
    top_k: int = 5,
) -> list[SearchResult]:
    scores: dict[int, float] = {}
    items: dict[int, SearchResult] = {}

    for rank, result in enumerate(vector_results, start=1):
        scores[result.chunk_id] = scores.get(result.chunk_id, 0.0) + 1.0 / (
            k + rank
        )
        items[result.chunk_id] = result

    for rank, result in enumerate(fts_results, start=1):
        scores[result.chunk_id] = scores.get(result.chunk_id, 0.0) + 1.0 / (
            k + rank
        )
        items[result.chunk_id] = result

    ranked_ids = sorted(scores, key=lambda cid: (-scores[cid], cid))[:top_k]

    return [
        SearchResult(
            chunk_id=items[cid].chunk_id,
            document_id=items[cid].document_id,
            filename=items[cid].filename,
            page=items[cid].page,
            content=items[cid].content,
            score=scores[cid],
        )
        for cid in ranked_ids
    ]


# =============================================================================
# PostgreSQL Hybrid Search (Filtered by policy_id)
# =============================================================================

MAX_FTS_QUERY_CHARS = 2_000
MAX_FTS_TERM_BYTES = 128


def _sanitize_fts_query(query: str) -> str:
    """Bound and sanitize full-text search input so Postgres tsquery cannot overflow."""
    head = query[: MAX_FTS_QUERY_CHARS * 2]
    head = head.replace("\x00", " ").encode("utf-8", "replace").decode("utf-8")
    kept: list[str] = []
    total = 0
    for word in head.split():
        if len(word.encode("utf-8")) > MAX_FTS_TERM_BYTES:
            continue
        extra = len(word) + (1 if kept else 0)
        if total + extra > MAX_FTS_QUERY_CHARS:
            break
        kept.append(word)
        total += extra
    return " ".join(kept)


def vector_search(
    db: Session,
    query_embedding: list[float],
    policy_id: str,
    limit: int = 20,
) -> list[SearchResult]:
    embedding_literal = "[" + ",".join(str(x) for x in query_embedding) + "]"
    sql = text(
        """
        SELECT
            c.id AS chunk_id,
            c.document_id,
            d.filename,
            c.page,
            c.content,
            1 - (c.embedding <=> CAST(:embedding AS vector)) AS score
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE d.policy_id = :policy_id
          AND d.claim_id IS NULL
          AND c.embedding IS NOT NULL
        ORDER BY c.embedding <=> CAST(:embedding AS vector)
        LIMIT :limit
        """
    )
    rows = db.execute(
        sql,
        {"embedding": embedding_literal, "policy_id": policy_id, "limit": limit},
    ).mappings()
    return [SearchResult(**dict(row)) for row in rows]


def full_text_search(
    db: Session,
    query: str,
    policy_id: str,
    limit: int = 20,
) -> list[SearchResult]:
    safe_query = _sanitize_fts_query(query)
    if not safe_query:
        return []
    sql = text(
        """
        WITH q AS (
            SELECT NULLIF(
                replace(plainto_tsquery('english', :query)::text, ' & ', ' | '),
                ''
            )::tsquery AS tsq
        )
        SELECT
            c.id AS chunk_id,
            c.document_id,
            d.filename,
            c.page,
            c.content,
            ts_rank(c.tsv, q.tsq) AS score
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        CROSS JOIN q
        WHERE d.policy_id = :policy_id
          AND d.claim_id IS NULL
          AND q.tsq IS NOT NULL
          AND c.tsv @@ q.tsq
        ORDER BY score DESC
        LIMIT :limit
        """
    )
    rows = db.execute(
        sql,
        {"query": safe_query, "policy_id": policy_id, "limit": limit},
    ).mappings()
    return [SearchResult(**dict(row)) for row in rows]


def hybrid_search(
    db: Session,
    query: str,
    query_embedding: list[float],
    policy_id: str,
    top_k: int = 5,
    candidate_k: int = 20,
    rrf_k: int = 60,
) -> list[SearchResult]:
    vec_hits = vector_search(db, query_embedding, policy_id, limit=candidate_k)
    fts_hits = full_text_search(db, query, policy_id, limit=candidate_k)
    return reciprocal_rank_fusion(vec_hits, fts_hits, k=rrf_k, top_k=top_k)
