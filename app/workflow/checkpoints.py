"""Where a paused run is kept, so that it survives a restart.

LangGraph saves the state after each step in tables in the same PostgreSQL
database. A run that waits for a person is read back from there.
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from app.schemas import models

# Only these types may be rebuilt from a saved state.
SAVED_TYPES = [
    (models.__name__, kind.__name__)
    for kind in (
        models.ClaimFacts,
        models.CoverageResult,
        models.CoverageStatus,
        models.Decision,
        models.Recommendation,
        models.FraudReport,
        models.FlagType,
        models.ToolName,
        models.ReviewOutcome,
    )
]

# Making the tables waits for every open transaction. Give up rather than hang.
SETUP_LOCK_TIMEOUT = "30s"
# Two first runs at once would wait on each other.
_setup_lock = threading.Lock()


def serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=SAVED_TYPES)


@contextmanager
def postgres_checkpointer(database_url: str) -> Iterator[PostgresSaver]:
    """A saver with its own connection. It makes its tables the first time."""
    url = make_url(database_url).set(drivername="postgresql")
    with psycopg.connect(
        url.render_as_string(hide_password=False),
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
    ) as connection:
        saver = PostgresSaver(connection, serde=serializer())
        connection.execute("SELECT set_config('lock_timeout', %s, false)", (SETUP_LOCK_TIMEOUT,))
        with _setup_lock:
            saver.setup()
        connection.execute("RESET lock_timeout")
        yield saver
