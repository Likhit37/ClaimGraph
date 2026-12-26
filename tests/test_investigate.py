from datetime import date
from decimal import Decimal

from langgraph.graph import END, START, StateGraph

from app.schemas.models import Citation, ClaimFacts, CoverageResult, FraudReport
from app.schemas.state import ClaimState
from app.workflow.decide import decide
from app.workflow.investigate import investigate_node


def test_the_placeholder_finds_nothing():
    assert investigate_node({}) == {"fraud": FraudReport()}


def test_it_runs_as_a_langgraph_node():
    graph = StateGraph(ClaimState)
    graph.add_node("investigate", investigate_node)
    graph.add_edge(START, "investigate")
    graph.add_edge("investigate", END)

    assert graph.compile().invoke({"claim_id": "CLM-1"})["fraud"] == FraudReport()


def test_the_rules_treat_it_as_a_finished_investigation():
    """With no report at all, the rules would send every claim to a person."""
    page = Citation(file="claim.pdf", page=1)
    values = {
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
    facts = ClaimFacts(**{name: [{"value": v, "source": page}] for name, v in values.items()})
    covered = CoverageResult(status="covered", citations=[page])

    decision = decide(facts, [], covered, investigate_node({})["fraud"])

    assert decision.recommendation == "approve"
    assert decision.flags == []
