"""The tools the agent may call. The model chooses a name; it never writes a query."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from neo4j import Driver
from pydantic import BaseModel, ConfigDict, Field

from app.graph import queries
from app.schemas.models import FlagType, ToolName


class ClaimArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str


class FinishArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flags: list[FlagType] = Field(default_factory=list)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    run: Callable[[str], Any] | None  # None only for finish
    # A claim is not cleared until every required tool has answered.
    required: bool = True


FINISH = Tool(
    "finish",
    "End the investigation and name the flags that the results support.",
    FinishArgs,
    None,
    required=False,
)

_GRAPH = (
    (ToolName.GET_CLAIM, "Who and what this claim is linked to.", queries.get_claim),
    (ToolName.CLAIMANT_HISTORY, "Every claim by the same claimant.", queries.claimant_history),
    (ToolName.SHARED_CONTACTS, "Other claimants with the same phone or bank account.",
     queries.shared_contacts),
    (ToolName.VEHICLE_HISTORY, "Every claim on the same vehicle.", queries.vehicle_history),
    (ToolName.GARAGE_LINKS, "Linked claimants who used the same garage.", queries.garage_links),
    (ToolName.SIMILAR_DESCRIPTIONS, "Near-identical descriptions by other claimants.",
     queries.similar_descriptions),
)


def graph_tools(driver: Driver) -> dict[str, Tool]:
    tools = {
        name.value: Tool(
            name.value,
            description,
            ClaimArgs,
            partial(query, driver),
            required=name is not ToolName.GET_CLAIM,
        )
        for name, description, query in _GRAPH
    }
    return {**tools, FINISH.name: FINISH}
