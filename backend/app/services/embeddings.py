"""Embedding providers for the vector leg of hybrid retrieval.

In order of preference:
  1. An OpenAI-compatible embeddings API, when one is configured.
  2. A semantic model that runs on this machine (ONNX; bge-small, 384 dimensions). The model file is downloaded once
     into .cache/semantic-models and nothing leaves the machine.
  3. Hashed word and character-gram features. These rank passages on shared vocabulary only: they are not a semantic
     model, and the interface labels them that way.

Every provider has a `name` that identifies the model. Chunks store the name they were embedded with, so a search
can tell when vectors were made by a different model and re-embed them rather than compare incompatible vectors.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from typing import Any

import httpx

from ..config import Settings, embeddings_configured

TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("the a an and or of to in for on with by is are be shall must will this that these those it its as at from".split())


def tokenise(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


class EmbeddingUnavailable(RuntimeError):
    """A provider could not be loaded. The message is safe to show."""


class HttpEmbeddingProvider:
    kind = "semantic"

    def __init__(self, base_url: str, api_key: str, model: str, timeout: int = 40):
        self.base_url, self.api_key, self.model = base_url.rstrip("/"), api_key, model
        self.timeout = timeout
        self.name = model
        self.dim: int | None = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), 64):
            batch = texts[start : start + 64]
            r = httpx.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "input": batch},
                timeout=self.timeout,
            )
            r.raise_for_status()
            data = r.json()["data"]
            out.extend([list(map(float, item["embedding"])) for item in sorted(data, key=lambda d: d.get("index", 0))])
        self.dim = len(out[0]) if out else None
        return out

    def embed_query(self, texts: list[str]) -> list[list[float]]:
        return self.embed(texts)


class OnnxSemanticEmbedding:
    """A sentence-embedding model (default BAAI/bge-small-en-v1.5) running locally through fastembed/ONNX Runtime."""

    kind = "semantic"

    def __init__(self, model_name: str, cache_dir: str):
        self.model_name, self.cache_dir = model_name, str(cache_dir)
        self.name = f"{model_name} (local semantic model)"
        self._model: Any = None
        self.dim: int | None = None

    def load(self) -> None:
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name, cache_dir=self.cache_dir)
            self.dim = self._model.embedding_size

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.load()
        return [list(map(float, v)) for v in self._model.embed(texts, batch_size=32)]

    def embed_query(self, texts: list[str]) -> list[list[float]]:
        # bge models expect a short instruction in front of a query; query_embed adds the one for this model.
        self.load()
        return [list(map(float, v)) for v in self._model.query_embed(texts)]


class LocalHashEmbedding:
    """Deterministic, dependency-free fallback: signed hashing of word unigrams, bigrams and character 4-grams.
    It ranks passages on shared vocabulary. It is not a semantic model and is presented as such."""

    kind = "hashed"

    def __init__(self, dim: int = 384):
        self.dim = dim
        self.name = "hashed word features (fallback, not semantic)"

    def _features(self, text: str) -> list[str]:
        toks = [t for t in tokenise(text) if t not in STOP]
        feats = [f"w:{t}" for t in toks]
        feats += [f"b:{a}_{b}" for a, b in zip(toks, toks[1:])]
        compact = re.sub(r"\s+", " ", text.lower())
        feats += [f"c:{compact[i : i + 4]}" for i in range(0, max(0, len(compact) - 3))]
        return feats

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            v = [0.0] * self.dim
            counts = Counter(self._features(text))
            for f, c in counts.items():
                h = hashlib.blake2b(f.encode("utf-8"), digest_size=8).digest()
                idx = int.from_bytes(h[:4], "little") % self.dim
                sign = 1.0 if h[4] & 1 else -1.0
                # sub-linear term frequency and feature-type weighting (words matter most)
                weight = 1.0 if f.startswith("w:") else (0.6 if f.startswith("b:") else 0.15)
                v[idx] += sign * weight * (1 + math.log(c))
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out

    def embed_query(self, texts: list[str]) -> list[list[float]]:
        return self.embed(texts)


_CACHED: tuple[tuple[Any, ...], Any] | None = None
_NOTE: str | None = None  # why a semantic model is not in use, when it is not


def get_embedding_provider(settings: Settings | None = None) -> Any:
    global _CACHED, _NOTE
    s = settings or Settings()
    key = (
        s.embedding_base_url,
        s.embedding_model,
        s.semantic_encoder,
        s.semantic_model,
        str(s.semantic_cache_dir),
        s.local_embedding_dim,
    )
    if _CACHED is not None and _CACHED[0] == key:
        return _CACHED[1]
    _NOTE = None
    provider: Any
    if embeddings_configured(s):
        provider = HttpEmbeddingProvider(s.embedding_base_url, s.embedding_api_key, s.embedding_model, s.provider_timeout_seconds)  # type: ignore[arg-type]
    elif s.semantic_encoder in ("auto", "onnx"):
        candidate = OnnxSemanticEmbedding(s.semantic_model, s.semantic_cache_dir)
        try:
            candidate.load()
            provider = candidate
        except Exception as e:  # noqa: BLE001 - no network, no disk space, unsupported Python: fall back and say why
            _NOTE = f"The local semantic model could not be loaded ({type(e).__name__}); hashed word features are in use instead."
            provider = LocalHashEmbedding(s.local_embedding_dim)
    else:
        _NOTE = "Semantic encoding is switched off; hashed word features are in use."
        provider = LocalHashEmbedding(s.local_embedding_dim)
    _CACHED = (key, provider)
    return provider


def embedding_status(settings: Settings | None = None) -> dict[str, Any]:
    """What the interface needs to say about the vector leg."""
    s = settings or Settings()
    p = get_embedding_provider(s)
    return {
        "provider": p.name,
        "kind": p.kind,  # semantic | hashed
        "is_semantic": p.kind == "semantic",
        "dimension": p.dim,
        "label": "Semantic model" if p.kind == "semantic" else "Hashed word features (not a semantic model)",
        "note": _NOTE,
    }
