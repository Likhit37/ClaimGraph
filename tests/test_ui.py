"""The demo screen against a fake API."""

from typing import ClassVar

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from data import load_demo
from ui import api

RUN = {
    "run_id": "R1",
    "claim_id": "CLM-1",
    "status": "awaiting_review",
    "recommendation": "review",
    "payable": 1000.0,
    "coverage": "covered",
    "flags": ["shared_contact"],
    "reasons": ["Shared phone."],
    "citations": [{"file": "a.pdf", "page": 1}],
    "review": None,
}


class FakeApi:
    reviews: ClassVar[list] = []

    def __init__(self, url, token):
        pass

    def start_run(self, claim_id):
        return "R1"

    def wait_for(self, run_id):
        return RUN

    def get_run(self, run_id):
        if not self.reviews:
            return RUN
        review = {"outcome": self.reviews[0][1], "reviewer": self.reviews[0][2], "note": None}
        return {**RUN, "status": "completed", "review": review}

    def review(self, *answer):
        self.reviews.append(answer)

    def trace(self, run_id):
        return [{"node": "extract", "tool": None}]

    def graph(self, claim_id):
        raise api.ApiError("503: The graph is not configured.")


def test_a_claim_is_assessed_and_then_decided(monkeypatch):
    monkeypatch.setattr(api, "ApiClient", FakeApi)
    FakeApi.reviews = []
    screen = AppTest.from_file("../ui/streamlit_app.py", default_timeout=30).run()

    def box(label):
        return next(item for item in screen.text_input if item.label == label)

    box("Claim number").input("CLM-1").run()
    screen.button[0].click().run()
    assert "REVIEW" in screen.warning[0].value
    assert [t.value for t in screen.text][-1] == "Shared phone."

    screen.radio[0].set_value("reject")
    box("Your name").input("Asha")
    screen.button[1].click().run()

    assert FakeApi.reviews == [("R1", "reject", "Asha", "")]
    assert "REJECT by Asha" in [t.value for t in screen.text]
    assert not screen.exception


def client(handler):
    transport = httpx.MockTransport(handler)
    return api.ApiClient("", "t", httpx.Client(base_url="http://api", transport=transport))


def test_an_error_from_the_api_is_put_in_words():
    refused = client(lambda request: httpx.Response(404, json={"detail": "Claim not found."}))

    with pytest.raises(api.ApiError, match="404: Claim not found."):
        refused.start_run("CLM-9")


def test_a_claim_number_cannot_change_the_address():
    seen = []

    def handler(request):
        seen.append(request.url.raw_path.decode())
        return httpx.Response(200, json={"run_id": "R1"})

    client(handler).start_run("../runs?x=1")

    assert seen[0].startswith("/claims/%2E%2E%2Fruns%3F")
    assert seen[0].endswith("/runs")


def test_an_empty_token_still_makes_a_legal_header():
    seen = []

    def handler(request):
        seen.append(request.headers["Authorization"])
        return httpx.Response(200, json={"run_id": "R1"})

    transport = httpx.MockTransport(handler)
    api.ApiClient("", " ", httpx.Client(base_url="http://api", transport=transport)).start_run("C")

    assert seen == ["Bearer"]


def test_a_run_still_going_is_not_shown_as_a_failure(monkeypatch):
    class Running(FakeApi):
        def get_run(self, run_id):
            return {**RUN, "status": "running", "recommendation": None, "reasons": [],
                    "citations": [], "flags": []}

    monkeypatch.setattr(api, "ApiClient", Running)
    screen = AppTest.from_file("../ui/streamlit_app.py", default_timeout=30)
    screen.session_state["run_id"] = "R1"
    screen.run()

    assert "Still running" in screen.info[0].value
    assert not screen.error
    assert "Check again" in [button.label for button in screen.button]


def test_loading_without_the_embedding_settings_stops_first(monkeypatch):
    monkeypatch.setenv("API_BEARER_TOKEN", "t")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        load_demo.main()


def test_graph_labels_cannot_break_out_of_the_drawing():
    graph = {"nodes": [{"id": 'Garage:"x', "type": "Garage", "label": '"x]'}], "edges": []}

    assert '\\"x]' in api.dot(graph, "CLM-1")


def test_loading_twice_skips_what_is_there_and_retries_a_dropout():
    answers = [502, 201, 409]

    class Client:
        def post(self, path):
            return httpx.Response(answers.pop(0), json={})

    assert load_demo.post(Client(), "/policies", sleep=lambda s: None) is True
    assert load_demo.post(Client(), "/policies", sleep=lambda s: None) is False
