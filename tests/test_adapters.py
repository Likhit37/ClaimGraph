"""Offline unit tests for app/workflow/adapters.py."""

from types import SimpleNamespace
from typing import Any

import pytest

from app.retrieval.search import SearchResult
from app.workflow import adapters
from app.workflow.extract import SourceChunk


class _FakeResult:
    def __init__(self, rows: list[tuple[str, int, str]]) -> None:
        self._rows = rows

    def all(self) -> list[tuple[str, int, str]]:
        return self._rows


class _FakeSession:
    def __init__(
        self,
        claim: Any | None,
        rows: list[tuple[str, int, str]] | None = None,
    ) -> None:
        self._claim = claim
        self._rows = rows or []
        self.executed_stmt: Any | None = None

    def get(self, _model: Any, _pk: str) -> Any | None:
        return self._claim

    def execute(self, stmt: Any) -> _FakeResult:
        self.executed_stmt = stmt
        return _FakeResult(self._rows)


def test_db_chunk_loader_returns_empty_when_claim_missing() -> None:
    db = _FakeSession(claim=None)
    loader = adapters.make_db_chunk_loader(db)  # type: ignore[arg-type]
    assert loader("missing-claim") == []
    assert db.executed_stmt is None


def test_db_chunk_loader_maps_ordered_rows() -> None:
    claim = SimpleNamespace(id="CLM-1", policy_id="POL-1")
    rows = [
        ("policy.pdf", 1, "Policy terms."),
        ("claim.pdf", 1, "Incident report."),
    ]
    db = _FakeSession(claim=claim, rows=rows)
    loader = adapters.make_db_chunk_loader(db)  # type: ignore[arg-type]

    chunks = loader("CLM-1")
    assert chunks == [
        SourceChunk(file="policy.pdf", page=1, text="Policy terms."),
        SourceChunk(file="claim.pdf", page=1, text="Incident report."),
    ]
    sql = str(db.executed_stmt)
    assert "ORDER BY documents.id, chunks.page, chunks.id" in sql


def test_hybrid_clause_retriever_maps_search_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_hybrid_search(
        db: Any,
        *,
        query: str,
        query_embedding: list[float],
        policy_id: str,
        top_k: int,
    ) -> list[SearchResult]:
        captured["query"] = query
        captured["embedding"] = query_embedding
        captured["policy_id"] = policy_id
        captured["top_k"] = top_k
        return [
            SearchResult(
                chunk_id=10,
                document_id=2,
                filename="policy.pdf",
                page=3,
                content="Bumper collisions are covered.",
                score=0.9,
            )
        ]

    monkeypatch.setattr(adapters, "hybrid_search", fake_hybrid_search)
    retriever = adapters.make_hybrid_clause_retriever(
        db=object(),  # type: ignore[arg-type]
        embed_query=lambda q: [0.1, 0.2],
        top_k=4,
    )

    chunks = retriever("POL-1", "Rear bumper collision")
    assert chunks == [
        SourceChunk(file="policy.pdf", page=3, text="Bumper collisions are covered.")
    ]
    assert captured == {
        "query": "Rear bumper collision",
        "embedding": [0.1, 0.2],
        "policy_id": "POL-1",
        "top_k": 4,
    }

def test_db_policy_id_loader_found_and_missing() -> None:
    claim = SimpleNamespace(id="CLM-1", policy_id="POL-9")
    loader = adapters.make_db_policy_id_loader(_FakeSession(claim=claim))  # type: ignore[arg-type]
    assert loader("CLM-1") == "POL-9"

    missing = adapters.make_db_policy_id_loader(_FakeSession(claim=None))  # type: ignore[arg-type]
    assert missing("CLM-404") is None
