import logging
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import main as api_main
from app.api.auth import require_bearer_token
from app.db.models import Chunk, Claim, Claimant, Document, Policy
from app.db.session import get_db
from app.retrieval.embeddings import GeminiEmbedder


class FakeSession:
    def __init__(
        self,
        *,
        existing_claimants: set[str] | None = None,
        existing_policies: set[str] | None = None,
        existing_claims: set[str] | None = None,
    ) -> None:
        self.events: list[str] = []
        self.added: list[object] = []
        self.flushed = 0
        self.committed = False
        self.rolled_back = False
        self._next_doc_id = 1
        self.existing_claimants = (
            {"CLMT-1"} if existing_claimants is None else existing_claimants
        )
        self.existing_policies = (
            {"POL-EXISTING"} if existing_policies is None else existing_policies
        )
        self.existing_claims = set() if existing_claims is None else existing_claims

    def get(self, model: object, pk: str) -> object | None:
        self.events.append("get")
        if model is Claimant and pk in self.existing_claimants:
            return object()
        if model is Policy and pk in self.existing_policies:
            return object()
        if model is Claim and pk in self.existing_claims:
            return object()
        return None

    def add(self, obj: object) -> None:
        self.events.append("add")
        self.added.append(obj)

    def flush(self) -> None:
        self.events.append("flush")
        self.flushed += 1
        for obj in self.added:
            if isinstance(obj, Document) and obj.id is None:
                obj.id = self._next_doc_id
                self._next_doc_id += 1

    def commit(self) -> None:
        self.events.append("commit")
        self.committed = True

    def rollback(self) -> None:
        self.events.append("rollback")
        self.rolled_back = True


