"""Evidence verification: search proposes passages with reasons; a person decides what they mean.

A passage found by search never marks anything as met. A requirement counts as met when the matching engine finds the
business's records verified, or when the owner has read the source and confirmed it. Decisions the engine makes with
numbers (capacity, tolerance) cannot be overridden from a passage. Every decision is recorded with who made it and
from which document. The tests leave the demonstration data as they found it."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import compute_and_store_readiness, refresh_sme_matches
from app.db import SessionLocal
from app.main import create_app
from app.models import EvidenceRecord, Indicator, Requirement, RequirementReview, SME
from app.seed import ensure_seeded


@pytest.fixture(scope="module", autouse=True)
def restored():
    """Put the demonstration data back after the module's decisions: other suites count on the seeded state."""
    ensure_seeded()
    db = SessionLocal()
    sme = db.query(SME).filter_by(code="SME-0142").one()
    before = {
        "evidence": db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id).count(),
        "reviews": db.query(RequirementReview).count(),
        "indicator": {i.code: (i.verification_status, i.value, i.evidence_document_id, i.evidence_locator, i.origin, i.confirmed_by, i.note)
                      for i in db.query(Indicator).filter(Indicator.sme_id == sme.id).all()},
    }
    db.close()
    yield
    db = SessionLocal()
    try:
        sme = db.query(SME).filter_by(code="SME-0142").one()
        db.query(RequirementReview).delete(synchronize_session=False)
        kept = db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id).order_by(EvidenceRecord.id).limit(before["evidence"]).all()
        db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id, EvidenceRecord.id.notin_([e.id for e in kept])).delete(synchronize_session=False)
        for code, state in before["indicator"].items():
            row = db.query(Indicator).filter(Indicator.sme_id == sme.id, Indicator.code == code).first()
            if row:
                (row.verification_status, row.value, row.evidence_document_id, row.evidence_locator, row.origin, row.confirmed_by, row.note) = state
        db.query(Indicator).filter(Indicator.sme_id == sme.id, Indicator.code.notin_(list(before["indicator"]))).delete(synchronize_session=False)
        db.commit()
        compute_and_store_readiness(db, sme, triggered_by="test_restore")
        refresh_sme_matches(db, sme)
        db.commit()
    finally:
        db.close()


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


def _requirement(db: Session, code: str, with_rule: bool) -> tuple[Requirement, int]:
    from app.models import Opportunity

    opp = db.query(Opportunity).filter_by(code=code).one()
    r = next(r for r in db.query(Requirement).filter(Requirement.opportunity_id == opp.id).all() if bool(r.check) is with_rule and r.level == "mandatory")
    return r, opp.id


def _standing(client: TestClient, opp_id: int, requirement_id: int) -> dict:
    detail = client.get(f"/api/v1/opportunities/{opp_id}").json()
    return next(r for r in detail["match"]["requirements"] if r["id"] == requirement_id)


def test_search_then_confirm_turns_review_needed_into_met_after_review(client: TestClient, db: Session):
    requirement, opp_id = _requirement(db, "OPP-0042", with_rule=False)
    before = _standing(client, opp_id, requirement.id)
    assert before["outcome"] == "manual_review" and before["outcome_label"] == "Review needed"

    # 1. Search the business's own documents for passages about this requirement
    found = client.post("/api/v1/evidence/search", json={"query": requirement.requirement_description, "document_type": "evidence", "k": 6}).json()
    assert found["meta"]["passages_searched"] > 0 and found["hits"][0]["explanation"]
    assert all(h["source"]["document_type"] == "evidence" for h in found["hits"])
    top = found["hits"][0]
    assert top["signal"] != "none" and top["source"]["document_name"] and top["source"]["page"]

    # 2. Nothing is met by the search alone
    assert _standing(client, opp_id, requirement.id)["outcome"] == "manual_review"

    # 3. The owner reads the passage and confirms it
    confirmed = client.post("/api/v1/evidence/confirm", json={
        "document_id": top["source"]["document_id"], "chunk_id": top["chunk"]["chunk_id"], "requirement_id": requirement.id,
        "decision": "supports", "note": "Section 2 describes this on every order.",
    })
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["review"]["decision"] == "supports" and body["review"]["reviewed_by"] and "Lim Wei Han" in body["review"]["reviewed_by"]
    assert body["readiness"]["scores"] and body["evidence_id"]

    after = _standing(client, opp_id, requirement.id)
    assert after["outcome"] == "met" and after["outcome_label"] == "Met after review"
    assert "Confirmed by" in after["reason"] and "Section 2 describes this" in after["reason"]
    (ev,) = after["evidence"]
    assert ev["status"] == "human_review" and ev["document_name"] == top["source"]["document_name"] and ev["page"] == top["source"]["page"]
    assert ev["locator"] == top["source"]["locator"] and ev["text"] == top["chunk"]["text"]

    # 4. It is recorded as a person's decision, with its source
    on_file = client.get(f"/api/v1/evidence/requirements/{requirement.id}").json()
    assert on_file["human_review"]["decision"] == "supports" and on_file["met_with_evidence"] is False  # not the engine's "met with evidence"
    assert on_file["requirement"]["confidence_label"] == "No confidence estimate: matched by a wording rule"
    (record,) = [r for r in on_file["records"] if r["id"] == body["evidence_id"]]
    assert record["origin"] == "retrieval_confirmed" and record["status"] == "verified" and record["locator"] == top["source"]["locator"]
    assert record["verification_date"] and record["verified_by"]
    db.expire_all()
    review = db.query(RequirementReview).filter(RequirementReview.requirement_id == requirement.id).one()
    assert review.decision == "supports" and review.document_id == top["source"]["document_id"] and review.evidence_record_id == body["evidence_id"]
    summary = client.get("/api/v1/graph/summary").json()
    assert summary["edges"].get("MEETS_AFTER_REVIEW") == 1  # the decision is now a relationship in the graph


