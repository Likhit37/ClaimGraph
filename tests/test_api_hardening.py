"""Hardening tests for auth, input validation, limits, rollbacks, and real DB."""

import os
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api import main as api_main
from app.db.session import get_db

AUTH_HEADER = {"Authorization": "Bearer test-secret-token"}


def _minimal_pdf_bytes(text: str = "Rear bumper collision covered.") -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        (
            b"4 0 obj << /Type /Font /Subtype /Type1 "
            b"/BaseFont /Helvetica >> endobj\n"
        ),
        (
            f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
            + stream
            + b"\nendstream endobj\n"
        ),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        (
            f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("latin-1")
    )
    return bytes(out)


class _TrackingSession:
    def __init__(self, *, fail_on_commit: bool = False) -> None:
        self.added: list[Any] = []
        self.flushed = 0
        self.committed = 0
        self.rolled_back = 0
        self.fail_on_commit = fail_on_commit
        self._next_doc_id = 1

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        self.flushed += 1
        for obj in self.added:
            if hasattr(obj, "sha256") and getattr(obj, "id", None) is None:
                obj.id = self._next_doc_id
                self._next_doc_id += 1

    def commit(self) -> None:
        if self.fail_on_commit:
            raise IntegrityError("stmt", {}, Exception("duplicate key"))
        self.committed += 1

    def rollback(self) -> None:
        self.rolled_back += 1


@pytest.fixture
def tracked_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, _TrackingSession]]:
    monkeypatch.setenv("API_BEARER_TOKEN", "test-secret-token")
    session = _TrackingSession()

    def _override_db() -> Iterator[_TrackingSession]:
        yield session

    api_main.app.dependency_overrides[get_db] = _override_db
    try:
        yield TestClient(api_main.app), session
    finally:
        api_main.app.dependency_overrides.clear()


def test_401_on_every_protected_route(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, _ = tracked_client
    pdf = ("policy.pdf", _minimal_pdf_bytes(), "application/pdf")

    assert client.post("/claimants", json={"id": "C1", "name": "A"}).status_code == 401
    assert (
        client.post(
            "/policies",
            data={
                "id": "P1",
                "holder_id": "C1",
                "vehicle_reg": "TS09AB1234",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "coverage_limit": "50000",
                "deductible": "1000",
            },
            files={"file": pdf},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/claims",
            data={"id": "CL1", "policy_id": "P1", "claimant_id": "C1"},
            files=[("files", pdf)],
        ).status_code
        == 401
    )


def test_non_ascii_bearer_token_returns_401_not_500(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, _ = tracked_client
    res = client.post(
        "/claimants",
        headers=[(b"authorization", b"Bearer t\xf3ken")],
        json={"id": "C1", "name": "Ravi"},
    )
    assert res.status_code == 401

def test_400_on_bad_claimant_inputs(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, _ = tracked_client
    bad_payloads = [
        {"id": "   ", "name": "Ravi"},
        {"id": "C" * 101, "name": "Ravi"},
        {"id": "C1\x00bad", "name": "Ravi"},
        {"id": "C1", "name": "   "},
    ]
    for payload in bad_payloads:
        res = client.post("/claimants", headers=AUTH_HEADER, json=payload)
        assert res.status_code == 400


def test_400_on_impossible_policy_values(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, _ = tracked_client
    pdf = ("policy.pdf", _minimal_pdf_bytes(), "application/pdf")
    base = {
        "id": "P1",
        "holder_id": "C1",
        "vehicle_reg": "TS09AB1234",
        "start_date": "2026-06-01",
        "end_date": "2026-12-31",
        "coverage_limit": "50000",
        "deductible": "1000",
    }
    cases = [
        {**base, "end_date": "2026-01-01"},
        {**base, "coverage_limit": "-10"},
        {**base, "deductible": "-1"},
        {**base, "coverage_limit": "99999999999999"},
    ]
    for data in cases:
        res = client.post("/policies", headers=AUTH_HEADER, data=data, files={"file": pdf})
        assert res.status_code == 400


def test_413_and_rollback_on_oversized_pdf(
    tracked_client: tuple[TestClient, _TrackingSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session = tracked_client
    monkeypatch.setattr(api_main, "MAX_PDF_BYTES", 32)
    res = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data={
            "id": "P1",
            "holder_id": "C1",
            "vehicle_reg": "TS09AB1234",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            "coverage_limit": "50000",
            "deductible": "1000",
        },
        files={"file": ("big.pdf", b"x" * 64, "application/pdf")},
    )
    assert res.status_code == 413
    assert session.committed == 0
    assert session.rolled_back == 1


def test_409_and_rollback_on_integrity_error(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, session = tracked_client
    session.fail_on_commit = True
    res = client.post(
        "/claimants",
        headers=AUTH_HEADER,
        json={"id": "C-DUP", "name": "Ravi"},
    )
    assert res.status_code == 409
    assert session.rolled_back == 1


def test_filename_sanitized_to_basename_and_length_limited(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, session = tracked_client
    long_name = "..\\..\\secret\\" + ("a" * 200) + ".pdf"
    res = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data={
            "id": "P1",
            "holder_id": "C1",
            "vehicle_reg": "TS09AB1234",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            "coverage_limit": "50000",
            "deductible": "1000",
        },
        files={"file": (long_name, _minimal_pdf_bytes(), "application/pdf")},
    )
    assert res.status_code == 201
    stored_name = res.json()["document"]["filename"]
    assert "\\" not in stored_name
    assert "/" not in stored_name
    assert len(stored_name) <= api_main.MAX_FILENAME_LEN
    assert session.committed == 1


@pytest.mark.skipif(
    os.environ.get("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with Postgres running to run real-DB API test.",
)
def test_real_db_claimant_roundtrip_and_409(monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy import delete

    from app.db.models import Claimant
    from app.db.session import SessionLocal

    monkeypatch.setenv("API_BEARER_TOKEN", "real-db-test-token")
    client = TestClient(api_main.app)
    cid = "TEST-HARDENING-C1"
    headers = {"Authorization": "Bearer real-db-test-token"}
    try:
        r1 = client.post("/claimants", headers=headers, json={"id": cid, "name": "Test"})
        assert r1.status_code == 201
        r2 = client.post("/claimants", headers=headers, json={"id": cid, "name": "Test"})
        assert r2.status_code == 409
    finally:
        with SessionLocal() as db:
            db.execute(delete(Claimant).where(Claimant.id == cid))
            db.commit()
