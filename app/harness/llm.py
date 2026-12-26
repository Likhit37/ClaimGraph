"""The Gemini client, counting the tokens it uses."""

from typing import Any

import httpx

from app.workflow.llm import GeminiJSONClient


class CountingGeminiClient(GeminiJSONClient):
    tokens_in = 0
    tokens_out = 0

    def used(self) -> tuple[int, int]:
        return self.tokens_in, self.tokens_out

    def _parse_response(self, response: httpx.Response) -> dict[str, Any]:
        try:
            usage = response.json().get("usageMetadata") or {}
        except (ValueError, AttributeError):
            usage = {}
        self.tokens_in += usage.get("promptTokenCount", 0)
        self.tokens_out += usage.get("candidatesTokenCount", 0)
        self.tokens_out += usage.get("thoughtsTokenCount", 0)
        return super()._parse_response(response)
