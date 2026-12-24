"""Make invented claimants, policies, claims and PDFs to develop against.

Run it with `uv run python -m data.generator`. The same seed always gives the
same files. Every person, vehicle and number here is made up.
"""

import json
import random
import textwrap
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from app.schemas import ClaimFacts, CoverageResult

SEED = 42
SAMPLES = Path(__file__).parent / "samples"

LIMIT = 500_000
DEDUCTIBLE = 5_000

FIRST_NAMES = ["Asha", "Ravi", "Meena", "Kiran", "Farid", "Leela", "Joseph", "Nisha"]
LAST_NAMES = ["Sample", "Testwala", "Example", "Demo", "Mockson"]

COVER_CLAUSE = (
    "Section C1. We cover accidental damage to the insured vehicle caused by "
    "collision, fire, theft, flood or falling objects."
)
PAYMENT_CLAUSE = (
    "Section C2. We pay the claimed amount up to the coverage limit, "
    "less the deductible."
)
EXCLUSIONS = [
    (
        "Exclusion E1. We do not cover damage while the driver is under the "
        "influence of alcohol or drugs."
    ),
    (
        "Exclusion E2. We do not cover damage while the driver has no valid "
        "driving licence."
    ),
    "Exclusion E3. We do not cover wear and tear or mechanical failure.",
]

# scenario: what happened, the right recommendation, coverage and clause page
SCENARIOS = {
    "covered": (
        "Another vehicle hit the rear of my car while it was stopped at a red light.",
        "approve",
        "covered",
        2,
    ),
    "excluded": (
        "I hit a wall. The police report says I was under the influence of alcohol.",
        "reject",
        "excluded",
        3,
    ),
    "expired": (
        "A falling branch broke the windscreen and dented the roof.",
        "reject",
        None,
        None,
    ),
    "missing_amount": (
        "Flood water entered the engine while the car was parked.",
        "review",
        None,
        None,
    ),
    "conflicting_amounts": (
        "A motorcycle scraped both left doors in a parking area.",
        "review",
        None,
        None,
    ),
}


def inr(amount: int) -> str:
    """Amounts as printed. The built-in PDF fonts cannot show the rupee sign."""
    return f"INR {amount:,}"


def write_pdf(path: Path, pages: list[tuple[str, list[str]]]) -> None:
    # invariant=1 leaves out timestamps and random IDs.
    canvas = Canvas(str(path), pagesize=A4, invariant=1)
    for title, lines in pages:
        y = A4[1] - 72
        canvas.setFont("Helvetica-Bold", 14)
        canvas.drawString(72, y, title)
        canvas.setFont("Helvetica", 11)
        y -= 32
        for line in lines:
            for piece in textwrap.wrap(line, 80):
                canvas.drawString(72, y, piece)
                y -= 16
            y -= 8
        canvas.showPage()
    canvas.save()


def write_json(path: Path, data: list[dict]) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def found(value: object, file: str, page: int = 1) -> dict:
    return {"value": value, "source": {"file": file, "page": page}}


