"""Validate extracted claim facts for missing fields, conflicts, and bad dates."""

from app.schemas.models import ClaimFacts
from app.schemas.state import ClaimState
from app.workflow.decide import LISTED, NEEDED


def validate_facts(facts: ClaimFacts | None) -> list[str]:
    """Return a list of validation problems found in extracted facts."""
    if facts is None:
        return ["The documents could not be read."]

    problems: list[str] = []

    for name in NEEDED:
        if not getattr(facts, name):
            problems.append(f"Missing: {name.replace('_', ' ')}.")

    for name in LISTED:
        seen = getattr(facts, name)
        if len({item.value for item in seen}) > 1:
            problems.append(f"The documents disagree on {name.replace('_', ' ')}.")

    starts = {item.value for item in facts.policy_start_date}
    ends = {item.value for item in facts.policy_end_date}
    if len(starts) == 1 and len(ends) == 1 and next(iter(starts)) > next(iter(ends)):
            problems.append("Policy start date is after policy end date.")

    return problems


def validate_node(state: ClaimState) -> dict[str, list[str]]:
    """LangGraph validate node: append deduplicated validation issues to state."""
    existing = list(state.get("problems", []))
    for problem in validate_facts(state.get("extracted")):
        if problem not in existing:
            existing.append(problem)
    return {"problems": existing}
