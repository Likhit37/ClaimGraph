import os
import time
from typing import Any, Protocol

import httpx

# =============================================================================
# Constants & Interface
# =============================================================================

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
BATCH_SIZE = 100  # the most one request may hold
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_WAIT = 60.0


class Embedder(Protocol):
    dimension: int

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


# =============================================================================
# Gemini Batch Embedder
# =============================================================================


class GeminiEmbedder:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        dimension: int = 768,
        timeout: float = 30.0,
        max_retries: int = 3,
        retry_base_delay: float = 1.0,
    ) -> None:
        raw_key = (
            api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        )
        raw_model = (
            model
            if model is not None
            else os.getenv("GEMINI_EMBEDDING_MODEL", "")
        )

        cleaned_key = raw_key.strip()
        cleaned_model = raw_model.strip().removeprefix("models/").strip()

        if not cleaned_key:
            raise ValueError("GEMINI_API_KEY must be set")
        if not cleaned_model:
            raise ValueError("GEMINI_EMBEDDING_MODEL must be set")
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")

        self.api_key = cleaned_key
        self.model = cleaned_model
        self.dimension = dimension
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        formatted = [f"title: none | text: {text}" for text in texts]
        vectors: list[list[float]] = []
        for start in range(0, len(formatted), BATCH_SIZE):
            vectors.extend(
                self._batch_embed(formatted[start : start + BATCH_SIZE])
            )
        return vectors

    def embed_query(self, text: str) -> list[float]:
        formatted = f"task: search result | query: {text}"
        return self._batch_embed([formatted])[0]

    def _batch_embed(self, formatted_texts: list[str]) -> list[list[float]]:
        url = f"{GEMINI_API_BASE}/models/{self.model}:batchEmbedContents"
        body = {
            "requests": [
                {
                    "model": f"models/{self.model}",
                    "content": {"parts": [{"text": item}]},
                    "output_dimensionality": self.dimension,
                }
                for item in formatted_texts
            ]
        }

        for attempt in range(self.max_retries + 1):
            last = attempt == self.max_retries
            try:
                response = httpx.post(
                    url,
                    headers={"x-goog-api-key": self.api_key},
                    json=body,
                    timeout=self.timeout,
                )
            except httpx.TransportError:
                if last:
                    raise
                time.sleep(min(self.retry_base_delay * (2**attempt), MAX_WAIT))
                continue
            if response.status_code in RETRY_STATUSES and not last:
                time.sleep(min(self._retry_delay(response, attempt), MAX_WAIT))
                continue
            response.raise_for_status()
            return self._parse_embeddings(response.json(), len(formatted_texts))

        raise RuntimeError("Unreachable retry state")

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("Retry-After")
        if retry_after is not None:
            try:
                return max(0.0, float(retry_after))
            except ValueError:
                pass
        return self.retry_base_delay * (2**attempt)

    def _parse_embeddings(
        self, payload: dict[str, Any], expected_count: int
    ) -> list[list[float]]:
        raw_items = payload.get("embeddings")
        if not isinstance(raw_items, list):
            raise TypeError(
                "Expected 'embeddings' list in Gemini response, "
                f"got {type(raw_items).__name__}"
            )
        if len(raw_items) != expected_count:
            raise ValueError(
                f"Expected {expected_count} embeddings, got {len(raw_items)}"
            )

        vectors: list[list[float]] = []
        for idx, item in enumerate(raw_items):
            values = item.get("values") if isinstance(item, dict) else None
            if not isinstance(values, list):
                raise TypeError(
                    f"Embedding entry {idx} missing 'values' list"
                )
            if len(values) != self.dimension:
                raise ValueError(
                    f"Expected {self.dimension}-dim embedding at index {idx}, "
                    f"got {len(values)}"
                )
            vectors.append(values)
        return vectors
