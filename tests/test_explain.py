from decimal import Decimal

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


def rejected(*reasons: str, citations: list[Citation] = PAGES) -> Decision:
    return Decision(
        recommendation="reject",
        payable=Decimal(0),
        reasons=list(reasons) or [PERIOD],
        citations=citations,
    )


def test_the_reasons_stay_as_written_and_pages_are_added():
    assert explain(rejected()).reasons == [PERIOD, SEE]


def test_only_the_reasons_change():
    before = rejected()
    after = explain(before, FLAGGED)
    assert after.model_dump(exclude={"reasons"}) == before.model_dump(exclude={"reasons"})
    assert before.reasons == [PERIOD]


def test_graph_findings_are_written_by_code():
    decision = explain(rejected("Needs a closer look: shared contact."), FLAGGED)
    assert decision.reasons == [
        "Needs a closer look: shared contact.",
        "Shared contact: The same phone number is on another claim (claims CLM-1002)",
        SEE,
    ]


def test_a_page_cited_twice_is_named_once():
    assert explain(rejected(citations=[*PAGES, PAGES[0]])).reasons == [PERIOD, SEE]


def test_without_citations_no_page_line_is_added():
    assert explain(rejected(citations=[])).reasons == [PERIOD]


def test_running_it_twice_adds_nothing_new():
    once = explain(rejected(), FLAGGED)
    assert explain(once, FLAGGED).reasons == once.reasons


def test_the_node_updates_the_decision():
    state = {"decision": rejected(), "fraud": None}
    assert explain_node(state)["decision"].reasons == [PERIOD, SEE]


def test_the_node_does_nothing_without_a_decision():
    assert explain_node({"decision": None, "fraud": None}) == {}
