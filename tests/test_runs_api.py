"""Offline tests for POST /claims/{claim_id}/runs and GET /runs/{run_id}."""

import logging
import uuid
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.exc import IntegrityError

from app.api import main as api_main
from app.api import runs as runs_api
from app.db.models import Claim, Review, Run, RunStep
from app.db.session import get_db
from app.schemas.models import (
    Citation,
    ClaimFacts,
    CoverageResult,
    CoverageStatus,
    FraudReport,
    Sourced,
)
from app.workflow.checkpoints import serializer

AUTH_HEADER = {"Authorization": "Bearer test-run-token"}


def _complete_facts() -> ClaimFacts:
    cite = Citation(file="policy.pdf", page=1)
    claim_cite = Citation(file="claim.pdf", page=1)
    return ClaimFacts(
        policy_id=[Sourced(value="POL-1", source=cite)],
        claimant_name=[Sourced(value="Asha Mockson", source=claim_cite)],
        vehicle_reg=[Sourced(value="XX00 AB 1234", source=claim_cite)],
        garage_id=[Sourced(value="GAR-1", source=claim_cite)],
        incident_date=[Sourced(value=date(2026, 6, 15), source=claim_cite)],
        claimed_amount=[Sourced(value=Decimal("42000.00"), source=claim_cite)],
        policy_start_date=[Sourced(value=date(2026, 1, 1), source=cite)],
        policy_end_date=[Sourced(value=date(2026, 12, 31), source=cite)],
        coverage_limit=[Sourced(value=Decimal("500000.00"), source=cite)],
        deductible=[Sourced(value=Decimal("5000.00"), source=cite)],
        description=Sourced(value="Rear bumper collision", source=claim_cite),
    )


class _FakeStore:
    def __init__(self, *, claims: set[str] | None = None) -> None:
        self.claims: dict[str, Claim] = {
            cid: Claim(id=cid, policy_id="POL-1", claimant_id="CUST-1", status="received")
            for cid in (claims or set())
        }
        self.runs: dict[uuid.UUID, Run] = {}
        self.steps: list[RunStep] = []
        self.reviews: list[Review] = []
        self.fail_on_run_commit = False


class _FakeSession:
    def __init__(self, store: _FakeStore, label: str) -> None:
        self.store = store
        self.label = label
        self.pending: list[Any] = []
        self.committed = 0
        self.rolled_back = 0
        self.closed = False

    def scalars(self, statement: Any) -> Any:
        """Every stored row of the asked table: each test has only one run."""
        model = statement.column_descriptions[0]["entity"]
        rows = self.store.steps if model is RunStep else self.store.reviews

        class Rows(list):
            def first(self) -> Any:
                return self[0] if self else None

        return Rows(rows)

    def get(self, model: Any, pk: Any, **_how: Any) -> Any:
        if model is Claim:
            return self.store.claims.get(pk)
        if model is Run:
            return self.store.runs.get(pk)
        return None

    def add(self, obj: Any) -> None:
        self.pending.append(obj)

    def commit(self) -> None:
        if self.store.fail_on_run_commit and any(isinstance(o, Run) for o in self.pending):
            raise IntegrityError("stmt", {}, Exception("duplicate run"))
        for obj in self.pending:
            if isinstance(obj, Run):
                if obj.started_at is None:
                    obj.started_at = datetime.now(UTC)
                self.store.runs[obj.id] = obj
            elif isinstance(obj, RunStep):
                self.store.steps.append(obj)
            elif isinstance(obj, Review):
                self.store.reviews.append(obj)
        self.pending.clear()
        self.committed += 1

    def rollback(self) -> None:
        self.pending.clear()
        self.rolled_back += 1

    def close(self) -> None:
        self.closed = True


def _approved_steps(_db: Any) -> runs_api.PipelineSteps:
    return runs_api.PipelineSteps(
        extract=lambda _state: {"extracted": _complete_facts()},
        validate=lambda _state: {"problems": []},
        coverage=lambda _state: {
            "coverage": CoverageResult(
                status=CoverageStatus.COVERED,
                citations=[Citation(file="policy.pdf", page=3)],
            )
        },
        investigate=lambda _state: {"fraud": FraudReport()},
    )


@pytest.fixture
def runs_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    monkeypatch.setenv("API_BEARER_TOKEN", "test-run-token")
    store = _FakeStore(claims={"CLM-1"})
    request_sessions: list[_FakeSession] = []
    background_sessions: list[_FakeSession] = []

    def _override_db() -> Iterator[_FakeSession]:
        session = _FakeSession(store, "request")
        request_sessions.append(session)
        try:
            yield session
        finally:
            session.close()

    def _session_factory() -> _FakeSession:
        session = _FakeSession(store, "background")
        background_sessions.append(session)
        return session

    api_main.app.dependency_overrides[get_db] = _override_db
    api_main.app.dependency_overrides[runs_api.get_session_factory] = lambda: _session_factory
    saver = InMemorySaver(serde=serializer())
    api_main.app.dependency_overrides[runs_api.get_checkpointer_factory] = (
        lambda: lambda: nullcontext(saver)
    )
    api_main.app.dependency_overrides[runs_api.get_step_factory] = lambda: _approved_steps
    try:
        yield {
            "client": TestClient(api_main.app),
            "store": store,
            "request_sessions": request_sessions,
            "background_sessions": background_sessions,
        }
    finally:
        api_main.app.dependency_overrides.clear()


