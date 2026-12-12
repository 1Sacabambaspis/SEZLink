"""Evidence verification endpoints: search the documents for passages relevant to a requirement, and record a
person's decision on what a passage means.

Search proposes and explains; it never marks anything as met. A requirement counts as met only when the matching
engine finds the underlying record verified, or when the business owner reviews the source and confirms it."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..services.di.canonical import describe_locator
from ..models import Chunk, Document, EvidenceRecord, Indicator, Requirement, RequirementReview, SME, User
from ..seed import get_rubric
from ..security import assert_document_read, assert_sme_write, current_user, default_sme_for, record_audit, require_roles
from .deps import compute_and_store_readiness, refresh_sme_matches, requirement_dict, requirement_review_dict

router = APIRouter(prefix="/evidence", tags=["evidence"])


class SearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=400)
    k: int = Field(default=8, ge=1, le=25)
    document_type: Literal["evidence", "procurement"] | None = None
    document_ids: list[int] | None = Field(default=None, max_length=50)
    strategy: Literal["lexical", "semantic", "hybrid", "hybrid_rerank"] | None = None


@router.post("/search")
def search_evidence_passages(body: SearchRequest, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..services.evidence_retrieval import RetrievalUnavailable, search_evidence

    try:
        out = search_evidence(db, user, body.query, k=body.k, document_type=body.document_type, document_ids=body.document_ids,
                              strategy=body.strategy, settings=get_settings())
    except RetrievalUnavailable as e:
        raise HTTPException(status_code=503, detail={"code": "retrieval_unavailable", "message": str(e)}) from e
    record_audit(db, user, "evidence_search", "document", "-", {"k": body.k, "document_type": body.document_type, "words": len(body.query.split())})
    db.commit()
    return out


class ConfirmPassage(BaseModel):
    document_id: int
    chunk_id: int
    requirement_id: int | None = None
    criterion_code: str | None = None
    decision: Literal["supports", "does_not_support"] = "supports"
    note: str | None = Field(default=None, max_length=500)
    text: str | None = Field(default=None, max_length=2000)  # defaults to the passage's own text


class RecordReview(BaseModel):
    """A decision on a requirement without a passage (for example, that the business cannot meet it)."""

    requirement_id: int
    decision: Literal["supports", "does_not_support"] = "does_not_support"
    note: str | None = Field(default=None, max_length=500)


def _target_sme(db: Session, user: User) -> SME:
    sme = default_sme_for(db, user)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "No business profile found."})
    assert_sme_write(user, sme.id)
    return sme


def _recompute(db: Session, sme: SME, user: User, triggered_by: str) -> dict[str, Any]:
    # Read the business's records as they are now, not as they were when this request started.
    db.flush()
    db.expire(sme, ["capabilities", "machinery", "certifications", "indicators"])
    readiness = compute_and_store_readiness(db, sme, triggered_by=triggered_by)
    refresh_sme_matches(db, sme)
    return readiness


def _apply_review(db: Session, sme: SME, user: User, requirement: Requirement, decision: str, note: str | None, record: EvidenceRecord | None) -> dict[str, Any]:
    rv = RequirementReview(sme_id=sme.id, requirement_id=requirement.id, decision=decision, note=note, reviewed_by=user.name,
                           document_id=record.document_id if record else None, evidence_record_id=record.id if record else None)
    db.add(rv)
    db.flush()
    readiness = _recompute(db, sme, user, "requirement_reviewed")
    record_audit(db, user, "review_requirement", "requirement", requirement.id,
                 {"decision": decision, "document_id": record.document_id if record else None, "page": describe_locator(record.locator, record.page_number) if record else None}, sme_id=sme.id)
    db.commit()
    db.refresh(rv)
    return {"review": requirement_review_dict(rv), "readiness": readiness}


@router.post("/confirm")
def confirm_passage(body: ConfirmPassage, user: User = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    """Record that the owner reviewed one passage and what it means for a requirement or readiness requirement."""
    if bool(body.requirement_id) == bool(body.criterion_code):
        raise HTTPException(status_code=422, detail={"code": "one_target", "message": "Choose either a buyer requirement or a readiness requirement."})
    doc = db.get(Document, body.document_id)
    chunk = db.get(Chunk, body.chunk_id) if body.chunk_id else None
    if not doc or not chunk or chunk.document_id != doc.id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "That passage is no longer in this document."})
    assert_document_read(user, doc)
    sme = _target_sme(db, user)
    if doc.sme_id and doc.sme_id != sme.id and user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "You can only confirm passages from your own documents."})
    if not doc.sme_id and body.decision == "supports":
        raise HTTPException(status_code=422, detail={"code": "not_evidence", "message": "A tender document states a requirement; it is not evidence that you meet it."})
    text = (body.text or "").strip() or chunk.chunk_text
    meta = chunk.metadata_ or {}
    record = EvidenceRecord(
        sme_id=sme.id, criterion_code=body.criterion_code, indicator_code=body.criterion_code, requirement_id=body.requirement_id,
        document_id=doc.id, chunk_id=chunk.id, page_number=chunk.page_number, locator=meta.get("locator"),
        evidence_status="verified" if body.decision == "supports" else "not_met", supporting_text=text[:2000],
        verification_date=date.today(), verified_by=user.name, note=body.note, origin="retrieval_confirmed",
    )
    db.add(record)
    db.flush()

    if body.criterion_code:
        if body.decision != "supports":
            raise HTTPException(status_code=422, detail={"code": "unsupported", "message": "A readiness requirement can only be confirmed, not declined, from a passage."})
        if body.criterion_code not in {c["code"] for c in get_rubric(db)["criteria"]}:
            raise HTTPException(status_code=422, detail={"code": "unknown_criterion", "message": "That readiness requirement does not exist."})
        row = db.query(Indicator).filter(Indicator.sme_id == sme.id, Indicator.code == body.criterion_code).first()
        if row is None:
            row = Indicator(sme_id=sme.id, code=body.criterion_code, dimension="operational")
            db.add(row)
        if not row.value or str(row.value).strip().lower() in ("no", ""):
            row.value = "yes"
        row.verification_status = "verified"
        row.evidence_document_id = doc.id
        row.evidence_page = chunk.page_number
        row.evidence_locator = meta.get("locator")
        row.note = (body.note or text)[:300]
        row.origin, row.confirmed_by = "retrieval_confirmed", user.name
        readiness = _recompute(db, sme, user, "evidence_confirmed_from_search")
        record_audit(db, user, "confirm_passage", "evidence_record", record.id,
                     {"criterion": body.criterion_code, "document": doc.document_name, "source": describe_locator(meta.get("locator"), chunk.page_number)}, sme_id=sme.id)
        db.commit()
        return {"evidence_id": record.id, "criterion_code": body.criterion_code, "readiness": readiness}

    requirement = db.get(Requirement, body.requirement_id)
    if requirement is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Requirement not found."})
    if requirement.check and body.decision == "supports":
        raise HTTPException(
            status_code=422,
            detail={
                "code": "checked_automatically",
                "message": "This requirement is checked against your business records automatically. To mark it as met, confirm the underlying "
                "record in your readiness report (for example the certificate or the capability).",
            },
        )
    return {"evidence_id": record.id, **_apply_review(db, sme, user, requirement, body.decision, body.note, record)}


@router.post("/review")
def review_requirement(body: RecordReview, user: User = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    requirement = db.get(Requirement, body.requirement_id)
    if requirement is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Requirement not found."})
    sme = _target_sme(db, user)
    if requirement.check and body.decision == "supports":
        raise HTTPException(status_code=422, detail={"code": "checked_automatically", "message": "This requirement is checked automatically against your business records."})
    return _apply_review(db, sme, user, requirement, body.decision, body.note, None)


@router.get("/requirements/{requirement_id}")
def evidence_for_requirement(requirement_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The evidence on file for one requirement, and whether the engine counts it as met."""
    from ..domains.knowledge_graph import evidence_for

    requirement = db.get(Requirement, requirement_id)
    if requirement is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Requirement not found."})
    sme = default_sme_for(db, user)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "No business profile found."})
    out = evidence_for(db, sme, requirement_id=requirement_id)
    out["requirement"] = requirement_dict(requirement)
    return out
