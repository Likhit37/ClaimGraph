"""The workflow: the steps of SPEC.md joined into one LangGraph graph.

    extract -> validate -> coverage -> investigate -> decide -> explain

Ingest happens at upload. The first three steps are passed in, so this file does
not depend on a model or a database. A step that fails sends the claim to a
person (decision rule 1).
"""

import logging
import traceback
from collections.abc import Callable
from typing import Any

from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langsmith import tracing_context

from app.schemas.state import ClaimState
from app.workflow.decide import decide
from app.workflow.explain import explain_node
from app.workflow.investigate import investigate_node

log = logging.getLogger(__name__)

# True while investigate is a placeholder. Remove it with the Stage 3 agent.
LINKS_NOT_CHECKED = "Links between claims were not checked."

Step = Callable[[ClaimState], dict[str, Any]]


def build_pipeline(*, extract: Step, validate: Step, coverage: Step) -> CompiledStateGraph:
    """Join the steps. Each takes the state and returns the parts it changed."""
    # LangGraph will not let a node share a name with a part of the state, so the
    # coverage node is called check_coverage.
    nodes = {
        "extract": _guarded("extract", extract, {"extracted": None}),
        "validate": _guarded("validate", validate, {}),
        "check_coverage": _guarded("coverage", coverage, {"coverage": None}),
        "investigate": _guarded("investigate", investigate_node, {"fraud": None}),
        "decide": _decide,
        "explain": _explain,
    }
    graph = StateGraph(ClaimState)
    previous = START
    for name, node in nodes.items():
        graph.add_node(name, node)
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile()


def run_claim(pipeline: CompiledStateGraph, *, claim_id: str, run_id: str) -> ClaimState:
    """Assess one claim. Always run the graph through here: it keeps tracing off."""
    state: ClaimState = {
        "run_id": run_id,
        "claim_id": claim_id,
        "extracted": None,
        "problems": [],
        "coverage": None,
        "fraud": None,
        "decision": None,
        "review": None,
    }
    # LangSmith, which LangGraph brings, would send claim text to an online service.
    with tracing_context(enabled=False):
        return pipeline.invoke(state)


def _guarded(name: str, step: Step, when_failed: dict[str, None]) -> Step:
    """Run a step so that it can add problems but never remove or crash on one."""

    def run(state: ClaimState) -> dict[str, Any]:
        earlier = list(state["problems"])
        try:
            update = step(state) or {}
            problems = [*earlier, *update.get("problems", [])]
        except GraphBubbleUp:
            raise  # LangGraph's way of pausing a run, not a failure
        except Exception as error:  # noqa: BLE001
            # The error's message is left out because it can hold claim text.
            where = "".join(traceback.format_tb(error.__traceback__))
            log.error(
                "The %s step failed for claim %s: %s\n%s",
                name,
                state["claim_id"],
                type(error).__name__,
                where,
            )
            update = when_failed
            problems = [*earlier, f"The {name} step failed."]
        return {**update, "problems": list(dict.fromkeys(problems))}

    return run


def _decide(state: ClaimState) -> dict[str, Any]:
    decision = decide(state["extracted"], state["problems"], state["coverage"], state["fraud"])
    return {"decision": decision}


def _explain(state: ClaimState) -> dict[str, Any]:
    decision = explain_node(state)["decision"]
    reasons = [*decision.reasons, LINKS_NOT_CHECKED]
    return {"decision": decision.model_copy(update={"reasons": reasons})}
