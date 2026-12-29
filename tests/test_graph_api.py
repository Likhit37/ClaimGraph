"""GET /claims/{id}/graph without a real database or graph."""

from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from app.api import graph as graph_api
from app.api import main as api_main
from app.db.session import get_db
from app.graph.client import get_driver

AUTH = {"Authorization": "Bearer test-token"}


class Database:
    def get(self, model, key):
        return object() if key == "CLM-1" else None


def client(monkeypatch, driver=True):
    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")
    overrides = api_main.app.dependency_overrides
    monkeypatch.setitem(overrides, get_db, Database)
    monkeypatch.setitem(overrides, get_driver, lambda: object() if driver else None)
    return TestClient(api_main.app)


def test_the_route_needs_the_token(monkeypatch):
    assert client(monkeypatch).get("/claims/CLM-1/graph").status_code == 401


def test_without_a_graph_it_answers_503(monkeypatch):
    response = client(monkeypatch, driver=False).get("/claims/CLM-1/graph", headers=AUTH)

    assert response.status_code == 503


def test_an_unknown_claim_is_404(monkeypatch):
    assert client(monkeypatch).get("/claims/CLM-9/graph", headers=AUTH).status_code == 404


def test_it_returns_the_nodes_and_edges(monkeypatch):
    found = {
        "nodes": [{"id": "Claim:CLM-1", "type": "Claim", "label": "CLM-1"}],
        "edges": [],
    }
    monkeypatch.setattr(graph_api, "sync", lambda db, driver: None)
    monkeypatch.setattr(graph_api.queries, "neighbourhood", lambda driver, claim_id: found)

    response = client(monkeypatch).get("/claims/CLM-1/graph", headers=AUTH)

    assert response.json() == {"claim_id": "CLM-1", **found}


def test_a_graph_that_is_down_is_503(monkeypatch):
    def down(db, driver):
        raise ServiceUnavailable("secret-address")

    monkeypatch.setattr(graph_api, "sync", down)

    response = client(monkeypatch).get("/claims/CLM-1/graph", headers=AUTH)

    assert response.status_code == 503
    assert "secret-address" not in response.text
