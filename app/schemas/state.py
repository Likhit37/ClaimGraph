"""The case folder that the workflow passes from step to step."""

from typing import TypedDict

from app.schemas.models import (
    ClaimFacts,
    CoverageResult,
    Decision,
    FraudReport,
    ReviewOutcome,
)


class ClaimState(TypedDict):
    run_id: str
    claim_id: str
    extracted: ClaimFacts | None
    problems: list[str]
    coverage: CoverageResult | None
    fraud: FraudReport | None
    decision: Decision | None
    review: ReviewOutcome | None
