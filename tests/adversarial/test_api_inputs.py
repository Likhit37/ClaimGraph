"""Bad input to the three create routes. A bad request must get a 4xx, never a 500."""

import pytest
from conftest import (
    claim_files,
    claim_form,
    new_claimant,
    new_policy,
    pdf_file,
    policy_form,
    uid,
)

LONG = "A" * 10_000
NUL = "bad\x00value"


def refused(response) -> None:
    assert 400 <= response.status_code < 500, f"{response.status_code}: {response.text[:200]}"


# --- claimants ---------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"id": "x"},
        {"name": "x"},
        {"id": None, "name": "x"},
        {"id": 123, "name": "x"},
        {"id": "x", "name": ["a"]},
        {"id": "x", "name": True},
        [],
        "text",
    ],
    ids=["empty", "no-name", "no-id", "null-id", "int-id", "list-name", "bool-name", "list", "string"],
)
def test_claimant_wrong_shape_is_refused(api, body):
    refused(api.post("/claimants", json=body))


def test_claimant_broken_json_is_refused(api):
    refused(
        api.post("/claimants", content=b"{not json", headers={"Content-Type": "application/json"})
    )


@pytest.mark.parametrize("field", ["id", "name"])
@pytest.mark.parametrize("value", ["", "   "], ids=["empty", "spaces"])
def test_claimant_blank_id_or_name_is_refused(api, field, value):
    body = {"id": uid("C"), "name": "Asha", field: value}
    refused(api.post("/claimants", json=body))


@pytest.mark.parametrize("field", ["id", "name", "phone", "bank_account"])
def test_claimant_nul_character_is_refused(api, field):
    refused(api.post("/claimants", json={"id": uid("C"), "name": "Asha", field: NUL}))


def test_claimant_lone_surrogate_is_refused(api):
    raw = b'{"id": "%s", "name": "\\ud800"}' % uid("C").encode()
    refused(api.post("/claimants", content=raw, headers={"Content-Type": "application/json"}))


def test_claimant_very_long_id_is_refused(api):
    # Random text, because repeated letters compress and fit in the index.
    import secrets

    refused(api.post("/claimants", json={"id": secrets.token_hex(8_000), "name": "x"}))


def test_claimant_very_long_name_is_refused(api):
    refused(api.post("/claimants", json={"id": uid("C"), "name": "A" * 5_000_000}))


def test_claimant_unknown_field_is_refused(api):
    body = {"id": uid("C"), "name": "Asha", "phnoe": "00000-11111"}
    refused(api.post("/claimants", json=body))


def test_claimant_unicode_is_stored_unchanged(api, db):
    name = "Zoë Ñandú आशा 王 🚗 \u202eevil"
    body = new_claimant(api, name=name)
    assert db("SELECT name FROM claimants WHERE id = :i", i=body["id"])[0][0] == name


def test_claimant_duplicate_is_409(api):
    body = new_claimant(api)
    assert api.post("/claimants", json=body).status_code == 409


def test_claimant_id_differing_only_by_spaces_is_the_same_claimant(api):
    body = new_claimant(api)
    response = api.post("/claimants", json={**body, "id": f" {body['id']} "})
    refused(response)


# --- policies ----------------------------------------------------------------


@pytest.mark.parametrize(
    "field",
    ["id", "holder_id", "vehicle_reg", "start_date", "end_date", "coverage_limit", "deductible"],
)
def test_policy_missing_field_is_refused(api, field):
    form = policy_form(new_claimant(api)["id"])
    del form[field]
    refused(api.post("/policies", data=form, files=pdf_file()))


def test_policy_missing_file_is_refused(api):
    refused(api.post("/policies", data=policy_form(new_claimant(api)["id"])))


@pytest.mark.parametrize(
    "changes",
    [
        {"start_date": "2026-02-30"},
        {"start_date": "31-12-2026"},
        {"start_date": "tomorrow"},
        {"coverage_limit": "abc"},
        {"coverage_limit": "NaN"},
        {"coverage_limit": "Infinity"},
        {"deductible": "-Infinity"},
    ],
    ids=["feb-30", "dmy", "word", "not-number", "nan", "inf", "neg-inf"],
)
def test_policy_wrong_type_is_refused(api, changes):
    form = policy_form(new_claimant(api)["id"], **changes)
    refused(api.post("/policies", data=form, files=pdf_file()))


@pytest.mark.parametrize(
    "changes",
    [
        {"coverage_limit": "-500000"},
        {"deductible": "-1"},
        {"coverage_limit": "10000000000"},
        {"deductible": "1e30"},
        {"coverage_limit": "100.005"},
        {"start_date": "2026-12-31", "end_date": "2026-01-01"},
        {"vehicle_reg": NUL},
        {"id": NUL},
        {"id": "   "},
        {"vehicle_reg": "   "},
    ],
    ids=[
        "negative-limit",
        "negative-deductible",
        "limit-too-large",
        "deductible-1e30",
        "three-decimals",
        "end-before-start",
        "nul-vehicle",
        "nul-id",
        "blank-id",
        "blank-vehicle",
    ],
)
def test_policy_impossible_value_is_refused(api, changes):
    form = policy_form(new_claimant(api)["id"], **changes)
    refused(api.post("/policies", data=form, files=pdf_file()))


