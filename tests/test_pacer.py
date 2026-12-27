"""The model client keeps to the free limit of requests a minute."""

import httpx

from app.harness.llm import CountingGeminiClient, Pacer


class Clock:
    def __init__(self):
        self.now, self.waits = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


def test_the_request_over_the_limit_waits_for_the_oldest_to_age_out():
    clock = Clock()
    pacer = Pacer(limit=2, window=60.0, clock=clock, sleep=clock.sleep)

    pacer.wait()
    clock.now = 10.0
    pacer.wait()
    assert clock.waits == []

    pacer.wait()
    assert clock.waits == [50.0]


def test_the_client_asks_the_pacer_before_each_request_and_each_retry():
    class Counting(Pacer):
        asked = 0

        def wait(self):
            self.asked += 1

    pacer = Counting(limit=1)
    answer = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
    replies = [httpx.Response(503), httpx.Response(200, json=answer),
               httpx.Response(200, json=answer)]
    transport = httpx.MockTransport(lambda request: replies.pop(0))
    llm = CountingGeminiClient("key", "model", client=httpx.Client(transport=transport),
                               pacer=pacer, sleep=lambda seconds: None)

    llm("system", "user")
    llm("system", "user")

    assert pacer.asked == 3
