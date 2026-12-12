"""Hybrid retrieval: lexical (BM25) and semantic (vector similarity), fused into one ranking.

The two methods fail in different places, which is why both are kept:
  * BM25 finds exact wording: certificate numbers, standards such as ISO 9001, figures and tolerances. It misses a
    passage that says "environmental management system registration" when the query says "ISO 14001 certificate".
  * Vector similarity finds passages that mean the same thing in different words. On its own it is unreliable for
    exact identifiers, where every certificate number looks roughly like every other one.
Reciprocal rank fusion (RRF) combines the two rankings by rank, so neither method's score scale dominates.
Every hit carries an explanation of why it was retrieved: which methods found it, at what rank, which query terms it
contains and which identifiers it matches exactly.
Runs in-process over the chunks handed to it (fast for industrial tenders up to hundreds of pages)."""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from typing import Any

from .embeddings import STOP, tokenise

K1, B = 1.5, 0.75

# The words a question is made of ("how", "which", "can", "we") plus the general stop list are not content terms:
# they are left out when counting how much of a query a passage contains, so "What is the tightest tolerance we can
# hold on enclosures?" is four content terms, not seven. They still take part in the wording match itself, where a
# passage that says "when" is a slightly better answer to a question that asks "when".
QUESTION_WORDS = set(
    "how what which who whom whose when where why do does did done doing can could would should may might must have has had "
    "we you they he she it me us them my our your their his her its was were been being there here about than then also "
    "much many very just only please any some into over under up down out off per".split()
)
QUERY_STOP = STOP | QUESTION_WORDS

IDENTIFIER = re.compile(r"\b(?:[a-z]{1,6}[-]?)+[- ]?\d[\w.-]*\b|\b\d[\d,]*(?:\.\d+)?\b")
STRATEGIES = ("lexical", "semantic", "hybrid", "hybrid_rerank")


def bm25_scores(query: str, docs_tokens: list[list[str]]) -> list[float]:
    if not docs_tokens:
        return []
    n = len(docs_tokens)
    avgdl = sum(len(d) for d in docs_tokens) / n or 1.0
    df: Counter[str] = Counter()
    for d in docs_tokens:
        df.update(set(d))
    q = [t for t in dict.fromkeys(tokenise(query)) if t and t not in STOP]  # "the" and "is" are not evidence of a match
    scores = []
    for d in docs_tokens:
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * (tf[t] * (K1 + 1)) / (tf[t] + K1 * (1 - B + B * len(d) / avgdl))
        scores.append(s)
    return scores


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    num = sum(x * y for x, y in zip(a, b))
    da = math.sqrt(sum(x * x for x in a))
    db = math.sqrt(sum(y * y for y in b))
    return num / (da * db) if da and db else 0.0


def _ranks(values: list[float]) -> list[int]:
    order = sorted(range(len(values)), key=lambda i: (-values[i], i))
    r = [0] * len(values)
    for rank, i in enumerate(order, start=1):
        r[i] = rank
    return r


def index_text(chunk: dict[str, Any]) -> str:
    """The text a chunk is matched and embedded on: its own words, preceded by the section heading and table header
    it sits under. The chunk's `text` itself is never altered, so quotations stay verbatim."""
    parts = [chunk.get("section") or "", chunk.get("context") or "", chunk.get("text") or ""]
    return "\n".join(p for p in parts if p)


@lru_cache(maxsize=8192)
def _identifiers_in(text: str) -> tuple[str, ...]:
    found = {m.group(0).replace(",", "") for m in IDENTIFIER.finditer(text.lower()) if any(ch.isdigit() for ch in m.group(0))}
    return tuple(sorted(found))


def identifiers(text: str) -> list[str]:
    """Exact identifiers in a passage: certificate and certificate numbers, standards with their number, figures.
    "ISO 9001" and "CAL-0142-031" are each one identifier; "3,200" is one number.

    The result is remembered per text: every search reads the identifiers of every passage it ranks, and the same
    passages are ranked search after search. Finding them once cut a labelled check of 38 questions from about
    19 seconds to about one on the demonstration documents."""
    return list(_identifiers_in(text))