def test_run_routes_require_bearer_token(runs_env: dict[str, Any]) -> None:
    client: TestClient = runs_env["client"]
    r1 = client.post("/claims/CLM-1/runs")
    r2 = client.get(f"/runs/{uuid.uuid4()}")
    assert r1.status_code == 401
    assert r1.headers.get("www-authenticate") == "Bearer"
    assert r2.status_code == 401
    assert r2.headers.get("www-authenticate") == "Bearer"


def test_the_request_lets_go_of_the_database_before_the_run_starts(
    runs_env: dict[str, Any],
) -> None:
    closed_when_the_run_began: list[bool] = []

    def _factory(db: Any) -> runs_api.PipelineSteps:
        closed_when_the_run_began.extend(s.closed for s in runs_env["request_sessions"])
        return _approved_steps(db)

    api_main.app.dependency_overrides[runs_api.get_step_factory] = lambda: _factory
    runs_env["client"].post("/claims/CLM-1/runs", headers=AUTH_HEADER)

    assert closed_when_the_run_began == [True]


def test_start_run_returns_503_when_pipeline_not_configured(
    runs_env: dict[str, Any],
) -> None:
    api_main.app.dependency_overrides[runs_api.get_step_factory] = lambda: None
    res = runs_env["client"].post("/claims/CLM-1/runs", headers=AUTH_HEADER)
    assert res.status_code == 503
    assert runs_env["store"].runs == {}


def test_start_run_validates_claim_id_and_handles_missing_claim(
    runs_env: dict[str, Any],
) -> None:
    client: TestClient = runs_env["client"]
    assert (
        client.post("/claims/" + ("C" * 101) + "/runs", headers=AUTH_HEADER).status_code
        == 400
    )
    assert client.post("/claims/MISSING/runs", headers=AUTH_HEADER).status_code == 404
    assert client.post("/claims/%20%20/runs", headers=AUTH_HEADER).status_code == 400


def test_get_run_handles_bad_uuid_and_missing_run(runs_env: dict[str, Any]) -> None:
    client: TestClient = runs_env["client"]
    assert client.get("/runs/not-a-uuid", headers=AUTH_HEADER).status_code == 400
    assert client.get(f"/runs/{uuid.uuid4()}", headers=AUTH_HEADER).status_code == 404


