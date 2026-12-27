"""A paused run keeps its state, and only the listed types are rebuilt from it."""

import logging
import os
import threading
import uuid
from collections.abc import Iterator
from datetime import date
from functools import partial

import psycopg
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.schemas.models import ClaimFacts, FraudReport, ReviewOutcome
from app.workflow import checkpoints
from app.workflow.checkpoints import postgres_checkpointer, serializer
from app.workflow.pipeline import build_pipeline, resume_run, run_claim
from evaluation.run import new_database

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


def plain(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


@pytest.fixture
def empty_database() -> Iterator[str]:
    """A new migrated database in which nothing has been run yet."""
    server = os.environ["CHECKPOINT_TEST_URL"]
    url = new_database(server)
    try:
        yield url
    finally:
        with psycopg.connect(plain(server), autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{make_url(url).database}" WITH (FORCE)')


@pytest.fixture
def real_app(empty_database, monkeypatch) -> Iterator[tuple]:
    """The API on a new database with one claim, and fake model steps."""
    from app.api import main, runs
    from app.db.models import Claim, Claimant, Policy
    from app.db.session import get_db

    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")
    engine = create_engine(empty_database)
    sessions = sessionmaker(bind=engine, autoflush=False)
    with sessions() as db:
        db.add(Claimant(id="CUST-1", name="Asha Mockson"))
        db.flush()
        db.add(Policy(id="POL-1", holder_id="CUST-1", vehicle_reg="XX00 AB 1234",
                      start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
                      coverage_limit=500000, deductible=5000))
        db.flush()
        db.add(Claim(id="CLM-1", policy_id="POL-1", claimant_id="CUST-1"))
        db.commit()

    def request_db():
        with sessions() as db:
            yield db

    main.app.dependency_overrides.update({
        get_db: request_db,
        runs.get_session_factory: lambda: sessions,
        runs.get_checkpointer_factory: lambda: partial(postgres_checkpointer, empty_database),
        runs.get_step_factory: lambda: lambda db: runs.PipelineSteps(**STEPS),
    })
    try:
        client = TestClient(main.app, headers={"Authorization": "Bearer test-token"})
        yield client, sessions
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()


def answered(call):
    """The response, or a failure if the request is still waiting after 20 seconds."""
    responses: list = []
    worker = threading.Thread(target=lambda: responses.append(call()), daemon=True)
    worker.start()
    worker.join(20)
    assert responses, "the request is waiting on its own open transaction"
    return responses[0]


ANSWER_BODY = {"outcome": "approve", "reviewer": "Asha"}


@pytest.mark.skipif(not os.getenv("CHECKPOINT_TEST_URL"), reason="no test PostgreSQL")
def test_the_first_run_on_a_new_database_finishes(real_app):
    """Making the saved-state tables waits for every open transaction, so the
    request that starts a run must not still be holding one."""
    client, _ = real_app

    run_id = answered(lambda: client.post("/claims/CLM-1/runs")).json()["run_id"]

    assert client.get(f"/runs/{run_id}").json()["status"] == "awaiting_review"
    review = answered(lambda: client.post(f"/runs/{run_id}/review", json=ANSWER_BODY))
    assert review.status_code == 200


@pytest.mark.skipif(not os.getenv("CHECKPOINT_TEST_URL"), reason="no test PostgreSQL")
def test_reviewing_a_run_that_has_no_saved_state_answers(real_app):
    """A run paused before saved state existed: the tables are not there yet."""
    from app.db.models import Run

    client, sessions = real_app
    run_id = uuid.uuid4()
    with sessions() as db:
        db.add(Run(id=run_id, claim_id="CLM-1", status="awaiting_review"))
        db.commit()

    review = answered(lambda: client.post(f"/runs/{run_id}/review", json=ANSWER_BODY))

    assert review.status_code == 409


@pytest.mark.skipif(not os.getenv("CHECKPOINT_TEST_URL"), reason="no test PostgreSQL")
def test_making_the_tables_gives_up_instead_of_waiting_for_ever(empty_database, monkeypatch):
    monkeypatch.setattr(checkpoints, "SETUP_LOCK_TIMEOUT", "2s")
    with psycopg.connect(plain(empty_database)) as other:
        other.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        other.execute("SELECT count(*) FROM claims")

        with pytest.raises(psycopg.errors.LockNotAvailable), postgres_checkpointer(empty_database):
            pass
