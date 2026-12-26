"""Database and retrieval adapters for extract_node and coverage_node."""

from collections.abc import Callable

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Claim, Document
from app.retrieval.search import hybrid_search
from app.workflow.coverage import ClauseRetriever, PolicyIdLoader
from app.workflow.extract import ChunkLoader, SourceChunk


def make_db_chunk_loader(db: Session) -> ChunkLoader:
    """Return a ChunkLoader that reads claim and policy chunks ordered by (page, id)."""

    def load_chunks(claim_id: str) -> list[SourceChunk]:
        claim = db.get(Claim, claim_id)
        if claim is None:
            return []

        stmt = (
            select(Document.filename, Chunk.page, Chunk.content)
            .join(Chunk, Chunk.document_id == Document.id)
            .where(
                or_(
                    Document.claim_id == claim.id,
                    (Document.policy_id == claim.policy_id)
                    & Document.claim_id.is_(None),
                )
            )
            .order_by(Document.id, Chunk.page, Chunk.id)
        )
        rows = db.execute(stmt).all()
        return [
            SourceChunk(file=filename, page=page, text=content)
            for filename, page, content in rows
        ]

    return load_chunks


def make_hybrid_clause_retriever(
    db: Session,
    embed_query: Callable[[str], list[float]],
    *,
    top_k: int = 5,
) -> ClauseRetriever:
    """Return a ClauseRetriever backed by embed_query + hybrid_search."""

    def retrieve(policy_id: str, query: str) -> list[SourceChunk]:
        query_embedding = embed_query(query)
        results = hybrid_search(
            db,
            query=query,
            query_embedding=query_embedding,
            policy_id=policy_id,
            top_k=top_k,
        )
        return [
            SourceChunk(file=r.filename, page=r.page, text=r.content)
            for r in results
        ]

    return retrieve

def make_db_policy_id_loader(db: Session) -> PolicyIdLoader:
    """Return a PolicyIdLoader that reads policy_id from the claim record."""

    def load_policy_id(claim_id: str) -> str | None:
        claim = db.get(Claim, claim_id)
        return claim.policy_id if claim is not None else None

    return load_policy_id
