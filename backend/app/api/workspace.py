"""Dashboard overview, structured reports (JSON + DOCX), settings, audit log, search, and public demo showcase."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import embeddings_configured, get_settings, llm_configured
from ..db import get_db, is_postgres
from ..demo_content import DISTRICTS, DISTRICT_NAME
from ..domains.consortium import plan_consortium
from ..domains.profile import build_profile
from ..domains.readiness import compute_readiness
from ..models import AuditLog, Document, Match, Opportunity, Requirement, Setting, SME, User
from ..security import assert_sme_read, current_user, default_sme_for, record_audit, require_roles
from ..seed import get_rubric, seed_database
from ..services.embeddings import get_embedding_provider
from ..services.audit_log import describe_audit, rubric_names
from ..services.reports import build_readiness_docx
from .deps import (
    build_consortium_party,
    compute_and_store_readiness,
    compute_match_for,
    opportunity_summary,
    refresh_sme_matches,
    requirement_dict,
    sme_summary,
)

router = APIRouter(tags=["workspace"])


class RubricWeightsUpdate(BaseModel):
    weights: dict[str, int]


@router.get("/dashboard/overview")
def dashboard_overview(
    sme_id: int | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    sme = db.get(SME, sme_id) if sme_id else default_sme_for(db, user)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "No SME profile found."})
    assert_sme_read(user, sme.id)
    settings = get_settings()
    rubric = get_rubric(db, settings)
    profile = build_profile(db, sme)
    readiness = compute_readiness(profile, rubric, declared_credit=settings.declared_credit)

    opps = db.query(Opportunity).order_by(Opportunity.code).all()
    opp_items = []
    for opp in opps:
        m = db.query(Match).filter(Match.sme_id == sme.id, Match.opportunity_id == opp.id).first()
        if m is None:
            compute_match_for(db, sme, opp, persist=True)
            m = db.query(Match).filter(Match.sme_id == sme.id, Match.opportunity_id == opp.id).first()
        opp_items.append(opportunity_summary(opp, match=m))
    db.commit()

    # Order opportunities by highest fit descending
    opp_items.sort(key=lambda o: (-(o.get("match", {}).get("fit") or 0), o["code"]))

    audits = (
        db.query(AuditLog)
        .filter((AuditLog.sme_id == sme.id) | (AuditLog.sme_id.is_(None)))
        .order_by(AuditLog.created_at.desc())
        .limit(8)
        .all()
    )
    activity = [
        {
            "id": a.id,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "detail": a.detail,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in audits
    ]

    sc = readiness["scores"]
    best = opp_items[0] if opp_items else None
    statement = (
        f"{sme.company_name} stands at {sc['reported']:.1f} / 100 ({readiness['band']['name']}), "
        f"with {sc['counts']['verified']} of {sc['applicable_criteria']} criteria supported by uploaded documents "
        f"and {sc['counts']['declared']} self-declared pending evidence."
    )
    return {
        "sme": sme_summary(sme),
        "position_statement": statement,
        "readiness": readiness,
        "needs_attention": readiness["findings"][:6],
        "opportunities": opp_items,
        "nearest_opportunity": best,
        "recent_activity": activity,
        "demo_mode": not llm_configured(settings),
    }


@router.get("/reports/readiness")
def report_preview(
    sme_id: int | None = Query(default=None),
    opportunity_id: int | None = Query(default=None),
    include_consortium: bool = Query(default=True),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    sme = db.get(SME, sme_id) if sme_id else default_sme_for(db, user)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "SME not found."})
    assert_sme_read(user, sme.id)
    settings = get_settings()
    rubric = get_rubric(db, settings)
    profile = build_profile(db, sme)
    readiness = compute_readiness(profile, rubric, declared_credit=settings.declared_credit)
    opps = db.query(Opportunity).order_by(Opportunity.code).all()
    matches = []
    for opp in opps:
        res = compute_match_for(db, sme, opp, persist=False)
        matches.append({
            "id": opp.id,
            "code": opp.code,
            "title": opp.title,
            "district_name": DISTRICT_NAME.get(opp.location, opp.location),
            "fit": res["fit"],
            "mandatory_met": res["mandatory"]["met"],
            "mandatory_total": res["mandatory"]["total"],
            "status_label": res["status_label"],
        })

    consortium_data = None
    if include_consortium:
        target = db.get(Opportunity, opportunity_id) if opportunity_id else db.query(Opportunity).filter(Opportunity.code == "OPP-0042").first()
        if target:
            consortium_data = _consortium_snapshot(db, sme, target)

    return {
        "sme": sme_summary(sme),
        "readiness": readiness,
        "matches": matches,
        "consortium": consortium_data,
        "disclaimer": "Decision-support summary only. Uploaded documents are user-provided and not independently authenticated.",
    }


@router.get("/reports/readiness.docx")
def report_docx(
    sme_id: int | None = Query(default=None),
    opportunity_id: int | None = Query(default=None),
    include_consortium: bool = Query(default=True),
    include_evidence: bool = Query(default=True),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    preview = report_preview(sme_id=sme_id, opportunity_id=opportunity_id, include_consortium=include_consortium, user=user, db=db)
    blob = build_readiness_docx(
        sme=preview["sme"],
        readiness=preview["readiness"],
        matches=preview["matches"],
        consortium_summary=preview["consortium"],
        include_evidence=include_evidence,
    )
    filename = f"SEZLink-Readiness-{preview['sme']['code']}.docx"
    return Response(
        content=blob,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/settings")
def get_app_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..services.di import reader_status
    from ..services.evidence_retrieval import retrieval_status
    from ..services.embeddings import embedding_status

    from .system import graph_status, language_model_status, solver_status

    s = get_settings()
    rubric = get_rubric(db, s)
    provider = get_embedding_provider(s)
    return {
        "rubric": rubric,
        "declared_credit": s.declared_credit,
        "integrations": {
            "llm_configured": llm_configured(s),
            "llm_model": s.llm_model if llm_configured(s) else None,
            "extraction_mode": "llm" if llm_configured(s) else "rules (demo mode)",
            "embeddings_configured": embeddings_configured(s),
            "embedding_provider": provider.name,
            "database_dialect": "postgresql" if is_postgres() else "sqlite",
            "consortium_solver": "Google OR-Tools CP-SAT",
            # What each component of the architecture is doing right now.
            "document_intelligence": reader_status(s),
            "retrieval": {**retrieval_status(s), "embedding": embedding_status(s)},
            "knowledge_graph": graph_status(),
            "solver": solver_status(),
            "language_model": language_model_status(s),
        },
        "user_role": user.role,
        "can_edit": user.role == "admin",
    }


@router.patch("/settings/rubric")
def update_rubric_weights(
    body: RubricWeightsUpdate,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    rubric = get_rubric(db)
    dim_keys = {d["key"] for d in rubric["dimensions"]}
    if set(body.weights.keys()) != dim_keys:
        raise HTTPException(status_code=400, detail={"code": "invalid_dimensions", "message": "Provide weights for all six readiness dimensions."})
    if any(v < 0 or v > 100 for v in body.weights.values()) or sum(body.weights.values()) != 100:
        raise HTTPException(status_code=400, detail={"code": "invalid_weights", "message": "Dimension weights must be non-negative integers summing to 100."})
    updated = {
        **rubric,
        "dimensions": [{**d, "weight": int(body.weights[d["key"]])} for d in rubric["dimensions"]],
    }
    db.merge(Setting(key="rubric", value=updated))
    db.flush()
    for sme in db.query(SME).all():
        compute_and_store_readiness(db, sme, triggered_by="rubric_updated")
    record_audit(db, user, "update_rubric_weights", "setting", "rubric", {"weights": body.weights})
    db.commit()
    return {"rubric": updated}


@router.post("/settings/reseed")
def reseed_demo(user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    counts = seed_database(db, get_settings(), reset=True)
    return {"ok": True, "counts": counts}


@router.get("/audit")
def list_audit(
    limit: int = Query(default=40, ge=1, le=200),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog)
    if user.role == "owner" and user.sme_id:
        q = q.filter((AuditLog.sme_id == user.sme_id) | (AuditLog.actor_id == user.id))
    rows = q.order_by(AuditLog.created_at.desc()).limit(limit).all()
    actor_ids = {a.actor_id for a in rows if a.actor_id}
    sme_ids = {a.sme_id for a in rows if a.sme_id}
    actors = {u.id: u for u in db.query(User).filter(User.id.in_(actor_ids)).all()} if actor_ids else {}
    smes = {s.id: s.company_name for s in db.query(SME).filter(SME.id.in_(sme_ids)).all()} if sme_ids else {}
    names = rubric_names(get_rubric(db))
    # Each entry carries the raw record and, beside it, the same thing in words for a business owner.
    return {
        "items": [
            {
                "id": a.id,
                "actor_id": a.actor_id,
                "actor_name": actors[a.actor_id].name if a.actor_id in actors else None,
                "actor_role": actors[a.actor_id].role if a.actor_id in actors else None,
                "sme_id": a.sme_id,
                "sme_name": smes.get(a.sme_id),
                "action": a.action,
                "action_label": describe_audit(a.action, a.entity_type, a.entity_id, a.detail, names)[0],
                "summary": describe_audit(a.action, a.entity_type, a.entity_id, a.detail, names)[1],
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "detail": a.detail,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in rows
        ]
    }


@router.get("/search")
def search_workspace(
    q: str = Query(min_length=2, max_length=120),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    like = f"%{q.strip()}%"
    opps = db.query(Opportunity).filter((Opportunity.title.ilike(like)) | (Opportunity.code.ilike(like)) | (Opportunity.industry.ilike(like))).limit(6).all()
    docs_q = db.query(Document).filter(Document.document_name.ilike(like))
    if user.role == "owner":
        docs_q = docs_q.filter((Document.sme_id == user.sme_id) | ((Document.document_type == "procurement") & (Document.sme_id.is_(None))))
    docs = docs_q.limit(6).all()
    rubric = get_rubric(db)
    criteria = [c for c in rubric["criteria"] if q.lower() in c["name"].lower() or q.lower() in c["description"].lower()][:6]
    return {
        "opportunities": [{"id": o.id, "code": o.code, "title": o.title, "district_name": DISTRICT_NAME.get(o.location, o.location)} for o in opps],
        "documents": [{"id": d.id, "document_name": d.document_name, "document_type": d.document_type} for d in docs],
        "criteria": [{"code": c["code"], "name": c["name"], "dimension": c["dimension"]} for c in criteria],
    }


@router.get("/public/showcase")
def public_showcase(db: Session = Depends(get_db)):
    """Unauthenticated read-only snapshot of the synthetic demo dataset for the landing page."""
    sme = db.query(SME).filter(SME.code == "SME-0142").first()
    opp42 = db.query(Opportunity).filter(Opportunity.code == "OPP-0042").first()
    opp34 = db.query(Opportunity).filter(Opportunity.code == "OPP-0034").first()
    if not sme or not opp42:
        raise HTTPException(status_code=503, detail={"code": "not_seeded", "message": "Demo dataset is not loaded."})
    settings = get_settings()
    rubric = get_rubric(db, settings)
    profile = build_profile(db, sme)
    readiness = compute_readiness(profile, rubric, declared_credit=settings.declared_credit)
    match42 = compute_match_for(db, sme, opp42, persist=False)
    match34 = compute_match_for(db, sme, opp34, persist=False) if opp34 else None
    consortium42 = _consortium_snapshot(db, sme, opp42)
    all_opps = []
    for o in db.query(Opportunity).order_by(Opportunity.code).all():
        m = compute_match_for(db, sme, o, persist=False)
        all_opps.append({
            **opportunity_summary(o),
            "match": {
                "fit": m["fit"],
                "mandatory_met": m["mandatory"]["met"],
                "mandatory_total": m["mandatory"]["total"],
                "status": m["status"],
                "status_label": m["status_label"],
                "can_fulfil_independently": m["can_fulfil_independently"],
                "needs_partner_for_capacity": m["needs_partner_for_capacity"],
                "why_recommended": m["why_recommended"],
            },
        })
    return {
        "synthetic": True,
        "label": "Synthetic demonstration figures computed live by SEZLink — no real companies or tenders.",
        "sme": sme_summary(sme),
        "readiness": {
            "plain_summary": readiness["plain_summary"],
            "scores": readiness["scores"],
            "band": readiness["band"],
            "dimensions": readiness["dimensions"],
            "criteria": [
                {
                    "code": c["code"],
                    "name": c["name"],
                    "dimension": c["dimension"],
                    "status": c["status"],
                    "status_label": c["status_label"],
                    "evidence_document": (c["evidence"][0]["document_name"] if c.get("evidence") else None),
                    "evidence_page": (c["evidence"][0].get("page") if c.get("evidence") else None),
                }
                for c in readiness["criteria"]
            ],
            "findings": readiness["findings"][:4],
        },
        "featured_opportunity": {
            "opportunity": opportunity_summary(opp42),
            "match": match42,
        },
        "closest_opportunity": {
            "opportunity": opportunity_summary(opp34),
            "match": match34,
        }
        if opp34
        else None,
        "consortium": consortium42,
        "all_opportunities": all_opps,
        "districts": DISTRICTS,
    }


def _consortium_snapshot(db: Session, sme: SME, opp: Opportunity) -> dict[str, Any]:
    mandatory = [
        requirement_dict(r)
        for r in db.query(Requirement)
        .filter(Requirement.opportunity_id == opp.id, Requirement.level == "mandatory")
        .order_by(Requirement.sort_order)
        .all()
    ]
    lead_party = build_consortium_party(db, sme, opp, mandatory)
    others = [build_consortium_party(db, s, opp, mandatory) for s in db.query(SME).filter(SME.id != sme.id).order_by(SME.code).all()]
    res = plan_consortium(
        lead=lead_party,
        candidates=others,
        opportunity={
            "id": opp.id,
            "code": opp.code,
            "title": opp.title,
            "location": opp.location,
            "required_capacity": opp.required_capacity or 0,
            "capacity_unit": opp.capacity_unit or "units/month",
        },
        mandatory=mandatory,
        include=set(),
        exclude=set(),
        max_members=4,
    )
    return {
        "opportunity_id": opp.id,
        "opportunity_code": opp.code,
        "opportunity_title": opp.title,
        **res,
    }
