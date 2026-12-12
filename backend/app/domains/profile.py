"""Converts ORM rows into the plain profile bundle the engines work on. Keeping the engines free of the database
makes them directly testable."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from ..models import Capability, Certification, EvidenceRecord, Indicator, Machine, RequirementReview, SME

ORIGIN_LABEL = {
    "owner_declared": "Entered by the business owner",
    "document_confirmed": "Confirmed from an uploaded document",
    "retrieval_confirmed": "Confirmed by the owner from a passage found by search",
    "owner_upload": "Uploaded by the business owner",
    "demo_seed": "Synthetic demonstration record",
}


def origin_label(origin: str | None, status: str | None) -> str:
    """Plain-English provenance of a business fact."""
    if origin and origin in ORIGIN_LABEL:
        return ORIGIN_LABEL[origin]
    if status == "verified":
        return "Marked verified"
    if status in ("declared", "missing"):
        return "Entered by the business owner"
    return "Recorded"


def iso(d: date | datetime | None) -> str | None:
    if d is None:
        return None
    return d.isoformat() if isinstance(d, date) and not isinstance(d, datetime) else d.date().isoformat()


def build_profile(db: Session, sme: SME) -> dict[str, Any]:
    evidence: dict[str, list[dict[str, Any]]] = {}
    docs: dict[int, str] = {}
    for d in sme.documents:
        docs[d.id] = d.document_name
    rows = db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id).all()
    for r in rows:
        if r.evidence_status == "superseded":
            continue  # replaced by a later statement from the owner; kept for the audit trail only
        key = r.criterion_code or r.indicator_code or ""
        if r.document_id in docs:
            docs.setdefault(r.document_id, f"document {r.document_id}")
        evidence.setdefault(key, []).append(
            {
                "id": r.id,
                "document_id": r.document_id,
                "document_name": _doc_name(db, r.document_id, docs),
                "page": r.page_number,
                "locator": r.locator,
                "text": r.supporting_text,
                "status": r.evidence_status,
                "verification_date": iso(r.verification_date),
                "verified_by": r.verified_by,
                "note": r.note,
                "origin": r.origin,
                "origin_label": origin_label(r.origin, r.evidence_status),
            }
        )

    by_record = {r.id: r for r in rows}
    decisions: dict[int, dict[str, Any]] = {}
    for rv in db.query(RequirementReview).filter(RequirementReview.sme_id == sme.id).order_by(RequirementReview.id).all():
        rec = by_record.get(rv.evidence_record_id) if rv.evidence_record_id else None
        doc_id = (rec.document_id if rec else None) or rv.document_id
        decisions[rv.requirement_id] = {
            "decision": rv.decision,
            "note": rv.note,
            "reviewed_by": rv.reviewed_by,
            "document_id": doc_id,
            "reviewed_at": rv.created_at.isoformat() if rv.created_at else None,
            "document": {
                "document_id": doc_id,
                "document_name": _doc_name(db, doc_id, docs) if doc_id else None,
                "page": rec.page_number if rec else None,
                "locator": rec.locator if rec else None,
                "text": rec.supporting_text if rec else None,
            }
            if doc_id
            else None,
        }

    indicators = {}
    for i in sme.indicators:
        indicators[i.code] = {
            "value": i.value,
            "status": i.verification_status,
            "note": i.note,
            "document_id": i.evidence_document_id,
            "page": i.evidence_page,
            "locator": i.evidence_locator,
            "document_name": _doc_name(db, i.evidence_document_id, docs) if i.evidence_document_id else None,
            "origin": i.origin,
            "origin_label": origin_label(i.origin, i.verification_status),
            "confirmed_by": i.confirmed_by,
        }

    return {
        "id": sme.id,
        "code": sme.code,
        "company_name": sme.company_name,
        "sector": sme.sector,
        "district": sme.district,
        "employee_count": sme.employee_count,
        "capacity_value": sme.capacity_value,
        "capacity_unit": sme.capacity_unit,
        "product_family": sme.product_family,
        "unit_cost": sme.unit_cost,
        "indicators": indicators,
        "certifications": [
            {
                "id": c.id,
                "standard": c.standard,
                "name": c.certification_name,
                "issuing_body": c.issuing_body,
                "certificate_no": c.certificate_no,
                "issue_date": iso(c.issue_date),
                "expiry_date": iso(c.expiry_date),
                "status": c.verification_status,
                "document_id": c.evidence_document_id,
                "document_name": _doc_name(db, c.evidence_document_id, docs) if c.evidence_document_id else None,
                "locator": c.evidence_locator,
                "origin": c.origin,
                "origin_label": origin_label(c.origin, c.verification_status),
                "confirmed_by": c.confirmed_by,
            }
            for c in sme.certifications
        ],
        "capabilities": [
            {
                "id": c.id,
                "category": c.capability_category,
                "name": c.capability_name,
                "description": c.description,
                "tolerance_mm": c.tolerance_mm,
                "capacity": c.capacity,
                "capacity_unit": c.capacity_unit,
                "status": c.verification_status,
                "document_id": c.evidence_document_id,
                "document_name": _doc_name(db, c.evidence_document_id, docs) if c.evidence_document_id else None,
                "page": c.evidence_page,
                "locator": c.evidence_locator,
                "origin": c.origin,
                "origin_label": origin_label(c.origin, c.verification_status),
                "confirmed_by": c.confirmed_by,
            }
            for c in sme.capabilities
        ],
        "machinery": [
            {
                "id": m.id,
                "name": m.name,
                "machine_type": m.machine_type,
                "control": m.control,
                "quantity": m.quantity,
                "year": m.year,
                "specification": m.specification,
                "status": m.verification_status,
                "document_id": m.evidence_document_id,
                "page": m.evidence_page,
                "origin": m.origin,
                "origin_label": origin_label(m.origin, m.verification_status),
            }
            for m in sme.machinery
        ],
        "evidence": evidence,
        # A person's decision on a requirement: the latest review per requirement for this business, with the
        # passage it rests on.
        "requirement_decisions": decisions,
    }


def _doc_name(db: Session, document_id: int | None, known: dict[int, str]) -> str | None:
    if document_id is None:
        return None
    if document_id in known:
        return known[document_id]
    from ..models import Document

    d = db.get(Document, document_id)
    return d.document_name if d else None


def capacity_status(profile: dict[str, Any]) -> str:
    """How well the SME's monthly capacity figure is supported: verified | declared | missing."""
    ind = profile.get("indicators", {}).get("ops_capacity_records")
    if profile.get("capacity_value") is None:
        return "missing"
    if ind and ind.get("status") == "verified" and str(ind.get("value", "")).lower() != "no":
        return "verified"
    if ind and str(ind.get("value", "")).lower() == "no":
        return "missing"
    return "declared"


__all__ = ["build_profile", "iso", "capacity_status", "Capability", "Certification", "Indicator", "Machine"]