def _ordinary_terms(hit: dict[str, Any], limit: int) -> list[str]:
    """Matched query terms that are ordinary words, i.e. not pieces of an identifier that is reported separately."""
    inside_ids = {t for i in hit["identifiers"] for t in tokenise(i)}
    terms = [t for t, _c in hit["matched_terms"] if t not in inside_ids]
    return (terms or [t for t, _c in hit["matched_terms"]])[:limit]


def _passes(chunk: dict[str, Any], page_filter: int | None, filters: dict[str, Any] | None) -> bool:
    if page_filter is not None and chunk.get("page") != page_filter:
        return False
    for key, wanted in (filters or {}).items():
        value = chunk.get(key)
        if isinstance(wanted, (set, list, tuple)):
            if value not in wanted:
                return False
        elif wanted is not None and value != wanted:
            return False
    return True


def explain(hit: dict[str, Any], query: str) -> str:
    """One plain-English sentence on why this passage came back for this query."""
    terms = _ordinary_terms(hit, 4)
    ids = hit["identifiers"][:3]
    found = f" Contains the words {', '.join(terms)}." if terms else ""
    exact = f" Exact match for {', '.join(ids)}." if ids else ""
    lex_rank, sem_rank = hit["lexical_rank"], hit["vector_rank"]
    if hit["signal"] == "both":
        how = f"Found by exact wording (rank {lex_rank}) and by meaning (rank {sem_rank})."
    elif hit["signal"] == "lexical":
        how = f"Found by exact wording only (rank {lex_rank}); it is not close in meaning to the question."
    elif hit["signal"] == "semantic":
        how = f"Found by meaning only (rank {sem_rank}); it uses different words for the same idea."
    else:
        how = "Weakly related: neither method ranked it; shown because few passages were available."
    return how + found + exact


