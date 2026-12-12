"""Document intake through the API: what each uploaded file is read with, what the processing steps really did, and
what stays unconfirmed until a person reviews it. With no reading service connected, the files the local reader cannot
read are refused with an explanation rather than stored as if they had been processed."""
from __future__ import annotations

import datetime
import io
from typing import Any

import pymupdf
import pytest
from docx import Document as make_docx
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.db import SessionLocal
from app.main import create_app
from app.models import Chunk, Document, Match, Opportunity, Requirement, SME
from app.seed import ensure_seeded


@pytest.fixture(scope="module", autouse=True)
def cleaned():
    """Remove what this module uploads, so the other suites keep counting the seeded documents."""
    ensure_seeded()
    db = SessionLocal()
    first_id = (db.query(Document.id).order_by(Document.id.desc()).first() or [0])[0]
    first_opp = (db.query(Opportunity.id).order_by(Opportunity.id.desc()).first() or [0])[0]
    db.close()
    yield
    db = SessionLocal()
    try:
        new_docs = [d.id for d in db.query(Document.id).filter(Document.id > first_id).all()]
        new_opps = [o.id for o in db.query(Opportunity.id).filter(Opportunity.id > first_opp).all()]
        db.query(Match).filter(Match.opportunity_id.in_(new_opps)).delete(synchronize_session=False)
        db.query(Requirement).filter(Requirement.opportunity_id.in_(new_opps)).delete(synchronize_session=False)
        db.query(Opportunity).filter(Opportunity.id.in_(new_opps)).delete(synchronize_session=False)
        db.query(Chunk).filter(Chunk.document_id.in_(new_docs)).delete(synchronize_session=False)
        db.query(Document).filter(Document.id.in_(new_docs)).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


@pytest.fixture(scope="module")
def client():
    app = create_app()
    with TestClient(app) as c:
        c.post("/api/v1/auth/demo-login", json={"role": "owner"})
        yield c


XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _xlsx_bytes() -> bytes:
    wb = Workbook()
    about = wb.active
    about.title = "About"
    about.append(["Planned maintenance schedule 2026"])
    about.append(["Preventive maintenance is planned for every machine at a fixed interval."])
    ws = wb.create_sheet("Machines")
    ws.append(["Asset ID", "Machine", "Service interval", "Last service", "Next service due"])
    ws.append(["CNC-01", "5-axis vertical machining centre", "500 hours", datetime.date(2026, 11, 2), datetime.date(2026, 12, 20)])
    ws.append(["LAT-01", "CNC lathe with live tooling", "1,000 hours", datetime.date(2026, 10, 30), datetime.date(2027, 2, 4)])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 72), "2. Supplier requirements")
    page.insert_textbox(pymupdf.Rect(60, 92, 520, 132), "2.1 The Supplier shall hold a valid ISO 9001 certificate issued by an accredited certification body.")
    page.insert_textbox(pymupdf.Rect(60, 142, 520, 182), "2.2 The Supplier shall sustain a production capacity of not fewer than 1,000 units per month.")
    page.insert_textbox(pymupdf.Rect(60, 192, 520, 232), "2.3 On-time delivery of 95% or better is expected over the previous twelve months.")
    data = doc.tobytes()
    doc.close()
    return data


def _upload(client: TestClient, name: str, data: bytes, mime: str, document_type: str = "evidence") -> dict:
    r = client.post("/api/v1/documents/upload", data={"document_type": document_type}, files={"file": (name, data, mime)})
    assert r.status_code == 200, r.text
    return r.json()["document"]


