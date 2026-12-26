import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.schemas.models import (
    Citation,
    ClaimFacts,
    CoverageResult,
    Evidence,
    FraudFlag,
    FraudReport,
)
from app.workflow.decide import decide, fact_problems, payable_amount

PAGE = Citation(file="claim.pdf", page=1)
CLAUSE = Citation(file="policy.pdf", page=2)

COVERED = CoverageResult(status="covered", citations=[CLAUSE])
EXCLUDED = CoverageResult(status="excluded", citations=[CLAUSE])
UNCLEAR = CoverageResult(status="unclear")

CLEAN = FraudReport()
FLAGGED = FraudReport(
    flags=[
        FraudFlag(
            type="shared_contact",
            evidence=[Evidence(tool="shared_contacts", summary="Same phone")],
        )
    ]
)

GOOD = {
    "policy_id": "POL-1",
    "claimant_name": "Asha Testwala",
    "vehicle_reg": "XX00 AB 1234",
    "incident_date": date(2026, 6, 15),
    "policy_start_date": date(2026, 1, 1),
    "policy_end_date": date(2026, 12, 31),
    "claimed_amount": Decimal(55000),
    "coverage_limit": Decimal(500000),
    "deductible": Decimal(5000),
}


def facts(**changes) -> ClaimFacts:
    """A complete, consistent claim. Pass None to drop a fact, a list to repeat it."""
    values = GOOD | changes
    built = {}
    for name, value in values.items():
        if value is None:
            continue
        items = value if isinstance(value, list) else [value]
        built[name] = [{"value": item, "source": PAGE} for item in items]
    return ClaimFacts(**built)


def test_rule_7_approves_a_clean_claim():
    decision = decide(facts(), [], COVERED, CLEAN)
    assert decision.recommendation == "approve"
    assert decision.payable == Decimal(50000)
    assert CLAUSE in decision.citations


@pytest.mark.parametrize("name", list(GOOD))
def test_rule_1_reviews_a_missing_fact(name):
    decision = decide(facts(**{name: None}), [], COVERED, CLEAN)
    assert decision.recommendation == "review"
    assert decision.payable is None
    assert name.replace("_", " ") in decision.reasons[0]


def test_rule_1_reviews_documents_that_disagree():
    both = [Decimal(55000), Decimal(60000)]
    decision = decide(facts(claimed_amount=both), [], COVERED, CLEAN)
    assert decision.recommendation == "review"
    assert "disagree" in decision.reasons[0]
    assert decision.citations == [PAGE]


def test_the_same_value_found_twice_is_not_a_conflict():
    twice = [Decimal(55000), Decimal("55000.00")]
    assert decide(facts(claimed_amount=twice), [], COVERED, CLEAN).recommendation == "approve"


@pytest.mark.parametrize(
    "other",
    ["XX00AB1234", "xx00 ab 1234", "XX00-AB-1234", "XX00\u2013AB\u20131234"],
    ids=["no spaces", "lower case", "hyphens", "dashes"],
)
def test_a_vehicle_number_written_two_ways_is_not_a_conflict(other):
    both = ["XX00 AB 1234", other]
    assert decide(facts(vehicle_reg=both), [], COVERED, CLEAN).recommendation == "approve"


@pytest.mark.parametrize(
    "other", ["XX00 AB 1235", "XX00.AB.1234"], ids=["another number", "dots"]
)
def test_two_different_vehicle_numbers_are_a_conflict(other):
    decision = decide(facts(vehicle_reg=["XX00 AB 1234", other]), [], COVERED, CLEAN)
    assert decision.reasons == ["The documents disagree on vehicle reg."]


@pytest.mark.parametrize("name", ["policy_id", "claimant_name", "vehicle_reg"])
@pytest.mark.parametrize(
    "blank",
    ["-", "\u2014", "\u200b", ["-", "--"], ["-", "- -"]],
    ids=["hyphen", "dash", "invisible", "two hyphens", "spaced hyphens"],
)
def test_a_value_with_no_letter_or_digit_counts_as_missing(name, blank):
    decision = decide(facts(**{name: blank}), [], COVERED, CLEAN)
    assert decision.recommendation == "review"
    assert decision.reasons[0] == f"Missing: {name.replace('_', ' ')}."


def test_an_amount_of_zero_is_not_missing():
    decision = decide(facts(deductible=Decimal(0)), [], COVERED, CLEAN)
    assert decision.recommendation == "approve"


def test_letters_that_only_sound_alike_are_different_vehicles():
    both = ["AB1\u00df", "AB1SS"]
    assert decide(facts(vehicle_reg=both), [], COVERED, CLEAN).recommendation == "review"


