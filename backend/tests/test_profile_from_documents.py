"""Business details read from a supplier profile, and tables read from a PDF.

A supplier or company profile is one of the files a business owns. Its staff count, location, registration number,
year established and monthly capacity are read as suggestions with the wording and the place each came from. They
reach the business profile only when the owner confirms them, and each keeps the file and page it was confirmed from
until the owner types over it. A PDF table is read row by row, so a search hit can point at one row. The tests leave
the data as they found it."""
from __future__ import annotations

import pytest
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import compute_and_store_readiness, refresh_sme_matches
from app.db import SessionLocal
from app.main import create_app
from app.models import Capability, Certification, Chunk, Document, EvidenceRecord, SME, User
from app.seed import ensure_seeded
from app.services.di import read_document
from app.services.di.canonical import describe_locator
from app.services.documents import chunk_document

PROFILE_FIELDS = ("employee_count", "district", "registration_number", "year_established", "capacity_value", "capacity_unit", "profile_sources")
TABLE = [
    ["Asset ID", "Machine", "Tolerance", "Location", "Year"],
    ["CNC-01", "5-axis machining centre", "±0.01 mm", "Bay 1", "2021"],
    ["CMM-02", "Coordinate measuring machine", "±0.002 mm", "Lab", "2020"],
    ["LAT-03", "CNC lathe", "±0.02 mm", "Bay 2", "2019"],
]


def _table_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 60), "3. Machinery and equipment", fontsize=12)
    cols, rows_y = [60, 150, 300, 420, 520], [80, 104, 128, 152, 176]
    for y in rows_y:
        page.draw_line((60, y), (540, y))
    for x in cols:
        page.draw_line((x, 80), (x, 176))
    for r, row in enumerate(TABLE):
        for c, text in enumerate(row):
            page.insert_text((cols[c] + 4, rows_y[r] + 16), text, fontsize=9)
    page.insert_text((60, 210), "All machines are maintained under a planned maintenance schedule.", fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def _profile_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    for text, y, size in [
        ("SUPPLIER PROFILE", 60, 16),
        ("TepatTek Precision Sdn Bhd", 84, 13),
        ("Company registration no. 201901012345 (ROC). Incorporated in 2010.", 108, 10),
        ("We are a precision machining company located in Senai, Johor, with 85 employees", 124, 10),
        ("and a covered production area of 6,000 square feet.", 138, 10),
        ("Stated monthly capacity: 8,000 units per month, across two shifts.", 158, 10),
        ("Certifications: ISO 9001:2015 (certificate no. MY-Q-2024-118).", 178, 10),
        ("On-time delivery for 2025: 96 percent.", 194, 10),
    ]:
        page.insert_text((60, y), text, fontsize=size)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture(scope="module", autouse=True)
def restored():
    ensure_seeded()
    db = SessionLocal()
    sme = db.query(SME).filter_by(code="SME-0142").one()
    first_doc = db.query(Document.id).order_by(Document.id.desc()).first()[0]
    state = {f: getattr(sme, f) for f in PROFILE_FIELDS}
    certs = {c.id: (c.verification_status, c.evidence_document_id, c.evidence_locator, c.certificate_no, c.origin, c.confirmed_by) for c in sme.certifications}
    caps = {c.id for c in sme.capabilities}
    records = {r.id: r.evidence_status for r in db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id).all()}
    sme_id = sme.id
    db.close()
    yield
    db = SessionLocal()
    try:
        sme = db.query(SME).filter_by(code="SME-0142").one()
        new_docs = [d.id for d in db.query(Document.id).filter(Document.id > first_doc).all()]
        db.query(EvidenceRecord).filter(EvidenceRecord.document_id.in_(new_docs)).delete(synchronize_session=False)
        db.query(Chunk).filter(Chunk.document_id.in_(new_docs)).delete(synchronize_session=False)
        db.query(Document).filter(Document.id.in_(new_docs)).delete(synchronize_session=False)
        db.query(Capability).filter(Capability.sme_id == sme.id, Capability.id.notin_(caps)).delete(synchronize_session=False)
        for cert in list(sme.certifications):
            if cert.id in certs:
                (cert.verification_status, cert.evidence_document_id, cert.evidence_locator, cert.certificate_no, cert.origin, cert.confirmed_by) = certs[cert.id]
            else:
                db.delete(cert)
        for f, value in state.items():
            setattr(sme, f, value)
        for rec in db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id).all():
            if rec.id in records and rec.evidence_status != records[rec.id]:
                rec.evidence_status = records[rec.id]
        db.commit()
        compute_and_store_readiness(db, sme, triggered_by="test_restore")
        refresh_sme_matches(db, sme)
        db.commit()
    finally:
        db.close()


