"""Every rule in SPEC.md section 3 at its edge, and several rules true at once."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.schemas.models import (
    Citation,
    ClaimFacts,
    CoverageResult,
    FraudFlag,
    FraudReport,
)
from app.workflow.decide import decide

PAGE = Citation(file="policy.pdf", page=1)
START, END = date(2026, 1, 1), date(2026, 12, 31)
DAY = timedelta(days=1)


def one(value):
    return [{"value": value, "source": {"file": "policy.pdf", "page": 1}}]


def facts(**changes) -> ClaimFacts:
    values = {
        "policy_id": "POL-1",
        "claimant_name": "Asha Testwala",
        "vehicle_reg": "XX00 AB 1234",
        "incident_date": date(2026, 6, 15),
        "claimed_amount": "42000",
        "policy_start_date": START,
        "policy_end_date": END,
        "coverage_limit": "500000",
        "deductible": "5000",
        **changes,
    }
    return ClaimFacts.model_validate(
        {name: [] if value is None else one(value) for name, value in values.items()}
    )


def coverage(status="covered") -> CoverageResult:
    return CoverageResult(status=status, citations=[] if status == "unclear" else [PAGE])


CLEAN = FraudReport()
FLAGGED = FraudReport(
    flags=[
        FraudFlag(
            type="shared_contact",
            evidence=[{"tool": "shared_contacts", "summary": "Same phone."}],
        )
    ]
)


def run(f=None, problems=(), c="covered", fraud=CLEAN):
    return decide(
        facts() if f is None else f, list(problems), coverage(c) if c else None, fraud
    )


@pytest.mark.parametrize(
    ("incident", "expected"),
    [(START - DAY, "reject"), (START, "approve"), (END, "approve"), (END + DAY, "reject")],
    ids=["day-before", "first-day", "last-day", "day-after"],
)
def test_policy_period_edges(incident, expected):
    assert run(facts(incident_date=incident)).recommendation == expected


@pytest.mark.parametrize(
    ("claimed", "limit", "deductible", "recommendation", "payable"),
    [
        ("0", "500000", "5000", "reject", "0"),
        ("4999.99", "500000", "5000", "reject", "0"),
        ("5000", "500000", "5000", "reject", "0"),
        ("5000.01", "500000", "5000", "approve", "0.01"),
        ("500000", "500000", "5000", "approve", "495000"),
        ("500000.01", "500000", "5000", "approve", "495000"),
        ("42000", "5000", "5000", "reject", "0"),
        ("42000", "0", "0", "reject", "0"),
        ("0.01", "500000", "0", "approve", "0.01"),
        ("9999999999.99", "9999999999.99", "0", "approve", "9999999999.99"),
    ],
)
def test_amount_edges(claimed, limit, deductible, recommendation, payable):
    result = run(facts(claimed_amount=claimed, coverage_limit=limit, deductible=deductible))
    assert (result.recommendation, result.payable) == (recommendation, Decimal(payable))


@pytest.mark.parametrize(
    ("kwargs", "expected", "rule"),
    [
        ({"f": {"incident_date": END + DAY, "claimed_amount": None}}, "review", 1),
        ({"f": {"incident_date": END + DAY}, "problems": ["x"]}, "review", 1),
        ({"f": {"incident_date": END + DAY}, "fraud": None}, "review", 1),
        ({"f": {"incident_date": END + DAY}, "c": "excluded"}, "reject", 2),
        ({"f": {"incident_date": END + DAY}, "c": None, "fraud": FLAGGED}, "reject", 2),
        ({"c": "excluded", "fraud": FLAGGED}, "reject", 3),
        ({"f": {"claimed_amount": "1"}, "c": "excluded"}, "reject", 3),
        ({"c": "unclear", "fraud": FLAGGED}, "review", 4),
        ({"f": {"claimed_amount": "1"}, "c": "unclear"}, "review", 4),
        ({"f": {"claimed_amount": "1"}, "fraud": FLAGGED}, "review", 5),
    ],
)
def test_first_matching_rule_wins(kwargs, expected, rule):
    changes = kwargs.pop("f", {})
    result = run(facts(**changes), **kwargs)
    reason = {
        1: ("Missing", "x", "The investigation"),
        2: ("The policy ran",),
        3: ("An exclusion",),
        4: ("It is not clear",),
        5: ("Needs a closer look",),
    }[rule]
    assert result.recommendation == expected
    assert result.reasons[0].startswith(reason), result.reasons


@pytest.mark.parametrize(
    "name",
    [
        "incident_date",
        "policy_start_date",
        "policy_end_date",
        "claimed_amount",
        "coverage_limit",
        "deductible",
    ],
)
def test_each_required_field_missing_gives_review(name):
    assert run(facts(**{name: None})).recommendation == "review"


@pytest.mark.parametrize("name", ["policy_id", "vehicle_reg", "claimant_name"])
def test_missing_identity_field_is_not_approved(name):
    """SPEC.md rule 1. A claim that never names its vehicle, policy or person."""
    assert run(facts(**{name: None})).recommendation == "review"


def test_a_policy_that_ends_before_it_starts_is_reviewed_not_rejected():
    """Broken dates mean the documents are wrong, not that the claimant was uninsured."""
    result = run(facts(policy_start_date=END, policy_end_date=START))
    assert result.recommendation == "review", result.reasons


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("XX00 AB 1234", "XX00AB1234"),
        ("XX00 AB 1234", "xx00 ab 1234"),
        ("XX00 AB 1234", "XX00-AB-1234"),
    ],
    ids=["spacing", "case", "hyphens"],
)
def test_same_vehicle_written_differently_is_not_a_conflict(first, second):
    values = facts().model_dump()
    values["vehicle_reg"] = one(first) + one(second)
    result = run(ClaimFacts.model_validate(values))
    assert result.recommendation == "approve", result.reasons


@pytest.mark.parametrize("bad", ["-1", "NaN", "Infinity", "10000000000", "1.005"])
def test_impossible_amounts_cannot_enter_the_facts(bad):
    with pytest.raises(ValueError):
        facts(claimed_amount=bad)


@pytest.mark.parametrize("bad", ["2026-02-30", "2025-02-29", "2026-13-01", "soon"])
def test_impossible_dates_cannot_enter_the_facts(bad):
    with pytest.raises(ValueError):
        facts(incident_date=bad)


def test_leap_day_is_a_real_date():
    result = run(
        facts(
            incident_date="2028-02-29",
            policy_start_date="2028-01-01",
            policy_end_date="2028-12-31",
        )
    )
    assert result.recommendation == "approve"