def test_the_latest_decision_wins_and_declining_is_recorded(client: TestClient, db: Session):
    requirement, opp_id = _requirement(db, "OPP-0042", with_rule=False)
    declined = client.post("/api/v1/evidence/review", json={"requirement_id": requirement.id, "decision": "does_not_support", "note": "We do not have a packing line."})
    assert declined.status_code == 200 and declined.json()["review"]["decision"] == "does_not_support"
    after = _standing(client, opp_id, requirement.id)
    assert after["outcome"] == "gap" and after["outcome_label"] == "Not met after review" and "packing line" in after["reason"]
    assert _standing(client, opp_id, requirement.id)["outcome"] == "gap"
    assert client.get(f"/api/v1/evidence/requirements/{requirement.id}").json()["human_review"]["decision"] == "does_not_support"


def test_a_passage_cannot_override_a_rule_the_engine_checks(client: TestClient, db: Session):
    requirement, opp_id = _requirement(db, "OPP-0042", with_rule=True)
    before = _standing(client, opp_id, requirement.id)
    found = client.post("/api/v1/evidence/search", json={"query": requirement.requirement_description, "document_type": "evidence", "k": 3}).json()
    top = found["hits"][0]
    assert before["outcome"] != "manual_review"  # the engine evaluates this one itself, from the business's records
    # Confirming "supports" on a requirement the engine checks with records is refused, with the way forward
    refused = client.post("/api/v1/evidence/confirm", json={
        "document_id": top["source"]["document_id"], "chunk_id": top["chunk"]["chunk_id"], "requirement_id": requirement.id, "decision": "supports",
    })
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "checked_automatically"
    assert "confirm the underlying record" in refused.json()["error"]["message"]
    assert client.post("/api/v1/evidence/review", json={"requirement_id": requirement.id, "decision": "supports"}).status_code == 422
    assert _standing(client, opp_id, requirement.id)["outcome"] == before["outcome"]  # nothing changed
    # Declining is allowed where the engine's own result is not a hard "met": it is a person's statement about their business
    if before["outcome"] not in ("met", "gap"):
        assert client.post("/api/v1/evidence/review", json={"requirement_id": requirement.id, "decision": "does_not_support"}).status_code == 200


def test_a_tender_is_not_evidence_that_a_business_meets_a_requirement(client: TestClient, db: Session):
    requirement, _opp_id = _requirement(db, "OPP-0042", with_rule=False)
    tender = client.post("/api/v1/evidence/search", json={"query": "The Supplier shall", "document_type": "procurement", "k": 1}).json()["hits"][0]
    assert tender["source"]["document_type"] == "procurement"
    refused = client.post("/api/v1/evidence/confirm", json={
        "document_id": tender["source"]["document_id"], "chunk_id": tender["chunk"]["chunk_id"], "requirement_id": requirement.id, "decision": "supports",
    })
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "not_evidence"


