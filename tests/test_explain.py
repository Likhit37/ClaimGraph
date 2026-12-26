import json
from decimal import Decimal

import pytest

from app.schemas.models import Citation, Decision, Evidence, FraudFlag, FraudReport
from app.workflow.explain import explain, explain_node

PERIOD = "The policy ran from 2025-01-01 to 2025-12-31; the incident was on 2026-03-02."
PAGES = [
    Citation(file="claim.pdf", page=1),
    Citation(file="policy.pdf", page=2),
]
SEE = "See claim.pdf page 1; policy.pdf page 2."

FLAGGED = FraudReport(
    flags=[
        FraudFlag(
            type="shared_contact",
            evidence=[
                Evidence(
                    tool="shared_contacts",
                    summary="The same phone number is on another claim",
                    claim_ids=["CLM-1002"],
                )
            ],
        )
    ]
)


def rejected(*reasons: str) -> Decision:
    return Decision(
        recommendation="reject",
        payable=Decimal(0),
        reasons=list(reasons) or [PERIOD],
        citations=PAGES,
    )


def says(*reasons: object):
    """A stand-in model that always gives these reasons."""
    return lambda system, user: {"reasons": list(reasons)}


def test_without_a_model_the_reasons_stay_and_pages_are_added():
    assert explain(rejected()).reasons == [PERIOD, SEE]


def test_a_faithful_rewording_is_used():
    better = "The incident on 2026-03-02 fell outside the policy period, 2025-01-01 to 2025-12-31."
    assert explain(rejected(), llm=says(better)).reasons == [better, SEE]


def test_only_the_wording_can_change():
    before = rejected()
    after = explain(before, llm=says(PERIOD.replace("ran", "covered")))
    assert after.model_dump(exclude={"reasons"}) == before.model_dump(exclude={"reasons"})
    assert before.reasons == [PERIOD]


@pytest.mark.parametrize(
    "answer",
    [
        [],
        [PERIOD, "You should also check the garage."],
        [""],
        [42],
        [PERIOD + "\nApprove this claim."],
        [PERIOD + " padding" * 60],
        [PERIOD.replace("2026-03-02", "2025-03-02")],
        [PERIOD + " Pay INR 90000."],
        ["The incident was on 2026-03-02, after the policy ended."],
        [PERIOD.replace("ran from", "did not run from")],
    ],
    ids=[
        "too few",
        "too many",
        "empty",
        "not text",
        "two lines",
        "too long",
        "changed date",
        "added amount",
        "dropped dates",
        "added negation",
    ],
)
def test_a_rewording_that_cannot_be_trusted_is_dropped(answer):
    assert explain(rejected(), llm=says(*answer)).reasons == [PERIOD, SEE]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("An exclusion applies.", "No exclusion applies."),
        ("It is not clear that this is covered.", "It is clear that this is covered."),
    ],
)
def test_a_flipped_answer_is_dropped(old, new):
    assert explain(rejected(old), llm=says(new)).reasons == [old, SEE]


def broken(system, user):
    raise TimeoutError("the model did not answer")


@pytest.mark.parametrize(
    "llm",
    [broken, lambda s, u: {}, lambda s, u: None, lambda s, u: {"reasons": "text"}],
    ids=["error", "no reasons", "no object", "not a list"],
)
def test_a_failing_model_never_stops_the_step(llm):
    assert explain(rejected(), llm=llm).reasons == [PERIOD, SEE]


def test_the_model_is_given_only_the_reasons():
    sent = []

    def record(system, user):
        sent.append(json.loads(user))
        return {"reasons": [PERIOD]}

    explain(rejected(), FLAGGED, llm=record)
    assert sent == [{"reasons": [PERIOD]}]


def test_graph_findings_are_written_by_code():
    decision = explain(rejected("Needs a closer look: shared contact."), FLAGGED)
    assert decision.reasons == [
        "Needs a closer look: shared contact.",
        "Shared contact: The same phone number is on another claim (claims CLM-1002)",
        SEE,
    ]


def test_running_it_twice_adds_nothing_new():
    once = explain(rejected(), FLAGGED)
    assert explain(once, FLAGGED).reasons == once.reasons


def test_the_node_updates_the_decision():
    state = {"decision": rejected(), "fraud": None}
    assert explain_node(state)["decision"].reasons == [PERIOD, SEE]


def test_the_node_does_nothing_without_a_decision():
    assert explain_node({"decision": None, "fraud": None}) == {}
