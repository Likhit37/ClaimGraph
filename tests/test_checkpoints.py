"""A paused run keeps its state, and only the listed types are rebuilt from it."""

import logging
import os
import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.schemas.models import ClaimFacts, FraudReport, ReviewOutcome
from app.workflow.checkpoints import postgres_checkpointer, serializer
from app.workflow.pipeline import build_pipeline, resume_run, run_claim

FACTS = ClaimFacts(policy_id=[{"value": "POL-1", "source": {"file": "a.pdf", "page": 1}}])
STEPS = {
    "extract": lambda state: {"extracted": FACTS},
    "validate": lambda state: {},
    "coverage": lambda state: {"coverage": None},
    "investigate": lambda state: {"fraud": FraudReport()},
}
ANSWER = ReviewOutcome(outcome="reject", reviewer="Asha")


def pause(saver, run_id):
    graph = build_pipeline(**STEPS, checkpointer=saver)
    return run_claim(graph, claim_id="CLM-1", run_id=run_id)


def test_a_review_pauses_and_resumes_without_repeating_steps(caplog):
    caplog.set_level(logging.WARNING)
    saver = InMemorySaver(serde=serializer())
    paused = pause(saver, "RUN-1")
    assert paused["review"] is None

    # resume_run builds a new graph whose earlier steps raise if they run again.
    done = resume_run(saver, run_id="RUN-1", review=ANSWER)

    assert done["review"] == ANSWER
    assert done["extracted"] == FACTS
    assert done["decision"] == paused["decision"]
    assert "unregistered" not in caplog.text.lower()
    assert "blocked" not in caplog.text.lower()


def test_an_unknown_or_finished_run_cannot_be_resumed():
    saver = InMemorySaver(serde=serializer())
    assert resume_run(saver, run_id="RUN-1", review=ANSWER) is None

    pause(saver, "RUN-1")
    resume_run(saver, run_id="RUN-1", review=ANSWER)

    assert resume_run(saver, run_id="RUN-1", review=ANSWER) is None


@pytest.mark.skipif(not os.getenv("CHECKPOINT_TEST_URL"), reason="no test PostgreSQL")
def test_the_state_survives_a_new_connection():
    url, run_id = os.environ["CHECKPOINT_TEST_URL"], str(uuid.uuid4())
    with postgres_checkpointer(url) as first:
        pause(first, run_id)

    with postgres_checkpointer(url) as second:
        done = resume_run(second, run_id=run_id, review=ANSWER)

    assert done["review"] == ANSWER
    assert done["extracted"] == FACTS
