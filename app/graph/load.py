"""Copy the claims and their links from PostgreSQL into Neo4j.

PostgreSQL is the source of truth, so the graph is replaced with a fresh copy
in one transaction. Running it twice gives the same graph. It runs before each
investigation, which means a link can never be missed because a copy was.
"""

import re
import threading

from neo4j import Driver, ManagedTransaction
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Claim, Claimant, Policy

SEPARATORS = re.compile(r"[\s\-‐-―]+")

PEOPLE = """
UNWIND $rows AS row
CREATE (p:Claimant {id: row.id})
FOREACH (number IN CASE WHEN row.phone IS NULL THEN [] ELSE [row.phone] END |
  MERGE (x:Phone {number: number}) MERGE (p)-[:USES]->(x))
FOREACH (number IN CASE WHEN row.account IS NULL THEN [] ELSE [row.account] END |
  MERGE (x:BankAccount {number: number}) MERGE (p)-[:USES]->(x))
"""

CLAIMS = """
UNWIND $rows AS row
MATCH (p:Claimant {id: row.claimant})
CREATE (c:Claim {id: row.id, date: row.date, description: row.description})
MERGE (p)-[:FILED]->(c)
MERGE (policy:Policy {id: row.policy})
MERGE (c)-[:UNDER]->(policy)
FOREACH (reg IN CASE WHEN row.vehicle IS NULL THEN [] ELSE [row.vehicle] END |
  MERGE (v:Vehicle {reg: reg}) MERGE (c)-[:INVOLVES]->(v))
FOREACH (garage IN CASE WHEN row.garage IS NULL THEN [] ELSE [row.garage] END |
  MERGE (g:Garage {id: garage}) MERGE (c)-[:REPAIRED_AT]->(g))
"""


# Two copies replacing the graph at once could both add the same claims.
_lock = threading.Lock()


def normalised(value: str | None) -> str | None:
    """The same number however it is spaced or capitalised. Blank means none."""
    cleaned = SEPARATORS.sub("", value or "").upper()
    return cleaned or None


def rows(db: Session) -> tuple[list[dict], list[dict]]:
    people = [
        {
            "id": c.id,
            "phone": normalised(c.phone),
            "account": normalised(c.bank_account),
        }
        for c in db.scalars(select(Claimant))
    ]
    claims = [
        {
            "id": claim.id,
            "claimant": claim.claimant_id,
            "policy": claim.policy_id,
            "vehicle": normalised(vehicle),
            "garage": normalised(claim.garage_id),
            "date": claim.incident_date.isoformat() if claim.incident_date else None,
            "description": claim.description,
        }
        for claim, vehicle in db.execute(
            select(Claim, Policy.vehicle_reg).join(Policy, Policy.id == Claim.policy_id)
        )
    ]
    return people, claims


def replace(driver: Driver, people: list[dict], claims: list[dict]) -> None:
    def write(tx: ManagedTransaction) -> None:
        tx.run("MATCH (n) DETACH DELETE n")
        tx.run(PEOPLE, rows=people)
        tx.run(CLAIMS, rows=claims)

    with driver.session() as session:
        session.execute_write(write)


def sync(db: Session, driver: Driver) -> None:
    with _lock:
        replace(driver, *rows(db))
