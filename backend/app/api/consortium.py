"""Consortium simulation endpoints backed by Google OR-Tools CP-SAT."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..domains.consortium import plan_consortium
from ..models import Consortium, ConsortiumMember, Opportunity, Requirement, SME, User
from ..security import assert_sme_read, current_user, default_sme_for, record_audit, require_roles
from .deps import build_consortium_party, opportunity_summary, requirement_dict

router = APIRouter(prefix="/consortium", tags=["consortium"])


class OptimizeRequest(BaseModel):
    opportunity_id: int
    lead_sme_id: int | None = None
    include_ids: list[int] = Field(default_factory=list)
    exclude_ids: list[int] = Field(default_factory=list)
    max_members: int = Field(default=4, ge=2, le=6)


class SaveConsortiumRequest(BaseModel):
    opportunity_id: int
    lead_sme_id: int | None = None
    objective: str
    plan: dict


@router.get("/candidates")
def list_candidates(
    opportunity_id: int = Query(...),
    lead_sme_id: int | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    opp = db.get(Opportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Opportunity not found."})
    lead = db.get(SME, lead_sme_id) if lead_sme_id else default_sme_for(db, user)
    if not lead:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Lead SME not found."})
    assert_sme_read(user, lead.id)

    mandatory = [
        requirement_dict(r)
        for r in db.query(Requirement)
        .filter(Requirement.opportunity_id == opp.id, Requirement.level == "mandatory")
        .order_by(Requirement.sort_order)
        .all()
    ]
    lead_party = build_consortium_party(db, lead, opp, mandatory)
    others = db.query(SME).filter(SME.id != lead.id).order_by(SME.code).all()
    candidates = [build_consortium_party(db, s, opp, mandatory) for s in others]
    return {
        "opportunity": opportunity_summary(opp),
        "lead": lead_party,
        "candidates": candidates,
        "mandatory_requirements": mandatory,
    }


@router.post("/optimize")
def optimize_consortium(
    body: OptimizeRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    opp = db.get(Opportunity, body.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Opportunity not found."})
    lead = db.get(SME, body.lead_sme_id) if body.lead_sme_id else default_sme_for(db, user)
    if not lead:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Lead SME not found."})
    assert_sme_read(user, lead.id)

    mandatory = [
        requirement_dict(r)
        for r in db.query(Requirement)
        .filter(Requirement.opportunity_id == opp.id, Requirement.level == "mandatory")
        .order_by(Requirement.sort_order)
        .all()
    ]
    lead_party = build_consortium_party(db, lead, opp, mandatory)
    others = db.query(SME).filter(SME.id != lead.id).order_by(SME.code).all()
    candidates = [build_consortium_party(db, s, opp, mandatory) for s in others]

    settings = get_settings()
    max_m = min(body.max_members, settings.max_members_per_consortium)
    result = plan_consortium(
        lead=lead_party,
        candidates=candidates,
        opportunity={
            "id": opp.id,
            "code": opp.code,
            "title": opp.title,
            "location": opp.location,
            "required_capacity": opp.required_capacity or 0,
            "capacity_unit": opp.capacity_unit or "units/month",
        },
        mandatory=mandatory,
        include=set(body.include_ids),
        exclude=set(body.exclude_ids),
        max_members=max_m,
    )
    record_audit(
        db,
        user,
        "consortium_optimize",
        "opportunity",
        opp.id,
        {"solver": result["solver"], "include": body.include_ids, "exclude": body.exclude_ids},
        sme_id=lead.id,
    )
    db.commit()
    return {
        "opportunity": opportunity_summary(opp),
        "lead": lead_party,
        "candidates": candidates,
        "mandatory_requirements": mandatory,
        "result": result,
    }


@router.post("/save")
def save_consortium(
    body: SaveConsortiumRequest,
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
):
    opp = db.get(Opportunity, body.opportunity_id)
    lead = db.get(SME, body.lead_sme_id) if body.lead_sme_id else default_sme_for(db, user)
    if not opp or not lead:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Opportunity or lead SME not found."})
    p = body.plan
    row = Consortium(
        opportunity_id=opp.id,
        lead_sme_id=lead.id,
        objective=body.objective,
        solver=str(p.get("solver", "ortools-cp-sat")),
        feasibility_status=str(p.get("feasibility", "shortfall")),
        solver_status=str(p.get("solver_status") or "UNKNOWN"),
        total_capacity=float(p.get("total_capacity", 0)),
        required_capacity=float(p.get("required", opp.required_capacity or 0)),
        estimated_cost=float(p.get("estimated_cost", 0)),
        plan=p,
    )
    db.add(row)
    db.flush()
    for m in p.get("members", []):
        db.add(
            ConsortiumMember(
                consortium_id=row.id,
                sme_id=int(m["sme_id"]),
                role=str(m.get("role", "partner")),
                allocated_capacity=float(m.get("allocated", 0)),
                unit_cost=float(m.get("unit_cost", 0)),
                estimated_cost=float(m.get("cost", 0)),
            )
        )
    record_audit(db, user, "consortium_save", "consortium", row.id, {"opportunity": opp.code, "objective": body.objective}, sme_id=lead.id)
    db.commit()
    return {"id": row.id, "saved": True}


@router.get("/saved")
def list_saved_consortia(user: User = Depends(current_user), db: Session = Depends(get_db)):
    lead = default_sme_for(db, user)
    q = db.query(Consortium)
    if user.role == "owner" and lead:
        q = q.filter(Consortium.lead_sme_id == lead.id)
    rows = q.order_by(Consortium.created_at.desc()).limit(20).all()
    items = []
    for c in rows:
        opp = db.get(Opportunity, c.opportunity_id)
        items.append({
            "id": c.id,
            "opportunity_id": c.opportunity_id,
            "opportunity_code": opp.code if opp else None,
            "opportunity_title": opp.title if opp else None,
            "objective": c.objective,
            "feasibility_status": c.feasibility_status,
            "total_capacity": c.total_capacity,
            "required_capacity": c.required_capacity,
            "estimated_cost": c.estimated_cost,
            "solver_status": c.solver_status,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "plan": c.plan,
        })
    return {"items": items}
