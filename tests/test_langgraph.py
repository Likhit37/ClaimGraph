"""LangGraph works with our state, and nothing is sent anywhere while it runs."""

from langgraph.graph import END, START, StateGraph
from langsmith import utils

from app.schemas.state import ClaimState


def test_a_node_can_update_the_claim_state():
    graph = StateGraph(ClaimState)
    graph.add_node("note", lambda state: {"problems": [*state["problems"], "seen"]})
    graph.add_edge(START, "note")
    graph.add_edge("note", END)

    result = graph.compile().invoke({"claim_id": "CLM-1", "problems": []})

    assert result["problems"] == ["seen"]
    assert result["claim_id"] == "CLM-1"


def test_tracing_to_the_online_service_is_off():
    assert not utils.tracing_is_enabled()
