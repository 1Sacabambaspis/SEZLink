"""Settings of the fusion, measured on the labelled set.

    backend/.venv/bin/python backend/scripts/eval_fusion.py

Reciprocal rank fusion adds 1 / (k + rank) from each method. Two settings decide what "ranked" means:

  * the weight of each method (wording, meaning). Equal weights are the reference.
  * a minimum-match rule for the wording method: a passage counts as a wording match only if it contains a share of
    the query's content terms (never fewer than a minimum number of them) and its BM25 score is at least a fraction
    of the best BM25 score for the query ("both"); "either" lets a passage through on one of the two alone.
    Without it, a passage that shares one generic word ("machines") outranks a passage the semantic method ranked
    near the top for meaning.

Every combination is scored on the same labelled questions. A setting is adopted only if it improves the set
overall without hurting the exact-wording and identifier questions, and the outcome is reported as what it is: one
small synthetic set. Passages no method ranked never count as found."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.seed import ensure_seeded  # noqa: E402
from app.services.evidence_retrieval import load_pool, refresh_embeddings  # noqa: E402
from app.services.embeddings import get_embedding_provider  # noqa: E402
from app.services.retrieval_eval import evaluate_strategies, load_eval_set  # noqa: E402

EXACT_TYPES = ("exact_term", "identifier", "mixed")
GRID = [
    # (meaning weight, minimum share of the best BM25 score, minimum share of query terms in the passage,
    #  minimum number of query terms, whether a passage must meet both conditions or either one)
    (1.0, 0.0, 0.0, 1, "either"),  # plain reciprocal rank fusion: the reference
    (1.0, 0.0, 0.5, 1, "both"),
    (1.0, 0.75, 0.5, 1, "both"),
    (1.0, 0.0, 0.5, 2, "both"),
    (1.0, 0.75, 0.5, 2, "both"),  # in use
    (1.0, 0.75, 0.6, 2, "both"),
    (1.0, 0.75, 0.75, 2, "both"),
    (1.0, 0.75, 0.5, 2, "either"),
    (1.25, 0.75, 0.5, 2, "both"),
    (1.5, 0.0, 0.0, 1, "either"),
]


def _exact_mrr(per_query: list[dict]) -> float:
    rows = [r["rank_by_strategy"]["hybrid_rerank"]["first_relevant_rank"] for r in per_query if r["type"] in EXACT_TYPES]
    return sum(1.0 / x if x else 0.0 for x in rows) / len(rows)


def main() -> int:
    ensure_seeded()
    settings = get_settings()
    db = SessionLocal()
    try:
        eval_set = load_eval_set()
        provider = get_embedding_provider(settings)
        pool, rows = load_pool(db, everything=True)
        refresh_embeddings(db, rows, pool, provider)
        query_vecs = provider.embed_query([q["query"] for q in eval_set["queries"]])
    finally:
        db.close()
    k = int(eval_set.get("k", 5))
    rrf_k = settings.retrieval_rrf_k
    print(f"Encoder: {provider.name} · {len(pool)} passages · {len(eval_set['queries'])} labelled queries · k={k} · RRF k={rrf_k}")
    print("A passage counts as found only when a method ranked it (not when it merely appears in stored order).")
    print()
    print(f"{'meaning':>7} {'min score':>9} {'share':>6} {'count':>5} {'rule':>7}  {'strategy':<14} {'recall@k':>9} {'MRR':>7} {'top-1':>7} {'exact-q MRR':>11}")
    base = evaluate_strategies(pool, eval_set, query_vecs, rrf_k=rrf_k)
    for name in ("lexical", "semantic"):
        m = base["strategies"][name]
        print(f"{'':>7} {'':>9} {'':>6} {'':>5} {'':>7}  {name:<14} {m['recall_at_k']:>9.3f} {m['mrr']:>7.3f} {m['top1_rate']:>7.3f} {'':>11}")
    for meaning, min_score, min_share, min_count, rule in GRID:
        res = evaluate_strategies(
            pool, eval_set, query_vecs, rrf_k=rrf_k, weights=(1.0, meaning), lexical_min=min_score, lexical_min_coverage=min_share,
            lexical_min_terms=min_count, lexical_rule=rule,
        )
        for strategy in ("hybrid", "hybrid_rerank"):
            m = res["strategies"][strategy]
            exact = _exact_mrr(res["per_query"]) if strategy == "hybrid_rerank" else None
            print(f"{meaning:>7.2f} {min_score:>9.2f} {min_share:>6.2f} {min_count:>5} {rule:>7}  {strategy:<14} {m['recall_at_k']:>9.3f} {m['mrr']:>7.3f} {m['top1_rate']:>7.3f} {exact if exact is None else f'{exact:>11.3f}'}")
    print()
    print("The row marked 'in use' is the application's retrieval settings. On a 38-question set one question is 2.6 points:")
    print("read the table as a regression check, not as a ranking of settings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
