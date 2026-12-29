"""The flag rules of SPEC.md section 5, applied to what the queries returned.

Plain code, so a flag can never be raised without a query result behind it.
"""

from datetime import date, timedelta

from app.schemas.models import Evidence, FlagType, FraudFlag, ToolName

YEAR = timedelta(days=365)
# This many claims within a year raise a flag.
REPEATS = 3


def flags_from(claim_id: str, results: dict[ToolName, list[dict]]) -> list[FraudFlag]:
    """The flags that the results support. A tool that was not asked supports none."""
    found: list[FraudFlag] = []

    def add(kind: FlagType, evidence: list[Evidence]) -> None:
        if evidence:
            found.append(FraudFlag(type=kind, evidence=evidence))

    add(
        FlagType.SHARED_CONTACT,
        [
            Evidence(
                tool=ToolName.SHARED_CONTACTS,
                summary=(
                    f"Claimant {row['claimant_id']} uses the same "
                    f"{'phone number' if row['kind'] == 'Phone' else 'bank account'} "
                    f"(ending {row['ending']})"
                ),
                claim_ids=row["claim_ids"],
            )
            for row in results.get(ToolName.SHARED_CONTACTS, [])
        ],
    )
    for kind, tool, subject in (
        (FlagType.REPEAT_VEHICLE, ToolName.VEHICLE_HISTORY, "The same vehicle"),
        (FlagType.CLAIMANT_FREQUENCY, ToolName.CLAIMANT_HISTORY, "The same claimant"),
    ):
        together = within_a_year(claim_id, results.get(tool, []))
        if len(together) >= REPEATS:
            add(
                kind,
                [
                    Evidence(
                        tool=tool,
                        summary=f"{subject} is on {len(together)} claims within 12 months",
                        claim_ids=together,
                    )
                ],
            )
    add(
        FlagType.GARAGE_CLUSTER,
        [
            Evidence(
                tool=ToolName.GARAGE_LINKS,
                summary=(
                    f"Claimant {row['claimant_id']} used the same garage ({row['garage']}) "
                    f"and shares a {_shared(row)} with this claimant"
                ),
                claim_ids=row["claim_ids"],
            )
            for row in results.get(ToolName.GARAGE_LINKS, [])
        ],
    )
    add(
        FlagType.COPIED_DESCRIPTION,
        [
            Evidence(
                tool=ToolName.SIMILAR_DESCRIPTIONS,
                summary=f"Claimant {row['claimant_id']} described the incident in nearly the same words",
                claim_ids=[row["claim_id"]],
            )
            for row in results.get(ToolName.SIMILAR_DESCRIPTIONS, [])
        ],
    )
    return found


def within_a_year(claim_id: str, history: list[dict]) -> list[str]:
    """The largest set of claims, this one included, that fall within one year."""
    dated = sorted(
        (date.fromisoformat(row["incident_date"]), row["claim_id"])
        for row in history
        if row["incident_date"]
    )
    best: list[str] = []
    for start, _ in dated:
        window = [other for day, other in dated if start <= day <= start + YEAR]
        if claim_id in window and len(window) > len(best):
            best = window
    return best


def _shared(row: dict) -> str:
    kinds = [("contact", row["shares_contact"]), ("vehicle", row["shares_vehicle"])]
    return " and a ".join(name for name, shared in kinds if shared)
