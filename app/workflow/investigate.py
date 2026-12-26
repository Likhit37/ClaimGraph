"""The investigate step. For now a placeholder that checks nothing.

Stage 3 replaces it with the agent that searches the graph. Until then every
claim comes out with no flags, which means "not checked", not "clean".
"""

from app.schemas.models import FraudReport
from app.schemas.state import ClaimState


def investigate_node(state: ClaimState) -> dict[str, FraudReport]:
    """LangGraph investigate node. An empty report lets the decision rules run."""
    return {"fraud": FraudReport()}
