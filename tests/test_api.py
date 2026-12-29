import io

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.api.main import app
from app.db.models import Claimant, Document, Policy
from app.db.session import get_db

AUTH_HEADERS = {"Authorization": "Bearer test-token"}


def _make_pdf(text: str) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(50, 750, text)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


class FakeSession:
    def __init__(
        self,
        *,
        existing_claimants: set[str] | None = None,
        existing_policies: set[str] | None = None,
    ) -> None:
        self.added: list[object] = []
        self.committed = False
        self.rolled_back = False
        self._next_doc_id = 1
        self.existing_claimants = (
            {"CLMNT-1"} if existing_claimants is None else existing_claimants
        )
        self.existing_policies = set() if existing_policies is None else existing_policies

    def get(self, model: object, pk: str) -> object | None:
        if model is Claimant and pk in self.existing_claimants:
            return object()
        if model is Policy and pk in self.existing_policies:
            return object()
        return None

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        for obj in self.added:
            if isinstance(obj, Document) and obj.id is None:
                obj.id = self._next_doc_id
                self._next_doc_id += 1

    def commit(self) -> None:
        self.flush()
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


def _get_client(fake_db: FakeSession) -> TestClient:
    def override_get_db():
        yield fake_db

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def test_health_is_public():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_protected_routes_require_bearer_token():
    fake_db = FakeSession()
    client = _get_client(fake_db)
    try:
        resp = client.post("/claimants", json={"id": "C-1", "name": "Alice"})
        assert resp.status_code == 401

        resp_bad = client.post(
            "/claimants",
            json={"id": "C-1", "name": "Alice"},
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert resp_bad.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_create_claimant():
    fake_db = FakeSession()
    client = _get_client(fake_db)
    try:
        resp = client.post(
            "/claimants",
            json={
                "id": "CLMNT-1",
                "name": "Ravi Kumar",
                "phone": "+91-9000000001",
                "bank_account": "ACCT-123",
            },
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        assert resp.json()["id"] == "CLMNT-1"
        assert fake_db.committed
    finally:
        app.dependency_overrides.clear()


def test_create_policy_stores_document_and_chunks():
    fake_db = FakeSession()
    client = _get_client(fake_db)
    try:
        pdf_bytes = _make_pdf("Motor policy schedule. Coverage limit 500000.")
        resp = client.post(
            "/policies",
            data={
                "id": "POL-0001",
                "holder_id": "CLMNT-1",
                "vehicle_reg": "TS09AB1234",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "coverage_limit": "500000.00",
                "deductible": "5000.00",
            },
            files={"file": ("policy.pdf", pdf_bytes, "application/pdf")},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["id"] == "POL-0001"
        assert body["document"]["filename"] == "policy.pdf"
        assert body["document"]["chunks"] >= 1
        assert fake_db.committed
        docs = [o for o in fake_db.added if isinstance(o, Document)]
        assert len(docs) == 1
        assert docs[0].policy_id == "POL-0001"
    finally:
        app.dependency_overrides.clear()


def test_create_claim_stores_documents_and_chunks():
    fake_db = FakeSession(existing_policies={"POL-0001"})
    client = _get_client(fake_db)
    try:
        form_pdf = _make_pdf("Claim form for minor collision damage.")
        est_pdf = _make_pdf("Repair estimate total 42000.")
        resp = client.post(
            "/claims",
            data={
                "id": "CLM-1001",
                "policy_id": "POL-0001",
                "claimant_id": "CLMNT-1",
                "incident_date": "2026-06-15",
                "claimed_amount": "42000.00",
                "description": "Rear bumper collision.",
            },
            files=[
                ("files", ("claim_form.pdf", form_pdf, "application/pdf")),
                ("files", ("estimate.pdf", est_pdf, "application/pdf")),
            ],
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["id"] == "CLM-1001"
        assert body["status"] == "received"
        assert len(body["documents"]) == 2
        assert fake_db.committed
        docs = [o for o in fake_db.added if isinstance(o, Document)]
        assert all(d.claim_id == "CLM-1001" for d in docs)
    finally:
        app.dependency_overrides.clear()
