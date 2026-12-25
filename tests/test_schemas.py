from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas import (
    ClaimFacts,
    ClaimState,
    CoverageResult,
    Decision,
    FraudFlag,
    ReviewOutcome,
)

PAGE = {"file": "policy.pdf", "page": 12}


def found(value, file="claim.pdf", page=1):
    return {"value": value, "source": {"file": file, "page": page}}


def test_missing_facts_are_empty():
    facts = ClaimFacts()
    assert facts.claimed_amount == []
    assert facts.description is None


def test_two_documents_can_disagree():
    facts = ClaimFacts(
        claimed_amount=[found("60000"), found("65000", "estimate.pdf", 2)]
    )
    assert [f.value for f in facts.claimed_amount] == [
        Decimal(60000),
        Decimal(65000),
    ]


def test_facts_survive_a_json_round_trip():
    facts = ClaimFacts(
        claimed_amount=[found("9999999999.99")],
        incident_date=[found("2026-11-02")],
    )
    assert ClaimFacts.model_validate_json(facts.model_dump_json()) == facts


@pytest.mark.parametrize("amount", ["-1", "1.001", "10000000000", "lots"])
def test_bad_amounts_are_refused(amount):
    with pytest.raises(ValidationError):
        ClaimFacts(claimed_amount=[found(amount)])


@pytest.mark.parametrize(
    "facts",
    [
        {"incident_date": [found("banana")]},
        {"policy_id": [found("   ")]},
        {"policy_id": [found("POL-1", page=0)]},
        {"approve_this_claim": True},
    ],
)
def test_bad_facts_are_refused(facts):
    with pytest.raises(ValidationError):
        ClaimFacts.model_validate(facts)


@pytest.mark.parametrize("status", ["covered", "excluded"])
def test_a_firm_coverage_answer_needs_a_citation(status):
    with pytest.raises(ValidationError):
        CoverageResult(status=status)
    assert CoverageResult(status=status, citations=[PAGE]).status == status


def test_unclear_coverage_needs_no_citation():
    assert CoverageResult(status="unclear").citations == []


def test_a_flag_needs_evidence():
    with pytest.raises(ValidationError):
        FraudFlag(type="shared_contact", evidence=[])


def test_unknown_flags_are_refused():
    evidence = [{"tool": "shared_contacts", "summary": "Same phone"}]
    with pytest.raises(ValidationError):
        FraudFlag(type="looks_suspicious", evidence=evidence)


def test_decision_json_matches_the_spec_example():
    decision = Decision(
        recommendation="review",
        payable="42000.00",
        coverage="covered",
        flags=["shared_contact"],
        reasons=["Phone number is shared with another claimant"],
        citations=[PAGE],
    )
    assert decision.model_dump(mode="json") == {
        "recommendation": "review",
        "payable": 42000.0,
        "coverage": "covered",
        "flags": ["shared_contact"],
        "reasons": ["Phone number is shared with another claimant"],
        "citations": [PAGE],
    }


def test_a_reviewer_can_only_approve_or_reject():
    with pytest.raises(ValidationError):
        ReviewOutcome(outcome="review", reviewer="Likhit")


def test_claim_state_has_the_keys_in_the_spec():
    assert set(ClaimState.__annotations__) == {
        "run_id",
        "claim_id",
        "extracted",
        "problems",
        "coverage",
        "fraud",
        "decision",
        "review",
    }