def test_other_facts_must_match_exactly():
    both = ["POL-1", "POL1"]
    assert decide(facts(policy_id=both), [], COVERED, CLEAN).recommendation == "review"


def test_fact_problems_gives_the_reasons_and_the_disputed_pages():
    found, disputed = fact_problems(facts(policy_id=None, claimed_amount=[1, 2]))
    assert found == ["Missing: policy id.", "The documents disagree on claimed amount."]
    assert disputed == [PAGE, PAGE]


def test_a_reason_already_recorded_is_listed_once():
    recorded = ["Missing: claimed amount.", "Missing: claimed amount."]
    decision = decide(facts(claimed_amount=None), recorded, COVERED, CLEAN)
    assert decision.reasons == ["Missing: claimed amount."]


@pytest.mark.parametrize(
    ("state", "problems", "fraud"),
    [
        (facts(), ["Coverage check failed."], CLEAN),
        (None, [], CLEAN),
        (facts(), [], None),
    ],
)
def test_rule_1_reviews_a_failed_step(state, problems, fraud):
    assert decide(state, problems, COVERED, fraud).recommendation == "review"


@pytest.mark.parametrize("day", [date(2025, 12, 31), date(2027, 1, 1)])
def test_rule_2_rejects_outside_the_policy_period(day):
    decision = decide(facts(incident_date=day), [], None, CLEAN)
    assert decision.recommendation == "reject"
    assert decision.payable is None


@pytest.mark.parametrize("day", [date(2026, 1, 1), date(2026, 12, 31)])
def test_first_and_last_day_of_the_policy_count(day):
    assert decide(facts(incident_date=day), [], COVERED, CLEAN).recommendation == "approve"


def test_rule_3_rejects_an_exclusion_and_cites_the_clause():
    decision = decide(facts(), [], EXCLUDED, CLEAN)
    assert decision.recommendation == "reject"
    assert decision.citations == [CLAUSE]


@pytest.mark.parametrize("coverage", [UNCLEAR, None])
def test_rule_4_reviews_unclear_or_absent_coverage(coverage):
    decision = decide(facts(), [], coverage, CLEAN)
    assert decision.recommendation == "review"
    assert decision.payable is None


def test_rule_5_reviews_a_flag():
    decision = decide(facts(), [], COVERED, FLAGGED)
    assert decision.recommendation == "review"
    assert decision.flags == ["shared_contact"]
    assert decision.payable == Decimal(50000)


def test_rule_6_rejects_when_nothing_is_payable():
    decision = decide(facts(claimed_amount=Decimal(4000)), [], COVERED, CLEAN)
    assert decision.recommendation == "reject"
    assert decision.payable == 0


def test_the_first_matching_rule_wins():
    late = date(2027, 3, 1)
    # Missing amount beats an expired policy.
    assert decide(facts(claimed_amount=None, incident_date=late), [], EXCLUDED, FLAGGED).recommendation == "review"
    # An expired policy beats a flag.
    assert decide(facts(incident_date=late), [], COVERED, FLAGGED).recommendation == "reject"
    # An exclusion beats a flag.
    assert decide(facts(), [], EXCLUDED, FLAGGED).recommendation == "reject"


@pytest.mark.parametrize(
    ("claimed", "limit", "deductible", "payable"),
    [
        (55000, 500000, 5000, 50000),
        (900000, 500000, 5000, 495000),
        (5000, 500000, 5000, 0),
        (100, 500000, 5000, 0),
    ],
)
def test_payable_amount(claimed, limit, deductible, payable):
    result = payable_amount(Decimal(claimed), Decimal(limit), Decimal(deductible))
    assert result == Decimal(payable)


ROOT = Path(__file__).resolve().parents[1]
ANSWER_KEYS = [ROOT / "data" / "samples", ROOT / "evaluation" / "cases"]


@pytest.mark.parametrize(
    "case",
    [
        case
        for folder in ANSWER_KEYS
        for case in json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    ],
    ids=lambda case: case["claim_id"],
)
def test_matches_the_answer_keys(case):
    coverage = case["coverage"] and CoverageResult.model_validate(case["coverage"])
    decision = decide(ClaimFacts.model_validate(case["facts"]), [], coverage, CLEAN)
    expected_payable = None if case["payable"] is None else Decimal(case["payable"])
    assert decision.recommendation == case["recommendation"]
    assert decision.payable == expected_payable
    assert decision.coverage == (coverage.status if coverage else None)