def test_excel_workbook_is_read_with_its_cells_and_stays_unconfirmed(client: TestClient):
    sme_id = client.get("/api/v1/auth/me").json()["sme"]["id"]
    before_upload = {c["code"]: (c["status"], c["demonstrated"]) for c in client.get(f"/api/v1/smes/{sme_id}/readiness").json()["readiness"]["criteria"]}
    doc = _upload(client, "Maintenance-Schedule.xlsx", _xlsx_bytes(), XLSX_MIME)
    assert doc["sme_id"] == sme_id

    assert doc["document_type"] == "evidence" and doc["is_demo"] is False and doc["source_kind"] == "xlsx"
    assert doc["processing_status"] == "ready" and doc["page_count"] == 2  # one page unit per worksheet
    assert doc["reader"] == {"engine": "local", "engine_label": "Local document reader", "model": "openpyxl", "models_used": [], "ocr_confidence": None, "fallback": None}
    assert [(s["name"], s["data_rows"]) for s in doc["sheets"]] == [("About", 0), ("Machines", 2)]
    assert doc["page_images"] is None  # a worksheet has no page image, and nothing pretends otherwise
    # The processing steps are the ones that ran, each with its measured time
    steps = {s["step"]: s for s in doc["progress"]["steps"]}
    assert list(steps) == ["extract", "chunk", "embed", "store", "requirements", "validate"]
    assert all(s["status"] == "done" and s["seconds"] >= 0 for s in steps.values())
    assert steps["extract"]["detail"] == "Local document reader · openpyxl · 2 worksheets · 0 table(s)"
    assert steps["chunk"]["detail"] == "4 passages, each with its source reference"
    assert "local semantic model" in steps["embed"]["detail"]
    assert "awaiting owner review" in steps["requirements"]["detail"]
    # What was extracted is a suggestion with its source cells, and nothing is verified by it
    sugg = doc["suggestions"]
    assert sugg["detected_type"] == "maintenance_schedule" and sugg["requires_user_confirmation"] is True
    (criterion,) = [c for c in sugg["suggested_criteria"] if c["criterion_code"] == "ops_maintenance"]
    assert criterion["confirmed"] is False and criterion["page"] == 1
    assert criterion["locator"] == {"kind": "xlsx", "page": 1, "sheet": "About", "row": 1, "cells": "A1"}  # the title row of the About sheet
    # Uploading and extracting changes no readiness score: the suggestion is not evidence until the owner confirms it
    readiness = client.get(f"/api/v1/smes/{doc['sme_id']}/readiness").json()["readiness"]
    after_upload = {c["code"]: (c["status"], c["demonstrated"]) for c in readiness["criteria"]}
    assert after_upload == before_upload

    # The worksheet is shown as rows with their cell ranges
    sheet = client.get(f"/api/v1/documents/{doc['id']}/sheets/2").json()
    assert sheet["sheet"] == "Machines" and sheet["columns"] == ["Asset ID", "Machine", "Service interval", "Last service", "Next service due"]
    assert [(r["row"], r["cells"]) for r in sheet["rows"]] == [(1, "A1:E1"), (2, "A2:E2"), (3, "A3:E3")]
    assert sheet["rows"][1]["values"][3:] == ["2026-11-02", "2026-12-20"]
    # The row read as the header keeps each column name in its own cell, so the viewer can line the names up with the rows
    assert sheet["header_row"] == 1 and sheet["rows"][0]["kind"] == "sheet_header"
    assert sheet["rows"][0]["cells_detail"] == [[1, "Asset ID"], [2, "Machine"], [3, "Service interval"], [4, "Last service"], [5, "Next service due"]]
    assert sheet["rows"][2]["kind"] == "sheet_row" and sheet["rows"][2]["cells_detail"][1] == [2, "CNC lathe with live tooling"]
    assert client.get(f"/api/v1/documents/{doc['id']}/sheets/9").status_code == 400
    assert client.get(f"/api/v1/documents/{doc['id']}/pages/1").status_code == 400  # no page images for a workbook
    assert client.get(f"/api/v1/documents/{doc['id']}").json()["sheets"] == doc["sheets"]

    # Search finds its rows, with the worksheet, the row and the cells each one came from
    found = client.post("/api/v1/evidence/search", json={"query": "service interval CNC lathe", "k": 5}).json()
    row = next(h for h in found["hits"] if h["source"]["document_id"] == doc["id"])
    assert (row["source"]["sheet"], row["source"]["row"], row["source"]["cells"]) == ("Machines", 3, "A3:E3")
    assert "CNC lathe with live tooling" in row["chunk"]["text"] and "Service interval: 1,000 hours" in row["chunk"]["text"]
    # What the upload reported is what is stored: reopening the file later shows the same steps, none back on "pending"
    assert client.get(f"/api/v1/documents/{doc['id']}").json()["progress"] == doc["progress"]


