"""Evidence retrieval over the stored documents.

Loads the passages a user is allowed to read, keeps their vectors current with the embedding model in use, runs the
hybrid search and attaches a source reference and an explanation to every hit. Nothing here decides whether a
passage satisfies a requirement: that is for the matching engine or a person. Retrieval proposes, with reasons."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import Chunk, Document
from .embeddings import get_embedding_provider
from .retrieval import STRATEGIES, hybrid_search, index_text


class RetrievalUnavailable(RuntimeError):
    """The vector leg could not run. The message is safe to show."""


def accessible_document_ids(db: Session, user) -> list[int]:
    """Documents this user may read: an owner sees their own evidence and the public tender documents."""
    q = db.query(Document.id)
    if user.role == "owner":
        q = q.filter((Document.sme_id == user.sme_id) | ((Document.document_type == "procurement") & Document.sme_id.is_(None)))
    elif user.role == "viewer":
        q = q.filter(((Document.document_type == "procurement") & Document.sme_id.is_(None)) | (Document.sme_id == user.sme_id))
    return [row[0] for row in q.order_by(Document.id).all()]


def load_pool(db: Session, user=None, document_type: str | None = None, document_ids: list[int] | None = None, everything: bool = False):
    """(search pool, chunk rows). The pool is the list hybrid_search ranks; rows are the ORM objects behind it."""
    q = db.query(Document)
    if not everything:
        allowed = accessible_document_ids(db, user) if user is not None else []
        q = q.filter(Document.id.in_(allowed)) if allowed else q.filter(False)
    if document_type:
        q = q.filter(Document.document_type == document_type)
    if document_ids:
        q = q.filter(Document.id.in_(document_ids))
    docs = q.order_by(Document.id).all()
    by_id = {d.id: d for d in docs}
    rows = (
        db.query(Chunk).filter(Chunk.document_id.in_(list(by_id))).order_by(Chunk.document_id, Chunk.chunk_index).all() if by_id else []
    )
    pool = []
    for c in rows:
        d = by_id[c.document_id]
        meta = c.metadata_ or {}
        pool.append(
            {
                "chunk_id": c.id,
                "index": c.chunk_index,
                "document_id": d.id,
                "document_name": d.document_name,
                "document_type": d.document_type,
                "opportunity_id": d.opportunity_id,
                "source_kind": d.source_kind,
                "page": c.page_number,
                "text": c.chunk_text,
                "section": c.section,
                "context": meta.get("context"),
                "sheet": meta.get("sheet"),
                "kind": meta.get("kind"),
                "row": meta.get("row"),
                "locator": meta.get("locator") or {"kind": d.source_kind or "pdf", "page": c.page_number},
                "embedding": c.embedding,
                "embedding_model": meta.get("embedding_model"),
            }
        )
    return pool, rows


def refresh_embeddings(db: Session, rows: list[Chunk], pool: list[dict[str, Any]], provider) -> int:
    """Re-embed passages whose vector came from a different model (or none), so vectors are never compared across
    models. Returns how many were re-embedded."""
    stale = [(r, p) for r, p in zip(rows, pool) if not p.get("embedding") or p.get("embedding_model") != provider.name]
    if not stale:
        return 0
    try:
        vectors = provider.embed([index_text(p) for _r, p in stale])
    except Exception as e:  # noqa: BLE001
        raise RetrievalUnavailable(f"The embedding service failed, so passages could not be compared ({type(e).__name__}).") from e
    for (r, p), v in zip(stale, vectors):
        p["embedding"], p["embedding_model"] = v, provider.name
        r.embedding = v
        r.metadata_ = {**(r.metadata_ or {}), "embedding_model": provider.name}
    db.commit()
    return len(stale)


def default_strategy(settings: Settings | None = None) -> str:
    s = settings or get_settings()
    return "hybrid_rerank" if s.retrieval_rerank else "hybrid"


def source_ref(chunk: dict[str, Any]) -> dict[str, Any]:
    loc = chunk.get("locator") or {}
    return {
        "page": chunk.get("page"),
        "sheet": chunk.get("sheet") or loc.get("sheet"),
        "row": chunk.get("row"),
        "cells": loc.get("cells"),
        "table": loc.get("table"),
        "locator": loc,
        "document_id": chunk.get("document_id"),
        "document_name": chunk.get("document_name"),
        "document_type": chunk.get("document_type"),
        "has_page_image": (chunk.get("source_kind") or "pdf") in ("pdf", "image"),
    }


def search_evidence(
    db: Session,
    user,
    query: str,
    k: int = 8,
    document_type: str | None = None,
    document_ids: list[int] | None = None,
    strategy: str | None = None,
    settings: Settings | None = None,
    pool: list[dict[str, Any]] | None = None,
    query_vec: list[float] | None = None,
) -> dict[str, Any]:
    s = settings or get_settings()
    provider = get_embedding_provider(s)
    if pool is None:
        pool, rows = load_pool(db, user=user, document_type=document_type, document_ids=document_ids)
        try:
            refresh_embeddings(db, rows, pool, provider)
        except RetrievalUnavailable:
            db.rollback()
            raise
    if not pool:
        return {"hits": [], "meta": {"passages_searched": 0, "documents_searched": 0, "strategy": None}}
    try:
        qvec = query_vec or provider.embed_query([query])[0]
    except Exception as e:  # noqa: BLE001
        raise RetrievalUnavailable(f"The embedding service failed, so the question could not be compared ({type(e).__name__}).") from e
    chosen = strategy or default_strategy(s)
    hits = hybrid_search(pool, query, qvec, k=k, rrf_k=s.retrieval_rrf_k, strategy=chosen, lexical_min=s.retrieval_lexical_min,
                         lexical_min_coverage=s.retrieval_lexical_min_coverage, lexical_min_terms=s.retrieval_lexical_min_terms)
    for h in hits:
        h["source"] = source_ref(h["chunk"])
        h["chunk"].pop("embedding_model", None)
    return {
        "hits": hits,
        "meta": {
            "strategy": chosen,
            "lexical": "BM25 over passage wording",
            "semantic": provider.name if chosen != "lexical" else None,
            "semantic_is_model": provider.kind == "semantic",
            "fusion": "Reciprocal rank fusion" if chosen.startswith("hybrid") else None,
            "rerank": chosen == "hybrid_rerank",
            "passages_searched": len(pool),
            "documents_searched": len({p["document_id"] for p in pool}),
            "filters": {"document_type": document_type, "document_ids": document_ids},
        },
    }


def retrieval_status(settings: Settings | None = None) -> dict[str, Any]:
    s = settings or get_settings()
    provider = get_embedding_provider(s)
    return {
        "strategies": list(STRATEGIES),
        "default_strategy": default_strategy(s),
        "fusion": f"Reciprocal rank fusion (k={s.retrieval_rrf_k})",
        "lexical": "BM25",
        "rerank": "Query-term coverage and exact identifier matches reorder the top fused results" if s.retrieval_rerank else None,
        "minimum_match": (
            f"A passage counts as a wording match only if it contains at least {s.retrieval_lexical_min_coverage:.0%} of the question's "
            f"content terms (never fewer than {s.retrieval_lexical_min_terms}) and scores at least {s.retrieval_lexical_min:.0%} of the best wording score"
        ),
        "weights": "Wording and meaning count equally",
        "encoder": provider.name,
        "encoder_kind": provider.kind,
    }