def test_policy_very_long_id_is_refused(api):
    import secrets

    form = policy_form(new_claimant(api)["id"], id=secrets.token_hex(8_000))
    refused(api.post("/policies", data=form, files=pdf_file()))


def test_policy_unknown_holder_is_refused_and_nothing_stored(api, db):
    form = policy_form("nobody-" + uid("x"))
    refused(api.post("/policies", data=form, files=pdf_file()))
    assert not db("SELECT 1 FROM documents WHERE policy_id = :i", i=form["id"])


def test_policy_duplicate_is_409_and_keeps_one_document(api, db):
    policy = new_policy(api)
    again = api.post("/policies", data=policy, files=pdf_file())
    assert again.status_code == 409
    assert len(db("SELECT 1 FROM documents WHERE policy_id = :i", i=policy["id"])) == 1


# --- claims ------------------------------------------------------------------


@pytest.mark.parametrize("field", ["id", "policy_id", "claimant_id"])
def test_claim_missing_field_is_refused(api, field):
    form = claim_form(new_policy(api))
    del form[field]
    refused(api.post("/claims", data=form, files=claim_files()))


def test_claim_without_files_is_refused(api):
    refused(api.post("/claims", data=claim_form(new_policy(api))))


@pytest.mark.parametrize(
    "changes",
    [
        {"claimed_amount": "-42000"},
        {"claimed_amount": "10000000000"},
        {"claimed_amount": "NaN"},
        {"claimed_amount": "42000.009"},
        {"incident_date": "2026-13-01"},
        {"incident_date": "2999-01-01"},
        {"description": NUL},
        {"garage_id": NUL},
        {"id": "   "},
    ],
    ids=[
        "negative",
        "too-large",
        "nan",
        "three-decimals",
        "month-13",
        "incident-in-future",
        "nul-description",
        "nul-garage",
        "blank-id",
    ],
)
def test_claim_impossible_value_is_refused(api, changes):
    form = claim_form(new_policy(api), **changes)
    refused(api.post("/claims", data=form, files=claim_files()))


def test_claim_without_optional_fields_is_accepted(api):
    policy = new_policy(api)
    form = {"id": uid("CLM"), "policy_id": policy["id"], "claimant_id": policy["holder_id"]}
    assert api.post("/claims", data=form, files=claim_files()).status_code == 201


def test_claim_before_policy_is_refused_and_nothing_stored(api, db):
    claimant = new_claimant(api)
    form = claim_form({"id": "POL-none-" + uid("x"), "holder_id": claimant["id"]})
    refused(api.post("/claims", data=form, files=claim_files()))
    assert not db("SELECT 1 FROM claims WHERE id = :i", i=form["id"])


def test_claim_with_unknown_claimant_is_refused(api):
    form = claim_form(new_policy(api), claimant_id="nobody-" + uid("x"))
    refused(api.post("/claims", data=form, files=claim_files()))


def test_claim_on_another_persons_policy_is_flagged_or_refused(api):
    """Nothing in SPEC.md allows it, and no rule in decide.py would notice it."""
    policy = new_policy(api)
    stranger = new_claimant(api, name="Ravi Mockson")
    form = claim_form(policy, claimant_id=stranger["id"])
    refused(api.post("/claims", data=form, files=claim_files()))


def test_claim_duplicate_is_409_and_keeps_one_set_of_documents(api, db):
    form = claim_form(new_policy(api))
    assert api.post("/claims", data=form, files=claim_files()).status_code == 201
    assert api.post("/claims", data=form, files=claim_files()).status_code == 409
    assert len(db("SELECT 1 FROM documents WHERE claim_id = :i", i=form["id"])) == 1


def test_claim_bad_second_file_stores_nothing(api, db):
    form = claim_form(new_policy(api))
    response = api.post("/claims", data=form, files=claim_files(pdf_file()["file"][1], b"not a pdf"))
    refused(response)
    assert not db("SELECT 1 FROM claims WHERE id = :i", i=form["id"])
    assert not db("SELECT 1 FROM documents WHERE claim_id = :i", i=form["id"])


def test_claim_same_document_twice_is_stored_once(api, db):
    form = claim_form(new_policy(api))
    same = pdf_file()["file"][1]
    response = api.post("/claims", data=form, files=claim_files(same, same))
    if response.status_code == 201:
        rows = db("SELECT sha256 FROM documents WHERE claim_id = :i", i=form["id"])
        assert len(rows) == 1, f"stored {len(rows)} copies of one file"
