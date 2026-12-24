import os
from typing import Protocol

import httpx

# =============================================================================
# Embedding Interface
# =============================================================================


class Embedder(Protocol):
    dimension: int

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


# =============================================================================
# OpenAI-Compatible HTTP Embedder
# =============================================================================


class HTTPCompatibleEmbedder:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        dimension: int = 768,
        timeout: float = 30.0,
    ) -> None:
        raw_url = (
            base_url
            if base_url is not None
            else os.getenv("EMBEDDING_BASE_URL", "")
        )
        raw_model = (
            model if model is not None else os.getenv("EMBEDDING_MODEL", "")
        )
        raw_key = (
            api_key if api_key is not None else os.getenv("EMBEDDING_API_KEY")
        )

        if not raw_url.strip():
            raise ValueError("base_url or EMBEDDING_BASE_URL must be set")
        if not raw_model.strip():
            raise ValueError("model or EMBEDDING_MODEL must be set")

        self.base_url = raw_url.strip().rstrip("/")
        self.model = raw_model.strip()
        self.api_key = raw_key.strip() if raw_key else None
        self.dimension = dimension
        self.timeout = timeout

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        headers = (
            {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        )
        response = httpx.post(
            f"{self.base_url}/embeddings",
            headers=headers,
            json={"model": self.model, "input": texts},
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()

        items = sorted(payload["data"], key=lambda item: item["index"])
        vectors = [item["embedding"] for item in items]

        for vec in vectors:
            if len(vec) != self.dimension:
                raise ValueError(
                    f"Expected {self.dimension}-dim embedding, got {len(vec)}"
                )
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]