class FakeEmbedder:
    dimension = 768

    def __init__(self, events: list[str] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.events = events

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if self.events is not None:
            self.events.append("embed")
        self.calls.append(texts)
        return [[float(idx + 1)] * self.dimension for idx in range(len(texts))]

    def embed_query(self, text: str) -> list[float]:
        return [0.0] * self.dimension


class FailingEmbedder:
    dimension = 768

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        request = httpx.Request(
            "POST",
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-2:batchEmbedContents",
        )
        response = httpx.Response(status_code=500, request=request)
        raise httpx.HTTPStatusError(
            "Failed calling https://generativelanguage.googleapis.com/ with key=FAKE-LEAK-KEY-123",
            request=request,
            response=response,
        )

    def embed_query(self, text: str) -> list[float]:
        return [0.0] * self.dimension


def _stub_pdf_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fake_parse_with_timeout(
        _bytes: bytes,
        filename: str,
        **_kwargs: object,
    ) -> tuple[int, SimpleNamespace]:
        fake_parsed = SimpleNamespace(
            filename=filename,
            sha256="a" * 64,
            pages=[
                SimpleNamespace(page=1, text="Page one"),
                SimpleNamespace(page=2, text="Page two"),
            ],
            chunks=[
                SimpleNamespace(page=1, content="Chunk\x00one"),
                SimpleNamespace(page=2, content="Chunk two"),
            ],
        )
        return 2, fake_parsed

    monkeypatch.setattr(
        api_main, "parse_pdf_bytes_with_timeout", _fake_parse_with_timeout
    )


def _setup_client(
    db: FakeSession, embedder: object | None
) -> TestClient:
    api_main.app.dependency_overrides[require_bearer_token] = lambda: "test-token"
    api_main.app.dependency_overrides[get_db] = lambda: db
    api_main.app.dependency_overrides[api_main.get_embedder] = lambda: embedder
    return TestClient(api_main.app)


def test_policy_upload_embeds_sanitized_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_pdf_parsing(monkeypatch)
    db = FakeSession()
    embedder = FakeEmbedder()
    try:
        client = _setup_client(db, embedder)
        resp = client.post(
            "/policies",
            data={
                "id": "POL-1",
                "holder_id": "CLMT-1",
                "vehicle_reg": "TS09AB1234",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "coverage_limit": "50000.00",
                "deductible": "500.00",
            },
            files={"file": ("policy.pdf", b"%PDF-1.4 dummy", "application/pdf")},
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert resp.status_code == 201
    assert db.committed is True
    assert embedder.calls == [["Chunk one", "Chunk two"]]
    chunks = [obj for obj in db.added if isinstance(obj, Chunk)]
    assert len(chunks) == 2
    assert chunks[0].content == "Chunk one"
    assert chunks[0].embedding == [1.0] * 768
    assert chunks[1].embedding == [2.0] * 768


def test_claim_upload_embeds_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_pdf_parsing(monkeypatch)
    db = FakeSession()
    embedder = FakeEmbedder()
    try:
        client = _setup_client(db, embedder)
        resp = client.post(
            "/claims",
            data={
                "id": "CLM-1",
                "policy_id": "POL-EXISTING",
                "claimant_id": "CLMT-1",
            },
            files=[
                ("files", ("claim.pdf", b"%PDF-1.4 dummy", "application/pdf")),
            ],
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert resp.status_code == 201
    assert db.committed is True
    chunks = [obj for obj in db.added if isinstance(obj, Chunk)]
    assert len(chunks) == 2
    assert all(c.embedding is not None and len(c.embedding) == 768 for c in chunks)


def test_embed_failure_returns_fixed_502_without_leaking_key_or_url(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _stub_pdf_parsing(monkeypatch)
    db = FakeSession()
    caplog.set_level(logging.ERROR, logger="app.api.main")
    try:
        client = _setup_client(db, FailingEmbedder())
        resp = client.post(
            "/policies",
            data={
                "id": "POL-ERR",
                "holder_id": "CLMT-1",
                "vehicle_reg": "TS09AB1234",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "coverage_limit": "50000.00",
                "deductible": "500.00",
            },
            files={"file": ("policy.pdf", b"%PDF-1.4 dummy", "application/pdf")},
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert detail == "Could not embed PDF 'policy.pdf': embedding service failed."
    assert "FAKE-LEAK-KEY-123" not in resp.text
    assert "googleapis.com" not in resp.text
    assert "FAKE-LEAK-KEY-123" not in caplog.text
    assert "googleapis.com" not in caplog.text
    assert "HTTPStatusError" in caplog.text
    assert "status_code=500" in caplog.text
    assert db.added == []
    assert db.flushed == 0
    assert db.committed is False


def test_claim_embeds_all_files_before_db_write_and_skips_embed_on_bad_later_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_pdf_parsing(monkeypatch)
    db = FakeSession()
    embedder = FakeEmbedder(events=db.events)
    try:
        client = _setup_client(db, embedder)
        resp = client.post(
            "/claims",
            data={
                "id": "CLM-ORDER",
                "policy_id": "POL-EXISTING",
                "claimant_id": "CLMT-1",
            },
            files=[
                ("files", ("first.pdf", b"%PDF-1.4 dummy", "application/pdf")),
                ("files", ("second.pdf", b"%PDF-1.4 dummy", "application/pdf")),
            ],
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert resp.status_code == 201
    assert db.events.index("get") < db.events.index("rollback") < db.events.index("embed")
    assert db.events.index("embed") < db.events.index("add")
    assert db.events.count("embed") == 2

    bad_db = FakeSession()
    bad_embedder = FakeEmbedder(events=bad_db.events)
    monkeypatch.setattr(api_main, "MAX_PDF_BYTES", 10)
    try:
        client = _setup_client(bad_db, bad_embedder)
        resp_bad = client.post(
            "/claims",
            data={
                "id": "CLM-BAD2",
                "policy_id": "POL-EXISTING",
                "claimant_id": "CLMT-1",
            },
            files=[
                ("files", ("ok.pdf", b"12345", "application/pdf")),
                ("files", ("big.pdf", b"x" * 20, "application/pdf")),
            ],
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert resp_bad.status_code == 413
    assert bad_embedder.calls == []
    assert bad_db.added == []


def test_startup_warns_when_gemini_settings_missing(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_EMBEDDING_MODEL", raising=False)
    caplog.set_level(logging.WARNING, logger="app.api.main")
    with TestClient(api_main.app):
        pass
    assert "GEMINI_API_KEY" in caplog.text
    assert "GEMINI_EMBEDDING_MODEL" in caplog.text
    assert "without embeddings" in caplog.text


def test_duplicate_or_missing_parent_skips_embedding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_pdf_parsing(monkeypatch)
    cases = [
        (
            "/policies",
            {
                "id": "POL-DUP",
                "holder_id": "CLMT-1",
                "vehicle_reg": "TS09AB1234",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "coverage_limit": "50000.00",
                "deductible": "500.00",
            },
            {"file": ("policy.pdf", b"%PDF-1.4 dummy", "application/pdf")},
            {"existing_policies": {"POL-DUP"}},
        ),
        (
            "/policies",
            {
                "id": "POL-NEW",
                "holder_id": "CLMT-MISSING",
                "vehicle_reg": "TS09AB1234",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "coverage_limit": "50000.00",
                "deductible": "500.00",
            },
            {"file": ("policy.pdf", b"%PDF-1.4 dummy", "application/pdf")},
            {"existing_claimants": set()},
        ),
        (
            "/claims",
            {"id": "CLM-DUP", "policy_id": "POL-EXISTING", "claimant_id": "CLMT-1"},
            [
                ("files", ("first.pdf", b"%PDF-1.4 dummy", "application/pdf")),
                ("files", ("second.pdf", b"%PDF-1.4 dummy", "application/pdf")),
            ],
            {"existing_claims": {"CLM-DUP"}},
        ),
        (
            "/claims",
            {"id": "CLM-NEW", "policy_id": "POL-MISSING", "claimant_id": "CLMT-1"},
            [("files", ("first.pdf", b"%PDF-1.4 dummy", "application/pdf"))],
            {"existing_policies": set()},
        ),
        (
            "/claims",
            {"id": "CLM-NEW2", "policy_id": "POL-EXISTING", "claimant_id": "CLMT-MISSING"},
            [("files", ("first.pdf", b"%PDF-1.4 dummy", "application/pdf"))],
            {"existing_claimants": set()},
        ),
    ]
    for path, data, files, session_kwargs in cases:
        db = FakeSession(**session_kwargs)
        embedder = FakeEmbedder(events=db.events)
        try:
            client = _setup_client(db, embedder)
            resp = client.post(path, data=data, files=files)
        finally:
            api_main.app.dependency_overrides.clear()
        assert resp.status_code == 409, f"{path} {data} -> {resp.status_code}: {resp.text}"
        assert embedder.calls == []
        assert db.rolled_back is True
        assert db.added == []


def test_get_embedder_respects_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_EMBEDDING_MODEL", raising=False)
    assert api_main.get_embedder() is None

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "models/")
    assert api_main.get_embedder() is None

    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2")
    embedder = api_main.get_embedder()
    assert isinstance(embedder, GeminiEmbedder)
