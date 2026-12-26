"""Hardening tests for auth, input validation, limits, rollbacks, and real DB."""

import os
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api import main as api_main
from app.db.models import Claim, Claimant, Policy
from app.db.session import get_db

AUTH_HEADER = {"Authorization": "Bearer test-secret-token"}


def _minimal_pdf_bytes(text: str = "Rear bumper collision covered.") -> bytes:
    return _multi_page_pdf_bytes([text])


def _multi_page_pdf_bytes(pages: list[str]) -> bytes:
    # Object 1: Catalog, Object 2: Pages, Object 3: Font,
    # then (Page, Contents) pairs starting at object 4.
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        f"2 0 obj << /Type /Pages /Kids [{kids}] /Count {len(pages)} >> endobj\n".encode(
            "latin-1"
        ),
        b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    for i, text in enumerate(pages):
        page_num = 4 + 2 * i
        content_num = page_num + 1
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
        objs.append(
            (
                f"{page_num} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_num} 0 R >> endobj\n"
            ).encode("latin-1")
        )
        objs.append(
            f"{content_num} 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
            + stream
            + b"\nendstream endobj\n"
        )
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


def _policy_form(**overrides: str) -> dict[str, str]:
    base = {
        "id": "P1",
        "holder_id": "C1",
        "vehicle_reg": "TS09AB1234",
        "start_date": "2026-06-01",
        "end_date": "2026-12-31",
        "coverage_limit": "50000",
        "deductible": "1000",
    }
    return {**base, **overrides}


def _claim_form(**overrides: str) -> dict[str, str]:
    base = {
        "id": "CL1",
        "policy_id": "P-EXISTING",
        "claimant_id": "C1",
        "incident_date": "2026-07-01",
        "claimed_amount": "12000",
        "description": "Minor bumper dent.",
    }
    return {**base, **overrides}


class _TrackingSession:
    def __init__(self, *, fail_on_commit: bool = False) -> None:
        self.added: list[Any] = []
        self.flushed = 0
        self.committed = 0
        self.rolled_back = 0
        self.fail_on_commit = fail_on_commit
        self._next_doc_id = 1
        self.existing_claimants = {"C1"}
        self.existing_policies = {"P-EXISTING"}
        self.existing_claims: set[str] = set()

    def get(self, model: Any, pk: str) -> Any | None:
        if model is Claimant and pk in self.existing_claimants:
            return object()
        if model is Policy and pk in self.existing_policies:
            return object()
        if model is Claim and pk in self.existing_claims:
            return object()
        return None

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

    responses = [
        client.post("/claimants", json={"id": "C1", "name": "A"}),
        client.post(
            "/claimants",
            headers={"Authorization": "Basic dXNlcjpwYXNz"},
            json={"id": "C1", "name": "A"},
        ),
        client.post(
            "/policies",
            data=_policy_form(),
            files={"file": pdf},
        ),
        client.post(
            "/claims",
            data={"id": "CL1", "policy_id": "P-EXISTING", "claimant_id": "C1"},
            files=[("files", pdf)],
        ),
    ]
    for res in responses:
        assert res.status_code == 401
        assert res.headers.get("www-authenticate") == "Bearer"


