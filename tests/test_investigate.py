"""The agent loop with a fake model and fake tools: limits, mistakes and failures."""

from app.harness.llm import CountingGeminiClient
from app.harness.loop import DID_NOT_FINISH, NOT_CHECKED, investigate
from app.harness.tools import FINISH, ClaimArgs, Tool
from app.harness.trace import Tracer
from app.schemas.models import FlagType
from app.workflow.investigate import make_investigate_node
from app.workflow.llm import LLMError

SHARED = {"claimant_id": "CUST-2", "kind": "Phone", "ending": "11", "claim_ids": ["CLM-2"]}


def call(tool, **args):
    return {"tool": tool, "args": {"claim_id": "CLM-1", **args} if tool != "finish" else args}


def fake_tools(**behaviour):
    """Two tools. Each returns its rows, or raises each error given to it in turn."""

    def make(name, answer):
        answers = list(answer) if isinstance(answer, tuple) else None

        def run(claim_id):
            value = answers.pop(0) if answers else answer
            if isinstance(value, Exception):
                raise value
            return value

        return Tool(name, "A test tool.", ClaimArgs, run)

    rows = {"shared_contacts": [SHARED], "vehicle_history": [], **behaviour}
    return {**{n: make(n, a) for n, a in rows.items()}, "finish": FINISH}


def run(replies, tools=None, **limits):
    """Run the loop with a model that gives these replies in order."""
    asked = []
    queue = list(replies)

    def ask(system, user):
        asked.append(user)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    tracer = Tracer()
    found = investigate(
        "CLM-1", ask, tools or fake_tools(), tracer.add, sleep=lambda s: None, **limits
    )
    return found, asked, tracer.steps


ALL = [call("shared_contacts"), call("vehicle_history"), call("finish")]


def flags(found):
    return [flag.type for flag in found.report.flags]


def test_a_full_investigation_reports_what_the_tools_support():
    found, asked, steps = run(ALL)

    assert flags(found) == [FlagType.SHARED_CONTACT]
    assert found.problems == []
    assert [step["tool"] for step in steps] == ["shared_contacts", "vehicle_history", "finish"]
    assert "CUST-2" in asked[1]  # the model sees the result of its call


def test_a_flag_without_a_result_behind_it_is_discarded():
    found, _, steps = run([*ALL[:2], call("finish", flags=["garage_cluster"])])

    assert flags(found) == [FlagType.SHARED_CONTACT]
    assert steps[-1]["output"]["discarded"] == ["garage_cluster"]


def test_the_model_cannot_leave_out_a_supported_flag():
    found, _, _ = run([*ALL[:2], call("finish", flags=[])])

    assert flags(found) == [FlagType.SHARED_CONTACT]


def test_finishing_early_is_refused():
    found, asked, _ = run([call("finish"), *ALL])

    assert "Not checked yet: shared_contacts, vehicle_history." in asked[1]
    assert found.problems == []


def test_bad_arguments_are_returned_to_the_model():
    wrong = [
        {"tool": "shared_contacts", "args": {}},
        {"tool": "drop_database", "args": {}},
        {"tool": "shared_contacts", "args": {"claim_id": "CLM-999"}},
    ]

    found, asked, _ = run([*wrong, *ALL])

    assert "claim_id: Field required" in asked[1]
    assert "Unknown tool" in asked[2]
    assert "Only claim CLM-1 may be looked up." in asked[3]
    assert found.problems == []


def test_the_step_limit_sends_the_claim_to_a_person():
    found, asked, _ = run([call("shared_contacts")] * 20, max_steps=8)

    assert len(asked) == 8
    assert found.problems == [DID_NOT_FINISH]
    assert flags(found) == [FlagType.SHARED_CONTACT]  # what was found is kept


def test_the_token_budget_stops_the_loop():
    used = iter(range(0, 10_000, 400))

    found, asked, steps = run(ALL * 3, token_budget=500, tokens_used=lambda: next(used))

    assert len(asked) == 1
    assert found.problems == [DID_NOT_FINISH]
    assert steps[-1]["error"] == "TokenBudget"


def test_a_tool_that_fails_twice_is_retried():
    tools = fake_tools(shared_contacts=(TimeoutError(), TimeoutError(), [SHARED]))

    found, _, steps = run(ALL, tools)

    assert found.problems == []
    assert [step["error"] for step in steps[:3]] == ["TimeoutError", "TimeoutError", None]


def test_a_tool_that_keeps_failing_sends_the_claim_to_a_person():
    tools = fake_tools(shared_contacts=ConnectionError())

    found, _, steps = run(ALL, tools)

    assert found.problems == [NOT_CHECKED]
    assert len(steps) == 3


def test_an_error_that_will_not_pass_is_not_retried():
    found, _, steps = run(ALL, fake_tools(shared_contacts=ValueError("secret")))

    assert found.problems == [NOT_CHECKED]
    assert [step["error"] for step in steps] == ["ValueError"]


def test_a_model_failure_sends_the_claim_to_a_person():
    found, _, _ = run([LLMError("down")])

    assert found.problems == [DID_NOT_FINISH]


def test_without_a_graph_the_claim_is_not_cleared():
    node = make_investigate_node(None, None, None, None)

    assert node({"claim_id": "CLM-1"}) == {"fraud": None, "problems": [NOT_CHECKED]}


def test_tokens_are_counted_from_the_replies():
    class Reply:
        def json(self):
            return {
                "usageMetadata": {"promptTokenCount": 30, "candidatesTokenCount": 5},
                "candidates": [{"content": {"parts": [{"text": "{}"}]}}],
            }

    client = CountingGeminiClient(api_key="fake", model="fake")

    client._parse_response(Reply())
    client._parse_response(Reply())

    assert client.used() == (60, 10)
