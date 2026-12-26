"""Offline unit tests for app/workflow/llm.py."""

import json

import httpx
import pytest

from app.workflow.llm import MAX_WAIT, GeminiJSONClient, LLMError


def _ok_body(text: str) -> dict:
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def test_requires_api_key_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiJSONClient(model="test-model")

    with pytest.raises(ValueError, match="GEMINI_MODEL"):
        GeminiJSONClient(api_key="test-key")


def test_generate_json_success_and_headers() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-goog-api-key")
        seen["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json=_ok_body('{"status": "ok"}'))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    llm = GeminiJSONClient(api_key="dummy-key", model="gemini-test", client=client)

    result = llm("sys prompt", "user prompt")
    assert result == {"status": "ok"}
    assert seen["url"].endswith("/models/gemini-test:generateContent")
    assert seen["key"] == "dummy-key"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"


def test_strips_markdown_code_fence() -> None:
    fenced = '```json\n{"covered": true}\n```'
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json=_ok_body(fenced))
    )
    llm = GeminiJSONClient(
        api_key="dummy-key",
        model="gemini-test",
        client=httpx.Client(transport=transport),
    )
    assert llm("sys", "usr") == {"covered": True}


def test_retries_on_429_503_and_timeout_with_capped_wait() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "120"})
        if attempts == 2:
            return httpx.Response(503, text="unavailable")
        if attempts == 3:
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(200, json=_ok_body('{"ok": 1}'))

    llm = GeminiJSONClient(
        api_key="dummy-key",
        model="gemini-test",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=sleeps.append,
    )
    assert llm("sys", "usr") == {"ok": 1}
    assert attempts == 4
    assert sleeps[0] == MAX_WAIT
    assert len(sleeps) == 3


def test_non_retryable_400_fails_immediately() -> None:
    sleeps: list[float] = []
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(400, text="bad request")
    )
    llm = GeminiJSONClient(
        api_key="dummy-key",
        model="gemini-test",
        client=httpx.Client(transport=transport),
        sleep=sleeps.append,
    )
    with pytest.raises(LLMError, match="400"):
        llm("sys", "usr")
    assert sleeps == []


def test_invalid_or_non_object_json_raises_llm_error() -> None:
    for bad_text in ("not-json", "[1, 2, 3]"):
        transport = httpx.MockTransport(
            lambda _req, t=bad_text: httpx.Response(200, json=_ok_body(t))
        )
        llm = GeminiJSONClient(
            api_key="dummy-key",
            model="gemini-test",
            client=httpx.Client(transport=transport),
        )
        with pytest.raises(LLMError):
            llm("sys", "usr")

def test_strips_leading_models_prefix() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json=_ok_body('{"ok": true}'))

    llm = GeminiJSONClient(
        api_key="dummy-key",
        model="models/gemini-test",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert llm("sys", "usr") == {"ok": True}
    assert (
        seen["url"]
        == "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent"
    )


def test_null_or_empty_text_raises_llm_error() -> None:
    for bad in (None, "", "   "):
        body = {"candidates": [{"content": {"parts": [{"text": bad}]}}]}
        transport = httpx.MockTransport(
            lambda _req, b=body: httpx.Response(200, json=b)
        )
        llm = GeminiJSONClient(
            api_key="dummy-key",
            model="gemini-test",
            client=httpx.Client(transport=transport),
        )
        with pytest.raises(LLMError, match="empty text"):
            llm("sys", "usr")


def test_retries_on_generic_httpx_http_error() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.HTTPError("protocol glitch")
        return httpx.Response(200, json=_ok_body('{"ok": 1}'))

    llm = GeminiJSONClient(
        api_key="dummy-key",
        model="gemini-test",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=sleeps.append,
    )
    assert llm("sys", "usr") == {"ok": 1}
    assert attempts == 2
    assert len(sleeps) == 1
