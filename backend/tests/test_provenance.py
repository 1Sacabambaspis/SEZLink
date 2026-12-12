"""Where a readiness requirement's status comes from, and what changing it by hand does.

"Verified" is never a bare statement: it comes from a document a person attached or a passage they confirmed. When
the owner states a status by hand, it is recorded as their own statement, and documents that earlier stood behind
the requirement stop doing so instead of lingering under a different status. The tests leave the data as found."""
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import compute_and_store_readiness, refresh_sme_matches
from app.db import SessionLocal
from app.main import create_app
from app.models import EvidenceRecord, Indicator, SME
from app.seed import ensure_seeded

VERIFIED_WITH_DOCUMENT = "dig_records"  # seeded with a document behind it
NOT_EVIDENCED = "ops_planning"  # seeded as claimed in the profile, with no document


@pytest.fixture(scope="module", autouse=True)
def restored():
    ensure_seeded()
    db = SessionLocal()
    sme = db.query(SME).filter_by(code="SME-0142").one()
    sme_id = sme.id
    before = {
        "records": {r.id: r.evidence_status for r in db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme_id).all()},
        "count": db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme_id).count(),
        "indicator": {
            i.code: (i.verification_status, i.value, i.evidence_document_id, i.evidence_locator, i.origin, i.confirmed_by, i.note)
            for i in db.query(Indicator).filter(Indicator.sme_id == sme_id).all()
        },
    }
    db.close()
    yield
    db = SessionLocal()
    try:
        sme = db.query(SME).filter_by(code="SME-0142").one()
        for rec in db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id).all():
            if rec.id in before["records"]:
                rec.evidence_status = before["records"][rec.id]
        db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id, EvidenceRecord.id.notin_(list(before["records"]))).delete(synchronize_session=False)
        for code, state in before["indicator"].items():
            row = db.query(Indicator).filter(Indicator.sme_id == sme.id, Indicator.code == code).first()
            if row:
                (row.verification_status, row.value, row.evidence_document_id, row.evidence_locator, row.origin, row.confirmed_by, row.note) = state
        db.commit()
        compute_and_store_readiness(db, sme, triggered_by="test_restore")
        refresh_sme_matches(db, sme)
        db.commit()
        assert db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id).count() == before["count"]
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


@pytest.fixture(scope="module")
def sme_id(db: Session) -> int:
    return db.query(SME).filter_by(code="SME-0142").one().id


def _readiness_criterion(client: TestClient, sme_id: int, code: str) -> dict:
    criteria = client.get(f"/api/v1/smes/{sme_id}/readiness").json()["readiness"]["criteria"]
    return next(c for c in criteria if c["code"] == code)


def test_marking_verified_without_any_document_is_refused(client: TestClient, db: Session, sme_id: int):
    r = client.put(f"/api/v1/smes/{sme_id}/indicators", json={"code": NOT_EVIDENCED, "verification_status": "verified", "value": "yes"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "evidence_required"
    db.expire_all()
    row = db.query(Indicator).filter(Indicator.sme_id == sme_id, Indicator.code == NOT_EVIDENCED).one()
    assert row.verification_status != "verified"  # nothing changed


def test_a_status_stated_by_hand_is_the_owners_own_statement(client: TestClient, db: Session, sme_id: int):
    assert _readiness_criterion(client, sme_id, VERIFIED_WITH_DOCUMENT)["status"] == "verified"
    r = client.put(
        f"/api/v1/smes/{sme_id}/indicators",
        json={"code": VERIFIED_WITH_DOCUMENT, "verification_status": "declared", "value": "Sheets are kept at the bench", "note": "Said by the owner"},
    )
    assert r.status_code == 200
    assert r.json()["profile"]["indicators"][VERIFIED_WITH_DOCUMENT]["origin"] == "owner_declared"
    assert all(rec.evidence_status == "superseded" for rec in db.query(EvidenceRecord).filter(EvidenceRecord.criterion_code == VERIFIED_WITH_DOCUMENT).all())
    row = db.query(Indicator).filter(Indicator.sme_id == sme_id, Indicator.code == VERIFIED_WITH_DOCUMENT).one()
    db.refresh(row)
    assert row.evidence_document_id is None and row.confirmed_by
    criterion = _readiness_criterion(client, sme_id, VERIFIED_WITH_DOCUMENT)
    assert criterion["status"] == "declared" and criterion["evidence"] == []


def test_attaching_a_document_records_who_did_it_and_when(client: TestClient, db: Session, sme_id: int):
    sme = db.query(SME).filter_by(code="SME-0142").one()
    doc = sme.documents[0]
    r = client.put(
        f"/api/v1/smes/{sme_id}/indicators",
        json={"code": NOT_EVIDENCED, "verification_status": "verified", "value": "yes", "evidence_document_id": doc.id, "evidence_page": 2},
    )
    assert r.status_code == 200
    rec = db.query(EvidenceRecord).filter(EvidenceRecord.criterion_code == NOT_EVIDENCED).order_by(EvidenceRecord.id.desc()).first()
    db.refresh(rec)
    assert rec.origin == "owner_upload" and rec.evidence_status == "verified" and rec.verification_date == date.today()
    assert rec.document_id == doc.id and rec.page_number == 2 and rec.verified_by
    row = db.query(Indicator).filter(Indicator.sme_id == sme_id, Indicator.code == NOT_EVIDENCED).one()
    db.refresh(row)
    assert row.origin == "owner_upload" and row.verification_status == "verified"
    criterion = _readiness_criterion(client, sme_id, NOT_EVIDENCED)
    assert criterion["status"] == "verified" and criterion["evidence"][0]["origin_label"] == "Uploaded by the business owner"


def test_restating_a_verified_requirement_keeps_its_documents(client: TestClient, db: Session, sme_id: int):
    """Saying "verified" again while updating the note keeps the documents already behind it."""
    r = client.put(f"/api/v1/smes/{sme_id}/indicators", json={"code": NOT_EVIDENCED, "verification_status": "verified", "value": "yes", "note": "Schedule checked"})
    assert r.status_code == 200  # allowed because a verified record is on file from the test above
    criterion = _readiness_criterion(client, sme_id, NOT_EVIDENCED)
    assert criterion["status"] == "verified" and len(criterion["evidence"]) >= 1
