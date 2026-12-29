"""The run routes get the real steps only when the model is configured."""

from functools import partial

from app.api import runs
from app.workflow.coverage import coverage_node
from app.workflow.extract import extract_node
from app.workflow.validate import validate_node

SETTINGS = ("GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_EMBEDDING_MODEL")


def test_no_model_settings_means_no_steps():
    assert runs.get_step_factory() is None


def test_one_missing_setting_means_no_steps(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GEMINI_MODEL", "fake-model")

    assert runs.get_step_factory() is None


def test_with_every_setting_the_three_real_steps_are_built(monkeypatch):
    for name in SETTINGS:
        monkeypatch.setenv(name, "fake")

    steps = runs.get_step_factory()(object())

    assert isinstance(steps.extract, partial) and steps.extract.func is extract_node
    assert steps.validate is validate_node
    assert isinstance(steps.coverage, partial) and steps.coverage.func is coverage_node
    assert callable(steps.investigate)
    assert steps.tracer is not None
