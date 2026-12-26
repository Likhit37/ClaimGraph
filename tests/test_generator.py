import json
from datetime import date
from decimal import Decimal

import pytest
from pypdf import PdfReader

from app.schemas import ClaimFacts
from data.generator import CASES, SAMPLES, generate, generate_cases


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    folder = tmp_path_factory.mktemp("samples")
    generate(folder)
    return folder


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    folder = tmp_path_factory.mktemp("cases")
    generate_cases(folder)
    return folder


def load(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def by_id(records):
    return {record["id"]: record for record in records}


def page_texts(path):
    return [" ".join(page.extract_text().split()) for page in PdfReader(path).pages]


def all_files(folder):
    return {
        path.relative_to(folder).as_posix(): path
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def printed(value):
    """How a fact appears in a PDF."""
    if isinstance(value, Decimal):
        return f"INR {int(value):,}"
    if isinstance(value, date):
        return value.isoformat()
    return value


def test_the_same_seed_gives_identical_files(out, tmp_path):
    generate(tmp_path)
    first, second = all_files(out), all_files(tmp_path)
    assert first.keys() == second.keys()
    for name, path in first.items():
        assert path.read_bytes() == second[name].read_bytes(), name


def test_another_seed_gives_other_people(out, tmp_path):
    generate(tmp_path, seed=7)
    assert load(tmp_path, "claimants.json") != load(out, "claimants.json")


def test_records_link_up(out):
    claimants = by_id(load(out, "claimants.json"))
    policies = by_id(load(out, "policies.json"))
    claims = load(out, "claims.json")
    assert len(claimants) == len(policies) == len(claims) == 5
    for claim in claims:
        assert claim["claimant_id"] in claimants
        assert policies[claim["policy_id"]]["holder_id"] == claim["claimant_id"]
        for name in claim["documents"]:
            assert (out / "pdfs" / name).is_file()


def test_nothing_is_shared_by_accident(out):
    """Shared details are fraud signals, which belong to a later stage."""
    claimants = load(out, "claimants.json")
    policies = load(out, "policies.json")
    claims = load(out, "claims.json")
    for records, field in [
        (claimants, "name"),
        (claimants, "phone"),
        (claimants, "bank_account"),
        (policies, "vehicle_reg"),
        (claims, "garage_id"),
    ]:
        values = [record[field] for record in records]
        assert len(set(values)) == len(values), field
    assert all(c["phone"].startswith("00000-") for c in claimants)


def test_each_scenario_is_what_it_says(out):
    policies = by_id(load(out, "policies.json"))
    claims = by_id(load(out, "claims.json"))
    answers = {a["scenario"]: a for a in load(out, "expected.json")}
    assert {name: a["recommendation"] for name, a in answers.items()} == {
        "covered": "approve",
        "excluded": "reject",
        "expired": "reject",
        "missing_amount": "review",
        "conflicting_amounts": "review",
    }

    for scenario, answer in answers.items():
        claim = claims[answer["claim_id"]]
        policy = policies[claim["policy_id"]]
        active = policy["start_date"] <= claim["incident_date"] <= policy["end_date"]
        assert active == (scenario != "expired"), scenario

    missing = ClaimFacts.model_validate(answers["missing_amount"]["facts"])
    assert missing.claimed_amount == []
    assert claims[answers["missing_amount"]["claim_id"]]["claimed_amount"] is None

    conflict = ClaimFacts.model_validate(answers["conflicting_amounts"]["facts"])
    assert len({fact.value for fact in conflict.claimed_amount}) == 2

    covered = answers["covered"]
    claim = claims[covered["claim_id"]]
    policy = policies[claim["policy_id"]]
    capped = min(claim["claimed_amount"], policy["coverage_limit"])
    assert covered["payable"] == capped - policy["deductible"]


@pytest.mark.parametrize("folder", ["out", "cases"])
def test_every_fact_is_on_the_page_it_cites(folder, request):
    out = request.getfixturevalue(folder)
    checked = 0
    for answer in load(out, "expected.json"):
        facts = ClaimFacts.model_validate(answer["facts"])
        for field in ClaimFacts.model_fields:
            values = getattr(facts, field)
            for fact in values if isinstance(values, list) else [values]:
                pages = page_texts(out / "pdfs" / fact.source.file)
                assert printed(fact.value) in pages[fact.source.page - 1], field
                checked += 1
    assert checked > 50


def test_cited_clauses_are_on_those_pages(out):
    clauses = {"covered": "Section C1.", "excluded": "Exclusion E1."}
    for answer in load(out, "expected.json"):
        if answer["coverage"] is None:
            continue
        citation = answer["coverage"]["citations"][0]
        pages = page_texts(out / "pdfs" / citation["file"])
        assert clauses[answer["scenario"]] in pages[citation["page"] - 1]


def test_the_committed_samples_are_up_to_date(out):
    fresh, committed = all_files(out), all_files(SAMPLES)
    assert fresh.keys() == committed.keys()
    for name, path in fresh.items():
        if name.endswith(".pdf"):
            # Compare the words, so a library upgrade alone does not fail this.
            assert page_texts(path) == page_texts(committed[name]), name
        else:
            assert path.read_bytes() == committed[name].read_bytes(), name


def test_the_committed_test_claims_are_up_to_date(cases):
    fresh, committed = all_files(cases), all_files(CASES)
    assert fresh.keys() == committed.keys()
    for name, path in fresh.items():
        if name.endswith(".pdf"):
            assert page_texts(path) == page_texts(committed[name]), name
        else:
            assert path.read_bytes() == committed[name].read_bytes(), name


def test_there_are_ten_test_claims_and_some_are_held_back(cases):
    answers = load(cases, "expected.json")
    assert len(answers) == 10
    assert sum(answer.get("held_out", False) for answer in answers) == 3
    assert {a["recommendation"] for a in answers} == {"approve", "reject", "review"}


def test_samples_and_test_claims_share_nothing(out, cases):
    """Loading both into one database must not look like fraud."""
    for name, field in [
        ("claimants.json", "id"),
        ("claimants.json", "name"),
        ("claimants.json", "phone"),
        ("claimants.json", "bank_account"),
        ("policies.json", "id"),
        ("policies.json", "vehicle_reg"),
        ("claims.json", "id"),
        ("claims.json", "garage_id"),
    ]:
        values = [r[field] for folder in (out, cases) for r in load(folder, name)]
        assert len(set(values)) == len(values), field


def test_test_claims_say_what_their_answers_need(cases):
    policies = by_id(load(cases, "policies.json"))
    claims = by_id(load(cases, "claims.json"))
    clauses = {
        "covered_collision": "Section C1.",
        "covered_over_limit": "Section C1.",
        "covered_first_day": "Section C1.",
        "below_deductible": "Section C1.",
        "excluded_no_licence": "Exclusion E2.",
        "excluded_wear": "Exclusion E3.",
    }
    for answer in load(cases, "expected.json"):
        name = answer["scenario"]
        claim = claims[answer["claim_id"]]
        policy = policies[claim["policy_id"]]
        active = policy["start_date"] <= claim["incident_date"] <= policy["end_date"]
        assert active == (name not in ("expired", "not_started")), name
        if name in clauses:
            citation = answer["coverage"]["citations"][0]
            pages = page_texts(cases / "pdfs" / citation["file"])
            assert clauses[name] in pages[citation["page"] - 1], name
        if name == "covered_over_limit":
            assert answer["payable"] == policy["coverage_limit"] - policy["deductible"]
        if name == "below_deductible":
            assert answer["payable"] == 0
