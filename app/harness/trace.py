"""Collect what happened in one run, to be saved in `run_steps`."""

from collections.abc import Callable
from typing import Any


class Tracer:
    """A list of steps. Each gets the model tokens used since the one before it."""

    def __init__(self, used: Callable[[], tuple[int, int]] = lambda: (0, 0)) -> None:
        self.steps: list[dict[str, Any]] = []
        self._used = used
        self._seen = used()

    def add(
        self,
        node: str,
        *,
        tool: str | None = None,
        input: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
        error: str | None = None,
        latency_ms: int = 0,
    ) -> None:
        now = self._used()
        tokens_in, tokens_out = now[0] - self._seen[0], now[1] - self._seen[1]
        self._seen = now
        self.steps.append(
            {
                "node": node,
                "tool": tool,
                "input": input,
                "output": output,
                "error": error,
                "latency_ms": latency_ms,
                "tokens_in": tokens_in or None,
                "tokens_out": tokens_out or None,
            }
        )
