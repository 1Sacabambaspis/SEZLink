"""Document reading behind the processing pipeline.

`read_document` picks the reader: Azure AI Document Intelligence when an endpoint and key are configured, otherwise
the local reader. The result is the same canonical shape either way, with the engine recorded on it."""
from __future__ import annotations

from pathlib import Path

from ...config import Settings, azure_di_configured, get_settings
from .azure import AzureDocumentReader
from .canonical import ReadResult
from .local import DocumentReadError, LocalDocumentReader

__all__ = ["get_reader", "read_document", "reader_status", "DocumentReadError", "ReadResult"]

_SHOWN_FORMATS = (".pdf", ".docx", ".xlsx", ".png")


def get_reader(settings: Settings | None = None):
    s = settings or get_settings()
    if azure_di_configured(s):
        return AzureDocumentReader(
            s.azure_di_endpoint,  # type: ignore[arg-type]
            s.azure_di_api_key,  # type: ignore[arg-type]
            api_version=s.azure_di_api_version,
            timeout_seconds=s.azure_di_timeout_seconds,
            contract_fields=s.azure_di_contract_fields,
        )
    return LocalDocumentReader()


def model_plan(contract_fields: bool = True) -> dict[str, dict[str, list[str]]]:
    """Which model reads which file type, per kind of document. Not every model reads every format, so the plan
    differs between a supplier's own evidence (PDF, Word, Excel, photos of certificates) and a tender."""
    from .azure import select_models

    plan: dict[str, dict[str, list[str]]] = {}
    for document_type in ("evidence", "procurement"):
        plan[document_type] = {}
        for ext in _SHOWN_FORMATS:
            try:
                plan[document_type][ext] = [m["model"] for m in select_models(f"document{ext}", document_type, contract_fields)]
            except DocumentReadError:
                plan[document_type][ext] = []
    return plan


def reader_status(settings: Settings | None = None) -> dict:
    """What the interface needs to say about reading: which engine is active and which types it accepts."""
    from .azure import LAYOUT_FORMATS

    s = settings or get_settings()
    connected = azure_di_configured(s)
    return {
        "configured": connected,
        "engine": "azure_di" if connected else "local",
        "engine_label": "Azure AI Document Intelligence" if connected else "Local document reader",
        "layout_model": "prebuilt-layout",
        "contract_model": "prebuilt-contract" if s.azure_di_contract_fields else None,
        "api_version": s.azure_di_api_version,
        "model_plan": model_plan(s.azure_di_contract_fields) if connected else None,
        "accepts": sorted(LAYOUT_FORMATS) if connected else [".pdf", ".docx", ".xlsx"],
        "note": None
        if connected
        else "Azure AI Document Intelligence is not connected. Files are read locally from their text layer; scans and photos are not read.",
    }


def read_document(path: str | Path, filename: str = "", document_type: str = "evidence", settings: Settings | None = None) -> ReadResult:
    return get_reader(settings).read(path, filename, document_type)
