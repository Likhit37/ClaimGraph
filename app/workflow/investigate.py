"""The investigate step: refresh the graph, then let the agent search it."""

import threading
from collections.abc import Callable
from typing import Any

from neo4j import Driver
from sqlalchemy.orm import Session

from app.graph.load import sync
from app.harness.llm import CountingGeminiClient
from app.harness.loop import NOT_CHECKED, investigate
from app.harness.tools import graph_tools
from app.schemas.state import ClaimState

# Two runs replacing the graph at once could both add the same claims.
_graph_lock = threading.Lock()


def make_investigate_node(
    db: Session,
    driver: Driver | None,
    llm: CountingGeminiClient,
    record: Callable[..., None],
) -> Callable[[ClaimState], dict[str, Any]]:
    def node(state: ClaimState) -> dict[str, Any]:
        if driver is None:
            return {"fraud": None, "problems": [NOT_CHECKED]}
        with _graph_lock:
            sync(db, driver)
        found = investigate(
            state["claim_id"],
            llm,
            graph_tools(driver),
            record,
            tokens_used=lambda: sum(llm.used()),
        )
        return {"fraud": found.report, "problems": found.problems}

    return node
