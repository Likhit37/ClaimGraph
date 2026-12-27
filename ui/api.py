"""The calls the screen makes. The screen talks only to the API, never the database."""

import time
from typing import Any
from urllib.parse import quote

import httpx

WAIT_SECONDS = 300


class ApiError(RuntimeError):
    """The API said no, in words that can be shown to the person."""


class ApiClient:
    def __init__(self, base_url: str, token: str, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(base_url=base_url, timeout=30.0)
        # An empty token must not end in a space, which is not a legal header.
        self._headers = {"Authorization": f"Bearer {token.strip()}".strip()}

    def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, path, headers=self._headers, **kwargs)
        except httpx.HTTPError as error:
            raise ApiError("The API could not be reached. Is it running?") from error
        if response.status_code >= 300:
            try:
                detail = response.json()["detail"]
            except (ValueError, KeyError, TypeError):
                detail = response.reason_phrase
            raise ApiError(f"{response.status_code}: {detail}")
        return response.json()

    def start_run(self, claim_id: str) -> str:
        return self._call("POST", f"/claims/{_part(claim_id)}/runs")["run_id"]

    def get_run(self, run_id: str) -> dict[str, Any]:
        return self._call("GET", f"/runs/{_part(run_id)}")

    def wait_for(self, run_id: str, sleep=time.sleep) -> dict[str, Any]:
        for _ in range(WAIT_SECONDS):
            run = self.get_run(run_id)
            if run["status"] != "running":
                return run
            sleep(1)
        raise ApiError("The run is still going. Press 'Check again' in a moment.")

    def review(self, run_id: str, outcome: str, reviewer: str, note: str) -> None:
        body = {"outcome": outcome, "reviewer": reviewer, "note": note or None}
        self._call("POST", f"/runs/{_part(run_id)}/review", json=body)

    def trace(self, run_id: str) -> list[dict[str, Any]]:
        return self._call("GET", f"/runs/{_part(run_id)}/trace")["steps"]

    def graph(self, claim_id: str) -> dict[str, Any]:
        return self._call("GET", f"/claims/{_part(claim_id)}/graph")


def _part(value: str) -> str:
    """One piece of an address: a slash or question mark must not change the route."""
    return quote(value, safe="").replace(".", "%2E")


def dot(graph: dict[str, Any], claim_id: str) -> str:
    """The graph in Graphviz's language, which Streamlit can draw."""

    def quoted(text: str) -> str:
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'

    lines = ["digraph {", "rankdir=LR;", "node [shape=box, style=rounded];"]
    for node in graph["nodes"]:
        label = quoted(f"{node['type']}\n{node['label']}")
        bold = ", penwidth=3" if node["label"] == claim_id else ""
        lines.append(f"{quoted(node['id'])} [label={label}{bold}];")
    for edge in graph["edges"]:
        label = quoted(edge["type"].replace("_", " ").lower())
        lines.append(f"{quoted(edge['source'])} -> {quoted(edge['target'])} [label={label}];")
    return "\n".join([*lines, "}"])
