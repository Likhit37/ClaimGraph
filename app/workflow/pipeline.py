"""The workflow: the steps of SPEC.md joined into one LangGraph graph.

    extract -> validate -> coverage -> investigate -> decide -> explain

Ingest happens at upload. The first three steps are passed in, so this file does
not depend on a model or a database. A step that fails sends the claim to a
person (decision rule 1).
"""

import logging
import time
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

log = logging.getLogger(__name__)

Step = Callable[[ClaimState], dict[str, Any]]
# Called once for each step, to build the trace of a run.
Record = Callable[..., None]


def _nowhere(node: str, **details: Any) -> None:
    pass


def build_pipeline(
    *,
    extract: Step,
    validate: Step,
    coverage: Step,
    investigate: Step,
    record: Record = _nowhere,
) -> CompiledStateGraph:
    """Join the steps. Each takes the state and returns the parts it changed."""
    # LangGraph will not let a node share a name with a part of the state, so the
    # coverage node is called check_coverage.
    nodes = {
        "extract": _guarded("extract", extract, {"extracted": None}, record),
        "validate": _guarded("validate", validate, {}, record),
        "check_coverage": _guarded("coverage", coverage, {"coverage": None}, record),
        "investigate": _guarded("investigate", investigate, {"fraud": None}, record),
        "decide": _timed("decide", _decide, record),
        "explain": _timed("explain", _explain, record),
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


def _since(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _timed(name: str, step: Step, record: Record) -> Step:
    def run(state: ClaimState) -> dict[str, Any]:
        started = time.perf_counter()
        update = step(state)
        record(name, latency_ms=_since(started))
        return update

    return run


def _guarded(name: str, step: Step, when_failed: dict[str, None], record: Record) -> Step:
    """Run a step so that it can add problems but never remove or crash on one."""

    def run(state: ClaimState) -> dict[str, Any]:
        earlier = list(state["problems"])
        started = time.perf_counter()
        failure = None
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
            failure = type(error).__name__
            problems = [*earlier, f"The {name} step failed."]
        problems = list(dict.fromkeys(problems))
        added = [problem for problem in problems if problem not in earlier]
        output = {"problems": added} if added else None
        record(name, output=output, error=failure, latency_ms=_since(started))
        return {**update, "problems": problems}

    return run


def _decide(state: ClaimState) -> dict[str, Any]:
    decision = decide(state["extracted"], state["problems"], state["coverage"], state["fraud"])
    return {"decision": decision}


def _explain(state: ClaimState) -> dict[str, Any]:
    return {"decision": explain_node(state)["decision"]}
