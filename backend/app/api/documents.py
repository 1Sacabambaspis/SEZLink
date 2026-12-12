"""Document upload, processing, page image rendering, worksheet views, phrase location, Q&A, and evidence linking.

Every response that describes a document says which engine read it (Azure AI Document Intelligence or the local
reader), which model, and what structure was found, so the interface can show it."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import azure_di_configured, get_settings
from ..db import get_db
from ..services.profile_facts import confirm_fact
from ..services.di.canonical import READER_ENGINES
from ..services.di.excel import WorkbookError, sheet_view
from ..models import Capability, Certification, Chunk, Document, EvidenceRecord, Indicator, Opportunity, Requirement, SME, User
from ..security import assert_document_read, assert_sme_write, current_user, default_sme_for, record_audit, require_roles
from ..services.documents import IMAGE_TYPES, UploadError, locate_phrase, render_page, safe_name, validate_upload
from ..services.pipeline import PipelineFailure, answer_question, process_document, requirement_progress
from .deps import compute_and_store_readiness, compute_match_for, opportunity_summary, refresh_sme_matches, requirement_dict

router = APIRouter(prefix="/documents", tags=["documents"])


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class LinkEvidenceRequest(BaseModel):
    criterion_code: str | None = None
    requirement_id: int | None = None
    page_number: int = Field(default=1, ge=1)
    supporting_text: str | None = Field(default=None, max_length=1000)
    evidence_status: str = Field(default="verified", pattern="^(verified|declared|needs_verification)$")
    note: str | None = Field(default=None, max_length=300)


@router.get("")
def list_documents(
    document_type: str | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Document)
    if document_type:
        q = q.filter(Document.document_type == document_type)
    if user.role == "owner":
        q = q.filter((Document.sme_id == user.sme_id) | ((Document.document_type == "procurement") & (Document.sme_id.is_(None))))
    elif user.role == "viewer":
        q = q.filter(((Document.document_type == "procurement") & (Document.sme_id.is_(None))) | (Document.sme_id == user.sme_id))
    docs = q.order_by(Document.document_type.desc(), Document.created_at.desc()).all()
    items = []
    for d in docs:
        opp = db.get(Opportunity, d.opportunity_id) if d.opportunity_id else None
        items.append({
            "id": d.id,
            "document_name": d.document_name,
            "document_type": d.document_type,
            "sme_id": d.sme_id,
            "opportunity_id": d.opportunity_id,
            "opportunity_code": opp.code if opp else None,
            "opportunity_title": opp.title if opp else None,
            "page_count": d.page_count,
            "size_bytes": d.size_bytes,
            "processing_status": d.processing_status,
            "extraction_method": d.extraction_method,
            "source_kind": d.source_kind or Path(d.storage_path).suffix.lstrip(".").lower() or None,
            "reader_engine": d.reader_engine or "local",
            "is_demo": d.is_demo,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        })
    return {"items": items, "total": len(items)}


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    document_type: str = Form(default="evidence"),
    sme_id: int | None = Form(default=None),
    criterion_code: str | None = Form(default=None),
    page_number: int = Form(default=1),
    note: str | None = Form(default=None),
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
):
    if document_type not in ("evidence", "procurement"):
        raise HTTPException(status_code=400, detail={"code": "invalid_type", "message": "document_type must be evidence or procurement."})
    settings = get_settings()
    data = await file.read()
    try:
        ext, mime = validate_upload(file.filename or "upload.pdf", data, settings.max_upload_bytes, allow_images=azure_di_configured(settings))
    except UploadError as e:
        raise HTTPException(status_code=400, detail={"code": "invalid_upload", "message": str(e)}) from e

    target_sme: SME | None = None
    if document_type == "evidence":
        target_sme = db.get(SME, sme_id) if sme_id else default_sme_for(db, user)
        if not target_sme:
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Target SME not found."})
        assert_sme_write(user, target_sme.id)

    folder = "evidence" if document_type == "evidence" else "tenders"
    uploads_dir = Path(settings.storage_dir) / "uploads" / folder
    uploads_dir.mkdir(parents=True, exist_ok=True)
    stored = uploads_dir / safe_name(file.filename or f"document{ext}")
    stored.write_bytes(data)

    doc = Document(
        sme_id=target_sme.id if target_sme else None,
        document_name=(file.filename or stored.name)[:255],
        document_type=document_type,
        storage_path=str(stored),
        mime_type=mime,
        size_bytes=len(data),
        processing_status="uploaded",
        is_demo=False,
        uploaded_by=user.id,
    )
    db.add(doc)
    db.flush()

    try:
        process_document(db, doc, settings)
    except PipelineFailure as e:
        record_audit(db, user, "upload_process_failed", "document", doc.id, {"step": e.step, "error": e.message}, sme_id=doc.sme_id)
        db.commit()
        raise HTTPException(status_code=422, detail={"code": "pipeline_failed", "message": e.message, "step": e.step, "document_id": doc.id}) from e

    readiness = None
    if document_type == "evidence" and target_sme and criterion_code:
        _attach_evidence(db, target_sme, doc, criterion_code, None, page_number, note, "verified", user)
        readiness = compute_and_store_readiness(db, target_sme, triggered_by="evidence_uploaded")
        refresh_sme_matches(db, target_sme)

    record_audit(db, user, "upload_document", "document", doc.id, {"name": doc.document_name, "type": document_type, "criterion": criterion_code}, sme_id=doc.sme_id)
    db.commit()

    return {
        "document": _document_detail(db, doc, user),
        "readiness": readiness,
    }


@router.post("/{document_id}/process")
def reprocess_document(
    document_id: int,
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    assert_document_read(user, doc)
    try:
        process_document(db, doc, get_settings())
    except PipelineFailure as e:
        raise HTTPException(status_code=422, detail={"code": "pipeline_failed", "message": e.message, "step": e.step}) from e
    sme = default_sme_for(db, user)
    if doc.opportunity_id and sme:
        opp = db.get(Opportunity, doc.opportunity_id)
        if opp:
            compute_match_for(db, sme, opp, persist=True)
    record_audit(db, user, "reprocess_document", "document", doc.id, {"method": doc.extraction_method}, sme_id=doc.sme_id)
    db.commit()
    return _document_detail(db, doc, user)


@router.get("/{document_id}")
def get_document(document_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    assert_document_read(user, doc)
    return _document_detail(db, doc, user)


@router.get("/{document_id}/pages/{page_number}")
def get_document_page_image(
    document_id: int,
    page_number: int,
    dpi: int = Query(default=125, ge=72, le=200),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    assert_document_read(user, doc)
    kind = _page_image_kind(doc)
    if kind is None:
        raise HTTPException(status_code=400, detail={"code": "not_paginated", "message": "Page images are available for PDF files and photos only."})
    try:
        content, _size = render_page(doc.storage_path, page_number, dpi=dpi)
    except (UploadError, OSError) as e:
        raise HTTPException(status_code=400, detail={"code": "page_render_error", "message": str(e)}) from e
    media = "image/png" if content[:4] == b"\x89PNG" else (doc.mime_type or "image/jpeg" if kind == "image" else "image/png")
    return Response(content=content, media_type=media, headers={"Cache-Control": "private, max-age=300"})


def _page_image_kind(doc: Document) -> str | None:
    ext = Path(doc.storage_path).suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in IMAGE_TYPES:
        return "image"
    return None



@router.get("/{document_id}/sheets/{page_number}")
def get_worksheet(document_id: int, page_number: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Rows of one worksheet, each with its cell range: the source view for a spreadsheet."""
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    assert_document_read(user, doc)
    if Path(doc.storage_path).suffix.lower() not in (".xlsx", ".xlsm"):
        raise HTTPException(status_code=400, detail={"code": "not_spreadsheet", "message": "Worksheet views are available for Excel workbooks only."})
    try:
        return sheet_view(doc.storage_path, page_number)
    except WorkbookError as e:
        raise HTTPException(status_code=400, detail={"code": "sheet_error", "message": str(e)}) from e


