"""The steps joined together. Stand-ins replace the model and the database."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from langgraph.errors import GraphBubbleUp
from langsmith import utils

from app.schemas.models import ClaimFacts, CoverageResult
from app.workflow import pipeline
from app.workflow.pipeline import LINKS_NOT_CHECKED, build_pipeline, run_claim

CASES = json.loads(
    (Path(__file__).parents[1] / "evaluation" / "cases" / "expected.json").read_text("utf-8")
)
GOOD = next(case for case in CASES if case["claim_id"] == "CLM-2001")


def steps(case=GOOD, **replaced):
    """Stand-ins that answer what the case says the real steps should find."""
    coverage = case["coverage"]
    return {
        "extract": lambda state: {"extracted": ClaimFacts.model_validate(case["facts"])},
        "validate": lambda state: {},
        "coverage": lambda state: {
            "coverage": CoverageResult.model_validate(coverage) if coverage else None
        },
        **replaced,
    }


def run(case=GOOD, **replaced):
    graph = build_pipeline(**steps(case, **replaced))
    return run_claim(graph, claim_id=case["claim_id"], run_id="RUN-1")


def broken(state):
    raise RuntimeError("boom")


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["scenario"])
def test_each_test_claim_gets_the_expected_answer(case):
    decision = run(case)["decision"]

    assert decision.recommendation == case["recommendation"]
    if case["payable"] is not None:
        assert decision.payable == Decimal(str(case["payable"]))
    assert decision.reasons[-1] == LINKS_NOT_CHECKED


def test_the_steps_run_in_order_and_share_the_state():
    seen = []

    def noting(name):
        def step(state):
            seen.append((name, state["claim_id"], state["run_id"]))
            return steps()[name](state)

        return step

    run(**{name: noting(name) for name in ("extract", "validate", "coverage")})

    assert seen == [(name, "CLM-2001", "RUN-1") for name in ("extract", "validate", "coverage")]


@pytest.mark.parametrize("name", ["extract", "validate", "coverage"])
def test_a_step_that_fails_sends_the_claim_to_a_person(name):
    result = run(**{name: broken})

    assert result["decision"].recommendation == "review"
    assert f"The {name} step failed." in result["decision"].reasons


def test_a_failed_investigation_sends_the_claim_to_a_person(monkeypatch):
    monkeypatch.setattr(pipeline, "investigate_node", broken)

    result = run()

    assert result["decision"].recommendation == "review"
    assert "The investigate step failed." in result["decision"].reasons


def test_problems_from_a_step_reach_the_decision():
    result = run(validate=lambda state: {"problems": ["Something is wrong."]})

    assert result["decision"].recommendation == "review"
    assert "Something is wrong." in result["decision"].reasons


def test_a_run_sends_nothing_to_the_tracing_service(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "fake")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "http://127.0.0.1:9")
    utils.get_env_var.cache_clear()
    tracing = []

    def extract(state):
        tracing.append(utils.tracing_is_enabled())
        return steps()["extract"](state)

    try:
        assert utils.tracing_is_enabled(), "the settings above should switch tracing on"
        run(extract=extract)
    finally:
        utils.get_env_var.cache_clear()

    assert tracing == [False]


def noted(state):
    return {"problems": ["Something is wrong."]}


def test_a_later_failure_keeps_earlier_problems():
    reasons = run(validate=noted, coverage=broken)["decision"].reasons

    assert "Something is wrong." in reasons
    assert "The coverage step failed." in reasons


def test_a_step_cannot_remove_an_earlier_problem():
    result = run(validate=noted, coverage=lambda state: {"coverage": None, "problems": []})

    assert result["decision"].recommendation == "review"
    assert "Something is wrong." in result["decision"].reasons


@pytest.mark.parametrize("answer", ["text", ["list"], {"problems": None}])
def test_a_step_that_answers_nonsense_counts_as_failed(answer):
    result = run(validate=lambda state: answer)

    assert result["decision"].recommendation == "review"
    assert "The validate step failed." in result["decision"].reasons


def test_the_log_leaves_out_the_error_message(caplog):
    private = "words from a claim document"

    def extract(state):
        raise ValueError(private)

    run(extract=extract)

    assert "ValueError" in caplog.text
    assert private not in caplog.text


def test_a_langgraph_pause_is_not_treated_as_a_failure():
    def pause(state):
        raise GraphBubbleUp

    with pytest.raises(GraphBubbleUp):
        pipeline._guarded("extract", pause, {})({"claim_id": "CLM-1", "problems": []})
