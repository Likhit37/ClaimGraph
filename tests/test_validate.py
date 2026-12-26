"""Unit tests for the pure-Python validate node."""

from datetime import date
from decimal import Decimal

from app.schemas.models import Citation, ClaimFacts, Sourced
from app.schemas.state import ClaimState
from app.workflow.validate import validate_facts, validate_node


def _cite(file: str = "claim.pdf", page: int = 1) -> Citation:
    return Citation(file=file, page=page)


def _valid_facts() -> ClaimFacts:
    return ClaimFacts(
        policy_id=[Sourced(value="POL-1", source=_cite("policy.pdf", 1))],
        claimant_name=[Sourced(value="Jane Doe", source=_cite("claim.pdf", 1))],
        vehicle_reg=[Sourced(value="TS09AB1234", source=_cite("claim.pdf", 1))],
        garage_id=[Sourced(value="GAR-1", source=_cite("claim.pdf", 1))],
        incident_date=[Sourced(value=date(2026, 6, 15), source=_cite("claim.pdf", 1))],
        claimed_amount=[Sourced(value=Decimal("1500.00"), source=_cite("claim.pdf", 1))],
        policy_start_date=[Sourced(value=date(2026, 1, 1), source=_cite("policy.pdf", 1))],
        policy_end_date=[Sourced(value=date(2026, 12, 31), source=_cite("policy.pdf", 1))],
        coverage_limit=[Sourced(value=Decimal("10000.00"), source=_cite("policy.pdf", 2))],
        deductible=[Sourced(value=Decimal("500.00"), source=_cite("policy.pdf", 2))],
        description=Sourced(value="Rear bumper collision", source=_cite("claim.pdf", 1)),
    )


def test_valid_facts_have_no_problems() -> None:
    assert validate_facts(_valid_facts()) == []


def test_none_facts_reports_unreadable() -> None:
    assert validate_facts(None) == ["The documents could not be read."]


def test_missing_required_field_is_reported() -> None:
    facts = _valid_facts().model_copy(update={"incident_date": []})
    assert validate_facts(facts) == ["Missing: incident date."]


def test_identical_duplicate_values_are_not_a_conflict() -> None:
    facts = _valid_facts().model_copy(
        update={
            "claimed_amount": [
                Sourced(value=Decimal("1500.00"), source=_cite("claim.pdf", 1)),
                Sourced(value=Decimal("1500.00"), source=_cite("invoice.pdf", 2)),
            ]
        }
    )
    assert validate_facts(facts) == []


def test_conflicting_values_are_reported() -> None:
    facts = _valid_facts().model_copy(
        update={
            "claimed_amount": [
                Sourced(value=Decimal("1500.00"), source=_cite("claim.pdf", 1)),
                Sourced(value=Decimal("2200.00"), source=_cite("invoice.pdf", 2)),
            ]
        }
    )
    assert validate_facts(facts) == ["The documents disagree on claimed amount."]


def test_inverted_policy_dates_are_reported() -> None:
    facts = _valid_facts().model_copy(
        update={
            "policy_start_date": [Sourced(value=date(2026, 12, 31), source=_cite("policy.pdf", 1))],
            "policy_end_date": [Sourced(value=date(2026, 1, 1), source=_cite("policy.pdf", 1))],
        }
    )
    assert validate_facts(facts) == ["Policy start date is after policy end date."]


def test_validate_node_preserves_and_deduplicates_problems() -> None:
    facts = _valid_facts().model_copy(update={"deductible": []})
    state: ClaimState = {
        "run_id": "run-1",
        "claim_id": "claim-1",
        "extracted": facts,
        "problems": ["Existing warning.", "Missing: deductible."],
        "coverage": None,
        "fraud": None,
        "decision": None,
        "review": None,
    }
    assert validate_node(state) == {
        "problems": ["Existing warning.", "Missing: deductible."]
    }


def test_validate_node_treats_spaced_and_compact_vehicle_reg_as_same() -> None:
    facts = _valid_facts().model_copy(
        update={
            "vehicle_reg": [
                Sourced(value="XX00 AB 1234", source=_cite("policy.pdf", 1)),
                Sourced(value="XX00AB1234", source=_cite("claim.pdf", 1)),
            ]
        }
    )
    state: ClaimState = {
        "run_id": "run-1",
        "claim_id": "claim-1",
        "extracted": facts,
        "problems": [],
        "coverage": None,
        "fraud": None,
        "decision": None,
        "review": None,
    }
    assert validate_node(state) == {"problems": []}