def test_worksheet_rows_keep_their_own_cells_when_a_row_has_gaps(client: TestClient):
    wb = Workbook()
    ws = wb.active
    ws.title = "Stock"
    ws.append(["Part", "Qty", "Location"])
    ws.append(["Bolt M8", None, "Rack A2"])
    out = io.BytesIO()
    wb.save(out)
    doc = _upload(client, "Stock.xlsx", out.getvalue(), XLSX_MIME)
    sheet = client.get(f"/api/v1/documents/{doc['id']}/sheets/1").json()
    assert sheet["header_row"] == 1
    header, row = sheet["rows"]
    assert header["kind"] == "sheet_header" and header["cells"] == "A1:C1"
    assert header["cells_detail"] == [[1, "Part"], [2, "Qty"], [3, "Location"]]
    assert row["kind"] == "sheet_row" and row["cells"] == "A2:C2" and row["values"] == ["Bolt M8", "Rack A2"]
    assert row["cells_detail"] == [[1, "Bolt M8"], [3, "Rack A2"]]  # the empty cell is left out, not shifted across


def test_every_processing_step_is_stored_as_it_ran(client: TestClient):
    """The step strip is drawn from what is stored, not from memory: a finished document must not look half done later."""
    uploaded = _upload(client, "Supplier-Requirements.pdf", _pdf_bytes(), "application/pdf", document_type="procurement")
    stored = client.get(f"/api/v1/documents/{uploaded['id']}").json()
    assert stored["processing_status"] == "ready" and stored["progress"]["error"] is None
    steps = {s["step"]: s for s in stored["progress"]["steps"]}
    assert list(steps) == ["extract", "chunk", "embed", "store", "requirements", "validate"]
    assert [s["status"] for s in steps.values()] == ["done"] * 6
    assert all(s["seconds"] is not None and s["seconds"] >= 0 for s in steps.values())
    # The details written after a step's own commit are stored with it
    assert steps["extract"]["detail"] == "Local document reader · pymupdf · 1 page · 0 table(s)"
    assert steps["chunk"]["detail"] == f"{len(stored['passages'])} passages, each with its source reference"
    assert steps["store"]["detail"] == f"{len(stored['passages'])} passages"
    assert steps["requirements"]["detail"].startswith(f"{len(stored['requirements'])} requirements (wording rules); ")
    assert "0 with measured word confidence" in steps["requirements"]["detail"]
    # The last step's detail is written after that step was stored, so it is the one most easily lost
    rules = sum(1 for r in stored["requirements"] if r.get("check"))
    assert rules > 0 and steps["validate"]["detail"] == f"{rules} machine rules attached, 0 quotations unmatched"
    assert stored["progress"] == uploaded["progress"]
    # A note raised while reading the document (here: no language model is connected) is stored with the steps
    notes = stored["progress"]["notes"]
    assert notes == uploaded["progress"]["notes"] and notes and all(n["status"] == "warning" for n in notes)


