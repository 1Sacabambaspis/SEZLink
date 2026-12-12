"""FastAPI application entry point for SEZLink."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import auth, consortium, documents, evidence, graph, opportunities, smes, system, workspace
from .config import get_settings, llm_configured
from .db import is_postgres
from .seed import ensure_seeded
from .services.di import reader_status
from .services.embeddings import get_embedding_provider


@asynccontextmanager
async def lifespan(_app: FastAPI):
    s = get_settings()
    if s.seed_on_startup:
        ensure_seeded()
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="SEZLink API",
        version="0.1.0",
        description="SME readiness, document intelligence, hybrid evidence retrieval, opportunity matching, a capability knowledge graph, and consortium optimisation for the Johor–Singapore corridor.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(HTTPException)
    async def http_error(_req: Request, exc: HTTPException):
        if isinstance(exc.detail, dict) and "code" in exc.detail and "message" in exc.detail:
            return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": f"http_{exc.status_code}", "message": str(exc.detail)}})

    @app.exception_handler(Exception)
    async def unhandled_error(_req: Request, _exc: Exception):
        # Keeps crash details out of the response; the traceback still reaches the server log.
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "server_error", "message": "The server ran into an unexpected error."}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_req: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "validation_error", "message": "Some submitted fields were invalid.", "details": exc.errors()}},
        )

    @app.get("/api/v1/health", tags=["system"])
    def health():
        reader = reader_status(s)
        return {
            "status": "ok",
            "database": "postgresql" if is_postgres() else "sqlite",
            "extraction_mode": "llm" if llm_configured(s) else "rules",
            "document_reader": reader["engine"],
            "semantic_encoder": get_embedding_provider(s).kind,
        }

    prefix = "/api/v1"
    app.include_router(auth.router, prefix=prefix)
    app.include_router(smes.router, prefix=prefix)
    app.include_router(opportunities.router, prefix=prefix)
    app.include_router(documents.router, prefix=prefix)
    app.include_router(consortium.router, prefix=prefix)
    app.include_router(evidence.router, prefix=prefix)
    app.include_router(graph.router, prefix=prefix)
    app.include_router(system.router, prefix=prefix)
    app.include_router(workspace.router, prefix=prefix)
    return app


app = create_app()