def generate(out: Path = SAMPLES, seed: int = SEED) -> None:
    """Write the JSON records, the PDFs and the correct answers into `out`."""
    rng = random.Random(seed)
    pdfs = out / "pdfs"
    pdfs.mkdir(parents=True, exist_ok=True)

    count = len(SCENARIOS)
    first_names = rng.sample(FIRST_NAMES, count)
    last_names = rng.sample(LAST_NAMES, count)
    phones = rng.sample(range(10_000, 100_000), count)
    accounts = rng.sample(range(100_000, 1_000_000), count)
    plates = rng.sample(range(1_000, 10_000), count)

    claimants, policies, claims, expected = [], [], [], []

    for i, (scenario, case) in enumerate(SCENARIOS.items()):
        description, recommendation, coverage, clause_page = case
        number = i + 1
        claimant_id = f"CUST-{number:04}"
        policy_id = f"POL-{number:04}"
        claim_id = f"CLM-{1000 + number}"
        garage_id = f"GAR-{number:02}"
        name = f"{first_names[i]} {last_names[i]}"
        # XX is not a real state code, and no real mobile number starts with 0.
        vehicle_reg = f"XX00 AB {plates[i]}"

        year = 2025 if scenario == "expired" else 2026
        start, end = date(year, 1, 1), date(year, 12, 31)
        incident = date(2026, 3, 1) + timedelta(days=rng.randrange(240))

        amount = rng.randrange(20, 90) * 1_000
        claimed = None if scenario == "missing_amount" else amount
        estimate = claimed
        if scenario == "conflicting_amounts":
            estimate = amount + rng.randrange(1, 4) * 5_000

        policy_file = f"{policy_id}_policy.pdf"
        form_file = f"{claim_id}_claim_form.pdf"
        estimate_file = f"{claim_id}_estimate.pdf"
        documents = [form_file]

        write_pdf(
            pdfs / policy_file,
            [
                (
                    "Motor policy schedule",
                    [
                        f"Policy number: {policy_id}",
                        f"Policy holder: {name}",
                        f"Vehicle registration: {vehicle_reg}",
                        f"Policy start date: {start.isoformat()}",
                        f"Policy end date: {end.isoformat()}",
                        f"Coverage limit: {inr(LIMIT)}",
                        f"Deductible: {inr(DEDUCTIBLE)}",
                    ],
                ),
                ("What we cover", [COVER_CLAUSE, PAYMENT_CLAUSE]),
                ("What we do not cover", EXCLUSIONS),
            ],
        )
        stated = "not stated" if claimed is None else inr(claimed)
        write_pdf(
            pdfs / form_file,
            [
                (
                    "Motor claim form",
                    [
                        f"Claim number: {claim_id}",
                        f"Policy number: {policy_id}",
                        f"Claimant: {name}",
                        f"Vehicle registration: {vehicle_reg}",
                        f"Garage: {garage_id}",
                        f"Date of incident: {incident.isoformat()}",
                        f"Amount claimed: {stated}",
                        "What happened:",
                        description,
                    ],
                )
            ],
        )

        facts = {
            "policy_id": [found(policy_id, policy_file), found(policy_id, form_file)],
            "claimant_name": [found(name, policy_file), found(name, form_file)],
            "vehicle_reg": [
                found(vehicle_reg, policy_file),
                found(vehicle_reg, form_file),
            ],
            "garage_id": [found(garage_id, form_file)],
            "incident_date": [found(incident, form_file)],
            "claimed_amount": [],
            "policy_start_date": [found(start, policy_file)],
            "policy_end_date": [found(end, policy_file)],
            "coverage_limit": [found(LIMIT, policy_file)],
            "deductible": [found(DEDUCTIBLE, policy_file)],
            "description": found(description, form_file),
        }
        if claimed is not None:
            facts["claimed_amount"].append(found(claimed, form_file))

        # A claim with no amount has no repair estimate either.
        if estimate is not None:
            documents.append(estimate_file)
            write_pdf(
                pdfs / estimate_file,
                [
                    (
                        "Repair estimate",
                        [
                            f"Claim number: {claim_id}",
                            f"Garage: {garage_id}",
                            f"Vehicle registration: {vehicle_reg}",
                            f"Estimated total: {inr(estimate)}",
                        ],
                    )
                ],
            )
            facts["vehicle_reg"].append(found(vehicle_reg, estimate_file))
            facts["garage_id"].append(found(garage_id, estimate_file))
            facts["claimed_amount"].append(found(estimate, estimate_file))

        claimants.append(
            {
                "id": claimant_id,
                "name": name,
                "phone": f"00000-{phones[i]}",
                "bank_account": f"TEST-ACCT-{accounts[i]}",
            }
        )
        policies.append(
            {
                "id": policy_id,
                "holder_id": claimant_id,
                "vehicle_reg": vehicle_reg,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "coverage_limit": LIMIT,
                "deductible": DEDUCTIBLE,
                "document": policy_file,
            }
        )
        claims.append(
            {
                "id": claim_id,
                "policy_id": policy_id,
                "claimant_id": claimant_id,
                "garage_id": garage_id,
                "incident_date": incident.isoformat(),
                "claimed_amount": claimed,
                "description": description,
                "documents": documents,
            }
        )

        clause = None
        if coverage is not None:
            clause = CoverageResult(
                status=coverage,
                citations=[{"file": policy_file, "page": clause_page}],
            ).model_dump(mode="json")
        payable = None
        if recommendation == "approve":
            payable = max(0, min(claimed, LIMIT) - DEDUCTIBLE)
        expected.append(
            {
                "claim_id": claim_id,
                "scenario": scenario,
                "recommendation": recommendation,
                "payable": payable,
                "coverage": clause,
                "facts": ClaimFacts.model_validate(facts).model_dump(mode="json"),
            }
        )

    write_json(out / "claimants.json", claimants)
    write_json(out / "policies.json", policies)
    write_json(out / "claims.json", claims)
    write_json(out / "expected.json", expected)


if __name__ == "__main__":
    generate()
    print(f"Wrote {len(SCENARIOS)} sample claims to {SAMPLES}")
