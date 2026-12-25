import httpx
import pytest

from app.retrieval.embeddings import GeminiEmbedder


def reply(url, body):
    texts = [item["content"]["parts"][0]["text"] for item in body["requests"]]
    vectors = [{"values": [float(text.rsplit(" ", 1)[1])]} for text in texts]
    request = httpx.Request("POST", url)
    return httpx.Response(200, json={"embeddings": vectors}, request=request)


def test_more_than_100_texts_are_sent_in_batches_in_order(monkeypatch):
    sizes = []

    def fake_post(url, headers, json, timeout):
        sizes.append(len(json["requests"]))
        return reply(url, json)

    monkeypatch.setattr(httpx, "post", fake_post)
    embedder = GeminiEmbedder(api_key="test", model="test", dimension=1)
    vectors = embedder.embed_texts([f"line {n}" for n in range(101)])
    assert sizes == [100, 1]
    assert vectors == [[float(n)] for n in range(101)]


@pytest.mark.parametrize("failure", [500, 503, httpx.ReadTimeout("slow")])
def test_a_passing_failure_is_retried(monkeypatch, failure):
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append(1)
        if len(calls) > 1:
            return reply(url, json)
        if isinstance(failure, Exception):
            raise failure
        return httpx.Response(failure, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    embedder = GeminiEmbedder(
        api_key="test", model="test", dimension=1, retry_base_delay=0
    )
    assert embedder.embed_texts(["line 7"]) == [[7.0]]
    assert len(calls) == 2
