"""Opportunities explorer, matching analysis, and tender document intake endpoints."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import azure_di_configured, get_settings
from ..db import get_db
from ..demo_content import DISTRICTS, DISTRICT_NAME
from ..models import Document, Match, Opportunity, Requirement, SME, User
from ..security import assert_sme_read, current_user, default_sme_for, record_audit, require_roles
from ..services.documents import UploadError, safe_name, validate_upload
from ..services.pipeline import PipelineFailure, process_document, requirement_progress
from .deps import compute_match_for, opportunity_summary, requirement_dict

router = APIRouter(tags=["opportunities"])


class MatchRequest(BaseModel):
    opportunity_id: int
    sme_id: int | None = None


@router.get("/opportunities")
def list_opportunities(
    district: str | None = Query(default=None),
    industry: str | None = Query(default=None),
    q: str | None = Query(default=None),
    sme_id: int | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    sme = db.get(SME, sme_id) if sme_id else default_sme_for(db, user)
    if sme:
        assert_sme_read(user, sme.id)
    query = db.query(Opportunity)
    if district and district != "all":
        query = query.filter(Opportunity.location == district)
    if industry and industry != "all":
        query = query.filter(Opportunity.industry == industry)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter((Opportunity.title.ilike(like)) | (Opportunity.code.ilike(like)) | (Opportunity.description.ilike(like)))
    opps = query.order_by(Opportunity.code).all()

    items = []
    for opp in opps:
        match = None
        if sme:
            match = db.query(Match).filter(Match.sme_id == sme.id, Match.opportunity_id == opp.id).first()
            if match is None:
                compute_match_for(db, sme, opp, persist=True)
                match = db.query(Match).filter(Match.sme_id == sme.id, Match.opportunity_id == opp.id).first()
        items.append(opportunity_summary(opp, match=match))
    db.commit()

    industries = sorted({o.industry for o in db.query(Opportunity).all()})
    return {
        "items": items,
        "total": len(items),
        "districts": DISTRICTS,
        "industries": industries,
    }


@router.get("/opportunities/{opportunity_id}")
def get_opportunity(
    opportunity_id: int,
    sme_id: int | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    opp = db.get(Opportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Opportunity not found."})
    sme = db.get(SME, sme_id) if sme_id else default_sme_for(db, user)
    if sme:
        assert_sme_read(user, sme.id)
    reqs = db.query(Requirement).filter(Requirement.opportunity_id == opp.id).order_by(Requirement.sort_order).all()
    match_detail = compute_match_for(db, sme, opp, persist=True) if sme else None
    db.commit()
    source_doc = db.get(Document, opp.source_document_id) if opp.source_document_id else None
    return {
        "opportunity": opportunity_summary(opp, req_count=len(reqs)),
        "requirements": [requirement_dict(r) for r in reqs],
        "match": match_detail,
        "source_document": {
            "id": source_doc.id,
            "document_name": source_doc.document_name,
            "page_count": source_doc.page_count,
            "processing_status": source_doc.processing_status,
            "extraction_method": source_doc.extraction_method,
            "progress": requirement_progress(source_doc),
            "is_demo": source_doc.is_demo,
        }
        if source_doc
        else None,
    }


@router.post("/opportunities/analyze")
async def analyze_opportunity_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    district: str = Form(default="johor_bahru"),
    industry: str | None = Form(default=None),
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    data = await file.read()
    try:
        ext, mime = validate_upload(file.filename or "tender.pdf", data, settings.max_upload_bytes, allow_images=azure_di_configured(settings))
    except UploadError as e:
        raise HTTPException(status_code=400, detail={"code": "invalid_upload", "message": str(e)}) from e

    uploads_dir = Path(settings.storage_dir) / "uploads" / "tenders"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    stored = uploads_dir / safe_name(file.filename or f"tender{ext}")
    stored.write_bytes(data)

    doc = Document(
        sme_id=None,
        document_name=(file.filename or stored.name)[:255],
        document_type="procurement",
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
        record_audit(db, user, "analyze_opportunity_failed", "document", doc.id, {"step": e.step, "error": e.message})
        db.commit()
        raise HTTPException(status_code=422, detail={"code": "pipeline_failed", "message": e.message, "step": e.step, "document_id": doc.id}) from e

    opp = db.get(Opportunity, doc.opportunity_id) if doc.opportunity_id else None
    if opp:
        if title and title.strip():
            opp.title = title.strip()[:200]
        if district in DISTRICT_NAME:
            opp.location = district
        if industry and industry.strip():
            opp.industry = industry.strip()[:80]
        opp.status = "open"
        db.flush()

    sme = default_sme_for(db, user)
    match_detail = compute_match_for(db, sme, opp, persist=True) if (sme and opp) else None
    record_audit(db, user, "analyze_opportunity", "opportunity", opp.id if opp else doc.id, {"document": doc.document_name, "method": doc.extraction_method})
    db.commit()

    reqs = db.query(Requirement).filter(Requirement.opportunity_id == opp.id).order_by(Requirement.sort_order).all() if opp else []
    return {
        "opportunity": opportunity_summary(opp, req_count=len(reqs)) if opp else None,
        "document": {
            "id": doc.id,
            "document_name": doc.document_name,
            "page_count": doc.page_count,
            "processing_status": doc.processing_status,
            "extraction_method": doc.extraction_method,
            "progress": requirement_progress(doc),
        },
        "requirements": [requirement_dict(r) for r in reqs],
        "match": match_detail,
    }


@router.post("/matching/analyze")
def analyze_match(body: MatchRequest, user: User = Depends(current_user), db: Session = Depends(get_db)):
    opp = db.get(Opportunity, body.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Opportunity not found."})
    sme = db.get(SME, body.sme_id) if body.sme_id else default_sme_for(db, user)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_read(user, sme.id)
    result = compute_match_for(db, sme, opp, persist=True)
    record_audit(db, user, "matching_analyze", "opportunity", opp.id, {"sme_id": sme.id, "fit": result["fit"]}, sme_id=sme.id)
    db.commit()
    return {"opportunity": opportunity_summary(opp), "match": result}