@pytest.fixture(scope="module")
def client():
    app = create_app()
    with TestClient(app) as c:
        c.post("/api/v1/auth/demo-login", json={"role": "owner"})
        yield c


@pytest.fixture(scope="module")
def db() -> Session:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="module")
def sme_id(client: TestClient) -> int:
    return client.get("/api/v1/auth/me").json()["sme"]["id"]


def _upload(client: TestClient, name: str, data: bytes) -> dict:
    r = client.post("/api/v1/documents/upload", data={"document_type": "evidence"}, files={"file": (name, data, "application/pdf")})
    assert r.status_code == 200, r.text
    return r.json()["document"]


def _profile(client: TestClient, sme_id: int) -> dict:
    return client.get(f"/api/v1/smes/{sme_id}").json()


def test_a_ruled_table_in_a_pdf_is_read_as_rows_with_their_own_places(tmp_path):
    path = tmp_path / "machines.pdf"
    path.write_bytes(_table_pdf())
    res = read_document(path, "machines.pdf", "evidence")
    page = res.extracted["pages"][0]
    assert [b["type"] for b in page["blocks"]] == ["paragraph", "table_row", "table_row", "table_row", "table_row", "paragraph"]
    # Each row keeps every cell whole (the last column is too narrow for its text) and the box it occupies on the page
    assert [b["text"] for b in page["blocks"][1:5]] == [" | ".join(row) for row in TABLE]
    header, second = page["blocks"][1], page["blocks"][2]
    assert (header["table"], header["row"]) == (0, 0) and (second["table"], second["row"]) == (0, 1)
    assert set(second["locator"]) == {"kind", "page", "table", "row", "bbox"} and second["locator"]["page"] == 1 and len(second["locator"]["bbox"]) == 4
    assert describe_locator(second["locator"]) == "page 1, table 1, row 2"
    # The table's wording is not read a second time as a passage, and the sentences around it still are
    assert [b["text"] for b in page["blocks"] if b["type"] == "paragraph"] == ["3. Machinery and equipment", "All machines are maintained under a planned maintenance schedule."]
    assert res.structure["tables"] == [{"page": 1, "index": 0, "rows": 4}]
    chunks = chunk_document(res.extracted)
    assert [c["kind"] for c in chunks] == ["paragraph", "table_row", "table_row", "table_row", "table_row", "paragraph"]  # one passage per row


