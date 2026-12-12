"""Hybrid retrieval (lexical + semantic), its explanations, and the labelled quality check.

The unit tests use hand-made vectors in a three-idea space, so each strategy's behaviour can be reasoned about
exactly. The integration tests run the labelled set against the seeded demonstration documents and check the
properties that justify the default strategy; they do not assert that one fixed number never moves."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.main import create_app
from app.models import Chunk, Document, User
from app.seed import ensure_seeded
from app.services.evidence_retrieval import RetrievalUnavailable, refresh_embeddings, search_evidence
from app.services.retrieval import hybrid_search, identifiers, index_text
from app.services.retrieval_eval import evaluate_strategies, run_retrieval_evaluation

# Three "ideas": remedies for defective goods, time limits, maintenance. Vectors are unit length.
REMEDY, TIME, MAINTENANCE = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]
PLAIN_FUSION = {"lexical_min": 0.0, "lexical_min_coverage": 0.0, "lexical_min_terms": 1, "lexical_rule": "either"}  # no minimum-match rule


def _chunk(text, page, embedding, document_type="procurement", document_id=1):
    return {"chunk_id": page, "index": page - 1, "document_id": document_id, "document_name": f"doc{document_id}.pdf",
            "document_type": document_type, "page": page, "text": text, "embedding": embedding}


POOL = [
    _chunk("Warranty claims shall be submitted within thirty days of delivery.", 2, [0.857, 0.514, 0.0]),
    _chunk("The Supplier shall repair or replace defective items at no charge.", 3, REMEDY),
    _chunk("Planned maintenance is carried out every 500 machine hours.", 1, MAINTENANCE, document_type="evidence", document_id=2),
    _chunk("Certificate number MY-QMS-0142-2024 is valid until 14 August 2027.", 1, TIME, document_type="evidence", document_id=2),
    _chunk("Payment terms are net sixty days from invoice date.", 4, TIME),
]


@pytest.fixture(scope="module", autouse=True)
def _seeded():
    ensure_seeded()


@pytest.fixture(scope="module")
def db() -> Session:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="module")
def client():
    app = create_app()
    with TestClient(app) as c:
        c.post("/api/v1/auth/demo-login", json={"role": "owner"})
        yield c


# ---------------------------------------------------------------- unit: one ranking, two methods, with reasons


def test_exact_wording_and_meaning_are_reported_separately_and_fused():
    # The warranty passage matches "warranty claims thirty days" on every word; in meaning the repair passage is closest
    query, query_vec = "warranty claims thirty days", REMEDY
    lexical = hybrid_search(POOL, query, query_vec, strategy="lexical")
    semantic = hybrid_search(POOL, query, query_vec, strategy="semantic")
    assert lexical[0]["chunk"]["text"].startswith("Warranty claims") and lexical[0]["signal"] == "lexical"
    assert all(h["vector"] == 0.0 and h["vector_rank"] is None for h in lexical)
    assert semantic[0]["chunk"]["text"].startswith("The Supplier shall repair") and semantic[0]["signal"] == "semantic"
    assert all(h["lexical"] == 0.0 and h["lexical_rank"] is None for h in semantic)

    # Fused: the warranty passage is ranked by both methods; the repair passage by meaning only
    hybrid = hybrid_search(POOL, query, query_vec, strategy="hybrid", k=3)
    assert [h["rank"] for h in hybrid] == [1, 2, 3]
    first, second, third = hybrid
    assert first["chunk"]["text"].startswith("Warranty claims") and first["signal"] == "both"
    assert (first["lexical_rank"], first["vector_rank"], first["score"]) == (1, 2, pytest.approx(1 / 61 + 1 / 62, abs=1e-6))
    assert second["chunk"]["text"].startswith("The Supplier shall repair") and second["signal"] == "semantic"
    assert (second["lexical_rank"], second["vector_rank"], second["score"]) == (None, 1, pytest.approx(1 / 61, abs=1e-6))
    assert third["signal"] == "none" and third["score"] == 0.0  # nothing to go on: shown last, and labelled


def test_fusion_ties_are_settled_on_query_coverage_and_exact_identifiers():
    tie = [
        _chunk("Guarantee repair service.", 1, [1.0, 0.0, 0.0]),
        _chunk("Warranty claims for defective items: repair or replace.", 2, [0.6, 0.8, 0.0]),
        _chunk("Certificate MY-QMS-0142-2024 valid until 2027.", 3, [0.0, 1.0, 0.0]),
    ]
    query, query_vec = "warranty repair defective guarantee", REMEDY
    hybrid = hybrid_search(tie, query, query_vec, strategy="hybrid", k=3)
    # Each passage ranks first by one method and second by the other, so reciprocal rank fusion cannot separate them
    assert [(h["chunk"]["page"], h["lexical_rank"], h["vector_rank"], round(h["score"], 6)) for h in hybrid[:2]] == [(1, 2, 1, 0.032522), (2, 1, 2, 0.032522)]
    assert [h["chunk"]["page"] for h in hybrid] == [1, 2, 3]  # only their position in the document separates them

    rerank = hybrid_search(tie, query, query_vec, strategy="hybrid_rerank", k=3)
    top, second, third = rerank
    # Query coverage decides: three of four content terms against two
    assert (top["chunk"]["page"], top["coverage"], top["rerank_score"]) == (2, 0.75, pytest.approx(1 + 0.2 * 0.75))
    assert (second["chunk"]["page"], second["coverage"], second["rerank_score"]) == (1, 0.5, pytest.approx(1 + 0.2 * 0.5))
    assert third["rerank_score"] == 0.0
    assert top["explanation"] == "Found by exact wording (rank 1) and by meaning (rank 2). Contains the words warranty, repair, defective."


def test_a_weak_partial_word_match_does_not_outrank_what_the_semantic_method_found():
    # "Which machines can cut metal in five directions at once?" shares one generic word, "machines", with the two
    # workshop passages and none with the machinery list, which is the passage that answers it.
    everyday = [
        _chunk("Machines shall be calibrated before cutting any metal part.", 1, [0.6, 0.0, 0.8]),
        _chunk("Five machines are available for cutting trials.", 2, [0.48, 0.6, 0.64]),
        _chunk("2 x 5-axis vertical machining centre. Travels 500 x 400 x 350 mm.", 3, MAINTENANCE, document_type="evidence", document_id=2),
        _chunk("Payment terms are net sixty days.", 4, TIME),
    ]
    query, query_vec = "Which machines can cut metal in five directions at once?", MAINTENANCE
    plain = hybrid_search(everyday, query, query_vec, strategy="hybrid", k=3, **PLAIN_FUSION)
    assert [h["chunk"]["page"] for h in plain] == [2, 1, 3]  # without the rule, the one-word matches come first

    gated = hybrid_search(everyday, query, query_vec, strategy="hybrid", k=3)
    assert [h["chunk"]["page"] for h in gated] == [3, 1, 2]
    assert gated[0]["signal"] == "semantic" and gated[0]["lexical_rank"] is None
    assert all(h["lexical"] == 0.0 and h["signal"] != "lexical" for h in gated[1:])  # no longer claimed as wording matches

    # A passage that really matches on wording is unaffected: three of four content terms, and the best score
    exact = hybrid_search(everyday, "metal part cutting trials", [0.0, 0.0, 0.0], strategy="hybrid", k=2)
    assert exact[0]["chunk"]["page"] == 1 and exact[0]["signal"] == "lexical" and exact[0]["lexical_rank"] == 1
    assert exact[1]["signal"] == "none"  # two of four terms at 63% of the best score is not a wording match

    # The rule is reported, not hidden: a passage can carry a raw BM25 score and still not be a wording match
    assert gated[1]["coverage"] == 1 / 3 and gated[1]["explanation"].startswith("Found by meaning only")


def test_minimum_match_never_fewer_than_two_terms():
    two = [_chunk("Warranty claims within thirty days.", 1, [0.857, 0.514, 0.0]), _chunk("Repair or replace defective items.", 2, REMEDY)]
    # One shared word out of a two-word question is half the terms, but it is below the minimum of two
    hits = hybrid_search(two, "warranty guarantee", [0.6, 0.8, 0.0], strategy="hybrid_rerank", k=2)
    assert all(h["signal"] == "semantic" for h in hits) and hits[0]["chunk"]["page"] == 1
    hits = hybrid_search(two, "warranty claims", [0.6, 0.8, 0.0], strategy="hybrid_rerank", k=2)
    assert hits[0]["chunk"]["page"] == 1 and hits[0]["signal"] == "both" and hits[0]["lexical_rank"] == 1


def test_paraphrase_is_found_by_meaning_when_no_word_matches():
    hits = hybrid_search(POOL, "How long is the guarantee?", [0.6, 0.8, 0.0], strategy="hybrid_rerank", k=2)
    assert hits[0]["chunk"]["text"].startswith("Warranty claims")
    assert hits[0]["signal"] == "semantic" and hits[0]["lexical_rank"] is None and hits[0]["lexical"] == 0.0
    assert hits[0]["explanation"] == "Found by meaning only (rank 1); it uses different words for the same idea."
    assert all(h["signal"] == "semantic" for h in hits)  # "how", "is" and "the" are not evidence of a wording match


def test_question_words_are_not_counted_as_content_but_still_take_part_in_the_wording_match():
    # "When is the certificate valid?" has two content terms, not five
    when = hybrid_search(POOL, "When is the certificate valid?", TIME, strategy="hybrid_rerank", k=5)
    assert when[0]["chunk"]["text"].startswith("Certificate number")
    assert when[0]["matched_terms"] == [("certificate", 1), ("valid", 1)] and when[0]["coverage"] == 1.0
    # "What is the tightest tolerance we can hold on enclosures?" has four; nothing in this pool contains any of them
    hits = hybrid_search(POOL, "What is the tightest tolerance we can hold on enclosures?", [0.0, 0.0, 0.0], strategy="hybrid_rerank", k=5)
    assert hits[0]["matched_terms"] == [] and all(h["signal"] == "none" for h in hits)  # so no passage is claimed as an answer


def test_every_hit_says_why_it_came_back():
    hits = hybrid_search(POOL, "Is our certificate MY-QMS-0142-2024 still valid?", TIME, strategy="hybrid_rerank", k=5)
    top = hits[0]
    assert top["chunk"]["text"].startswith("Certificate number MY-QMS-0142-2024")
    assert top["explanation"] == "Found by exact wording (rank 1) and by meaning (rank 1). Contains the words certificate, valid. Exact match for my-qms-0142-2024."
    assert top["identifiers"] == ["my-qms-0142-2024"]
    # "is" and "our" are not content terms; "still" is one, and the passage does not contain it
    assert top["matched_terms"] == [("certificate", 1), ("qms", 1), ("0142", 1), ("2024", 1), ("valid", 1)] and top["coverage"] == pytest.approx(5 / 6)
    # The reordering score is the fused score plus query coverage plus a bonus for the exact identifier
    assert top["rerank_score"] == pytest.approx(1 + 0.2 * 5 / 6 + 0.15)
    assert set(top) >= {"score", "lexical", "vector", "lexical_rank", "vector_rank", "matched_terms", "coverage", "identifiers", "signal", "rank", "strategy", "explanation", "chunk"}
    assert "embedding" not in top["chunk"]  # vectors stay in the database


def test_identifiers_and_index_text():
    assert identifiers("ISO 9001 and cert MY-QMS-0142-2024, 3,200 units, ±0.01 mm") == ["0.01", "3200", "iso 9001", "my-qms-0142-2024"]
    assert identifiers("achieved tolerance") == []
    chunk = {"text": "Achieved tolerance ±0.01 mm.", "section": "Machinery and Equipment List", "context": "Machine | Tolerance"}
    assert index_text(chunk) == "Machinery and Equipment List\nMachine | Tolerance\nAchieved tolerance ±0.01 mm."
    assert chunk["text"] == "Achieved tolerance ±0.01 mm."  # the passage itself is never altered


def test_filters_narrow_the_search_before_ranking():
    hits = hybrid_search(POOL, "planned maintenance", [0.5, 0.5, 0.707], filters={"document_type": "evidence"}, k=8)
    assert len(hits) == 2 and {h["chunk"]["document_id"] for h in hits} == {2}
    assert hits[0]["chunk"]["text"].startswith("Planned maintenance") and hits[0]["signal"] == "both" and hits[0]["lexical_rank"] == 1
    assert hits[1]["chunk"]["text"].startswith("Certificate number") and hits[1]["signal"] == "semantic"
    hits = hybrid_search(POOL, "planned maintenance", [0.5, 0.5, 0.707], page_filter=1, k=8)
    assert len(hits) == 2 and {h["chunk"]["page"] for h in hits} == {1} and hits[0]["lexical_rank"] == 1
    assert hybrid_search(POOL, "anything", [1.0, 0.0, 0.0], filters={"document_type": "image"}) == []
    assert len(hybrid_search(POOL, "certificate", [1.0, 0.0, 0.0], k=2)) == 2


def test_weak_hits_are_labelled_rather_than_presented_as_matches():
    hits = hybrid_search(POOL, "kitchen sink", [0.0, 0.0, 0.0], strategy="lexical", k=3)
    assert len(hits) == 3 and all(h["signal"] == "none" and h["score"] == 0.0 for h in hits)
    assert hits[0]["explanation"].startswith("Weakly related: neither method ranked it")


# ---------------------------------------------------------------- vectors are never compared across models


def test_passages_are_re_embedded_when_the_model_changes(db: Session):
    from app.services.embeddings import get_embedding_provider

    rows = db.query(Chunk).order_by(Chunk.id).limit(3).all()
    provider = get_embedding_provider()
    assert provider.kind == "semantic"  # the local semantic model, not the hashed fallback
    pool = [{"embedding": None, "embedding_model": "some-older-model", "text": c.chunk_text, "page": c.page_number} for c in rows]
    assert refresh_embeddings(db, rows, pool, provider) == 3
    db.refresh(rows[0])
    assert len(rows[0].embedding) == 384 and rows[0].metadata_["embedding_model"] == provider.name
    assert refresh_embeddings(db, rows, pool, provider) == 0  # a second pass finds nothing to do


def test_embedding_failure_is_reported_not_swallowed(db: Session):
    class Broken:
        name = "broken"

        def embed(self, texts):
            raise RuntimeError("service down")

    rows = db.query(Chunk).limit(1).all()
    with pytest.raises(RetrievalUnavailable, match="The embedding service failed"):
        refresh_embeddings(db, rows, [{"embedding": None, "embedding_model": None, "text": "x", "page": 1}], Broken())


# ---------------------------------------------------------------- the labelled quality check


def test_labelled_check_scores_every_strategy_and_resolves_its_targets(db: Session):
    out = run_retrieval_evaluation(db)
    assert out["queries"] == 38 and out["k"] == 5
    assert out["label"].startswith("Labelled retrieval checks over the synthetic demonstration documents")
    assert out["encoder_is_semantic_model"] is True and out["default_strategy"] == "hybrid_rerank"
    assert set(out["strategies"]) == {"lexical", "semantic", "hybrid", "hybrid_rerank"}
    # Every labelled target must exist in the stored passages, otherwise the numbers would be measuring nothing
    assert out["unresolved_targets"] == []
    for m in out["strategies"].values():
        assert 0.0 <= m["recall_at_k"] <= 1.0 and 0.0 <= m["mrr"] <= 1.0 and 0.0 <= m["ndcg_at_k"] <= 1.0 and 0.0 <= m["top1_rate"] <= 1.0
    # Why both halves are kept: each method alone misses something the other finds
    assert {"q36", "q37"} <= set(out["complementarity"]["missed_by_lexical_found_by_semantic"])
    assert out["complementarity"]["missed_by_semantic_found_by_lexical"]
    # The default is never behind another strategy on recall, rank or top-1, and it is ahead of wording alone on recall
    st = out["strategies"]
    for other in ("lexical", "semantic", "hybrid"):
        assert st["hybrid_rerank"]["recall_at_k"] >= st[other]["recall_at_k"]
        assert st["hybrid_rerank"]["mrr"] >= st[other]["mrr"]
        assert st["hybrid_rerank"]["top1_rate"] >= st[other]["top1_rate"]
    assert st["hybrid_rerank"]["recall_at_k"] > st["lexical"]["recall_at_k"]
    # The everyday-word questions are found by meaning and lost by wording: the fusion must not lose them again
    assert not ({"q36", "q37"} & {f["id"] for f in out["failures"]})
    # What the default misses, it lists; and on this set every remaining miss is a miss under every strategy
    assert {f["id"] for f in out["failures"]} == {"q11", "q38"}
    for f in out["failures"]:
        assert f["query"] and set(f["other_strategies"]) == set(st) and all(v is None for v in f["other_strategies"].values())
    assert len(out["per_query"]) == 38 and all(set(r["rank_by_strategy"]) == set(st) for r in out["per_query"])
    # "How much extra could we make if we ran Saturdays?" has no wording match ("Saturdays" is not "Saturday"):
    # the right passage appears third when wording alone is asked, in stored order, and is not counted as found
    q38 = next(r for r in out["per_query"] if r["id"] == "q38")
    assert q38["rank_by_strategy"]["lexical"]["first_relevant_rank"] is None


def test_evaluation_is_a_pure_function_of_the_pool():
    query = {"id": "t1", "type": "everyday", "query": "When does upkeep happen?"}
    eval_set = {"k": 3, "queries": [{**query, "targets": [{"document": "doc2.pdf", "page": 1, "anchor": "every 500 machine hours"}]}]}
    out = evaluate_strategies(POOL, eval_set, [MAINTENANCE], rrf_k=60)
    assert out["unresolved_targets"] == [] and out["strategies"]["semantic"]["top1_rate"] == 1.0
    # Wording alone has nothing to go on, so it lists passages in stored order; the right one being third is not a hit
    assert out["strategies"]["lexical"]["top1_rate"] == 0.0 and out["strategies"]["lexical"]["recall_at_k"] == 0.0
    assert out["per_query"][0]["rank_by_strategy"]["lexical"]["first_relevant_rank"] is None
    lost = evaluate_strategies(POOL, {"k": 3, "queries": [{**query, "targets": [{"document": "nope.pdf", "page": 9, "anchor": "x"}]}]}, [MAINTENANCE])
    assert lost["unresolved_targets"] == [{"id": "t1", "target": {"document": "nope.pdf", "page": 9, "anchor": "x"}}]


# ---------------------------------------------------------------- who may read what


def test_search_respects_what_a_user_may_read(db: Session):
    owner = db.query(User).filter_by(role="owner").one()
    out = search_evidence(db, owner, "AS9100D aerospace certificate", document_type="evidence", k=25)
    names = {h["chunk"]["document_name"] for h in out["hits"]}
    assert names and "ISO-9001-Certificate-AeroSelatan-demo.pdf" not in names  # another business's private document
    assert out["meta"]["strategy"] == "hybrid_rerank" and out["meta"]["rerank"] is True and out["meta"]["semantic_is_model"] is True
    assert all(h["source"]["document_type"] == "evidence" for h in out["hits"])
    assert all({"page", "sheet", "cells", "locator", "document_id", "document_name", "has_page_image"} <= set(h["source"]) for h in out["hits"])

    admin = db.query(User).filter_by(role="admin").one()
    everything = {h["chunk"]["document_name"] for h in search_evidence(db, admin, "AS9100D aerospace certificate", document_type="evidence", k=25)["hits"]}
    assert "ISO-9001-Certificate-AeroSelatan-demo.pdf" in everything

    only = [d.id for d in db.query(Document).filter(Document.document_name == "Calibration-Register-demo.pdf")]
    assert {h["chunk"]["document_id"] for h in search_evidence(db, owner, "calibration", document_ids=only)["hits"]} == set(only)


# ---------------------------------------------------------------- the API


def test_search_endpoint_returns_explained_hits_with_their_sources(client: TestClient):
    r = client.post("/api/v1/evidence/search", json={"query": "on-time delivery performance", "k": 4, "document_type": "evidence"})
    assert r.status_code == 200
    body = r.json()
    assert body["meta"]["passages_searched"] > 0 and body["meta"]["fusion"] == "Reciprocal rank fusion"
    assert len(body["hits"]) == 4
    top = body["hits"][0]
    assert top["source"]["document_name"] == "Delivery-KPI-2026-demo.pdf" and top["source"]["page"] == 1 and top["source"]["has_page_image"] is True
    assert top["explanation"].startswith("Found by") and top["rank"] == 1 and top["strategy"] == "hybrid_rerank"
    assert "embedding" not in top["chunk"]
    # Strategy and filters are honoured and reported
    lex = client.post("/api/v1/evidence/search", json={"query": "on-time delivery performance", "k": 3, "strategy": "lexical"}).json()
    assert lex["meta"]["strategy"] == "lexical" and lex["meta"]["fusion"] is None and lex["meta"]["semantic"] is None
    assert all(h["vector"] == 0.0 for h in lex["hits"])
    doc_ids = sorted({h["source"]["document_id"] for h in body["hits"]})
    narrowed = client.post("/api/v1/evidence/search", json={"query": "delivery", "k": 6, "document_ids": doc_ids}).json()
    assert narrowed["meta"]["filters"]["document_ids"] == doc_ids
    assert {h["source"]["document_id"] for h in narrowed["hits"]} <= set(doc_ids)


def test_search_rejects_what_it_cannot_answer_honestly(client: TestClient):
    assert client.post("/api/v1/evidence/search", json={"query": "ab"}).status_code == 422
    assert client.post("/api/v1/evidence/search", json={"query": "delivery", "strategy": "guess"}).status_code == 422
    nothing = client.post("/api/v1/evidence/search", json={"query": "delivery", "document_ids": [999999]}).json()
    assert nothing == {"hits": [], "meta": {"passages_searched": 0, "documents_searched": 0, "strategy": None}}


def test_evaluation_endpoint_reports_measured_numbers_with_their_scope(client: TestClient):
    r = client.get("/api/v1/retrieval/evaluation")
    assert r.status_code == 200
    body = r.json()
    assert body["queries"] == 38 and body["corpus"]["passages"] > 0
    assert body["encoder"] == "BAAI/bge-small-en-v1.5 (local semantic model)" and body["encoder_is_semantic_model"] is True
    assert body["label"].startswith("Labelled retrieval checks over the synthetic demonstration documents")
    assert body["strategies"]["hybrid_rerank"]["recall_at_k"] >= body["strategies"]["lexical"]["recall_at_k"]


def test_retrieval_requires_sign_in():
    with TestClient(create_app()) as anonymous:
        assert anonymous.post("/api/v1/evidence/search", json={"query": "delivery performance"}).status_code == 401
        assert anonymous.get("/api/v1/retrieval/evaluation").status_code == 401
