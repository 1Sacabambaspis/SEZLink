"""What the platform is running and in what role, so the interface can tell a connected service from a labelled
fallback. Also the retrieval quality checks, computed live."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import Settings, get_settings, llm_configured
from ..db import get_db, is_postgres
from ..models import User
from ..security import current_user

router = APIRouter(tags=["system"])


def solver_status() -> dict:
    try:
        import ortools
        from ortools.sat.python import cp_model  # noqa: F401

        return {"name": "Google OR-Tools CP-SAT", "version": ortools.__version__, "available": True,
                "role": "Decides which partner plans reach the target and which rules each plan satisfies; a language model never does."}
    except Exception:  # noqa: BLE001
        return {"name": "Exact enumeration (OR-Tools not installed)", "version": None, "available": False,
                "role": "Decides partner plans for small partner lists; a language model never does."}


def graph_status() -> dict:
    return {
        "storage": "relational",
        "storage_label": "Relational database" + (" (PostgreSQL)" if is_postgres() else " (SQLite)"),
        "role": "Every relationship is a stored record: certifications, capabilities, evidence links, requirement rules and review decisions.",
    }


def language_model_status(s: Settings) -> dict:
    configured = llm_configured(s)
    return {
        "configured": configured,
        "model": s.llm_model if configured else None,
        "used_for": ["Reading requirements from a tender (optional)", "Answering a question in the document viewer (optional)"],
        "never_used_for": ["Readiness scores", "Opportunity matching", "Consortium feasibility"],
        "note": None if configured else "No language model is connected: requirements are found by wording rules and document questions return the relevant passages.",
    }


@router.get("/system/capabilities")
def capabilities(user: User = Depends(current_user)):
    from ..services.di import reader_status
    from ..services.evidence_retrieval import retrieval_status
    from ..services.embeddings import embedding_status

    s = get_settings()
    return {
        "document_intelligence": reader_status(s),
        "retrieval": {**retrieval_status(s), "embedding": embedding_status(s)},
        "knowledge_graph": graph_status(),
        "solver": solver_status(),
        "language_model": language_model_status(s),
        # Limits the interface states out loud, so it never quotes a number the server does not enforce
        "limits": {
            "max_upload_bytes": s.max_upload_bytes,
            "max_upload_label": f"{s.max_upload_bytes // (1024 * 1024)} MB",
            "max_members_per_consortium": s.max_members_per_consortium,
        },
        "database": "postgresql" if is_postgres() else "sqlite",
    }


@router.get("/retrieval/evaluation")
def retrieval_evaluation(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..services.evidence_retrieval import RetrievalUnavailable
    from ..services.retrieval_eval import run_retrieval_evaluation

    try:
        return run_retrieval_evaluation(db, get_settings())
    except RetrievalUnavailable as e:
        raise HTTPException(status_code=503, detail={"code": "retrieval_unavailable", "message": str(e)}) from e
