"""Shared API serialisers, readiness/match recomputation, and consortium party assembly."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from ..config import get_settings
from ..demo_content import DISTRICT_NAME
from ..domains.matching import covers, match_profile_to_opportunity
from ..domains.profile import build_profile, capacity_status, iso
from ..domains.readiness import compute_readiness
from ..models import Assessment, Document, EvidenceRecord, Match, Opportunity, Requirement, SME, User
from ..seed import get_rubric


def user_summary(u: User) -> dict[str, Any]:
    return {
        "id": u.id,
        "email": u.email,
        "name": u.name,
        "role": u.role,
        "sme_id": u.sme_id,
        "is_demo": u.is_demo,
    }


def sme_summary(s: SME) -> dict[str, Any]:
    return {
        "id": s.id,
        "code": s.code,
        "company_name": s.company_name,
        "registration_number": s.registration_number,
        "sector": s.sector,
        "business_description": s.business_description,
        "district": s.district,
        "district_name": DISTRICT_NAME.get(s.district, s.district.replace("_", " ").title()),
        "year_established": s.year_established,
        "employee_count": s.employee_count,
        "capacity_value": s.capacity_value,
        "capacity_unit": s.capacity_unit,
        "product_family": s.product_family,
        "unit_cost": s.unit_cost,
        "is_demo": s.is_demo,
    }


def requirement_dict(r: Requirement) -> dict[str, Any]:
    return {
        "id": r.id,
        "opportunity_id": r.opportunity_id,
        "sort_order": r.sort_order,
        "name": r.requirement_name,
        "description": r.requirement_description,
        "category": r.requirement_category,
        "level": r.level,
        "source_document_id": r.source_document_id,
        "source_page": r.source_page,
        "supporting_text": r.supporting_text,
        "confidence": r.confidence,
        "confidence_source": r.confidence_source,
        "confidence_label": confidence_label(r.confidence, r.confidence_source),
        "ocr_confidence": r.ocr_confidence,
        "ocr_confidence_basis": r.ocr_confidence_basis,
        "source_locator": r.source_locator,
        "extraction_method": r.extraction_method,
        "quote_verified": r.quote_verified,
        "check": r.check,
    }


def confidence_label(confidence: float | None, source: str | None) -> str:
    """What, if anything, the confidence number of a requirement means."""
    if confidence is None or not source:
        return "No confidence estimate: matched by a wording rule"
    if source == "model_reported":
        return "Model-reported confidence (not calibrated)"
    return "Confidence"


def requirement_review_dict(rv) -> dict[str, Any]:
    if rv is None:
        return None
    return {"decision": rv.decision, "note": rv.note, "reviewed_by": rv.reviewed_by, "document_id": rv.document_id, "reviewed_at": rv.created_at.isoformat() if rv.created_at else None}


def opportunity_summary(opp: Opportunity, req_count: int | None = None, match: Match | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": opp.id,
        "code": opp.code,
        "title": opp.title,
        "industry": opp.industry,
        "description": opp.description,
        "opportunity_type": opp.opportunity_type,
        "location": opp.location,
        "district_name": DISTRICT_NAME.get(opp.location, opp.location.replace("_", " ").title()),
        "buyer_type": opp.buyer_type,
        "required_capacity": opp.required_capacity,
        "capacity_unit": opp.capacity_unit,
        "required_by": iso(opp.required_by),
        "status": opp.status,
        "source_document_id": opp.source_document_id,
        "is_demo": opp.is_demo,
        "requirement_count": req_count if req_count is not None else len(opp.requirements),
    }
    if match:
        data["match"] = {
            "fit": match.match_score,
            "mandatory_met": match.mandatory_met,
            "mandatory_total": match.mandatory_total,
            "status": match.assessment_status,
            "status_label": (match.result or {}).get("status_label"),
        }
    return data


def compute_and_store_readiness(db: Session, sme: SME, triggered_by: str = "profile_update") -> dict[str, Any]:
    settings = get_settings()
    rubric = get_rubric(db, settings)
    profile = build_profile(db, sme)
    result = compute_readiness(profile, rubric, declared_credit=settings.declared_credit)
    db.add(
        Assessment(
            sme_id=sme.id,
            rubric_version=rubric["version"],
            computed_at=datetime.utcnow(),
            scores=result,
            triggered_by=triggered_by,
            is_synthetic_snapshot=False,
        )
    )
    db.flush()
    return result


def compute_match_for(db: Session, sme: SME, opp: Opportunity, persist: bool = True) -> dict[str, Any]:
    profile = build_profile(db, sme)
    reqs = db.query(Requirement).filter(Requirement.opportunity_id == opp.id).order_by(Requirement.sort_order).all()
    req_dicts = [requirement_dict(r) for r in reqs]
    result = match_profile_to_opportunity(
        profile,
        {
            "id": opp.id,
            "code": opp.code,
            "title": opp.title,
            "required_capacity": opp.required_capacity,
            "capacity_unit": opp.capacity_unit,
        },
        req_dicts,
    )
    if persist:
        existing = db.query(Match).filter(Match.sme_id == sme.id, Match.opportunity_id == opp.id).first()
        if existing:
            existing.match_score = result["fit"]
            existing.mandatory_met = result["mandatory"]["met"]
            existing.mandatory_total = result["mandatory"]["total"]
            existing.assessment_status = result["status"]
            existing.result = result
        else:
            db.add(
                Match(
                    sme_id=sme.id,
                    opportunity_id=opp.id,
                    match_score=result["fit"],
                    mandatory_met=result["mandatory"]["met"],
                    mandatory_total=result["mandatory"]["total"],
                    assessment_status=result["status"],
                    result=result,
                )
            )
        db.flush()
    return result


def refresh_sme_matches(db: Session, sme: SME) -> None:
    for opp in db.query(Opportunity).all():
        compute_match_for(db, sme, opp, persist=True)


def build_consortium_party(db: Session, sme: SME, opp: Opportunity, mandatory_reqs: list[dict[str, Any]]) -> dict[str, Any]:
    profile = build_profile(db, sme)
    cap_stat = capacity_status(profile)
    # Check verified quality certification or quality procedure
    verified_quality = any(
        c["status"] == "verified"
        and (c["expiry_date"] is None or c["expiry_date"] >= date.today().isoformat())
        for c in profile["certifications"]
    ) or (profile["indicators"].get("q_control_plan", {}).get("status") == "verified")
    cov = {r["id"]: covers(profile, r) for r in mandatory_reqs}
    eligible = True
    reason = None
    if sme.capacity_value is None or sme.capacity_value <= 0:
        eligible = False
        reason = "No stated production capacity"
    elif opp.capacity_unit and sme.capacity_unit and sme.capacity_unit != opp.capacity_unit:
        eligible = False
        reason = f"Capacity measured in {sme.capacity_unit}, opportunity requires {opp.capacity_unit}"
    return {
        "id": sme.id,
        "code": sme.code,
        "name": sme.company_name,
        "sector": sme.sector,
        "district": sme.district,
        "district_name": DISTRICT_NAME.get(sme.district, sme.district.replace("_", " ").title()),
        "capacity": float(sme.capacity_value or 0),
        "capacity_unit": sme.capacity_unit,
        "unit_cost": float(sme.unit_cost or 100.0),
        "capacity_status": cap_stat,
        "verified_quality": verified_quality,
        "covers": cov,
        "eligible": eligible,
        "ineligible_reason": reason,
    }
