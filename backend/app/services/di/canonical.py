"""The shape every document reader returns, whichever service did the reading.

A reader turns a file into pages, and each page into ordered blocks. Every block carries a locator saying exactly
where it came from: a page and polygon for PDFs and images, a worksheet row and cell range for spreadsheets, a
paragraph index for Word files. Downstream steps (chunking, retrieval, requirement extraction, evidence review)
keep that locator so any statement can be traced back to its source.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

READER_ENGINES = {"azure_di": "Azure AI Document Intelligence", "local": "Local document reader"}


@dataclass
class ReadResult:
    extracted: dict[str, Any]  # pages and blocks, consumed by chunking and extraction
    structure: dict[str, Any]  # JSON summary kept on the document row (tables, key fields, OCR confidence, notes)
    confidence_for: Callable[[int | None, str], float | None] | None = None  # measured OCR confidence for a passage


def empty_document(kind: str, engine: str, model: str) -> dict[str, Any]:
    return {
        "kind": kind,  # pdf | docx | xlsx | image
        "engine": engine,  # azure_di | local
        "model": model,  # azure model id, or pymupdf | python-docx | openpyxl
        "models_used": [model],
        "pages": [],
        "page_count": 0,
        "page_sizes": [],
        "meta": {},
    }


def page_of(extracted: dict[str, Any], page: int | None) -> dict[str, Any] | None:
    if page is None:
        return extracted["pages"][0] if extracted["pages"] else None
    return next((p for p in extracted["pages"] if p.get("page") == page), None)


def locator_for_text(extracted: dict[str, Any], page: int | None, text: str) -> dict[str, Any] | None:
    """Locator of the block on `page` that contains `text` (whitespace-insensitive), or a page-level locator."""
    pg = page_of(extracted, page)
    if pg is None:
        return None
    needle = " ".join((text or "").split()).lower()
    if needle:
        for b in pg.get("blocks") or []:
            if needle in " ".join((b.get("text") or "").split()).lower():
                return dict(b["locator"])
    loc = {"kind": extracted["kind"], "page": pg.get("page")}
    if pg.get("sheet"):
        loc["sheet"] = pg["sheet"]
    return loc


def describe_locator(locator: dict[str, Any] | None, page: int | None = None) -> str:
    """Plain-English source reference: 'page 3', "Sheet 'Machines', row 4 (A4:E4)", 'paragraph 7'.

    Paragraphs and table rows are counted as a person counts them, from 1. The locator itself counts from 0."""
    if not locator:
        return f"page {page}" if page else "unpaginated"
    kind = locator.get("kind")
    if kind == "xlsx" or locator.get("sheet"):
        sheet = locator.get("sheet") or f"worksheet {locator.get('page')}"
        if locator.get("row") and locator.get("cells"):
            return f"Sheet '{sheet}', row {locator['row']} ({locator['cells']})"
        if locator.get("row_from"):
            return f"Sheet '{sheet}', rows {locator['row_from']}–{locator['row_to']}"
        return f"Sheet '{sheet}'"
    if kind == "docx":
        # Word files have no fixed pages, so a passage is known by its paragraphs or by its place in a table.
        numbers = locator.get("paragraphs") or ([locator["paragraph"]] if locator.get("paragraph") is not None else [])
        if numbers:
            first, last = numbers[0] + 1, numbers[-1] + 1
            return f"paragraph {first}" if first == last else f"paragraphs {first}–{last}"
        if locator.get("table") is not None and locator.get("row") is not None:
            return f"table {int(locator['table']) + 1}, row {int(locator['row']) + 1}"
        return "Word document"
    if locator.get("table") is not None and locator.get("row") is not None:
        return f"page {locator.get('page') or page}, table {int(locator['table']) + 1}, row {int(locator['row']) + 1}"
    # A passage of a page is found by its page; the viewer marks the passage itself on that page.
    pg = locator.get("page") or page
    return f"page {pg}" if pg else "unpaginated"


def jump_for_locator(locator: dict[str, Any] | None, page: int | None = None) -> tuple[int | None, str | None]:
    """(page to open, worksheet name) for the document viewer."""
    if not locator:
        return page, None
    return locator.get("page") or page, locator.get("sheet")