def test_a_page_without_a_table_is_read_as_before(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_textbox(pymupdf.Rect(60, 72, 520, 112), "2.1 The Supplier shall hold a valid ISO 9001 certificate issued by an accredited body.")
    doc.new_page().insert_textbox(pymupdf.Rect(60, 72, 520, 112), "3.1 Prices shall remain firm for twelve months.")
    path = tmp_path / "plain.pdf"
    doc.save(str(path))
    doc.close()
    res = read_document(path, "plain.pdf", "procurement")
    assert res.structure["tables"] == [] and all(b["type"] == "paragraph" for p in res.extracted["pages"] for b in p["blocks"])
    assert [b["paragraph"] for p in res.extracted["pages"] for b in p["blocks"]] == [0, 0]


def test_a_search_hit_can_point_at_one_row_of_a_table(client: TestClient):
    doc = _upload(client, "Machinery-List.pdf", _table_pdf())
    assert doc["processing_status"] == "ready" and doc["document_structure"]["tables"] == [{"page": 1, "index": 0, "rows": 4}]
    found = client.post("/api/v1/evidence/search", json={"query": "coordinate measuring machine", "k": 5}).json()
    hit = next(h for h in found["hits"] if h["source"]["document_id"] == doc["id"])
    assert (hit["source"]["locator"]["table"], hit["source"]["locator"]["row"]) == (0, 2)
    assert "CMM-02" in hit["chunk"]["text"] and "2020" in hit["chunk"]["text"] and hit["chunk"]["text"].endswith("2020")  # the whole row, nothing cut


def test_a_supplier_profile_is_recognised_and_its_details_are_read_with_their_place(client: TestClient):
    doc = _upload(client, "Supplier-Profile-TepatTek.pdf", _profile_pdf())
    sugg = doc["suggestions"]
    assert sugg["detected_type"] == "supplier_profile" and "6 business detail(s)" in sugg["summary"]
    facts = {f["field"]: f for f in sugg["profile_facts"]}
    assert {k: (facts[k]["value"], facts[k]["unit"]) for k in ("capacity_value", "ops_delivery_kpi", "employee_count", "district", "registration_number", "year_established")} == {
        "capacity_value": (8000, "units/month"), "ops_delivery_kpi": ("96%", "%"), "employee_count": (85, "employees"),
        "district": ("Senai", None), "registration_number": ("201901012345", None), "year_established": (2010, None),
    }
    # Nothing is confirmed by being read, and every detail says where it was read from
    assert sugg["requires_user_confirmation"] is True and all(f["confirmed"] is False and f["page"] == 1 and f["quote"] and f["locator"] for f in facts.values())
    assert facts["employee_count"]["quote"].endswith("with 85 employees") and set(facts["employee_count"]["locator"]) >= {"kind", "page", "paragraph"}
    cert = sugg["certifications"][0]
    assert (cert["standard"], cert["certificate_no"], cert["page"]) == ("ISO 9001", "MY-Q-2024-118", 1)


def test_confirmed_details_reach_the_profile_with_the_file_and_page_they_came_from(client: TestClient, sme_id: int, db: Session):
    doc = _upload(client, "Supplier-Profile-TepatTek.pdf", _profile_pdf())
    facts = {f["field"]: f for f in doc["suggestions"]["profile_facts"]}
    take = [f for f in doc["suggestions"]["profile_facts"] if f["field"] in ("employee_count", "district", "registration_number", "year_established", "capacity_value")]
    r = client.post(
        f"/api/v1/documents/{doc['id']}/confirm-evidence",
        json={
            "facts": [
                {"field": f["field"], "value": f["value"], "unit": f.get("unit"), "page_number": f["page"], "locator": f["locator"], "supporting_text": f["quote"]}
                for f in take
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert sorted(r.json()["facts"]) == ["capacity_value", "district", "employee_count", "registration_number", "year_established"]
    profile = _profile(client, sme_id)
    assert (profile["employee_count"], profile["district"], profile["registration_number"], profile["year_established"], profile["capacity_value"], profile["capacity_unit"]) == (
        85, "senai", "201901012345", 2010, 8000.0, "units/month"
    )
    sources = profile["profile_sources"]
    assert set(sources) == {"capacity_value", "district", "employee_count", "registration_number", "year_established"}
    staff = sources["employee_count"]
    assert (staff["document_id"], staff["document_name"], staff["page"], staff["origin"]) == (doc["id"], "Supplier-Profile-TepatTek.pdf", 1, "document_confirmed")
    assert staff["locator"] == facts["employee_count"]["locator"] and staff["text"] == facts["employee_count"]["quote"]
    actor = db.query(User).filter(User.role == "owner").first().name
    assert staff["confirmed_by"] == actor and staff["confirmed_at"]
    # The on-time delivery figure was not ticked, so it is not on the profile
    assert "ops_delivery_kpi" not in sources
    audit = client.get("/api/v1/audit").json()["items"][0]
    assert audit["action"] == "confirm_extracted_evidence" and "business details: monthly capacity, staff count, location, registration number, year established" in audit["summary"]


def test_typing_over_a_confirmed_detail_drops_the_record_of_where_it_came_from(client: TestClient, sme_id: int):
    r = client.patch(f"/api/v1/smes/{sme_id}", json={"employee_count": 90})
    assert r.status_code == 200, r.text
    sources = r.json()["profile_sources"]
    assert "employee_count" not in sources and {"capacity_value", "district", "registration_number", "year_established"} <= set(sources)
    assert r.json()["employee_count"] == 90
    audit = client.get("/api/v1/audit").json()["items"][0]
    assert audit["action"] == "update_profile" and "now typed by hand, no longer read from a file: staff count" in audit["summary"]


def test_a_detail_the_profile_cannot_hold_is_refused_and_nothing_changes(client: TestClient, sme_id: int):
    before = _profile(client, sme_id)
    doc = _upload(client, "Supplier-Profile-TepatTek.pdf", _profile_pdf())
    bad = client.post(f"/api/v1/documents/{doc['id']}/confirm-evidence", json={"facts": [{"field": "district", "value": "Atlantis"}]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_fact" and bad.json()["error"]["field"] == "district"
    assert "not one of the districts" in bad.json()["error"]["message"]
    not_a_detail = client.post(f"/api/v1/documents/{doc['id']}/confirm-evidence", json={"facts": [{"field": "unit_cost", "value": 5}]})
    assert not_a_detail.status_code == 422 and "is not a business detail" in not_a_detail.json()["error"]["message"]
    absurd = client.post(f"/api/v1/documents/{doc['id']}/confirm-evidence", json={"facts": [{"field": "employee_count", "value": "about eighty-five"}]})
    assert absurd.status_code == 422 and "whole number" in absurd.json()["error"]["message"]
    after = _profile(client, sme_id)
    assert {k: after[k] for k in ("district", "employee_count", "unit_cost", "profile_sources")} == {k: before[k] for k in ("district", "employee_count", "unit_cost", "profile_sources")}


def test_a_certificate_confirmed_from_a_file_keeps_its_place(client: TestClient, sme_id: int, db: Session):
    doc = _upload(client, "Supplier-Profile-TepatTek.pdf", _profile_pdf())
    cert = doc["suggestions"]["certifications"][0]
    r = client.post(
        f"/api/v1/documents/{doc['id']}/confirm-evidence",
        json={"certifications": [{"standard": cert["standard"], "certification_name": cert["certification_name"], "certificate_no": cert["certificate_no"],
                                  "page_number": cert["page"], "locator": cert["locator"]}]},
    )
    assert r.status_code == 200, r.text
    db.expire_all()
    row = db.query(Certification).filter(Certification.sme_id == sme_id, Certification.standard == "ISO 9001").one()
    assert row.evidence_document_id == doc["id"] and row.evidence_locator == cert["locator"] and row.confirmed_by
    # The opportunity page reads that place: the certificate no longer says "No page reference"
    match = client.post("/api/v1/matching/analyze", json={"opportunity_id": 4, "sme_id": sme_id}).json()["match"]
    iso = next(x for x in match["requirements"] if "ISO 9001" in x["name"])
    assert iso["outcome"] == "met"
    assert iso["evidence"] == [{"document_id": doc["id"], "document_name": "Supplier-Profile-TepatTek.pdf", "page": None, "locator": cert["locator"], "status": "verified"}]
    assert cert["locator"]["page"] == 1  # a place in the file, which the opportunity page shows instead of "No page reference"