def test_non_ascii_and_wrong_bearer_token_return_401_with_header(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, _ = tracked_client
    res_non_ascii = client.post(
        "/claimants",
        headers=[(b"authorization", b"Bearer t\xf3ken")],
        json={"id": "C1", "name": "Ravi"},
    )
    assert res_non_ascii.status_code == 401
    assert res_non_ascii.headers.get("www-authenticate") == "Bearer"

    res_wrong = client.post(
        "/claimants",
        headers={"Authorization": "Bearer wrong-token"},
        json={"id": "C1", "name": "Ravi"},
    )
    assert res_wrong.status_code == 401
    assert res_wrong.headers.get("www-authenticate") == "Bearer"


def test_400_on_bad_claimant_inputs(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, session = tracked_client
    bad_payloads = [
        {"id": "   ", "name": "Ravi"},
        {"id": "C" * 101, "name": "Ravi"},
        {"id": "C1\x00bad", "name": "Ravi"},
        {"id": "   \x00   ", "name": "Ravi"},
        {"id": "C1", "name": "   "},
        {"id": "C1", "name": "Ravi", "phone": "00000\x00111"},
        {"id": "C1", "name": "Ravi", "bank_account": "ACCT\x001"},
    ]
    for payload in bad_payloads:
        res = client.post("/claimants", headers=AUTH_HEADER, json=payload)
        assert res.status_code == 400
    assert session.committed == 0


@pytest.mark.parametrize(
    "raw_json",
    [
        b'{"id": "C1\\ud800", "name": "Ravi"}',
        b'{"id": "C1", "name": "\\ud800"}',
        b'{"id": "C1", "name": "   \\ud800   "}',
        b'{"id": "C1", "name": "Ravi", "phone": "\\ud800"}',
        b'{"id": "C1", "name": "Ravi", "bank_account": "\\udc00"}',
    ],
    ids=["id", "name", "padded-name", "phone", "bank-account"],
)
def test_claimant_lone_surrogates_return_400(
    tracked_client: tuple[TestClient, _TrackingSession],
    raw_json: bytes,
) -> None:
    client, session = tracked_client
    res = client.post(
        "/claimants",
        headers={**AUTH_HEADER, "Content-Type": "application/json"},
        content=raw_json,
    )
    assert res.status_code == 400
    assert session.committed == 0


def test_claimant_valid_unicode_and_surrogate_pair_emoji_accepted(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, session = tracked_client
    raw_json = b'{"id": "C-UNI", "name": "Asha \\u0936 \\ud83d\\ude97"}'
    res = client.post(
        "/claimants",
        headers={**AUTH_HEADER, "Content-Type": "application/json"},
        content=raw_json,
    )
    assert res.status_code == 201
    assert res.json()["name"] == "Asha \u0936 \U0001f697"
    assert session.committed == 1


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({"end_date": "2026-01-01"}, 400),
        ({"coverage_limit": "-10"}, 400),
        ({"deductible": "-1"}, 400),
        ({"coverage_limit": "99999999999999"}, 400),
        ({"coverage_limit": "NaN"}, 422),
        ({"deductible": "Infinity"}, 422),
        ({"coverage_limit": "100.005"}, 400),
        ({"coverage_limit": "100.000"}, 400),
        ({"coverage_limit": "1e-3"}, 400),
        ({"coverage_limit": "1e-20000"}, 400),
        ({"coverage_limit": "0e-20000"}, 400),
        ({"coverage_limit": "100.0000000000000000000000000000001"}, 400),
        ({"deductible": "10.005"}, 400),
        ({"deductible": "1e-20000"}, 400),
    ],
)
def test_400_on_impossible_policy_values(
    tracked_client: tuple[TestClient, _TrackingSession],
    overrides: dict[str, str],
    expected_status: int,
) -> None:
    client, session = tracked_client
    pdf = ("policy.pdf", _minimal_pdf_bytes(), "application/pdf")
    res = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data=_policy_form(**overrides),
        files={"file": pdf},
    )
    assert res.status_code == expected_status, f"{overrides} -> {res.status_code}: {res.text}"
    assert session.committed == 0


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("0", "0.00"),
        ("-0", "0.00"),
        ("0.00", "0.00"),
        ("0e+20000", "0.00"),
        ("100", "100"),
        ("100.5", "100.5"),
        ("100.00", "100.00"),
        ("9999999999.99", "9999999999.99"),
    ],
)
def test_valid_policy_amounts_accepted(
    tracked_client: tuple[TestClient, _TrackingSession],
    amount: str,
    expected: str,
) -> None:
    client, session = tracked_client
    pdf = ("policy.pdf", _minimal_pdf_bytes(), "application/pdf")
    res = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data=_policy_form(coverage_limit=amount, deductible="0"),
        files={"file": pdf},
    )
    assert res.status_code == 201, res.text
    assert res.json()["coverage_limit"] == expected
    assert session.committed == 1


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({"id": "   "}, 400),
        ({"id": "C" * 101}, 400),
        ({"id": "CL1\x00bad"}, 400),
        ({"policy_id": "   "}, 400),
        ({"policy_id": "P1\x00bad"}, 400),
        ({"claimant_id": "   "}, 400),
        ({"claimant_id": "C1\x00bad"}, 400),
        ({"garage_id": "G" * 101}, 400),
        ({"garage_id": "GAR\x001"}, 400),
        ({"description": "d" * 5001}, 400),
        ({"description": "desc\x00bad"}, 400),
        ({"claimed_amount": "-42000"}, 400),
        ({"claimed_amount": "10000000000"}, 400),
        ({"claimed_amount": "NaN"}, 422),
        ({"claimed_amount": "Infinity"}, 422),
        ({"claimed_amount": "42000.009"}, 400),
        ({"claimed_amount": "42000.000"}, 400),
        ({"claimed_amount": "1e-3"}, 400),
        ({"claimed_amount": "1e-20000"}, 400),
        ({"claimed_amount": "0e-20000"}, 400),
    ],
)
def test_400_on_bad_claim_inputs(
    tracked_client: tuple[TestClient, _TrackingSession],
    overrides: dict[str, str],
    expected_status: int,
) -> None:
    client, session = tracked_client
    pdf = ("claim.pdf", _minimal_pdf_bytes(), "application/pdf")
    res = client.post(
        "/claims",
        headers=AUTH_HEADER,
        data=_claim_form(**overrides),
        files=[("files", pdf)],
    )
    assert res.status_code == expected_status, f"{overrides} -> {res.status_code}: {res.text}"
    assert session.committed == 0


