"""Connect to Neo4j with the settings in the environment."""

import os
from functools import lru_cache

from neo4j import Driver, GraphDatabase


def get_driver() -> Driver | None:
    """The shared driver, or None when the graph is not configured."""
    uri = os.getenv("NEO4J_URI", "").strip()
    password = os.getenv("NEO4J_PASSWORD", "").strip()
    return _driver(uri, password) if uri and password else None


@lru_cache(maxsize=1)
def _driver(uri: str, password: str) -> Driver:
    return GraphDatabase.driver(
        uri,
        auth=("neo4j", password),
        connection_timeout=5.0,
        notifications_min_severity="OFF",
    )
