"""The fixed questions that can be asked of the graph. No one else writes Cypher.

Each takes the claim being assessed. The answers hold ids, dates and the last two
characters of a shared number: no phone or account numbers and no free text.
"""

import re
from difflib import SequenceMatcher

from neo4j import Driver, Query

TIMEOUT_SECONDS = 5.0
# Two descriptions this alike were very probably copied.
COPIED_AT = 0.9

GET_CLAIM = """
MATCH (p:Claimant)-[:FILED]->(c:Claim {id: $id})
OPTIONAL MATCH (c)-[:UNDER]->(policy:Policy)
OPTIONAL MATCH (c)-[:INVOLVES]->(v:Vehicle)
OPTIONAL MATCH (c)-[:REPAIRED_AT]->(g:Garage)
RETURN c.id AS claim_id, p.id AS claimant_id, policy.id AS policy_id,
       v.reg AS vehicle, g.id AS garage, c.date AS incident_date
"""

CLAIMANT_HISTORY = """
MATCH (p:Claimant)-[:FILED]->(:Claim {id: $id})
MATCH (p)-[:FILED]->(other:Claim)
RETURN other.id AS claim_id, other.date AS incident_date ORDER BY claim_id
"""

SHARED_CONTACTS = """
MATCH (p:Claimant)-[:FILED]->(:Claim {id: $id})
MATCH (p)-[:USES]->(x)<-[:USES]-(q:Claimant)
OPTIONAL MATCH (q)-[:FILED]->(theirs:Claim)
RETURN q.id AS claimant_id, labels(x)[0] AS kind, right(x.number, 2) AS ending,
       collect(theirs.id) AS claim_ids
ORDER BY claimant_id, kind
"""

VEHICLE_HISTORY = """
MATCH (:Claim {id: $id})-[:INVOLVES]->(v:Vehicle)
MATCH (other:Claim)-[:INVOLVES]->(v)
RETURN other.id AS claim_id, other.date AS incident_date ORDER BY claim_id
"""

# A busy garage alone is never listed: the other claimant must also share a
# phone, account or vehicle with this one.
GARAGE_LINKS = """
MATCH (p:Claimant)-[:FILED]->(:Claim {id: $id})-[:REPAIRED_AT]->(g:Garage)
MATCH (g)<-[:REPAIRED_AT]-(theirs:Claim)<-[:FILED]-(q:Claimant)
WHERE q <> p
WITH p, q, g, collect(DISTINCT theirs.id) AS claim_ids
WITH q, g, claim_ids,
     EXISTS { (p)-[:USES]->()<-[:USES]-(q) } AS shares_contact,
     EXISTS { (p)-[:FILED]->()-[:INVOLVES]->(:Vehicle)<-[:INVOLVES]-()<-[:FILED]-(q) }
       AS shares_vehicle
WHERE shares_contact OR shares_vehicle
RETURN g.id AS garage, q.id AS claimant_id, claim_ids, shares_contact, shares_vehicle
ORDER BY claimant_id
"""

DESCRIPTIONS = """
MATCH (p:Claimant)-[:FILED]->(mine:Claim {id: $id})
MATCH (q:Claimant)-[:FILED]->(theirs:Claim)
WHERE q <> p AND mine.description IS NOT NULL AND theirs.description IS NOT NULL
RETURN mine.description AS mine, theirs.description AS theirs,
       theirs.id AS claim_id, q.id AS claimant_id
ORDER BY claim_id
"""


NEIGHBOURHOOD = """
MATCH (me:Claimant)-[:FILED]->(c:Claim {id: $id})
CALL (me, c) {
  MATCH (c)-[r]-() RETURN r
  UNION
  MATCH (me)-[r:USES|FILED]->() RETURN r
  UNION
  MATCH (me)-[:USES]->()<-[r:USES]-() RETURN r
  UNION
  MATCH (c)-[:INVOLVES|REPAIRED_AT]->()<-[r]-() RETURN r
  UNION
  MATCH (c)-[:INVOLVES|REPAIRED_AT]->()<--(:Claim)<-[r:FILED]-() RETURN r
}
WITH DISTINCT r, startNode(r) AS a, endNode(r) AS b
RETURN elementId(a) AS source, labels(a)[0] AS source_type,
       coalesce(a.id, a.reg, right(a.number, 2)) AS source_name,
       type(r) AS type,
       elementId(b) AS target, labels(b)[0] AS target_type,
       coalesce(b.id, b.reg, right(b.number, 2)) AS target_name
ORDER BY source_type, source_name, type, target_type, target_name
"""


def _ask(driver: Driver, cypher: str, claim_id: str) -> list[dict]:
    with driver.session() as session:
        return session.run(Query(cypher, timeout=TIMEOUT_SECONDS), id=claim_id).data()


def get_claim(driver: Driver, claim_id: str) -> list[dict]:
    return _ask(driver, GET_CLAIM, claim_id)


def claimant_history(driver: Driver, claim_id: str) -> list[dict]:
    return _ask(driver, CLAIMANT_HISTORY, claim_id)


def shared_contacts(driver: Driver, claim_id: str) -> list[dict]:
    return _ask(driver, SHARED_CONTACTS, claim_id)


def vehicle_history(driver: Driver, claim_id: str) -> list[dict]:
    return _ask(driver, VEHICLE_HISTORY, claim_id)


def garage_links(driver: Driver, claim_id: str) -> list[dict]:
    return _ask(driver, GARAGE_LINKS, claim_id)


def similar_descriptions(driver: Driver, claim_id: str) -> list[dict]:
    found = []
    for row in _ask(driver, DESCRIPTIONS, claim_id):
        mine, theirs = _words(row["mine"]), _words(row["theirs"])
        # autojunk would ignore common words in a long story and miss a copy.
        likeness = SequenceMatcher(None, mine, theirs, autojunk=False).ratio()
        if likeness >= COPIED_AT:
            found.append(
                {
                    "claim_id": row["claim_id"],
                    "claimant_id": row["claimant_id"],
                    "likeness": round(likeness, 2),
                }
            )
    return found


def neighbourhood(driver: Driver, claim_id: str) -> dict[str, list[dict]]:
    """What is around one claim, for people to look at. Numbers are masked."""
    nodes: dict[str, dict] = {}
    edges = []
    for row in _ask(driver, NEIGHBOURHOOD, claim_id):
        ends = []
        for side in ("source", "target"):
            key, kind, name = row[side], row[f"{side}_type"], row[f"{side}_name"]
            if key not in nodes:
                secret = kind in ("Phone", "BankAccount")
                nodes[key] = {
                    # The database's own key stays inside; numbers get a counter.
                    "id": f"{kind}-{len(nodes) + 1}" if secret else f"{kind}:{name}",
                    "type": kind,
                    "label": f"ending {name}" if secret else name,
                }
            ends.append(nodes[key]["id"])
        edges.append({"source": ends[0], "type": row["type"], "target": ends[1]})
    return {"nodes": list(nodes.values()), "edges": edges}


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())
