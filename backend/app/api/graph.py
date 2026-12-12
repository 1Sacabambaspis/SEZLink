"""SME capability knowledge graph endpoints: relationship discovery and explainable partner suggestions.
Every answer comes from stored records (see domains/knowledge_graph.py); nothing here is a demonstration."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..domains import knowledge_graph as kg
from ..models import Opportunity, SME, User
from ..security import assert_sme_read, current_user, default_sme_for

router = APIRouter(prefix="/graph", tags=["knowledge graph"])

# An owner sees which records other businesses hold (that is what partner discovery is for) but not their
# documents: those stay private to the business that uploaded them.
INCLUDES_PRIVATE = ("admin", "viewer")


def _lead(db: Session, user: User, sme_id: int | None) -> SME:
    sme = db.get(SME, sme_id) if sme_id else default_sme_for(db, user)
    if not sme:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "No business profile found."})
    assert_sme_read(user, sme.id)
    return sme


@router.get("/summary")
def graph_summary(sme_id: int | None = Query(default=None), user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = _lead(db, user, sme_id)
    return kg.summary(db, sme)


@router.get("/partners")
def partners(
    sme_id: int | None = Query(default=None),
    opportunity_id: int | None = Query(default=None),
    limit: int = Query(default=8, ge=1, le=25),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Which businesses complement this one, and exactly what each one closes."""
    sme = _lead(db, user, sme_id)
    return kg.suggest_partners(db, sme, opportunity_id=opportunity_id, include_private=user.role in INCLUDES_PRIVATE, limit=limit)


@router.get("/view")
def view(
    sme_id: int | None = Query(default=None),
    opportunity_id: int | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Nodes and edges for the relationship diagram."""
    sme = _lead(db, user, sme_id)
    return kg.graph_view(db, sme, opportunity_id=opportunity_id, include_private=user.role in INCLUDES_PRIVATE)


@router.get("/certifications/{standard}/holders")
def holders(
    standard: str,
    verified_only: bool = Query(default=True),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return kg.certification_holders(db, standard, verified_only=verified_only, include_private=user.role in INCLUDES_PRIVATE)


@router.get("/opportunities/{opportunity_id}/contributors")
def contributors(opportunity_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Which businesses could contribute to an opportunity, requirement by requirement."""
    opp = db.get(Opportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Opportunity not found."})
    return kg.contributors(db, opp, include_private=user.role in INCLUDES_PRIVATE)


@router.get("/gaps/{code}/closers")
def closers(code: str, sme_id: int | None = Query(default=None), user: User = Depends(current_user), db: Session = Depends(get_db)):
    sme = _lead(db, user, sme_id)
    return kg.gap_closers(db, sme, code, include_private=user.role in INCLUDES_PRIVATE)
