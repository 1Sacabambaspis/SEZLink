"""Application settings. Every value can be overridden by an environment variable prefixed with SEZLINK_."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# <repo>/backend/app/config.py -> <repo>
ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_prefix="SEZLINK_", extra="ignore")

    # Database. SQLite by default so the project runs with no external services; point SEZLINK_DATABASE_URL at a
    # PostgreSQL database to run the same relational schema there.
    database_url: str = f"sqlite:///{ROOT / 'backend' / 'sezlink.db'}"
    secret_key: str = "dev-only-secret-change-before-deploying"
    access_token_minutes: int = 60 * 12
    cors_origins: list[str] = ["http://localhost:3000"]
    storage_dir: Path = ROOT / "storage"
    demo_data_dir: Path = ROOT / "data" / "demo"

    # Azure AI Document Intelligence: the document reader for contracts, tenders, certificates and spreadsheets.
    # With an endpoint and key the pipeline reads every supported file through the service; without them the local
    # reader (PyMuPDF, python-docx, openpyxl) is used and the interface says so.
    azure_di_endpoint: str | None = None
    azure_di_api_key: str | None = None
    azure_di_api_version: str = "2024-11-30"
    azure_di_contract_fields: bool = True  # run prebuilt-contract on tender PDFs/images for header fields
    azure_di_timeout_seconds: int = 180

    # LLM provider (any OpenAI-compatible chat completions API). Used only for requirement extraction and Q&A.
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    provider_timeout_seconds: int = 40

    # Vector leg of hybrid retrieval. "auto" uses the embedding API when configured, otherwise the local ONNX
    # semantic model when it can be loaded, otherwise hashed lexical features (which are not semantic and are
    # labelled that way). The hashed fallback has no model to download.
    embedding_base_url: str | None = None
    embedding_api_key: str | None = None
    embedding_model: str | None = None
    semantic_encoder: str = "auto"  # auto | onnx | hashed
    semantic_model: str = "BAAI/bge-small-en-v1.5"
    semantic_cache_dir: Path = ROOT / ".cache" / "semantic-models"
    local_embedding_dim: int = 384

    # Retrieval: reciprocal-rank fusion of BM25 (lexical) and vector similarity (semantic).
    retrieval_rrf_k: int = 60
    retrieval_rerank: bool = True
    # Minimum-match rule for the wording method inside the fusion (see services/retrieval.hybrid_search)
    retrieval_lexical_min: float = 0.75
    retrieval_lexical_min_coverage: float = 0.5
    retrieval_lexical_min_terms: int = 2  # deterministic reranking of the fused top results (term coverage, exact identifiers)

    # Scoring and limits.
    declared_credit: float = 0.5
    max_upload_bytes: int = 15 * 1024 * 1024
    max_members_per_consortium: int = 4
    seed_on_startup: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()


def llm_configured(s: Settings | None = None) -> bool:
    s = s or get_settings()
    return bool(s.llm_base_url and s.llm_api_key and s.llm_model)


def embeddings_configured(s: Settings | None = None) -> bool:
    s = s or get_settings()
    return bool(s.embedding_base_url and s.embedding_api_key and s.embedding_model)


def azure_di_configured(s: Settings | None = None) -> bool:
    s = s or get_settings()
    return bool(s.azure_di_endpoint and s.azure_di_api_key)
