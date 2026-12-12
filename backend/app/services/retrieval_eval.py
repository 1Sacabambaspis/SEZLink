"""Retrieval quality checks, run live against the passages actually stored.

A small labelled set (data/demo/retrieval_eval.json) pairs questions with the passage that answers each one: the
document, the page and the exact wording it must contain. Every retrieval strategy is run on the same questions and
scored on whether the right passage comes back near the top. The result also lists where a single method fails and
the other succeeds, which is the reason both are kept.

These numbers describe the synthetic demonstration documents. They are a regression check for the retrieval
settings, not a benchmark of real-world performance, and the interface presents them that way."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..config import ROOT, Settings, get_settings
from .evidence_retrieval import default_strategy, load_pool, refresh_embeddings
from .embeddings import get_embedding_provider
from .retrieval import STRATEGIES, hybrid_search

EVAL_FILE = ROOT / "data" / "demo" / "retrieval_eval.json"


def _norm(s: str) -> str:
    return " ".join((s or "").lower().replace("’", "'").split())


def _key(c: dict[str, Any]) -> tuple:
    """Identity of a passage: its document, its position in that document, and its text."""
    return (c.get("document_id"), c.get("index"), c.get("text"))


def _ndcg(rel: list[int], k: int) -> float:
    gains = [1.0 if r else 0.0 for r in rel[:k]]
    dcg = sum(g / math.log2(i + 2) for i, g in enumerate(gains))
    ideal = sum(1 / math.log2(i + 2) for i in range(min(sum(rel), k)))
    return dcg / ideal if ideal else 0.0


def load_eval_set() -> dict[str, Any]:
    return json.loads(EVAL_FILE.read_text(encoding="utf-8"))


def evaluate_strategies(
    pool: list[dict[str, Any]], eval_set: dict[str, Any], query_vecs: list[list[float]], rrf_k: int = 60, **search_options: Any
) -> dict[str, Any]:
    """Score every strategy on the labelled set against `pool`. Pure: no database access.

    A passage counts as found only when a method actually ranked it: when nothing matched, the search still lists
    passages (in stored order, labelled as weakly related) and one of them happening to be the right one is not a hit."""
    k = int(eval_set.get("k", 5))
    per_query, unresolved = [], []
    sums = {s: {"recall": 0.0, "mrr": 0.0, "ndcg": 0.0, "top1": 0} for s in STRATEGIES}
    for q, qvec in zip(eval_set["queries"], query_vecs):
        relevant: set[tuple] = set()
        for t in q["targets"]:
            hits = [
                _key(c)
                for c in pool
                if c.get("document_name") == t["document"] and c.get("page") == t["page"] and _norm(t["anchor"]) in _norm(c.get("text") or "")
            ]
            if not hits:
                unresolved.append({"id": q["id"], "target": t})
            relevant.update(hits)
        row: dict[str, Any] = {"id": q["id"], "query": q["query"], "type": q["type"], "relevant_passages": len(relevant), "rank_by_strategy": {}}
        for s in STRATEGIES:
            ranked = hybrid_search(pool, q["query"], qvec, k=k, rrf_k=rrf_k, strategy=s, **search_options)
            rel = [1 if h["signal"] != "none" and _key(h["chunk"]) in relevant else 0 for h in ranked]
            found = sum(rel)
            first = next((i + 1 for i, r in enumerate(rel) if r), None)
            n_rel = len(relevant)
            sums[s]["recall"] += (found / n_rel) if n_rel else 0.0
            sums[s]["mrr"] += (1.0 / first) if first else 0.0
            sums[s]["ndcg"] += _ndcg(rel, k)
            sums[s]["top1"] += 1 if first == 1 else 0
            row["rank_by_strategy"][s] = {"first_relevant_rank": first, "found": found, "of": n_rel}
        per_query.append(row)
    n = len(eval_set["queries"])
    return {
        "k": k,
        "strategies": {
            s: {
                "recall_at_k": round(v["recall"] / n, 4),
                "mrr": round(v["mrr"] / n, 4),
                "ndcg_at_k": round(v["ndcg"] / n, 4),
                "top1_rate": round(v["top1"] / n, 4),
            }
            for s, v in sums.items()
        },
        "per_query": per_query,
        "unresolved_targets": unresolved,
    }


def run_retrieval_evaluation(db: Session, settings: Settings | None = None) -> dict[str, Any]:
    s = settings or get_settings()
    eval_set = load_eval_set()
    provider = get_embedding_provider(s)
    pool, rows = load_pool(db, everything=True)
    refresh_embeddings(db, rows, pool, provider)
    query_vecs = provider.embed_query([q["query"] for q in eval_set["queries"]])
    result = evaluate_strategies(pool, eval_set, query_vecs, rrf_k=s.retrieval_rrf_k, lexical_min=s.retrieval_lexical_min,
                                 lexical_min_coverage=s.retrieval_lexical_min_coverage, lexical_min_terms=s.retrieval_lexical_min_terms)
    chosen = default_strategy(s)
    fails = [r for r in result["per_query"] if r["rank_by_strategy"][chosen]["first_relevant_rank"] is None]
    lex_only = [r["id"] for r in result["per_query"] if r["rank_by_strategy"]["lexical"]["first_relevant_rank"] is None and r["rank_by_strategy"]["semantic"]["first_relevant_rank"] is not None]
    sem_only = [r["id"] for r in result["per_query"] if r["rank_by_strategy"]["semantic"]["first_relevant_rank"] is None and r["rank_by_strategy"]["lexical"]["first_relevant_rank"] is not None]
    return {
        "label": eval_set["label"],
        "queries": len(eval_set["queries"]),
        "k": result["k"],
        "corpus": {"passages": len(pool), "documents": len({p["document_id"] for p in pool})},
        "encoder": provider.name,
        "encoder_is_semantic_model": provider.kind == "semantic",
        "strategies": result["strategies"],
        "default_strategy": chosen,
        "failures": [
            {"id": r["id"], "query": r["query"], "type": r["type"], "other_strategies": {k2: v["first_relevant_rank"] for k2, v in r["rank_by_strategy"].items()}}
            for r in fails
        ],
        "complementarity": {
            "missed_by_lexical_found_by_semantic": lex_only,
            "missed_by_semantic_found_by_lexical": sem_only,
        },
        "unresolved_targets": result["unresolved_targets"],
        "per_query": result["per_query"],
    }