@router.get("/{document_id}/locate")
def locate_in_document(
    document_id: int,
    page: int = Query(ge=1),
    phrase: str = Query(default="", max_length=600),
    requirement_id: int | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Where wording sits on a page: rectangles found in the PDF's own text layer, and, when a reading service
    returned them, the polygons it gave for the requirement's paragraph. `page_size` is in PDF points."""
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    assert_document_read(user, doc)
    out: dict[str, Any] = {"rects": [], "polygons": [], "page_size": [0, 0], "azure_size": None}
    if requirement_id is not None:
        r = db.get(Requirement, requirement_id)
        loc = (r.source_locator or {}) if r else {}
        if loc.get("polygons") and r.source_page in (page, None):
            out["polygons"], out["azure_size"] = loc["polygons"], loc.get("azure_size")
    if not doc.storage_path.lower().endswith(".pdf"):
        return out
    # Located even for an empty phrase, so the page size in points is always known for drawing a passage's box.
    found = locate_phrase(doc.storage_path, page, phrase)
    out["rects"], out["page_size"] = found["rects"], found["page_size"] or [0, 0]
    return out


@router.post("/{document_id}/ask")
def ask_document(
    document_id: int,
    body: AskRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    assert_document_read(user, doc)
    res = answer_question(db, doc, body.question, get_settings())
    record_audit(db, user, "ask_document", "document", doc.id, {"method": res["method"]}, sme_id=doc.sme_id)
    db.commit()
    return res


@router.get("/{document_id}/download")
def download_document(document_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    assert_document_read(user, doc)
    p = Path(doc.storage_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail={"code": "file_missing", "message": "File is not present on disk."})
    return FileResponse(path=str(p), filename=doc.document_name, media_type=doc.mime_type or "application/octet-stream")


@router.post("/{document_id}/evidence")
def link_evidence(
    document_id: int,
    body: LinkEvidenceRequest,
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    sme = db.get(SME, doc.sme_id) if doc.sme_id else default_sme_for(db, user)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_write(user, sme.id)
    if doc.sme_id and doc.sme_id != sme.id and user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "You can only link your own evidence documents."})
    rec = _attach_evidence(db, sme, doc, body.criterion_code, body.requirement_id, body.page_number, body.supporting_text or body.note, body.evidence_status, user)
    readiness = compute_and_store_readiness(db, sme, triggered_by="evidence_linked")
    refresh_sme_matches(db, sme)
    record_audit(db, user, "link_evidence", "evidence_record", rec.id, {"criterion": body.criterion_code, "document": doc.document_name}, sme_id=sme.id)
    db.commit()
    return {"evidence_id": rec.id, "readiness": readiness}


class ConfirmEvidenceCriterion(BaseModel):
    criterion_code: str
    page_number: int = Field(default=1, ge=1)
    supporting_text: str | None = Field(default=None, max_length=1000)
    locator: dict[str, Any] | None = None  # page, worksheet row and cells, or paragraph (from the suggestion)


class ConfirmCertification(BaseModel):
    standard: str
    certification_name: str
    certificate_no: str | None = None
    page_number: int | None = Field(default=None, ge=1)
    locator: dict[str, Any] | None = None  # where the certificate sits in the file, when the reader found the place


class ConfirmProfileFact(BaseModel):
    """A business detail the owner confirms from the file: the value as the file states it, and where."""
    field: str
    value: float | str
    unit: str | None = Field(default=None, max_length=60)
    page_number: int | None = Field(default=None, ge=1)
    locator: dict[str, Any] | None = None
    supporting_text: str | None = Field(default=None, max_length=600)


class ConfirmCapability(BaseModel):
    category: str
    name: str
    tolerance_mm: float | None = None
    page_number: int = Field(default=1, ge=1)
    locator: dict[str, Any] | None = None


class ConfirmEvidenceRequest(BaseModel):
    criteria: list[ConfirmEvidenceCriterion] = Field(default_factory=list)
    certifications: list[ConfirmCertification] = Field(default_factory=list)
    capabilities: list[ConfirmCapability] = Field(default_factory=list)
    capacity_value: float | None = Field(default=None, ge=0)
    capacity_unit: str | None = Field(default=None, max_length=60)
    facts: list[ConfirmProfileFact] = Field(default_factory=list)


def _certificate_place(page_number: int | None, locator: dict[str, Any] | None, doc: Document) -> dict[str, Any] | None:
    """Where a certificate is in its file, as far as the confirmation says."""
    if locator:
        place = dict(locator)
        if page_number and "page" not in place:
            place["page"] = page_number
        return place
    if page_number:
        return {"kind": doc.source_kind or "pdf", "page": page_number}
    return None


@router.get("/{document_id}/suggestions")
def get_evidence_suggestions(document_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    assert_document_read(user, doc)
    return {"document_id": doc.id, "document_name": doc.document_name, "suggestions": _suggestions(db, doc)}


@router.post("/{document_id}/confirm-evidence")
def confirm_extracted_evidence(
    document_id: int,
    body: ConfirmEvidenceRequest,
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
):
    """Explicit user confirmation step: saves only the extracted criteria, certifications, capabilities and
    business details (monthly capacity, staff count, location, registration number, year established) that the
    SME owner reviewed and approved. A confirmed detail keeps the file and the place in it it was read from."""
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Document not found."})
    sme = db.get(SME, doc.sme_id) if doc.sme_id else default_sme_for(db, user)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_write(user, sme.id)
    if doc.sme_id and doc.sme_id != sme.id and user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "You can only confirm evidence for your own business."})

    linked_criteria: list[str] = []
    for item in body.criteria:
        _attach_evidence(db, sme, doc, item.criterion_code, None, item.page_number, item.supporting_text, "verified", user,
                         origin="document_confirmed", locator=item.locator)
        linked_criteria.append(item.criterion_code)

    added_certs: list[str] = []
    for c in body.certifications:
        existing = db.query(Certification).filter(Certification.sme_id == sme.id, Certification.standard == c.standard).first()
        if existing:
            existing.verification_status = "verified"
            existing.evidence_document_id = doc.id
            if c.certificate_no:
                existing.certificate_no = c.certificate_no
        else:
            existing = Certification(
                sme_id=sme.id,
                standard=c.standard,
                certification_name=c.certification_name,
                certificate_no=c.certificate_no,
                evidence_document_id=doc.id,
                verification_status="verified",
            )
            db.add(existing)
        existing.origin, existing.confirmed_by = "document_confirmed", user.name
        existing.evidence_locator = _certificate_place(c.page_number, c.locator, doc)
        added_certs.append(c.standard)

    added_caps: list[str] = []
    for cap in body.capabilities:
        existing = db.query(Capability).filter(Capability.sme_id == sme.id, Capability.capability_category == cap.category).first()
        if existing:
            existing.verification_status = "verified"
            existing.evidence_document_id = doc.id
            existing.evidence_page = cap.page_number
            existing.evidence_locator = cap.locator
            if cap.tolerance_mm is not None:
                existing.tolerance_mm = cap.tolerance_mm
        else:
            existing = Capability(
                sme_id=sme.id,
                capability_category=cap.category,
                capability_name=cap.name,
                tolerance_mm=cap.tolerance_mm,
                evidence_document_id=doc.id,
                evidence_page=cap.page_number,
                evidence_locator=cap.locator,
                verification_status="verified",
            )
            db.add(existing)
        existing.origin, existing.confirmed_by = "document_confirmed", user.name
        added_caps.append(cap.name)

    confirmed_facts: list[str] = []
    for fact in body.facts:
        source = {
            "document_id": doc.id, "page": fact.page_number, "locator": dict(fact.locator) if fact.locator else None, "text": fact.supporting_text,
            "confirmed_by": user.name, "confirmed_at": date.today().isoformat(), "origin": "document_confirmed",
        }
        try:
            confirm_fact(sme, fact.field, fact.value, fact.unit, source)
        except ValueError as e:
            raise HTTPException(status_code=422, detail={"code": "invalid_fact", "message": str(e), "field": fact.field}) from None
        confirmed_facts.append(fact.field)
    if body.capacity_value is not None and "capacity_value" not in confirmed_facts:
        # Sent without a place in the file: saved, but nothing is recorded about where the figure came from.
        sme.capacity_value = body.capacity_value
        if body.capacity_unit:
            sme.capacity_unit = body.capacity_unit

    db.flush()
    readiness = compute_and_store_readiness(db, sme, triggered_by="evidence_confirmed")
    refresh_sme_matches(db, sme)
    record_audit(
        db,
        user,
        "confirm_extracted_evidence",
        "document",
        doc.id,
        {"criteria": linked_criteria, "certifications": added_certs, "capabilities": added_caps, "facts": confirmed_facts},
        sme_id=sme.id,
    )
    db.commit()
    return {
        "confirmed": True,
        "linked_criteria": linked_criteria,
        "certifications": added_certs,
        "capabilities": added_caps,
        "facts": confirmed_facts,
        "readiness": readiness,
    }


def _extract_stored_suggestions(doc: Document) -> dict[str, Any] | None:
    for entry in doc.processing_log or []:
        if isinstance(entry, dict) and entry.get("suggestions"):
            return entry["suggestions"]
    return None


def _attach_evidence(
    db: Session,
    sme: SME,
    doc: Document,
    criterion_code: str | None,
    requirement_id: int | None,
    page_number: int,
    supporting_text: str | None,
    status: str,
    user: User,
    origin: str = "owner_upload",
    locator: dict[str, Any] | None = None,
) -> EvidenceRecord:
    rec = EvidenceRecord(
        sme_id=sme.id,
        criterion_code=criterion_code,
        indicator_code=criterion_code,
        requirement_id=requirement_id,
        document_id=doc.id,
        page_number=page_number,
        locator=locator,
        evidence_status=status,
        supporting_text=supporting_text,
        verification_date=date.today(),
        verified_by=user.name,
        origin=origin,
    )
    db.add(rec)
    if criterion_code:
        ind = db.query(Indicator).filter(Indicator.sme_id == sme.id, Indicator.code == criterion_code).first()
        if ind is None:
            ind = Indicator(sme_id=sme.id, code=criterion_code, dimension="operational", value="Evidence uploaded")
            db.add(ind)
        ind.verification_status = status
        ind.evidence_document_id = doc.id
        ind.evidence_page = page_number
        ind.evidence_locator = locator
        if status == "verified":
            ind.origin, ind.confirmed_by = origin, user.name
        if supporting_text:
            ind.note = supporting_text[:300]
    db.flush()
    return rec


def _document_detail(db: Session, doc: Document, user: User) -> dict[str, Any]:
    chunks = db.query(Chunk).filter(Chunk.document_id == doc.id).order_by(Chunk.chunk_index).all()
    opp = db.get(Opportunity, doc.opportunity_id) if doc.opportunity_id else None
    reqs = db.query(Requirement).filter(Requirement.opportunity_id == opp.id).order_by(Requirement.sort_order).all() if opp else []
    sme = default_sme_for(db, user)
    match_detail = compute_match_for(db, sme, opp, persist=False) if (opp and sme) else None
    structure = doc.document_structure or {}
    return {
        "id": doc.id,
        "document_name": doc.document_name,
        "document_type": doc.document_type,
        "sme_id": doc.sme_id,
        "opportunity_id": doc.opportunity_id,
        "page_count": doc.page_count,
        "size_bytes": doc.size_bytes,
        "mime_type": doc.mime_type,
        "processing_status": doc.processing_status,
        "extraction_method": doc.extraction_method,
        "is_demo": doc.is_demo,
        "source_kind": doc.source_kind or ("pdf" if str(doc.storage_path).lower().endswith(".pdf") else None),
        "reader": {
            "engine": doc.reader_engine or "local",
            "engine_label": READER_ENGINES.get(doc.reader_engine or "local", "Local document reader"),
            "model": doc.reader_model,
            "models_used": structure.get("models_used") or [],
            "ocr_confidence": structure.get("ocr_confidence"),
            "fallback": structure.get("fallback"),
        },
        "document_structure": structure or None,
        "sheets": structure.get("worksheets") or [],
        "page_images": _page_image_kind(doc),
        "progress": requirement_progress(doc),
        "chunk_count": len(chunks),
        "pages_text": _pages_text(chunks),
        "passages": _passages(chunks),
        "opportunity": opportunity_summary(opp, req_count=len(reqs)) if opp else None,
        "requirements": [requirement_dict(r) for r in reqs],
        "match": match_detail,
        "suggestions": _suggestions(db, doc),
    }


def _suggestions(db: Session, doc: Document) -> dict[str, Any] | None:
    """Extraction suggestions for a supporting document. Documents processed before suggestions were kept are
    analysed on first view from their stored passages, with each passage's source locator."""
    suggestions = _extract_stored_suggestions(doc)
    if suggestions is None and doc.document_type == "evidence":
        rows = db.query(Chunk).filter(Chunk.document_id == doc.id).order_by(Chunk.chunk_index).all()
        pages: dict[int, dict[str, Any]] = {}
        for c in rows:
            number = c.page_number or 1
            pg = pages.setdefault(number, {"page": number, "text": "", "blocks": []})
            pg["text"] += c.chunk_text + "\n\n"
            pg["blocks"].append({"text": c.chunk_text, "locator": (c.metadata_ or {}).get("locator")})
        if pages:
            from ..services.evidence_extractor import extract_evidence_suggestions

            extracted = {"kind": doc.source_kind or "pdf", "pages": list(pages.values())}
            suggestions = extract_evidence_suggestions(extracted["pages"], doc.document_name, extracted)
    if doc.document_type == "evidence" and suggestions:
        linked = {ev.criterion_code for ev in db.query(EvidenceRecord).filter(EvidenceRecord.document_id == doc.id).all() if ev.criterion_code}
        for item in suggestions.get("suggested_criteria", []):
            if item.get("criterion_code") in linked:
                item["confirmed"] = True
        if suggestions.get("suggested_criteria") and all(item.get("confirmed") for item in suggestions["suggested_criteria"]):
            suggestions["requires_user_confirmation"] = False
    return suggestions


def _passages(chunks: list[Chunk]) -> list[dict[str, Any]]:
    """The passages stored for this file, each with the locator that says where in the file it was taken from."""
    return [
        {
            "chunk_id": c.id,
            "index": c.chunk_index,
            "page": c.page_number,
            "text": c.chunk_text,
            "section": c.section,
            "locator": (c.metadata_ or {}).get("locator"),
        }
        for c in chunks
    ]


def _pages_text(chunks: list[Chunk]) -> list[dict[str, Any]]:
    by_page: dict[int, list[str]] = {}
    for c in chunks:
        p = c.page_number or 1
        by_page.setdefault(p, []).append(c.chunk_text)
    return [{"page": p, "text": "\n\n".join(parts)} for p, parts in sorted(by_page.items())]
