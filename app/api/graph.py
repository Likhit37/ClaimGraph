"""GET /claims/{id}/graph: what a claim is linked to."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from neo4j import Driver
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.auth import require_bearer_token
from app.db.models import Claim
from app.db.session import get_db
from app.graph import queries
from app.graph.client import get_driver
from app.graph.load import sync

router = APIRouter(dependencies=[Depends(require_bearer_token)])


class Node(BaseModel):
    id: str
    type: str
    label: str


class Edge(BaseModel):
    source: str
    type: str
    target: str


class GraphResponse(BaseModel):
    claim_id: str
    nodes: list[Node]
    edges: list[Edge]


@router.get("/claims/{claim_id}/graph", response_model=GraphResponse)
def get_claim_graph(
    claim_id: str,
    db: Annotated[Session, Depends(get_db)],
    driver: Annotated[Driver | None, Depends(get_driver)],
) -> GraphResponse:
    if driver is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The graph is not configured.")
    # PostgreSQL cannot hold a NUL character, so no claim has one.
    if "\x00" in claim_id or db.get(Claim, claim_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found.")
    try:
        sync(db, driver)
        found = queries.neighbourhood(driver, claim_id)
    except (DriverError, Neo4jError) as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The graph could not be reached."
        ) from error
    return GraphResponse(claim_id=claim_id, **found)
