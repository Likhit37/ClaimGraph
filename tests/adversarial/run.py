"""Run the attack tests against a test database.

    python tests/adversarial/run.py <qa.env> [pytest arguments]

<qa.env> holds QA_DATABASE_URL and API_BEARER_TOKEN for the test containers.
Each run makes its own new database, so a rerun starts clean.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def fresh_database(url: str) -> str:
    """A new empty database for this run. Nothing that already exists is touched."""
    server = make_url(url)
    if server.port in (None, 5432):
        raise SystemExit("Refusing: the test database must not be on port 5432.")
    name = f"qa_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
    engine = create_engine(server, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    engine.dispose()
    return server.set(database=name).render_as_string(hide_password=False)


def main() -> int:
    env = dict(os.environ, CLAIMGRAPH_ADVERSARIAL="1", PYTHONDONTWRITEBYTECODE="1")
    for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            name, value = line.split("=", 1)
            env[name] = value
    env["QA_DATABASE_URL"] = env["DATABASE_URL"] = fresh_database(env["QA_DATABASE_URL"])
    migrate = [sys.executable, "-m", "alembic", "upgrade", "head"]
    subprocess.run(migrate, cwd=ROOT, env=env, check=True)
    tests = sys.argv[2:] or [str(HERE)]
    command = [sys.executable, "-m", "pytest", *tests]
    return subprocess.run(command, cwd=ROOT, env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