def test_a_step_that_fails_is_stored_as_failed_with_the_steps_that_ran_before_it(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    import app.services.pipeline as pipeline_module

    def cannot_chunk(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        raise ValueError("The passages could not be built from this file.")

    monkeypatch.setattr(pipeline_module, "chunk_document", cannot_chunk)
    r = client.post("/api/v1/documents/upload", data={"document_type": "procurement"}, files={"file": ("Tender.pdf", _pdf_bytes(), "application/pdf")})
    assert r.status_code == 422 and r.json()["error"]["step"] == "chunk"
    stored = client.get(f"/api/v1/documents/{r.json()['error']['document_id']}").json()
    assert stored["processing_status"] == "failed" and "could not be built" in stored["progress"]["error"]
    steps = {s["step"]: s for s in stored["progress"]["steps"]}
    assert steps["extract"]["status"] == "done" and steps["extract"]["detail"] == "Local document reader · pymupdf · 1 page · 0 table(s)"
    assert steps["chunk"]["status"] == "failed" and "could not be built" in steps["chunk"]["detail"]
    assert [steps[name]["status"] for name in ("embed", "store", "requirements", "validate")] == ["pending"] * 4
    assert stored["progress"]["notes"] == []


def test_word_file_is_read_by_paragraph(client: TestClient):
    d = make_docx()
    d.add_heading("Inspection and Test Procedure QP-08", level=1)
    d.add_paragraph("This procedure sets out incoming, in-process and final inspection for machined parts.")
    d.add_paragraph("Lot traceability: material heat numbers are recorded against each work order.")
    out = io.BytesIO()
    d.save(out)
    doc = _upload(client, "QP-08.docx", out.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert doc["source_kind"] == "docx" and doc["page_count"] is None and doc["page_images"] is None
    assert doc["reader"]["model"] == "python-docx"
    assert doc["progress"]["steps"][0]["detail"] == "Local document reader · python-docx · unpaginated · 0 table(s)"
    found = client.post("/api/v1/evidence/search", json={"query": "lot traceability material heat numbers", "k": 3}).json()
    hit = next(h for h in found["hits"] if h["source"]["document_id"] == doc["id"])
    assert hit["source"]["page"] is None and hit["source"]["locator"] == {"kind": "docx", "paragraphs": [1, 2, 3]}  # the passage spans three paragraphs
    assert {c["criterion_code"] for c in doc["suggestions"]["suggested_criteria"]} >= {"q_control_plan", "cap_traceability"}


def test_a_tender_reports_how_it_was_read_and_quotes_its_source(client: TestClient):
    doc = _upload(client, "Supplier-Requirements.pdf", _pdf_bytes(), "application/pdf", document_type="procurement")
    assert doc["document_type"] == "procurement" and doc["source_kind"] == "pdf" and doc["page_count"] == 1 and doc["page_images"] == "pdf"
    assert doc["reader"]["engine"] == "local" and doc["reader"]["model"] == "pymupdf" and doc["reader"]["ocr_confidence"] is None
    assert doc["extraction_method"] == "rules" and doc["suggestions"] is None
    assert doc["progress"]["steps"][0]["detail"] == "Local document reader · pymupdf · 1 page · 0 table(s)"
    steps = {s["step"]: s for s in doc["progress"]["steps"]}
    assert "wording rules" in steps["requirements"]["detail"] and "0 with measured word confidence" in steps["requirements"]["detail"]
    assert len(doc["requirements"]) == 3 and all(r["quote_verified"] for r in doc["requirements"])
    for r in doc["requirements"]:
        # Found by a wording rule: the quotation is real, and no confidence number is invented for it
        assert r["source_page"] == 1 and r["confidence"] is None and r["ocr_confidence"] is None and r["confidence_source"] is None
        assert r["confidence_label"] == "No confidence estimate: matched by a wording rule"
        # A page, a passage and the box it occupies on the page, all from the PDF's own text layer; no service polygons
        assert set(r["source_locator"]) == {"kind", "page", "paragraph", "bbox"} and r["source_locator"]["page"] == 1 and len(r["source_locator"]["bbox"]) == 4
    first = next(r for r in doc["requirements"] if "ISO 9001" in r["supporting_text"])
    assert first["source_locator"]["paragraph"] == 1  # the sentence wrapped over two printed lines is one passage
    assert sorted(r["source_locator"]["paragraph"] for r in doc["requirements"]) == [1, 2, 3]
    # The viewer can highlight the wording from the PDF's own text layer; there are no service polygons to draw
    where = client.get(f"/api/v1/documents/{doc['id']}/locate", params={"page": 1, "phrase": "valid ISO 9001 certificate", "requirement_id": first["id"]}).json()
    assert len(where["rects"]) >= 1 and where["page_size"][0] > 0 and where["polygons"] == [] and where["azure_size"] is None
    # And the saved pages are the ones the PDF has
    png = client.get(f"/api/v1/documents/{doc['id']}/pages/1")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"


def test_files_the_local_reader_cannot_read_are_refused_with_an_explanation(client: TestClient):
    scan = pymupdf.open()
    pix = pymupdf.open(stream=_pdf_bytes(), filetype="pdf")[0].get_pixmap(dpi=72)
    photo = pymupdf.open()
    photo.new_page().insert_image(photo[0].rect, pixmap=pix)
    png_bytes = pix.tobytes("png")
    refused = client.post("/api/v1/documents/upload", data={"document_type": "evidence"}, files={"file": ("Certificate.png", png_bytes, "image/png")})
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "invalid_upload"
    assert "Azure AI Document Intelligence" in refused.json()["error"]["message"]  # the way to enable it is named
    scanned = io.BytesIO()
    photo.save(scanned)
    photo.close()
    failed = client.post("/api/v1/documents/upload", data={"document_type": "evidence"}, files={"file": ("Scan.pdf", scanned.getvalue(), "application/pdf")})
    assert failed.status_code == 422 and failed.json()["error"]["step"] == "extract"
    assert "No text layer" in failed.json()["error"]["message"] and failed.json()["error"]["document_id"]
    stored = client.get(f"/api/v1/documents/{failed.json()['error']['document_id']}").json()
    assert stored["processing_status"] == "failed" and stored["progress"]["steps"][0]["status"] == "failed"
    bad = client.post("/api/v1/documents/upload", data={"document_type": "evidence"}, files={"file": ("Drawing.dwg", b"AC1027", "application/octet-stream")})
    assert bad.status_code == 400
    disguised = client.post("/api/v1/documents/upload", data={"document_type": "evidence"}, files={"file": ("Schedule.xlsx", b"PK\x03\x04 not a workbook", XLSX_MIME)})
    assert disguised.status_code == 400 and "not a valid XLSX file" in disguised.json()["error"]["message"]  # caught before it is stored
    assert client.post("/api/v1/documents/upload", data={"document_type": "contract"}, files={"file": ("x.pdf", _pdf_bytes(), "application/pdf")}).status_code == 400
    with TestClient(create_app()) as viewer:
        viewer.post("/api/v1/auth/demo-login", json={"role": "viewer"})
        assert viewer.post("/api/v1/documents/upload", data={"document_type": "evidence"}, files={"file": ("x.pdf", _pdf_bytes(), "application/pdf")}).status_code == 403


def test_the_services_endpoint_says_what_is_running(client: TestClient):
    caps = client.get("/api/v1/system/capabilities").json()
    di = caps["document_intelligence"]
    assert di["configured"] is False and di["engine"] == "local" and di["engine_label"] == "Local document reader"
    assert di["accepts"] == [".pdf", ".docx", ".xlsx"] and di["model_plan"] is None
    assert "Azure AI Document Intelligence is not connected" in di["note"] and "scans and photos are not read" in di["note"]
    assert di["layout_model"] == "prebuilt-layout" and di["contract_model"] == "prebuilt-contract" and di["api_version"] == "2024-11-30"
    assert caps["retrieval"]["default_strategy"] == "hybrid_rerank" and caps["retrieval"]["embedding"]["is_semantic"] is True
    assert "at least 50% of the question's content terms" in caps["retrieval"]["minimum_match"]
    assert caps["knowledge_graph"]["storage"] == "relational" and caps["database"] == "sqlite"
    assert caps["solver"]["available"] is True and caps["solver"]["name"] == "Google OR-Tools CP-SAT" and caps["solver"]["version"]
    assert caps["language_model"]["configured"] is False
    assert {"Readiness scores", "Opportunity matching", "Consortium feasibility"} <= set(caps["language_model"]["never_used_for"])
    assert caps["language_model"]["used_for"] and set(caps["language_model"]["used_for"]).isdisjoint(caps["language_model"]["never_used_for"])
    health = client.get("/api/v1/health").json()
    assert health["document_reader"] == "local" and health["semantic_encoder"] == "semantic"
    settings = client.get("/api/v1/settings").json()["integrations"]
    assert settings["document_intelligence"]["engine"] == "local" and settings["solver"]["available"] is True
    assert settings["knowledge_graph"]["storage"] == "relational" and settings["language_model"]["configured"] is False
