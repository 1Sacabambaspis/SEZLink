"""End-to-end API tests covering authentication, RBAC boundaries, document intelligence, consortium and DOCX export."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture(scope="module")
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c


def test_health_and_public_showcase(client: TestClient):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    pub = client.get("/api/v1/public/showcase")
    assert pub.status_code == 200
    body = pub.json()
    assert body["synthetic"] is True
    assert body["sme"]["code"] == "SME-0142"
    assert len(body["readiness"]["criteria"]) == 24
    assert body["featured_opportunity"]["opportunity"]["code"] == "OPP-0042"
    assert len(body["consortium"]["plans"]) == 3


def test_auth_rbac_and_document_privacy(client: TestClient):
    # Unauthenticated request rejected
    assert client.get("/api/v1/dashboard/overview").status_code == 401

    # Demo owner login
    r = client.post("/api/v1/auth/demo-login", json={"role": "owner"})
    assert r.status_code == 200
    owner_sme_id = r.json()["sme"]["id"]

    # Owner can view own overview & profile
    ov = client.get("/api/v1/dashboard/overview")
    assert ov.status_code == 200
    assert ov.json()["sme"]["id"] == owner_sme_id

    # Owner cannot read another SME's profile or edit rubric settings
    other_id = owner_sme_id + 1
    assert client.get(f"/api/v1/smes/{other_id}").status_code == 403
    assert client.patch("/api/v1/settings/rubric", json={"weights": {"digital": 20, "operational": 20, "quality": 20, "esg": 15, "workforce": 10, "industrial": 15}}).status_code == 403

    # Viewer cannot mutate SME profile
    client.post("/api/v1/auth/demo-login", json={"role": "viewer"})
    assert client.patch(f"/api/v1/smes/{owner_sme_id}", json={"employee_count": 40}).status_code == 403

    # Switch back to owner for remaining tests
    client.post("/api/v1/auth/demo-login", json={"role": "owner"})


def test_opportunities_document_workspace_consortium_and_docx(client: TestClient):
    client.post("/api/v1/auth/demo-login", json={"role": "owner"})

    opps = client.get("/api/v1/opportunities").json()["items"]
    assert len(opps) >= 6
    opp42 = next(o for o in opps if o["code"] == "OPP-0042")

    detail = client.get(f"/api/v1/opportunities/{opp42['id']}").json()
    assert detail["source_document"] is not None
    doc_id = detail["source_document"]["id"]

    # Render page 5 PNG & locate quote
    png = client.get(f"/api/v1/documents/{doc_id}/pages/5")
    assert png.status_code == 200
    assert png.headers["content-type"] == "image/png"
    assert png.content[:4] == b"\x89PNG"

    loc = client.get(f"/api/v1/documents/{doc_id}/locate", params={"page": 5, "phrase": "ISO 9001"})
    assert loc.status_code == 200
    assert len(loc.json()["rects"]) >= 1

    # Ask document (extractive fallback without LLM key)
    ask = client.post(f"/api/v1/documents/{doc_id}/ask", json={"question": "What monthly capacity is required?"})
    assert ask.status_code == 200
    assert ask.json()["method"] == "extractive"
    assert len(ask.json()["citations"]) >= 1

    # Consortium optimization via OR-Tools
    cons = client.post("/api/v1/consortium/optimize", json={"opportunity_id": opp42["id"]})
    assert cons.status_code == 200
    plans = cons.json()["result"]["plans"]
    assert len(plans) == 3
    assert plans[0]["feasibility"] == "feasible"

    # Real DOCX report export
    docx = client.get("/api/v1/reports/readiness.docx")
    assert docx.status_code == 200
    assert docx.content[:2] == b"PK"  # valid ZIP/OOXML header


def test_guided_evidence_upload_suggestions_and_user_confirmation(client: TestClient):
    import pymupdf

    client.post("/api/v1/auth/demo-login", json={"role": "owner"})
    # Build a small real PDF containing a preventive maintenance programme
    doc = pymupdf.open()
    pg = doc.new_page()
    pg.insert_text((60, 72), "Preventive Maintenance Programme 2026\nPlanned maintenance scheduled every 500 machine hours.")
    pdf_bytes = doc.tobytes()
    doc.close()

    # 1. Upload evidence without auto-linking -> suggestions returned, readiness NOT yet auto-verified
    up = client.post(
        "/api/v1/documents/upload",
        data={"document_type": "evidence"},
        files={"file": ("Maintenance-Schedule.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 200
    doc_payload = up.json()["document"]
    sugg = doc_payload["suggestions"]
    assert sugg is not None
    assert sugg["requires_user_confirmation"] is True
    assert any(c["criterion_code"] == "ops_maintenance" for c in sugg["suggested_criteria"])

    # 2. User explicitly confirms the extracted criterion -> readiness recalculates with verified evidence
    conf = client.post(
        f"/api/v1/documents/{doc_payload['id']}/confirm-evidence",
        json={
            "criteria": [
                {
                    "criterion_code": "ops_maintenance",
                    "page_number": 1,
                    "supporting_text": "Planned maintenance scheduled every 500 machine hours.",
                }
            ]
        },
    )
    assert conf.status_code == 200
    assert "ops_maintenance" in conf.json()["linked_criteria"]
    by_code = {c["code"]: c for c in conf.json()["readiness"]["criteria"]}
    assert by_code["ops_maintenance"]["status"] == "verified"

    # Leave the demonstration data as they were found: the other suites count on them.
    from app.api.deps import compute_and_store_readiness, refresh_sme_matches
    from app.db import SessionLocal
    from app.models import Chunk, Document, EvidenceRecord, Indicator, SME

    sme_id = client.get("/api/v1/auth/me").json()["sme"]["id"]
    db = SessionLocal()
    try:
        db.query(Chunk).filter(Chunk.document_id == doc_payload["id"]).delete(synchronize_session=False)
        db.query(EvidenceRecord).filter(EvidenceRecord.document_id == doc_payload["id"]).delete(synchronize_session=False)
        db.query(Indicator).filter(Indicator.sme_id == sme_id, Indicator.code == "ops_maintenance").delete(synchronize_session=False)
        db.query(Document).filter(Document.id == doc_payload["id"]).delete(synchronize_session=False)
        db.commit()
        sme = db.get(SME, sme_id)
        compute_and_store_readiness(db, sme, triggered_by="test_cleanup")
        refresh_sme_matches(db, sme)
        db.commit()
    finally:
        db.close()
