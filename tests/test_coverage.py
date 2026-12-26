"""Offline unit tests for app/workflow/coverage.py."""

from typing import Any

import pytest

from app.schemas.models import (
    Citation,
    ClaimFacts,
    CoverageStatus,
    Sourced,
)
from app.schemas.state import ClaimState
from app.workflow.coverage import assess_coverage, coverage_node
from app.workflow.extract import SourceChunk
from app.workflow.llm import LLMError


def _clauses() -> list[SourceChunk]:
    return [
        SourceChunk("policy.pdf", 3, "Collision damage to bumpers is covered."),
        SourceChunk("policy.pdf", 4, "Racing and off-road use are excluded."),
    ]


def _state_with_facts(policy_id: str | None = "POL-1") -> ClaimState:
    cite = Citation(file="claim.pdf", page=1)
    facts = ClaimFacts(
        policy_id=[Sourced(value=policy_id, source=cite)] if policy_id else [],
        description=Sourced(value="Rear bumper collision", source=cite),
    )
    return {
        "run_id": "run-1",
        "claim_id": "claim-1",
        "extracted": facts,
        "problems": [],
        "coverage": None,
        "fraud": None,
        "decision": None,
        "review": None,
    }

def test_no_clauses_returns_unclear_without_calling_llm() -> None:
    called = False

    def fail_if_called(_s: str, _u: str) -> dict[str, Any]:
        nonlocal called
        called = True
        return {}

    result = assess_coverage("Rear bumper collision", [], fail_if_called)
    assert result.status is CoverageStatus.UNCLEAR
    assert result.citations == []
    assert not called


def test_assess_coverage_covered_with_valid_citation() -> None:
    payload = {
        "status": "covered",
        "citations": [{"file": "policy.pdf", "page": 3}],
    }
    result = assess_coverage("Rear bumper collision", _clauses(), lambda _s, _u: payload)
    assert result.status is CoverageStatus.COVERED
    assert result.citations == [Citation(file="policy.pdf", page=3)]


def test_assess_coverage_rejects_hallucinated_citation() -> None:
    payload = {
        "status": "excluded",
        "citations": [{"file": "policy.pdf", "page": 99}],
    }
    with pytest.raises(LLMError, match="not found in retrieved clauses"):
        assess_coverage("Track racing crash", _clauses(), lambda _s, _u: payload)


def test_assess_coverage_rejects_covered_without_citation() -> None:
    payload = {"status": "covered", "citations": []}
    with pytest.raises(LLMError, match="failed validation"):
        assess_coverage("Rear bumper collision", _clauses(), lambda _s, _u: payload)


def test_coverage_node_unclear_when_policy_id_missing() -> None:
    result = coverage_node(
        _state_with_facts(policy_id=None),
        retriever=lambda _pid, _q: _clauses(),
        llm=lambda _s, _u: {},
    )
    assert result["coverage"].status is CoverageStatus.UNCLEAR
    assert result["problems"] == []


def test_coverage_node_records_problem_on_llm_error() -> None:
    def boom(_s: str, _u: str) -> dict[str, Any]:
        raise LLMError("timeout")

    result = coverage_node(
        _state_with_facts(),
        retriever=lambda _pid, _q: _clauses(),
        llm=boom,
    )
    assert result["coverage"] is None
    assert any("timeout" in p for p in result["problems"])
