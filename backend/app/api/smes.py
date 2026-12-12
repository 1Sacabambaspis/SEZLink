"""SME profiles, capabilities, machinery, certifications, indicators, and readiness assessment endpoints."""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..domains.profile import build_profile
from ..domains.readiness import compute_readiness
from ..services.profile_facts import forget_sources
from ..models import Assessment, Capability, Certification, Document, EvidenceRecord, Indicator, Machine, SME, User
from ..security import assert_sme_read, assert_sme_write, current_user, default_sme_for, record_audit
from ..seed import get_rubric
from .deps import compute_and_store_readiness, refresh_sme_matches, sme_summary

router = APIRouter(prefix="/smes", tags=["smes"])


class SMEUpdate(BaseModel):
    company_name: str | None = Field(default=None, min_length=2, max_length=160)
    registration_number: str | None = Field(default=None, max_length=60)
    sector: str | None = Field(default=None, max_length=80)
    business_description: str | None = Field(default=None, max_length=2000)
    district: str | None = Field(default=None, max_length=40)
    year_established: int | None = Field(default=None, ge=1900, le=2030)
    employee_count: int | None = Field(default=None, ge=1, le=100000)
    capacity_value: float | None = Field(default=None, ge=0)
    capacity_unit: str | None = Field(default=None, max_length=60)
    product_family: str | None = Field(default=None, max_length=160)
    unit_cost: float | None = Field(default=None, ge=0)


class CapabilityCreate(BaseModel):
    capability_name: str = Field(min_length=2, max_length=120)
    capability_category: str = Field(min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=800)
    tolerance_mm: float | None = Field(default=None, gt=0)
    verification_status: str = Field(default="declared", pattern="^(verified|declared|needs_verification|missing)$")


class MachineCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    machine_type: str | None = Field(default=None, max_length=80)
    control: str | None = Field(default="manual", max_length=40)
    quantity: int = Field(default=1, ge=1, le=500)
    year: int | None = Field(default=None, ge=1950, le=2030)
    specification: str | None = Field(default=None, max_length=240)
    verification_status: str = Field(default="declared", pattern="^(verified|declared|needs_verification|missing)$")


class CertificationCreate(BaseModel):
    certification_name: str = Field(min_length=2, max_length=80)
    standard: str = Field(min_length=2, max_length=40)
    issuing_body: str | None = Field(default=None, max_length=120)
    certificate_no: str | None = Field(default=None, max_length=60)
    issue_date: date | None = None
    expiry_date: date | None = None
    verification_status: str = Field(default="declared", pattern="^(verified|declared|needs_verification|missing)$")


class IndicatorUpsert(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    dimension: str | None = Field(default=None, max_length=20)
    value: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=300)
    verification_status: str = Field(default="declared", pattern="^(verified|declared|needs_verification|missing|absent|not_applicable)$")
    evidence_document_id: int | None = None
    evidence_page: int | None = None


@router.get("")
def list_smes(
    district: str | None = Query(default=None),
    sector: str | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    q = db.query(SME)
    if user.role == "owner" and user.sme_id:
        q = q.filter(SME.id == user.sme_id)
    if district:
        q = q.filter(SME.district == district)
    if sector:
        q = q.filter(SME.sector.ilike(f"%{sector}%"))
    rows = q.order_by(SME.code).all()
    return {"items": [sme_summary(s) for s in rows], "total": len(rows)}


@router.get("/me")
def my_sme(user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = default_sme_for(db, user)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "No business profile found."})
    assert_sme_read(user, sme.id)
    return _full_sme_payload(db, sme)


