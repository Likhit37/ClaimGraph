"""The decision rules from SPEC.md section 3. Plain code with no AI in it.

The rules are tried in order and the first one that matches wins.
"""

import re
from collections.abc import Iterable
from decimal import Decimal

from app.schemas.models import (
    Citation,
    ClaimFacts,
    CoverageResult,
    CoverageStatus,
    Decision,
    FraudReport,
    Recommendation,
)

# Facts the rules cannot work without.
NEEDED = (
    "policy_id",
    "claimant_name",
    "vehicle_reg",
    "incident_date",
    "policy_start_date",
    "policy_end_date",
    "claimed_amount",
    "coverage_limit",
    "deductible",
)
# Every fact kept as a list, so that two different values can be spotted.
LISTED = tuple(name for name in ClaimFacts.model_fields if name != "description")


# Spaces, hyphens and dashes that may sit inside a vehicle number.
SEPARATORS = re.compile(r"[\s\-\u2010-\u2015]+")


def fact_problems(facts: ClaimFacts) -> tuple[list[str], list[Citation]]:
    """What is missing or disputed in the facts, and the pages that disagree."""
    found: list[str] = []
    disputed: list[Citation] = []
    for name in NEEDED:
        if not any(_says_something(item.value) for item in getattr(facts, name)):
            found.append(f"Missing: {name.replace('_', ' ')}.")
    for name in LISTED:
        seen = getattr(facts, name)
        if len({_comparable(name, item.value) for item in seen}) > 1:
            found.append(f"The documents disagree on {name.replace('_', ' ')}.")
            disputed.extend(item.source for item in seen)
    return found, disputed


def _says_something(value: object) -> bool:
    """A dash or an invisible character is a blank box, not a value."""
    return any(character.isalnum() for character in str(value))


def _comparable(name: str, value: object) -> object:
    """A vehicle number is the same number however it is spaced or capitalised."""
    if name == "vehicle_reg":
        return SEPARATORS.sub("", str(value)).lower()
    return value


def payable_amount(claimed: Decimal, limit: Decimal, deductible: Decimal) -> Decimal:
    return max(Decimal(0), min(claimed, limit) - deductible)


def decide(
    facts: ClaimFacts | None,
    problems: list[str],
    coverage: CoverageResult | None,
    fraud: FraudReport | None,
) -> Decision:
    """Recommend approve, reject or review. None means a step gave no result."""
    status = coverage.status if coverage else None
    flags = [flag.type for flag in fraud.flags] if fraud else []
    clauses = coverage.citations if coverage else []

    def result(
        recommendation: Recommendation,
        reasons: list[str],
        citations: Iterable[Citation] = (),
        payable: Decimal | None = None,
    ) -> Decision:
        unique: list[Citation] = []
        for citation in citations:
            if citation not in unique:
                unique.append(citation)
        return Decision(
            recommendation=recommendation,
            payable=payable,
            coverage=status,
            flags=flags,
            reasons=reasons,
            citations=unique,
        )

    # 1. Required field missing, documents conflict, or a step failed.
    found = list(problems)
    disputed: list[Citation] = []
    if facts is None:
        found.append("The documents could not be read.")
    else:
        problems_in_facts, disputed = fact_problems(facts)
        found.extend(problems_in_facts)
    if fraud is None:
        found.append("The investigation did not finish.")
    if found:
        # An earlier step may already have recorded the same problem.
        return result(Recommendation.REVIEW, list(dict.fromkeys(found)), disputed)

    incident = facts.incident_date[0]
    start = facts.policy_start_date[0]
    end = facts.policy_end_date[0]

    # 2. Policy inactive on the incident date. Both end days count as active.
    if not start.value <= incident.value <= end.value:
        period = f"The policy ran from {start.value} to {end.value}"
        return result(
            Recommendation.REJECT,
            [f"{period}; the incident was on {incident.value}."],
            [incident.source, start.source, end.source],
        )

    # 3. An exclusion applies, with a cited clause.
    if status is CoverageStatus.EXCLUDED:
        return result(Recommendation.REJECT, ["An exclusion applies."], clauses)

    # 4. Coverage unclear, or no clause retrieved.
    if status is not CoverageStatus.COVERED:
        return result(
            Recommendation.REVIEW, ["It is not clear that this is covered."], clauses
        )

    claimed = facts.claimed_amount[0]
    limit = facts.coverage_limit[0]
    deductible = facts.deductible[0]
    payable = payable_amount(claimed.value, limit.value, deductible.value)
    evidence = [*clauses, claimed.source, limit.source, deductible.source]

    # 5. Any fraud flag.
    if flags:
        names = ", ".join(flag.value.replace("_", " ") for flag in flags)
        return result(
            Recommendation.REVIEW, [f"Needs a closer look: {names}."], evidence, payable
        )

    # 6. Nothing to pay.
    if payable <= 0:
        return result(
            Recommendation.REJECT,
            ["The amount claimed does not exceed the deductible."],
            evidence,
            payable,
        )

    # 7. Otherwise approve.
    return result(
        Recommendation.APPROVE,
        ["Covered, the policy was active and nothing was flagged."],
        evidence,
        payable,
    )