def hybrid_search(
    chunks: list[dict[str, Any]],
    query: str,
    query_vec: list[float],
    k: int = 8,
    rrf_k: int = 60,
    page_filter: int | None = None,
    filters: dict[str, Any] | None = None,
    strategy: str = "hybrid",
    rerank_weight: tuple[float, float] = (0.2, 0.15),
    weights: tuple[float, float] = (1.0, 1.0),
    lexical_min: float = 0.75,
    lexical_min_coverage: float = 0.5,
    lexical_rule: str = "both",
    lexical_min_terms: int = 2,
) -> list[dict[str, Any]]:
    """Rank `chunks` for `query`. `strategy` is one of lexical, semantic, hybrid (RRF) or hybrid_rerank.

    When the two methods are fused, a passage counts as a wording match only if it is a real match: it contains at
    least `lexical_min_coverage` of the query's content terms (never fewer than `lexical_min_terms`) and its BM25
    score is at least `lexical_min` of the best BM25 score for the query. `lexical_rule` is "both" (in use) or
    "either". Without that minimum-match rule one generic word ("machines", "parts") shared with a passage outranks
    a passage the semantic method ranked near the top for meaning, which is the case fusion exists for.

    The defaults are the ones scripts/eval_fusion.py measured on the labelled set (38 questions, 76 passages,
    k = 5): recall 0.947, MRR 0.851 and top-1 0.789, against 0.895 / 0.792 / 0.711 for wording alone and
    0.776 / 0.616 / 0.500 for meaning alone. Stricter thresholds and a higher weight for the meaning method were
    measured on the same set and did worse, so `weights` stay at (1, 1)."""
    pool = [(c, i) for i, c in enumerate(chunks) if _passes(c, page_filter, filters)]  # (chunk, position in the filtered pool)
    if not pool:
        return []
    n = len(pool)
    texts = [index_text(c) for c, _pos in pool]
    tok_lists = [tokenise(t) for t in texts]
    use_lex, use_vec = strategy in ("lexical", "hybrid", "hybrid_rerank"), strategy != "lexical"
    lex = bm25_scores(query, tok_lists) if use_lex else [0.0] * n
    vec = [cosine(query_vec, c["embedding"]) if c.get("embedding") else 0.0 for c, _pos in pool] if use_vec else [0.0] * n
    q_terms = list(dict.fromkeys(t for t in tokenise(query) if t not in QUERY_STOP and len(t) > 1))
    q_ids = identifiers(query)

    matched, coverage = [], []
    for pos in range(n):
        tf = Counter(tok_lists[pos])
        m = [(t, tf[t]) for t in q_terms if t in tf]
        matched.append(m)
        coverage.append((len(m) / len(q_terms)) if q_terms else 0.0)

    if strategy in ("hybrid", "hybrid_rerank"):
        best = max(lex, default=0.0)
        low_score = [lex[pos] < lexical_min * best for pos in range(n)]
        needed = max(lexical_min_coverage * len(q_terms), min(lexical_min_terms, len(q_terms))) if q_terms else 0.0
        low_terms = [len(matched[pos]) < needed - 1e-9 for pos in range(n)]
        for pos in range(n):
            weak = (low_score[pos] or low_terms[pos]) if lexical_rule == "both" else (low_score[pos] and low_terms[pos])
            if weak or lex[pos] <= 0:
                lex[pos] = 0.0  # not a wording match after all: it must not outrank what the semantic method found

    lr, vr = _ranks(lex), _ranks(vec)
    fused = []
    for pos, (c, _orig) in enumerate(pool):
        if strategy == "lexical":
            score = 1 / (rrf_k + lr[pos]) if lex[pos] > 0 else 0.0
        elif strategy == "semantic":
            score = 1 / (rrf_k + vr[pos]) if vec[pos] > 0 else 0.0
        else:
            score = (weights[0] / (rrf_k + lr[pos]) if lex[pos] > 0 else 0.0) + (weights[1] / (rrf_k + vr[pos]) if vec[pos] > 0 else 0.0)
        text_ids = identifiers(texts[pos])
        fused.append(
            {
                "pool_index": pos,
                "score": score,
                "lexical": lex[pos],
                "vector": vec[pos],
                "lexical_rank": lr[pos] if lex[pos] > 0 else None,
                "vector_rank": vr[pos] if vec[pos] > 0 else None,
                "matched_terms": matched[pos],
                "coverage": coverage[pos],
                "identifiers": [i for i in q_ids if i in text_ids],
            }
        )
    for h in fused:
        h["signal"] = "both" if h["lexical"] > 0 and h["vector"] > 0 else ("lexical" if h["lexical"] > 0 else "semantic" if h["vector"] > 0 else "none")
    fused.sort(key=lambda x: (-x["score"], x["pool_index"]))
    if strategy in ("hybrid", "hybrid_rerank"):
        top, rest = fused[: max(k * 3, k)], fused[max(k * 3, k) :]
        if strategy == "hybrid_rerank" and top:
            # Deterministic rerank of the fused top group: query-term coverage and exact identifier matches settle
            # near-ties between passages that reciprocal rank fusion scores alike.
            best = top[0]["score"] or 1.0
            for h in top:
                h["rerank_score"] = round(h["score"] / best + rerank_weight[0] * h["coverage"] + rerank_weight[1] * min(1.0, len(h["identifiers"])), 6)
            top.sort(key=lambda x: (-x["rerank_score"], -x["score"], x["pool_index"]))
        fused = top + rest
    out = []
    for rank, h in enumerate(fused[:k], start=1):
        c = pool[h["pool_index"]][0]
        hit = {k2: v for k2, v in h.items() if k2 != "pool_index"}
        hit.update(
            {
                "chunk": {k2: v for k2, v in c.items() if k2 != "embedding"},
                "score": round(h["score"], 6),
                "lexical": round(h["lexical"], 4),
                "vector": round(h["vector"], 4),
                "rank": rank,
                "signal": h["signal"],
                "strategy": strategy,
            }
        )
        hit["explanation"] = explain(hit, query)
        out.append(hit)
    return out
