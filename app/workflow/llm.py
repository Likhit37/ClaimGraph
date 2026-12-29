"""Lightweight Gemini JSON client with retry and exponential backoff."""

import json
import os
import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_RETRIES = 4
INITIAL_WAIT = 1.0
MAX_WAIT = 60.0


class LLMError(RuntimeError):
    """Raised when the LLM call fails or returns unusable JSON."""


class JSONGenerator(Protocol):
    """Callable interface for generating a JSON object from prompts."""

    def __call__(self, system_prompt: str, user_prompt: str) -> dict[str, Any]: ...


def _strip_code_fence(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _retry_delay(attempt: int, retry_after: str | None = None) -> float:
    if retry_after:
        try:
            parsed = float(retry_after)
            if parsed >= 0:
                return min(MAX_WAIT, parsed)
        except ValueError:
            pass
    return min(MAX_WAIT, INITIAL_WAIT * (2**attempt))


class GeminiJSONClient:
    """Minimal Gemini REST client that requests and parses JSON objects."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 60.0,
        max_retries: int = MAX_RETRIES,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
        self.model = (model or os.environ.get("GEMINI_MODEL", "")).strip().removeprefix("models/")
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is required.")
        if not self.model:
            raise ValueError("GEMINI_MODEL is required.")

        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self._client = client
        self._sleep = sleep

    def __call__(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        return self.generate_json(system_prompt, user_prompt)

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        url = f"{self.base_url}/models/{self.model}:generateContent"
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        }

        if self._client is not None:
            response = self._post_with_retries(self._client, url, headers, payload)
        else:
            with httpx.Client(timeout=self.timeout) as client:
                response = self._post_with_retries(client, url, headers, payload)

        return self._parse_response(response)

    def _post_with_retries(
        self,
        client: httpx.Client,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = client.post(url, headers=headers, json=payload)
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt == self.max_retries:
                    raise LLMError(f"Gemini transport error: {exc}") from exc
                self._sleep(_retry_delay(attempt))
                continue

            if response.status_code in RETRY_STATUSES:
                if attempt == self.max_retries:
                    raise LLMError(
                        f"Gemini API failed after retries ({response.status_code})."
                    )
                delay = _retry_delay(attempt, response.headers.get("Retry-After"))
                self._sleep(delay)
                continue

            if response.status_code >= 400:
                snippet = response.text[:200]
                raise LLMError(f"Gemini API error {response.status_code}: {snippet}")

            return response

        raise LLMError(f"Gemini request failed: {last_exc}")

    def _parse_response(self, response: httpx.Response) -> dict[str, Any]:
        try:
            body = response.json()
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            if not isinstance(text, str) or not text.strip():
                raise LLMError("Gemini returned empty text.")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected Gemini response shape: {exc}") from exc

        try:
            parsed = json.loads(_strip_code_fence(text))
        except ValueError as exc:
            raise LLMError(f"Gemini returned invalid JSON: {exc}") from exc

        if not isinstance(parsed, dict):
            raise LLMError("Gemini JSON response must be an object.")
        return parsed
