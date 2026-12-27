"""The Gemini client, counting the tokens it uses and keeping to the free limit."""

import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any

import httpx

from app.workflow.llm import GeminiJSONClient


class Pacer:
    """Waits so that no more than `limit` requests start in any `window` seconds."""

    def __init__(
        self,
        limit: int,
        window: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.limit, self.window = limit, window
        self._clock, self._sleep = clock, sleep
        self._started: deque[float] = deque()
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            if len(self._started) >= self.limit:
                left = self._started.popleft() + self.window - self._clock()
                if left > 0:
                    self._sleep(left)
            self._started.append(self._clock())


# The free tier allows 15 requests a minute. Shared by every run in this process.
FREE_TIER = Pacer(limit=14)


class _Paced:
    """An HTTP client that waits its turn before every request, retries included."""

    def __init__(self, client: httpx.Client, pacer: Pacer) -> None:
        self._client, self._pacer = client, pacer

    def post(self, *args: Any, **kwargs: Any) -> httpx.Response:
        self._pacer.wait()
        return self._client.post(*args, **kwargs)


class CountingGeminiClient(GeminiJSONClient):
    tokens_in = 0
    tokens_out = 0

    def __init__(self, *args: Any, pacer: Pacer | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._pacer = pacer

    def _post_with_retries(self, client: Any, *args: Any, **kwargs: Any) -> httpx.Response:
        if self._pacer:
            client = _Paced(client, self._pacer)
        return super()._post_with_retries(client, *args, **kwargs)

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