def test_413_and_no_db_write_on_oversized_pdf(
    tracked_client: tuple[TestClient, _TrackingSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session = tracked_client
    monkeypatch.setattr(api_main, "MAX_PDF_BYTES", 32)
    res = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data=_policy_form(start_date="2026-01-01"),
        files={"file": ("big.pdf", b"x" * 64, "application/pdf")},
    )
    assert res.status_code == 413
    assert session.added == []
    assert session.flushed == 0
    assert session.committed == 0


def test_policy_skips_db_on_bad_pdf_and_rolls_back_on_integrity_error(
    tracked_client: tuple[TestClient, _TrackingSession],
) -> None:
    client, session = tracked_client
    bad_res = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data=_policy_form(),
        files={"file": ("bad.pdf", b"not a pdf", "application/pdf")},
    )
    assert bad_res.status_code == 400
    assert session.added == []
    assert session.flushed == 0
    assert session.committed == 0

    session.fail_on_commit = True
    dup_res = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data=_policy_form(),
        files={"file": ("policy.pdf", _minimal_pdf_bytes(), "application/pdf")},
    )
    assert dup_res.status_code == 409
    assert session.committed == 0
    # One rollback releases the pre-embedding read transaction; the second rolls back the IntegrityError.
    assert session.rolled_back == 2


def test_claim_skips_db_on_bad_or_oversized_pdf_and_rolls_back_on_integrity_error(
    tracked_client: tuple[TestClient, _TrackingSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session = tracked_client
    good_pdf = ("first.pdf", _minimal_pdf_bytes(), "application/pdf")
    bad_pdf = ("second.pdf", b"not a pdf", "application/pdf")
    res_bad = client.post(
        "/claims",
        headers=AUTH_HEADER,
        data=_claim_form(),
        files=[("files", good_pdf), ("files", bad_pdf)],
    )
    assert res_bad.status_code == 400
    assert session.added == []
    assert session.flushed == 0
    assert session.committed == 0

    session.fail_on_commit = True
    res_dup = client.post(
        "/claims",
        headers=AUTH_HEADER,
        data=_claim_form(),
        files=[("files", good_pdf)],
    )
    assert res_dup.status_code == 409
    assert session.committed == 0
    # One rollback releases the pre-embedding read transaction; the second rolls back the IntegrityError.
    assert session.rolled_back == 2

    session.fail_on_commit = False
    monkeypatch.setattr(api_main, "MAX_PDF_BYTES", 32)
    prior_added = len(session.added)
    prior_flushed = session.flushed
    res_big = client.post(
        "/claims",
        headers=AUTH_HEADER,
        data=_claim_form(),
        files=[("files", ("big.pdf", b"x" * 64, "application/pdf"))],
    )
    assert res_big.status_code == 413
    assert len(session.added) == prior_added
    assert session.flushed == prior_flushed
    assert session.committed == 0


def test_pdf_page_limit_enforced_and_skips_db(
    tracked_client: tuple[TestClient, _TrackingSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session = tracked_client
    assert api_main.MAX_PDF_PAGES == 100
    monkeypatch.setattr(api_main, "MAX_PDF_PAGES", 2)

    ok_pdf = ("two_pages.pdf", _multi_page_pdf_bytes(["Page 1", "Page 2"]), "application/pdf")
    res_ok = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data=_policy_form(),
        files={"file": ok_pdf},
    )
    assert res_ok.status_code == 201
    assert session.committed == 1
    # Releases the pre-embedding read transaction before writing.
    assert session.rolled_back == 1

    prior_added = len(session.added)
    prior_flushed = session.flushed
    too_many = (
        "three_pages.pdf",
        _multi_page_pdf_bytes(["Page 1", "Page 2", "Page 3"]),
        "application/pdf",
    )
    res_bad = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data=_policy_form(),
        files={"file": too_many},
    )
    assert res_bad.status_code == 400
    assert len(session.added) == prior_added
    assert session.flushed == prior_flushed
    assert session.committed == 1


def test_pdf_char_limit_enforced_and_skips_db(
    tracked_client: tuple[TestClient, _TrackingSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session = tracked_client
    assert api_main.MAX_PDF_CHARS == 500_000
    monkeypatch.setattr(api_main, "MAX_PDF_CHARS", 20)

    ok_pdf = ("exact.pdf", _minimal_pdf_bytes("a" * 20), "application/pdf")
    res_ok = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data=_policy_form(),
        files={"file": ok_pdf},
    )
    assert res_ok.status_code == 201
    assert session.committed == 1
    # Releases the pre-embedding read transaction before writing.
    assert session.rolled_back == 1

    prior_added = len(session.added)
    prior_flushed = session.flushed
    over_pdf = ("over.pdf", _minimal_pdf_bytes("a" * 21), "application/pdf")
    res_bad = client.post(
        "/policies",
        headers=AUTH_HEADER,
        data=_policy_form(),
        files={"file": over_pdf},
    )
    assert res_bad.status_code == 400
    assert len(session.added) == prior_added
    assert session.flushed == prior_flushed
    assert session.committed == 1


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
