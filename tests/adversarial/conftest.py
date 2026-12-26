"""Attack tests. They fail on purpose where the project has a defect.

They are skipped unless switched on, so the normal `pytest` run and CI stay green.
Run them with `tests/adversarial/run.py` (see docs/testing/README.md).

They refuse to run against anything but a test database on its own port.
"""

import io
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENABLED = os.getenv("CLAIMGRAPH_ADVERSARIAL") == "1"

if not ENABLED:
    collect_ignore_glob = ["test_*.py"]
else:
    from sqlalchemy.engine import make_url

    QA_URL = os.environ.get("QA_DATABASE_URL", "")
    if not QA_URL or make_url(QA_URL).port in (None, 5432):
        raise pytest.UsageError(
            "Set QA_DATABASE_URL to a test database that is not on port 5432."
        )
    os.environ["DATABASE_URL"] = QA_URL
    os.environ.setdefault("API_BEARER_TOKEN", "qa-token")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server:
    """A real uvicorn process, so hangs, crashes and logs can be observed."""

    def __init__(self, log_path: Path, env: dict[str, str]) -> None:
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.log_path = log_path
        self._log = log_path.open("wb")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.api.main:app", "--port", str(self.port)],
            cwd=ROOT,
            env=env,
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        self._wait()

    def _wait(self) -> None:
        import httpx

        for _ in range(100):
            if self.process.poll() is not None:
                break
            try:
                httpx.get(f"{self.url}/health", timeout=1)
                return
            except httpx.HTTPError:
                time.sleep(0.1)
        output = self.log()
        self.stop()
        raise RuntimeError("The test server did not start: " + output)

    def log(self) -> str:
        self._log.flush()
        return self.log_path.read_text(encoding="utf-8", errors="replace")

    def stop(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self._log.close()


@pytest.fixture(scope="session")
def token() -> str:
    return os.environ["API_BEARER_TOKEN"]


@pytest.fixture
def start_server(tmp_path):
    """Start a server with extra or changed environment settings."""
    servers: list[Server] = []

    def start(**env_changes: str) -> Server:
        env = {**os.environ, **env_changes}
        server = Server(tmp_path / f"server{len(servers)}.log", env)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.stop()


@pytest.fixture
def server(start_server) -> Server:
    return start_server()


@pytest.fixture(scope="session")
def shared_server(tmp_path_factory):
    """One server for the ordinary request tests, so they run quickly."""
    server = Server(tmp_path_factory.mktemp("shared") / "server.log", dict(os.environ))
    yield server
    server.stop()


@pytest.fixture
def api(shared_server, token):
    """An authorised client talking to a real server and the test database."""
    import httpx

    with httpx.Client(
        base_url=shared_server.url, headers={"Authorization": f"Bearer {token}"}, timeout=30
    ) as client:
        yield client


@pytest.fixture
def db():
    """Direct access to the test database, to check what was really stored."""
    from sqlalchemy import create_engine, text

    engine = create_engine(os.environ["DATABASE_URL"])

    def query(sql: str, **params):
        with engine.connect() as connection:
            return connection.execute(text(sql), params).fetchall()

    yield query
    engine.dispose()


def make_pdf(*pages: str, encrypt: str | None = None) -> bytes:
    """A small PDF with one line of text per page. An empty string is a blank page."""
    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    canvas = Canvas(buffer, encrypt=encrypt)
    for text in pages or ("Motor policy schedule.",):
        if text:
            canvas.drawString(50, 750, text)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def new_claimant(api, **changes) -> dict:
    body = {"id": uid("CUST"), "name": "Asha Testwala", **changes}
    response = api.post("/claimants", json=body)
    assert response.status_code == 201, response.text
    return body


def policy_form(holder_id: str, **changes) -> dict:
    return {
        "id": uid("POL"),
        "holder_id": holder_id,
        "vehicle_reg": "XX00 AB 1234",
        "start_date": "2026-01-01",
        "end_date": "2026-12-31",
        "coverage_limit": "500000",
        "deductible": "5000",
        **changes,
    }


def pdf_file(content: bytes | None = None, name: str = "policy.pdf") -> dict:
    return {"file": (name, make_pdf() if content is None else content, "application/pdf")}


def new_policy(api, holder_id: str | None = None, **changes) -> dict:
    holder_id = holder_id or new_claimant(api)["id"]
    form = policy_form(holder_id, **changes)
    response = api.post("/policies", data=form, files=pdf_file())
    assert response.status_code == 201, response.text
    return form


def claim_form(policy: dict, **changes) -> dict:
    return {
        "id": uid("CLM"),
        "policy_id": policy["id"],
        "claimant_id": policy["holder_id"],
        "incident_date": "2026-06-15",
        "claimed_amount": "42000",
        **changes,
    }


def claim_files(*contents: bytes) -> list:
    contents = contents or (make_pdf("Claim form."),)
    return [
        ("files", (f"doc{number}.pdf", content, "application/pdf"))
        for number, content in enumerate(contents)
    ]
