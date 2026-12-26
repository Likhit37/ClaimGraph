"""The explain step: reasons a reviewer can check against pages and graph findings.

Plain code only, with no model. The decision rules already write each reason as
a sentence, so nothing here can reword or contradict the recommendation.
"""

from app.schemas.models import Citation, Decision, FraudReport
from app.schemas.state import ClaimState


def explain(decision: Decision, fraud: FraudReport | None = None) -> Decision:
    """A copy of the decision with its findings and page numbers added to the reasons."""
    lines = [*decision.reasons, *_findings(fraud), *_pages(decision.citations)]
    return decision.model_copy(update={"reasons": list(dict.fromkeys(lines))})


def explain_node(state: ClaimState) -> dict[str, Decision]:
    """LangGraph explain node. It runs after decide."""
    decision = state.get("decision")
    if decision is None:
        return {}
    return {"decision": explain(decision, state.get("fraud"))}


def _findings(fraud: FraudReport | None) -> list[str]:
    """One line for each piece of evidence behind a flag."""
    lines = []
    for flag in fraud.flags if fraud else []:
        name = flag.type.value.replace("_", " ").capitalize()
        for evidence in flag.evidence:
            claims = ", ".join(evidence.claim_ids)
            suffix = f" (claims {claims})" if claims else ""
            lines.append(f"{name}: {evidence.summary}{suffix}")
    return lines


def _pages(citations: list[Citation]) -> list[str]:
    """One line naming each cited page once."""
    pages = dict.fromkeys(f"{citation.file} page {citation.page}" for citation in citations)
    return [f"See {'; '.join(pages)}."] if pages else []
