"""The flag rules: each needs a query result behind it, and lookalikes pass."""

from app.graph import queries
from app.graph.flags import flags_from, within_a_year
from app.graph.load import normalised
from app.schemas.models import FlagType, ToolName


def history(*dates):
    return [{"claim_id": f"CLM-{n}", "incident_date": day} for n, day in enumerate(dates, 1)]


def kinds(results):
    return [flag.type for flag in flags_from("CLM-1", results)]


def test_no_results_means_no_flags():
    assert flags_from("CLM-1", {}) == []


def test_three_claims_within_a_year_raise_a_flag_and_two_do_not():
    three = history("2026-01-01", "2026-06-01", "2026-12-31")

    assert kinds({ToolName.VEHICLE_HISTORY: three}) == [FlagType.REPEAT_VEHICLE]
    assert kinds({ToolName.CLAIMANT_HISTORY: three}) == [FlagType.CLAIMANT_FREQUENCY]
    assert kinds({ToolName.VEHICLE_HISTORY: three[:2]}) == []


def test_claims_spread_over_years_do_not_count():
    spread = history("2024-01-01", "2025-06-01", "2026-12-31")

    assert kinds({ToolName.CLAIMANT_HISTORY: spread}) == []


def test_the_window_must_include_the_claim_being_assessed():
    rows = history("2020-01-01", "2026-01-01", "2026-02-01", "2026-03-01")

    assert within_a_year("CLM-1", rows) == ["CLM-1"]
    assert len(within_a_year("CLM-2", rows)) == 3


def test_a_shared_number_is_named_only_by_its_last_two_characters():
    row = {"claimant_id": "CUST-2", "kind": "Phone", "ending": "25", "claim_ids": ["CLM-9"]}

    (flag,) = flags_from("CLM-1", {ToolName.SHARED_CONTACTS: [row]})

    assert flag.type == FlagType.SHARED_CONTACT
    assert flag.evidence[0].claim_ids == ["CLM-9"]
    assert flag.evidence[0].summary.endswith("phone number (ending 25)")


def test_garage_and_description_results_raise_their_flags():
    garage = {
        "garage": "GAR1",
        "claimant_id": "CUST-2",
        "claim_ids": ["CLM-9"],
        "shares_contact": True,
        "shares_vehicle": False,
    }
    copied = {"claim_id": "CLM-9", "claimant_id": "CUST-2", "likeness": 0.95}

    found = kinds({ToolName.GARAGE_LINKS: [garage], ToolName.SIMILAR_DESCRIPTIONS: [copied]})

    assert found == [FlagType.GARAGE_CLUSTER, FlagType.COPIED_DESCRIPTION]


def test_numbers_match_however_they_are_written():
    assert normalised("98-765 43210") == normalised("9876543210")
    assert normalised("  ") is None
    assert normalised(None) is None


def test_a_long_story_with_one_phrase_changed_is_still_a_copy(monkeypatch):
    sentence = (
        "On the evening of the third a heavy goods truck came round the bend far too fast "
        "and clipped the front left corner of my parked car outside the shop, breaking the "
        "headlamp, bending the bumper and scraping the whole wing before the driver stopped."
    )
    # Over 200 words: only then does SequenceMatcher start ignoring common ones.
    story = " ".join([sentence] * 5)
    row = {"claim_id": "CLM-2", "claimant_id": "CUST-2", "mine": story,
           "theirs": story.replace("heavy goods truck", "big lorry", 1)}
    monkeypatch.setattr(queries, "_ask", lambda driver, claim_id, query: [row])

    assert [found["claim_id"] for found in queries.similar_descriptions(None, "CLM-1")] == ["CLM-2"]