def test_confirming_a_passage_for_a_readiness_requirement(client: TestClient, db: Session):
    sme = db.query(SME).filter_by(code="SME-0142").one()
    readiness = client.get(f"/api/v1/smes/{sme.id}/readiness").json()
    before = next(c for c in readiness["readiness"]["criteria"] if c["code"] == "ops_maintenance")
    assert before["status"] == "missing"
    # The planned maintenance schedule is an Excel workbook: its passages are worksheet rows
    found = client.post("/api/v1/evidence/search", json={"query": "planned maintenance service interval for each machine", "document_type": "evidence", "k": 6}).json()
    row = next(h for h in found["hits"] if h["source"]["document_name"] == "Maintenance-Schedule-2026-demo.xlsx")
    # The passage remembers its worksheet, its row and its cells, and nothing pretends there is a page image
    assert row["source"]["sheet"] in ("About", "Machines", "Service log") and row["source"]["row"] and row["source"]["cells"]
    assert row["source"]["locator"]["kind"] == "xlsx"
    assert (row["source"]["locator"]["sheet"], row["source"]["locator"]["row"], row["source"]["locator"]["cells"]) == (row["source"]["sheet"], row["source"]["row"], row["source"]["cells"])
    assert row["source"]["has_page_image"] is False
    where = row["source"]["locator"]

    confirmed = client.post("/api/v1/evidence/confirm", json={
        "document_id": row["source"]["document_id"], "chunk_id": row["chunk"]["chunk_id"], "criterion_code": "ops_maintenance", "decision": "supports",
    })
    assert confirmed.status_code == 200, confirmed.text
    after = next(c for c in confirmed.json()["readiness"]["criteria"] if c["code"] == "ops_maintenance")
    assert after["status"] == "verified" and after["demonstrated"] > before["demonstrated"]
    db.expire_all()
    indicator = db.query(Indicator).filter(Indicator.sme_id == sme.id, Indicator.code == "ops_maintenance").one()
    assert indicator.verification_status == "verified" and indicator.origin == "retrieval_confirmed" and indicator.confirmed_by
    assert indicator.evidence_locator == where and indicator.evidence_document_id == row["source"]["document_id"]
    # A readiness requirement can only be confirmed from a passage, not declined from one
    assert client.post("/api/v1/evidence/confirm", json={
        "document_id": row["source"]["document_id"], "chunk_id": row["chunk"]["chunk_id"], "criterion_code": "ops_maintenance", "decision": "does_not_support",
    }).status_code == 422
    # The graph now shows the business meeting that readiness requirement, by the owner's confirmation
    assert client.get("/api/v1/graph/gaps/ops_maintenance/closers").json()["your_status"] == "met"


def test_confirm_rejects_malformed_and_unauthorised_requests(client: TestClient, db: Session):
    requirement, _opp_id = _requirement(db, "OPP-0042", with_rule=False)
    hit = client.post("/api/v1/evidence/search", json={"query": "calibration register", "k": 1}).json()["hits"][0]
    doc_id, chunk_id = hit["source"]["document_id"], hit["chunk"]["chunk_id"]
    assert client.post("/api/v1/evidence/confirm", json={"document_id": doc_id, "chunk_id": chunk_id}).status_code == 422  # no target
    assert client.post("/api/v1/evidence/confirm", json={"document_id": doc_id, "chunk_id": chunk_id, "requirement_id": requirement.id, "criterion_code": "q_iso9001"}).status_code == 422
    assert client.post("/api/v1/evidence/confirm", json={"document_id": 999999, "chunk_id": chunk_id, "requirement_id": requirement.id}).status_code == 404
    assert client.post("/api/v1/evidence/confirm", json={"document_id": doc_id, "chunk_id": 999999, "requirement_id": requirement.id}).status_code == 404
    assert client.post("/api/v1/evidence/confirm", json={"document_id": doc_id, "chunk_id": chunk_id, "criterion_code": "not_a_criterion"}).status_code == 422
    assert client.post("/api/v1/evidence/review", json={"requirement_id": 999999}).status_code == 404
    with TestClient(create_app()) as viewer:
        viewer.post("/api/v1/auth/demo-login", json={"role": "viewer"})
        assert viewer.post("/api/v1/evidence/review", json={"requirement_id": requirement.id}).status_code == 403
        assert viewer.post("/api/v1/evidence/confirm", json={"document_id": doc_id, "chunk_id": chunk_id, "requirement_id": requirement.id}).status_code == 403
        assert viewer.get("/api/v1/evidence/requirements/999999").status_code == 404
    with TestClient(create_app()) as anonymous:
        assert anonymous.post("/api/v1/evidence/search", json={"query": "calibration"}).status_code == 401
        assert anonymous.post("/api/v1/evidence/review", json={"requirement_id": requirement.id}).status_code == 401
