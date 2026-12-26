from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import main as api_main
from app.api.auth import require_bearer_token
from app.db.models import Chunk, Document
from app.db.session import get_db
from app.retrieval.embeddings import GeminiEmbedder


class FakeSession:
    def __init__(self) -> None:
        self.added: list[object] = []
        self.committed = False
        self.rolled_back = False
        self._next_doc_id = 1

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        for obj in self.added:
            if isinstance(obj, Document) and obj.id is None:
                obj.id = self._next_doc_id
                self._next_doc_id += 1

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


class FakeEmbedder:
    dimension = 768

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        return [[float(idx + 1)] * self.dimension for idx in range(len(texts))]

    def embed_query(self, text: str) -> list[float]:
        return [0.0] * self.dimension


class FailingEmbedder:
    dimension = 768

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise httpx.ConnectError("upstream unreachable")

    def embed_query(self, text: str) -> list[float]:
        return [0.0] * self.dimension


def _stub_pdf_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_reader = SimpleNamespace(pages=[object(), object()])
    fake_parsed = SimpleNamespace(
        filename="sample.pdf",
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
    monkeypatch.setattr(api_main, "PdfReader", lambda _bio: fake_reader)
    monkeypatch.setattr(
        api_main, "parse_pdf_bytes", lambda _bytes, filename: fake_parsed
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
                "policy_id": "POL-1",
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


def test_embed_failure_returns_502_and_rolls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_pdf_parsing(monkeypatch)
    db = FakeSession()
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
    assert "Could not embed PDF" in resp.json()["detail"]
    assert db.rolled_back is True
    assert db.committed is False


def test_get_embedder_respects_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_EMBEDDING_MODEL", raising=False)
    assert api_main.get_embedder() is None

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2")
    embedder = api_main.get_embedder()
    assert isinstance(embedder, GeminiEmbedder)
