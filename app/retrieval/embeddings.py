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
        self.base_url = (
            base_url or os.getenv("EMBEDDING_BASE_URL", "http://localhost:11434/v1")
        ).rstrip("/")
        self.api_key = api_key or os.getenv("EMBEDDING_API_KEY", "ollama")
        self.model = model or os.getenv("EMBEDDING_MODEL", "nomic-embed-text")
        self.dimension = dimension
        self.timeout = timeout

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        response = httpx.post(
            f"{self.base_url}/embeddings",
            headers={"Authorization": f"Bearer {self.api_key}"},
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