@router.get("/{sme_id}")
def get_sme(sme_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_read(user, sme.id)
    return _full_sme_payload(db, sme)


@router.patch("/{sme_id}")
def update_sme(sme_id: int, body: SMEUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_write(user, sme.id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(sme, k, v)
    # A value typed here is the owner's own statement, not something a file stated. A new unit changes the capacity.
    typed_over = forget_sources(sme, list(changes) + (["capacity_value"] if "capacity_unit" in changes else []))
    db.flush()
    readiness = compute_and_store_readiness(db, sme, triggered_by="profile_update")
    refresh_sme_matches(db, sme)
    record_audit(db, user, "update_profile", "sme", sme.id, {"fields": list(changes.keys()), "typed_over": typed_over}, sme_id=sme.id)
    db.commit()
    return {**_full_sme_payload(db, sme), "readiness": readiness}


@router.post("/{sme_id}/capabilities")
def add_capability(sme_id: int, body: CapabilityCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_write(user, sme.id)
    cap = Capability(sme_id=sme.id, **body.model_dump())
    db.add(cap)
    db.flush()
    compute_and_store_readiness(db, sme, triggered_by="capability_added")
    refresh_sme_matches(db, sme)
    record_audit(db, user, "add_capability", "capability", cap.id, {"name": cap.capability_name}, sme_id=sme.id)
    db.commit()
    return _full_sme_payload(db, sme)


@router.delete("/{sme_id}/capabilities/{cap_id}")
def delete_capability(sme_id: int, cap_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    cap = db.get(Capability, cap_id)
    if not sme or not cap or cap.sme_id != sme.id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Capability not found."})
    assert_sme_write(user, sme.id)
    db.delete(cap)
    db.flush()
    compute_and_store_readiness(db, sme, triggered_by="capability_deleted")
    refresh_sme_matches(db, sme)
    record_audit(db, user, "delete_capability", "capability", cap_id, None, sme_id=sme.id)
    db.commit()
    return _full_sme_payload(db, sme)


@router.post("/{sme_id}/machines")
def add_machine(sme_id: int, body: MachineCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_write(user, sme.id)
    m = Machine(sme_id=sme.id, **body.model_dump())
    db.add(m)
    db.flush()
    compute_and_store_readiness(db, sme, triggered_by="machine_added")
    record_audit(db, user, "add_machine", "machine", m.id, {"name": m.name}, sme_id=sme.id)
    db.commit()
    return _full_sme_payload(db, sme)


@router.delete("/{sme_id}/machines/{machine_id}")
def delete_machine(sme_id: int, machine_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    m = db.get(Machine, machine_id)
    if not sme or not m or m.sme_id != sme.id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Machine not found."})
    assert_sme_write(user, sme.id)
    db.delete(m)
    db.flush()
    compute_and_store_readiness(db, sme, triggered_by="machine_deleted")
    record_audit(db, user, "delete_machine", "machine", machine_id, None, sme_id=sme.id)
    db.commit()
    return _full_sme_payload(db, sme)


@router.post("/{sme_id}/certifications")
def add_certification(sme_id: int, body: CertificationCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_write(user, sme.id)
    cert = Certification(sme_id=sme.id, **body.model_dump())
    db.add(cert)
    db.flush()
    compute_and_store_readiness(db, sme, triggered_by="certification_added")
    refresh_sme_matches(db, sme)
    record_audit(db, user, "add_certification", "certification", cert.id, {"standard": cert.standard}, sme_id=sme.id)
    db.commit()
    return _full_sme_payload(db, sme)


@router.delete("/{sme_id}/certifications/{cert_id}")
def delete_certification(sme_id: int, cert_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    cert = db.get(Certification, cert_id)
    if not sme or not cert or cert.sme_id != sme.id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Certification not found."})
    assert_sme_write(user, sme.id)
    db.delete(cert)
    db.flush()
    compute_and_store_readiness(db, sme, triggered_by="certification_deleted")
    refresh_sme_matches(db, sme)
    record_audit(db, user, "delete_certification", "certification", cert_id, None, sme_id=sme.id)
    db.commit()
    return _full_sme_payload(db, sme)


@router.put("/{sme_id}/indicators")
def upsert_indicator(sme_id: int, body: IndicatorUpsert, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_write(user, sme.id)
    rubric = get_rubric(db)
    dim_map = {c["code"]: c["dimension"] for c in rubric["criteria"]}
    ind = db.query(Indicator).filter(Indicator.sme_id == sme.id, Indicator.code == body.code).first()
    if ind is None:
        ind = Indicator(sme_id=sme.id, code=body.code, dimension=body.dimension or dim_map.get(body.code, "operational"))
        db.add(ind)
    verified_records = (
        db.query(EvidenceRecord)
        .filter(EvidenceRecord.sme_id == sme.id, EvidenceRecord.criterion_code == body.code, EvidenceRecord.evidence_status == "verified")
        .all()
    )
    attaching = body.evidence_document_id is not None
    if body.verification_status == "verified" and not attaching and not verified_records:
        # Verification is never a bare statement: it comes from a document a person attached or a passage they confirmed.
        raise HTTPException(
            status_code=422,
            detail={
                "code": "evidence_required",
                "message": "A requirement can be marked verified only by attaching a document to it or by confirming a passage from one of your documents.",
            },
        )
    ind.value = body.value
    ind.note = body.note
    ind.verification_status = body.verification_status
    if attaching:
        doc = db.get(Document, body.evidence_document_id)
        if not doc or (doc.sme_id != sme.id and user.role != "admin"):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Evidence document does not belong to this SME."})
        ind.evidence_document_id = doc.id
        ind.evidence_page = body.evidence_page or 1
        ind.evidence_locator = None
        ind.origin, ind.confirmed_by = "owner_upload", user.name
        if body.verification_status == "verified":
            db.add(
                EvidenceRecord(
                    sme_id=sme.id,
                    criterion_code=body.code,
                    indicator_code=body.code,
                    document_id=doc.id,
                    page_number=body.evidence_page or 1,
                    evidence_status="verified",
                    supporting_text=body.note or body.value,
                    verification_date=date.today(),
                    verified_by=user.name,
                    origin="owner_upload",
                )
            )
    elif body.verification_status != "verified":
        # Stated by hand: from now on it is the owner's own statement, and earlier documents no longer stand behind it.
        ind.origin, ind.confirmed_by = "owner_declared", user.name
        ind.evidence_document_id = ind.evidence_page = ind.evidence_locator = None
        for rec in verified_records:
            rec.evidence_status = "superseded"
    db.flush()
    readiness = compute_and_store_readiness(db, sme, triggered_by="indicator_updated")
    refresh_sme_matches(db, sme)
    record_audit(db, user, "update_indicator", "indicator", body.code, {"status": body.verification_status, "value": body.value}, sme_id=sme.id)
    db.commit()
    return {"profile": _full_sme_payload(db, sme), "readiness": readiness}


@router.get("/{sme_id}/readiness")
def get_readiness(sme_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = db.get(SME, sme_id)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_read(user, sme.id)
    settings = get_settings()
    rubric = get_rubric(db, settings)
    profile = build_profile(db, sme)
    current = compute_readiness(profile, rubric, declared_credit=settings.declared_credit)
    history_rows = (
        db.query(Assessment)
        .filter(Assessment.sme_id == sme.id)
        .order_by(Assessment.computed_at.asc())
        .all()
    )
    history = []
    for h in history_rows:
        sc = h.scores or {}
        if "scores" in sc:
            history.append({
                "date": h.computed_at.isoformat(),
                "reported": sc["scores"]["reported"],
                "demonstrated": sc["scores"]["demonstrated"],
                "claimed": sc["scores"]["claimed"],
                "is_synthetic_snapshot": h.is_synthetic_snapshot,
                "triggered_by": h.triggered_by,
            })
        elif "reported" in sc:
            history.append({
                "date": h.computed_at.isoformat(),
                "reported": sc["reported"],
                "demonstrated": sc["demonstrated"],
                "claimed": sc["claimed"],
                "is_synthetic_snapshot": h.is_synthetic_snapshot,
                "triggered_by": h.triggered_by,
            })
    return {"sme": sme_summary(sme), "readiness": current, "history": history, "rubric": rubric}


def _profile_sources(db: Session, sme: SME) -> dict[str, Any]:
    """For each profile value confirmed from a file: the file, the place in it, and who confirmed it."""
    out: dict[str, Any] = {}
    for field, source in (sme.profile_sources or {}).items():
        doc = db.get(Document, source.get("document_id")) if source.get("document_id") else None
        if doc is not None:
            out[field] = {**source, "document_name": doc.document_name}
    return out


def _full_sme_payload(db: Session, sme: SME) -> dict[str, Any]:
    profile = build_profile(db, sme)
    docs = (
        db.query(Document)
        .filter(Document.sme_id == sme.id, Document.document_type == "evidence")
        .order_by(Document.created_at.desc())
        .all()
    )
    return {
        **sme_summary(sme),
        "profile_sources": _profile_sources(db, sme),
        "certifications": profile["certifications"],
        "capabilities": profile["capabilities"],
        "machinery": profile["machinery"],
        "indicators": profile["indicators"],
        "evidence_records": profile["evidence"],
        "evidence_documents": [
            {
                "id": d.id,
                "document_name": d.document_name,
                "page_count": d.page_count,
                "size_bytes": d.size_bytes,
                "processing_status": d.processing_status,
                "is_demo": d.is_demo,
            }
            for d in docs
        ],
    }