def test_start_run_executes_in_fresh_session_and_get_run_matches_spec(
    runs_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_SHA", "cf213ec")
    client: TestClient = runs_env["client"]

    post_res = client.post("/claims/CLM-1/runs", headers=AUTH_HEADER)
    assert post_res.status_code == 202
    accepted = post_res.json()
    run_id = accepted["run_id"]
    assert accepted["claim_id"] == "CLM-1"
    assert accepted["status"] == "running"

    req_session = runs_env["request_sessions"][0]
    bg_sessions = runs_env["background_sessions"]
    assert len(bg_sessions) == 1
    assert bg_sessions[0] is not req_session
    assert bg_sessions[0].closed is True

    stored_run = runs_env["store"].runs[uuid.UUID(run_id)]
    assert stored_run.git_sha == "cf213ec"
    assert len(runs_env["store"].steps) == 1
    assert runs_env["store"].steps[0].node == "pipeline"
    assert runs_env["store"].steps[0].latency_ms is not None

    get_res = client.get(f"/runs/{run_id}", headers=AUTH_HEADER)
    assert get_res.status_code == 200
    body = get_res.json()
    assert body["run_id"] == run_id
    assert body["claim_id"] == "CLM-1"
    assert body["status"] == "completed"
    assert body["recommendation"] == "approve"
    assert body["payable"] == 37000.0
    assert body["coverage"] == "covered"
    assert body["flags"] == []
    assert any(c == {"file": "policy.pdf", "page": 3} for c in body["citations"])
    assert body["finished_at"] is not None


def test_step_failure_routes_to_awaiting_review_without_leaking_text(
    runs_env: dict[str, Any],
) -> None:
    def _failing_extract(_state: Any) -> dict[str, Any]:
        raise RuntimeError("secret-claim-text")

    def _steps(_db: Any) -> runs_api.PipelineSteps:
        return runs_api.PipelineSteps(
            extract=_failing_extract,
            validate=lambda _state: {"problems": []},
            coverage=lambda _state: {"coverage": None},
            investigate=lambda _state: {"fraud": FraudReport()},
        )

    api_main.app.dependency_overrides[runs_api.get_step_factory] = lambda: _steps
    client: TestClient = runs_env["client"]
    post_res = client.post("/claims/CLM-1/runs", headers=AUTH_HEADER)
    assert post_res.status_code == 202
    run_id = post_res.json()["run_id"]

    body = client.get(f"/runs/{run_id}", headers=AUTH_HEADER).json()
    assert body["status"] == "awaiting_review"
    assert body["recommendation"] == "review"
    assert "The extract step failed." in body["reasons"]
    assert "secret-claim-text" not in str(body)


def test_step_factory_crash_marks_run_failed_and_hides_error_text(
    runs_env: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    def _broken_factory(_db: Any) -> runs_api.PipelineSteps:
        raise RuntimeError("FAKE-SECRET-KEY-AND-CLAIM-TEXT")

    api_main.app.dependency_overrides[runs_api.get_step_factory] = lambda: _broken_factory
    caplog.set_level(logging.ERROR, logger="app.api.runs")
    client: TestClient = runs_env["client"]
    post_res = client.post("/claims/CLM-1/runs", headers=AUTH_HEADER)
    assert post_res.status_code == 202
    run_id = post_res.json()["run_id"]

    body = client.get(f"/runs/{run_id}", headers=AUTH_HEADER).json()
    assert body["status"] == "failed"
    assert body["recommendation"] is None
    assert body["finished_at"] is not None
    assert runs_env["store"].steps[0].error == "RuntimeError"
    assert "RuntimeError" in caplog.text
    assert "FAKE-SECRET-KEY-AND-CLAIM-TEXT" not in caplog.text
    assert "FAKE-SECRET-KEY-AND-CLAIM-TEXT" not in str(body)
    assert runs_env["background_sessions"][0].rolled_back == 1
    assert runs_env["background_sessions"][0].closed is True


def test_start_run_rolls_back_and_returns_409_on_integrity_error(
    runs_env: dict[str, Any],
) -> None:
    runs_env["store"].fail_on_run_commit = True
    res = runs_env["client"].post("/claims/CLM-1/runs", headers=AUTH_HEADER)
    assert res.status_code == 409
    assert runs_env["request_sessions"][0].rolled_back == 1
    assert runs_env["background_sessions"] == []


def _review_steps(_db: Any) -> runs_api.PipelineSteps:
    """Coverage gives no answer, so the claim goes to a person."""
    return runs_api.PipelineSteps(
        extract=lambda _state: {"extracted": _complete_facts()},
        validate=lambda _state: {"problems": []},
        coverage=lambda _state: {"coverage": None},
        investigate=lambda _state: {"fraud": FraudReport()},
    )


def _paused_run(runs_env: dict[str, Any]) -> str:
    api_main.app.dependency_overrides[runs_api.get_step_factory] = lambda: _review_steps
    response = runs_env["client"].post("/claims/CLM-1/runs", headers=AUTH_HEADER)
    return response.json()["run_id"]


def test_a_paused_run_is_finished_by_a_person(runs_env: dict[str, Any]) -> None:
    client: TestClient = runs_env["client"]
    run_id = _paused_run(runs_env)
    assert client.get(f"/runs/{run_id}", headers=AUTH_HEADER).json()["status"] == "awaiting_review"

    answer = {"outcome": "approve", "reviewer": "Asha", "note": "Checked by phone."}
    response = client.post(f"/runs/{run_id}/review", json=answer, headers=AUTH_HEADER)

    assert response.status_code == 200
    body = client.get(f"/runs/{run_id}", headers=AUTH_HEADER).json()
    assert body["status"] == "completed"
    assert body["recommendation"] == "review"  # what the system said is kept
    assert body["review"] == answer
    trace = client.get(f"/runs/{run_id}/trace", headers=AUTH_HEADER).json()
    assert trace["steps"][-1]["node"] == "human_review"

    again = client.post(f"/runs/{run_id}/review", json=answer, headers=AUTH_HEADER)
    assert again.status_code == 409
    assert len(runs_env["store"].reviews) == 1


def test_an_approved_run_cannot_be_reviewed(runs_env: dict[str, Any]) -> None:
    client: TestClient = runs_env["client"]
    run_id = client.post("/claims/CLM-1/runs", headers=AUTH_HEADER).json()["run_id"]

    answer = {"outcome": "reject", "reviewer": "Asha"}
    response = client.post(f"/runs/{run_id}/review", json=answer, headers=AUTH_HEADER)

    assert response.status_code == 409


@pytest.mark.parametrize(
    "answer",
    [
        {"outcome": "maybe", "reviewer": "Asha"},
        {"outcome": "approve", "reviewer": "  "},
        {"outcome": "approve", "reviewer": "Asha", "payable": 99},
        {"outcome": "approve", "reviewer": "A\x00"},
    ],
)
def test_a_bad_answer_is_refused(runs_env: dict[str, Any], answer: dict[str, Any]) -> None:
    run_id = _paused_run(runs_env)

    response = runs_env["client"].post(
        f"/runs/{run_id}/review", json=answer, headers=AUTH_HEADER
    )

    assert response.status_code == 422
    assert runs_env["store"].reviews == []
