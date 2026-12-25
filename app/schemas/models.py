"""Data models shared by every step. Change them only when both owners agree."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Generic, Literal, Self, TypeVar

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, model_validator


class SchemaModel(BaseModel):
    """Base for all models: unknown fields are refused and stray spaces trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Text = Annotated[str, Field(min_length=1)]

# Matches numeric(12,2) in the database. Written to JSON as a number, as in SPEC.md.
Money = Annotated[
    Decimal,
    Field(ge=0, max_digits=12, decimal_places=2),
    PlainSerializer(float, return_type=float, when_used="json"),
]


class Recommendation(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    REVIEW = "review"


class CoverageStatus(StrEnum):
    COVERED = "covered"
    EXCLUDED = "excluded"
    UNCLEAR = "unclear"


class FlagType(StrEnum):
    SHARED_CONTACT = "shared_contact"
    REPEAT_VEHICLE = "repeat_vehicle"
    CLAIMANT_FREQUENCY = "claimant_frequency"
    GARAGE_CLUSTER = "garage_cluster"
    COPIED_DESCRIPTION = "copied_description"


class ToolName(StrEnum):
    """Investigation tools that can supply evidence."""

    GET_CLAIM = "get_claim"
    CLAIMANT_HISTORY = "claimant_history"
    SHARED_CONTACTS = "shared_contacts"
    VEHICLE_HISTORY = "vehicle_history"
    GARAGE_LINKS = "garage_links"
    SIMILAR_DESCRIPTIONS = "similar_descriptions"


class Citation(SchemaModel):
    """Where something was read."""

    file: Text
    page: int = Field(ge=1)


T = TypeVar("T")


class Sourced(SchemaModel, Generic[T]):
    """A value together with the page it came from."""

    value: T
    source: Citation


class ClaimFacts(SchemaModel):
    """What the documents say. Each fact lists every place it was found.

    An empty list means the fact is missing. Two or more different values
    mean the documents disagree.
    """

    policy_id: list[Sourced[Text]] = Field(default_factory=list)
    claimant_name: list[Sourced[Text]] = Field(default_factory=list)
    vehicle_reg: list[Sourced[Text]] = Field(default_factory=list)
    garage_id: list[Sourced[Text]] = Field(default_factory=list)
    incident_date: list[Sourced[date]] = Field(default_factory=list)
    claimed_amount: list[Sourced[Money]] = Field(default_factory=list)
    policy_start_date: list[Sourced[date]] = Field(default_factory=list)
    policy_end_date: list[Sourced[date]] = Field(default_factory=list)
    coverage_limit: list[Sourced[Money]] = Field(default_factory=list)
    deductible: list[Sourced[Money]] = Field(default_factory=list)
    # Free text: two wordings are not a conflict, so only one is kept.
    description: Sourced[Text] | None = None


class CoverageResult(SchemaModel):
    """Whether the policy covers the damage, and the clauses that say so."""

    status: CoverageStatus
    citations: list[Citation] = Field(default_factory=list)

    @model_validator(mode="after")
    def a_firm_answer_needs_a_citation(self) -> Self:
        if self.status is not CoverageStatus.UNCLEAR and not self.citations:
            raise ValueError("covered and excluded need at least one citation")
        return self


class Evidence(SchemaModel):
    """One tool result that supports a flag."""

    tool: ToolName
    summary: Text  # never put raw phone or account numbers here
    claim_ids: list[Text] = Field(default_factory=list)


class FraudFlag(SchemaModel):
    """A reason to look closer. It is not an accusation."""

    type: FlagType
    evidence: list[Evidence] = Field(min_length=1)


class FraudReport(SchemaModel):
    """Result of the investigation. No flags means nothing was found."""

    flags: list[FraudFlag] = Field(default_factory=list)


class Decision(SchemaModel):
    """The recommendation. It never pays or closes a claim."""

    recommendation: Recommendation
    payable: Money | None = None  # None when it cannot be worked out
    coverage: CoverageStatus | None = None
    flags: list[FlagType] = Field(default_factory=list)
    reasons: list[Text] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)


class ReviewOutcome(SchemaModel):
    """What the human reviewer decided."""

    outcome: Literal["approve", "reject"]
    reviewer: Text
    note: str | None = None
