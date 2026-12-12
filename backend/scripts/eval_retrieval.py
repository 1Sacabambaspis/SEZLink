"""Run the labelled retrieval checks and print them as a table.

    backend/.venv/bin/python backend/scripts/eval_retrieval.py

Reads the documents in the configured database (SEZLINK_DATABASE_URL, else the default SQLite file). It may
re-embed passages whose vectors came from a different model; it changes nothing else."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal, ensure_schema  # noqa: E402
from app.seed import ensure_seeded  # noqa: E402
from app.services.retrieval_eval import run_retrieval_evaluation  # noqa: E402


def main() -> int:
    ensure_seeded()
    ensure_schema()
    db = SessionLocal()
    try:
        res = run_retrieval_evaluation(db)
    finally:
        db.close()
    print(f"Encoder: {res['encoder']}  (semantic model: {res['encoder_is_semantic_model']})")
    print(f"Corpus: {res['corpus']['passages']} passages from {res['corpus']['documents']} documents · {res['queries']} labelled queries · k={res['k']}")
    print(f"Default strategy: {res['default_strategy']}")
    print()
    print(f"{'strategy':<16} {'recall@k':>9} {'MRR':>7} {'nDCG@k':>8} {'top-1':>7}")
    for name, m in res["strategies"].items():
        print(f"{name:<16} {m['recall_at_k']:>9.3f} {m['mrr']:>7.3f} {m['ndcg_at_k']:>8.3f} {m['top1_rate']:>7.3f}")
    c = res["complementarity"]
    print()
    print(f"Missed by lexical, found by semantic: {len(c['missed_by_lexical_found_by_semantic'])} {c['missed_by_lexical_found_by_semantic']}")
    print(f"Missed by semantic, found by lexical: {len(c['missed_by_semantic_found_by_lexical'])} {c['missed_by_semantic_found_by_lexical']}")
    print(f"Missed by the default strategy: {len(res['failures'])}")
    for f in res["failures"]:
        print(f"  {f['id']} [{f['type']}] {f['query']}  -> ranks in other strategies: {f['other_strategies']}")
    if res["unresolved_targets"]:
        print()
        print("UNRESOLVED TARGETS (the label does not match any stored passage):")
        for u in res["unresolved_targets"]:
            print(f"  {u['id']}: {u['target']}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
