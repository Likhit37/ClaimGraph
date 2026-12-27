"""The fixed queries against a real Neo4j. Skipped unless NEO4J_TEST_URI is set.

    NEO4J_TEST_URI=bolt://localhost:57687 NEO4J_TEST_PASSWORD=... uv run pytest tests/test_graph.py

It deletes everything in that database, so point it at a test one.
"""

import json
import os
from pathlib import Path

import pytest

from app.graph import queries
from app.graph.client import _driver
from app.graph.flags import flags_from
from app.graph.load import normalised, replace
from app.schemas.models import FlagType, ToolName

pytestmark = pytest.mark.skipif(not os.getenv("NEO4J_TEST_URI"), reason="no test Neo4j")

STORY = "A delivery van reversed into my front bumper in a market street."
OWN_STORIES = {
    1: "A cyclist scratched the rear door near the station.",
    2: "Hail cracked the windscreen during an evening storm.",
    3: "A cow walked into the headlamp on a village road.",
    4: "The boot lid was bent while loading furniture.",
    5: "Someone reversed into the side mirror at a petrol pump.",
    6: "A pothole broke the front suspension after heavy rain.",
    7: "Children playing cricket shattered a rear window.",
}


def person(number, phone=None, account=None):
    return {"id": f"CUST-{number}", "phone": phone, "account": account}


def claim(number, claimant, *, vehicle=None, garage="G-BUSY", date="2026-05-01", text=None):
    return {
        "id": f"CLM-{number}",
        "claimant": f"CUST-{claimant}",
        "policy": f"POL-{claimant}",
        "vehicle": vehicle or f"CAR{claimant}",
        "garage": garage,
        "date": date,
        "description": text or OWN_STORIES[number],
    }


@pytest.fixture(scope="module")
def driver():
    driver = _driver(os.environ["NEO4J_TEST_URI"], os.environ["NEO4J_TEST_PASSWORD"])
    people = [
        person(1, phone="0000011111"),
        person(2, phone="0000011111"),
        person(3),
        person(4),
        person(5, account="ACCT5"),
    ]
    claims = [
        claim(1, 1, text=STORY),
        claim(2, 2),
        claim(3, 3, text=STORY.upper() + "!"),
        claim(4, 4),
        claim(5, 4, date="2026-06-01"),
        claim(6, 4, date="2026-07-01"),
        claim(7, 5),
    ]
    replace(driver, people, claims)
    replace(driver, people, claims)  # twice gives the same graph
    return driver


def ask(driver, claim_id):
    tools = {
        ToolName.CLAIMANT_HISTORY: queries.claimant_history,
        ToolName.SHARED_CONTACTS: queries.shared_contacts,
        ToolName.VEHICLE_HISTORY: queries.vehicle_history,
        ToolName.GARAGE_LINKS: queries.garage_links,
        ToolName.SIMILAR_DESCRIPTIONS: queries.similar_descriptions,
    }
    results = {name: tool(driver, claim_id) for name, tool in tools.items()}
    return {flag.type for flag in flags_from(claim_id, results)}, results


def test_loading_twice_makes_no_duplicates(driver):
    (row,) = queries.get_claim(driver, "CLM-1")

    assert row["claimant_id"] == "CUST-1"


def test_a_shared_phone_a_cluster_and_a_copied_story_are_found(driver):
    flags, results = ask(driver, "CLM-1")

    assert flags == {FlagType.SHARED_CONTACT, FlagType.GARAGE_CLUSTER, FlagType.COPIED_DESCRIPTION}
    assert results[ToolName.SHARED_CONTACTS][0]["ending"] == "11"
    assert "0000011111" not in str(results)


def test_frequent_claims_on_one_car_are_found(driver):
    flags, _ = ask(driver, "CLM-4")

    assert flags == {FlagType.CLAIMANT_FREQUENCY, FlagType.REPEAT_VEHICLE}


def test_a_busy_garage_alone_is_never_a_flag(driver):
    flags, _ = ask(driver, "CLM-7")

    assert flags == set()


def test_the_neighbourhood_shows_links_without_the_numbers(driver):
    found = queries.neighbourhood(driver, "CLM-1")

    labels = {node["label"] for node in found["nodes"]}
    assert {"CLM-1", "CUST-1", "CUST-2", "ending 11"} <= labels
    assert "0000011111" not in str(found)
    ids = {node["id"] for node in found["nodes"]}
    assert all(edge["source"] in ids and edge["target"] in ids for edge in found["edges"])


def test_each_generated_test_claim_gets_exactly_its_flags(driver):
    """The counting behind Stage 3: rings are flagged and lookalikes are not."""
    cases = Path(__file__).parents[1] / "evaluation" / "cases"

    def read(name):
        files = (folder / f"{name}.json" for folder in (cases, cases / "links"))
        return [record for file in files for record in json.loads(file.read_text("utf-8"))]

    vehicles = {p["id"]: p["vehicle_reg"] for p in read("policies")}
    replace(
        driver,
        [
            {
                "id": c["id"],
                "phone": normalised(c["phone"]),
                "account": normalised(c["bank_account"]),
            }
            for c in read("claimants")
        ],
        [
            {
                "id": c["id"],
                "claimant": c["claimant_id"],
                "policy": c["policy_id"],
                "vehicle": normalised(vehicles[c["policy_id"]]),
                "garage": normalised(c["garage_id"]),
                "date": c["incident_date"],
                "description": c["description"],
            }
            for c in read("claims")
        ],
    )

    expected = read("expected")
    wrong = {}
    for case in expected:
        flags, _ = ask(driver, case["claim_id"])
        if {flag.value for flag in flags} != set(case.get("flags", [])):
            wrong[case["claim_id"]] = (case["scenario"], sorted(flags))

    assert wrong == {}
    assert len(expected) == 21
    assert sum(bool(case.get("flags")) for case in expected) == 5


def test_a_policy_with_no_usable_vehicle_number_does_not_stop_the_copy(driver):
    # Last: it replaces the graph the earlier tests share.
    blank = {**claim(1, 1), "vehicle": None}

    replace(driver, [person(1)], [blank])

    assert queries.get_claim(driver, "CLM-1")[0]["vehicle"] is None
