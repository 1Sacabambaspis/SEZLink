"""The embeddings API path (any OpenAI-compatible service), checked against the request it sends and the response
shape it reads. No service is called: the responses are written here."""
from __future__ import annotations

import httpx
import pytest

from app.config import Settings, embeddings_configured
from app.services import embeddings
from app.services.embeddings import HttpEmbeddingProvider, get_embedding_provider

URL = "https://example.invalid/v1/embeddings"


class _Response:
    def __init__(self, payload: dict, status: int = 200):
        self._payload, self.status = payload, status

    def raise_for_status(self) -> None:
        if self.status >= 400:
            request = httpx.Request("POST", URL)
            raise httpx.HTTPStatusError(f"HTTP {self.status}", request=request, response=httpx.Response(self.status, request=request))

    def json(self) -> dict:
        return self._payload


def test_the_api_provider_sends_batches_and_keeps_the_order_of_the_passages(monkeypatch: pytest.MonkeyPatch):
    calls: list[dict] = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        # A service may return the vectors in any order; each one names the passage it belongs to.
        return _Response({"data": [{"index": i, "embedding": [float(i), 1.0]} for i in reversed(range(len(json["input"])))]})

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = HttpEmbeddingProvider("https://example.invalid/v1/", "key-for-the-test", "test-embedding-model", timeout=12)
    vectors = provider.embed([f"passage {i}" for i in range(70)])
    # Every passage comes back in the order it was sent: 64 in the first batch, 6 in the second, each batch un-shuffled.
    assert [v[0] for v in vectors] == [float(i) for i in range(64)] + [float(i) for i in range(6)]
    assert [len(c["json"]["input"]) for c in calls] == [64, 6]  # sent in batches of 64
    assert all(c["url"] == URL and c["headers"] == {"Authorization": "Bearer key-for-the-test"} and c["timeout"] == 12 for c in calls)
    assert calls[0]["json"]["model"] == "test-embedding-model" and provider.dim == 2 and provider.kind == "semantic"


def test_a_failed_api_call_is_raised_rather_than_replaced_by_made_up_vectors(monkeypatch: pytest.MonkeyPatch):
    def fake_post(*_args: object, **_kwargs: object) -> _Response:
        return _Response({"error": {"message": "quota exceeded"}}, status=429)

    monkeypatch.setattr(httpx, "post", fake_post)
    with pytest.raises(httpx.HTTPStatusError):
        HttpEmbeddingProvider("https://example.invalid/v1", "key-for-the-test", "test-embedding-model").embed(["one passage"])


def test_a_configured_api_is_preferred_over_the_local_model(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(embeddings, "_CACHED", None)
    monkeypatch.setenv("SEZLINK_EMBEDDING_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("SEZLINK_EMBEDDING_API_KEY", "key-for-the-test")
    monkeypatch.setenv("SEZLINK_EMBEDDING_MODEL", "test-embedding-model")
    s = Settings()
    assert embeddings_configured(s) is True
    provider = get_embedding_provider(s)
    assert isinstance(provider, HttpEmbeddingProvider) and provider.name == "test-embedding-model"
    assert embeddings.embedding_status(s)["is_semantic"] is True
