"""Azure AI Document Intelligence reader.

Which model reads which file follows what each model accepts (API version 2024-11-30, generally available):
  * prebuilt-layout reads PDF, images (JPEG, PNG, BMP, TIFF), Word, Excel, PowerPoint and HTML. It returns
    paragraphs with their roles, tables with cell positions, and a measured confidence for every word.
  * prebuilt-contract accepts PDF and images only. It returns contract header fields: title, parties, dates and
    jurisdictions.
A spreadsheet is read by the workbook itself for its cell references (see excel.py); the layout model adds the
heading structure of each worksheet. Nothing extracted here is treated as verified: the text, tables and fields
are input for review. When the service cannot be reached, the local reader is used and the document says so.
"""
from __future__ import annotations

import datetime as dt
import re
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

from .canonical import ReadResult, empty_document
from .excel import WorkbookError, read_workbook
from .local import DocumentReadError, LocalDocumentReader, image_size

LAYOUT_FORMATS = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".heif", ".docx", ".xlsx", ".pptx", ".html", ".htm"}
CONTRACT_FORMATS = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}  # prebuilt-contract does not read Office files
IMAGE_FORMATS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".heif"}
HEADING_ROLES = {"title", "sectionHeading"}


class AzureReadError(RuntimeError):
    """The service failed. The message is safe to show and never contains credentials."""


def select_models(filename: str, document_type: str, contract_fields: bool = True) -> list[dict[str, str]]:
    """Models to run, in order, for this file. Raises when no supported model reads the format."""
    ext = Path(filename or "").suffix.lower()
    if ext not in LAYOUT_FORMATS:
        raise DocumentReadError(
            "Azure AI Document Intelligence does not read this file type. Upload a PDF, Word file, Excel workbook or image."
        )
    plan = [{"model": "prebuilt-layout", "purpose": "Text, structure, tables and measured word confidence"}]
    if document_type == "procurement" and ext in CONTRACT_FORMATS and contract_fields:
        plan.append({"model": "prebuilt-contract", "purpose": "Contract header fields (title, parties, dates)"})
    return plan


def _tokens(text: str) -> list[str]:
    out, buf = [], []
    for ch in (text or "").lower():
        if ch.isalnum():
            buf.append(ch)
        elif buf:
            out.append("".join(buf))
            buf = []
    if buf:
        out.append("".join(buf))
    return out


# The SDK keeps a field's value in the attribute named after its type; there is no single `value` attribute.
_SCALAR_VALUES = (
    "value_string", "value_date", "value_time", "value_phone_number", "value_number", "value_integer", "value_boolean",
    "value_country_region", "value_selection_mark", "value_signature", "value_address", "value_currency",
)
_CAMEL = re.compile(r"(?<!^)(?=[A-Z])")


def _plain(field: Any) -> Any:
    """One DocumentField (from prebuilt-contract) as plain JSON: dates as ISO strings, arrays and objects recursively."""
    if field is None or not any(hasattr(field, name) for name in ("value_string", "value_array", "value_object")):
        return field
    for name in _SCALAR_VALUES:
        v = getattr(field, name, None)
        if v is None:
            continue
        if isinstance(v, (dt.date, dt.time)):
            return v.isoformat()
        if hasattr(v, "_data"):  # structured values such as an address or an amount
            return {_CAMEL.sub("_", k).lower(): x for k, x in v._data.items() if x is not None}
        return v
    items = getattr(field, "value_array", None)
    if items is not None:
        return [_plain(x) for x in items]
    obj = getattr(field, "value_object", None)
    if obj is not None:
        return {k: _plain(x) for k, x in obj.items()}
    return None


def normalise_layout(result: Any, kind: str) -> tuple[dict[str, Any], Any, list[dict[str, Any]], dict[str, int], list[str]]:
    """AnalyzeResult (prebuilt-layout) as the canonical document.

    Returns (extracted, confidence_for, tables, paragraph_role_counts, notes). Paragraphs are placed on the page of
    their first bounding region, or when there is none (Word, Excel, HTML) inside the page whose text span contains
    theirs. Table cells are emitted with their table, so a paragraph that lies inside a cell is not repeated."""
    pages_in = list(getattr(result, "pages", None) or [])
    page_words: dict[int, list[Any]] = {p.page_number: list(getattr(p, "words", None) or []) for p in pages_in}
    page_dims = {p.page_number: [p.width, p.height, p.unit] for p in pages_in}
    page_spans = [(p.page_number, [(s.offset, s.offset + s.length) for s in (getattr(p, "spans", None) or [])]) for p in pages_in]

    def page_of(span: Any) -> int | None:
        if span is None:
            return None
        for number, spans in page_spans:
            if any(a <= span.offset < b for a, b in spans):
                return number
        return None

    tables: list[dict[str, Any]] = []
    cell_intervals: list[tuple[int, int]] = []
    for ti, t in enumerate(getattr(result, "tables", None) or []):
        cells = list(getattr(t, "cells", None) or [])
        grid: dict[int, dict[int, str]] = defaultdict(dict)
        pages_seen, header = set(), []
        for c in cells:
            for s in getattr(c, "spans", None) or []:
                cell_intervals.append((s.offset, s.offset + s.length))
            regions = list(getattr(c, "bounding_regions", None) or [])
            cn = regions[0].page_number if regions else page_of(c.spans[0] if getattr(c, "spans", None) else None)
            if cn is not None:
                pages_seen.add(cn)
            grid[c.row_index][c.column_index] = (c.content or "").strip()
            if str(getattr(getattr(c, "kind", None), "value", getattr(c, "kind", ""))) == "columnHeader":
                header.append((c.content or "").strip())
        width = max((len(r) for r in grid.values()), default=0)
        tables.append(
            {
                "index": ti,
                "pages": sorted(pages_seen),
                "page": min(pages_seen) if pages_seen else None,
                "row_count": t.row_count,
                "column_count": t.column_count,
                "header": header,
                "rows": [[grid[r].get(c, "") for c in range(width)] for r in sorted(grid)],
            }
        )

    paras_by_page: dict[int, list[dict[str, Any]]] = defaultdict(list)
    roles: dict[str, int] = defaultdict(int)
    for para in getattr(result, "paragraphs", None) or []:
        spans = list(getattr(para, "spans", None) or [])
        first = spans[0] if spans else None
        regions = list(getattr(para, "bounding_regions", None) or [])
        number = regions[0].page_number if regions else page_of(first)
        if number is None or number not in page_words:
            continue
        if first and any(a <= first.offset and first.offset + first.length <= b for a, b in cell_intervals):
            continue  # cell text is emitted with its table row
        role = str(getattr(getattr(para, "role", None), "value", "") or "")
        roles[role or "none"] += 1
        paras_by_page[number].append(
            {
                "offset": first.offset if first else 10**12,
                "text": para.content or "",
                "role": role or None,
                "polygons": [list(r.polygon) for r in regions if getattr(r, "polygon", None)],
            }
        )

    def table_rows_on(number: int) -> list[dict[str, Any]]:
        out = []
        for ti, t in enumerate(getattr(result, "tables", None) or []):
            rows: dict[int, list[Any]] = defaultdict(list)
            for c in getattr(t, "cells", None) or []:
                regions = list(getattr(c, "bounding_regions", None) or [])
                cn = regions[0].page_number if regions else page_of(c.spans[0] if getattr(c, "spans", None) else None)
                if cn == number:
                    rows[c.row_index].append(c)
            for r in sorted(rows):
                cs = sorted(rows[r], key=lambda c: c.column_index)
                polys = []
                for c in cs:
                    for reg in getattr(c, "bounding_regions", None) or []:
                        if getattr(reg, "polygon", None):
                            polys.append(list(reg.polygon))
                out.append(
                    {
                        "offset": min((s.offset for c in cs for s in (getattr(c, "spans", None) or [])), default=10**12),
                        "block": {
                            "type": "table_row",
                            "text": " | ".join((c.content or "").strip() for c in cs),
                            "table": ti,
                            "row": r,
                            "polygons": polys,
                            "locator": {"kind": kind, "page": number, "table": ti, "row": r, "polygons": polys, "azure_size": page_dims.get(number)},
                        },
                    }
                )
        return out

    extracted = empty_document(kind, "azure_di", str(getattr(result, "model_id", None) or "prebuilt-layout"))
    notes = [
        f"Service warning ({getattr(w, 'code', 'warning')}): {getattr(w, 'message', '')}".strip()
        for w in (getattr(result, "warnings", None) or [])
    ]
    all_confidences: list[float] = []
    for p in pages_in:
        n = p.page_number
        items: list[tuple[int, int, Any]] = [(q["offset"], 0, q) for q in paras_by_page.get(n, [])]
        items += [(x["offset"], 1, x["block"]) for x in table_rows_on(n)]
        items.sort(key=lambda q: (q[0], q[1]))
        blocks, para_index = [], 0
        for _offset, kind_index, item in items:
            if kind_index:
                blocks.append(item)
                continue
            blocks.append(
                {
                    "type": "paragraph",
                    "text": item["text"],
                    "paragraph": para_index,
                    "role": item["role"],
                    "row": None,
                    "locator": {
                        "kind": kind, "page": n, "paragraph": para_index, "polygons": item["polygons"], "azure_size": page_dims.get(n),
                    },
                }
            )
            para_index += 1
        para_text = "\n\n".join(b["text"] for b in blocks if b["type"] == "paragraph")
        table_text = "\n".join(b["text"] for b in blocks if b["type"] == "table_row")
        confidences = [float(w.confidence) for w in page_words.get(n, []) if getattr(w, "confidence", None) is not None]
        all_confidences.extend(confidences)
        extracted["pages"].append(
            {
                "page": n,
                "text": para_text + ("\n" + table_text if table_text else ""),
                "blocks": blocks,
                "locator_kind": "page",
                "words": len(page_words.get(n, [])),
                "ocr_confidence": round(statistics.fmean(confidences), 4) if confidences else None,
            }
        )
    extracted["page_count"] = len(extracted["pages"])
    extracted["meta"] = {"api_version": getattr(result, "api_version", None)}
    extracted["structure"] = {"paragraph_roles": dict(roles)}

    def confidence_for(page: int | None, text: str) -> tuple[float, str] | None:
        """Measured mean confidence of the service's words for a passage: (value, basis). basis is 'passage' when the
        words of the passage were located, or 'page' when only the page's words could be averaged."""
        number = page if page in page_words else (pages_in[0].page_number if page is None and pages_in else None)
        words = page_words.get(number) if number is not None else None
        if not words:
            return None
        toks = _tokens(text)
        flat = [(i, t) for i, w in enumerate(words) for t in _tokens(w.content)]
        n = len(toks)
        if n:
            for start in range(0, max(1, len(flat) - n + 1)):
                if [t for _i, t in flat[start : start + n]] == toks:
                    idxs = {i for i, _t in flat[start : start + n]}
                    vals = [float(words[i].confidence) for i in idxs if getattr(words[i], "confidence", None) is not None]
                    if vals:
                        return round(statistics.fmean(vals), 4), "passage"
        vals = [float(w.confidence) for w in words if getattr(w, "confidence", None) is not None]
        return (round(statistics.fmean(vals), 4), "page") if vals else None

    return extracted, confidence_for, tables, dict(roles), notes


def normalise_contract(result: Any) -> dict[str, Any] | None:
    """AnalyzeResult (prebuilt-contract) header fields, each with the service's own confidence for it. The service's
    confidence says how sure it is that it read the field, not that the field is true."""
    docs = list(getattr(result, "documents", None) or [])
    if not docs or not getattr(docs[0], "fields", None):
        return None
    out: dict[str, Any] = {}
    for name, f in docs[0].fields.items():
        value = _plain(f)
        if value is None:
            continue  # the service did not find this field in the document
        regions = list(getattr(f, "bounding_regions", None) or [])
        out[name] = {
            "value": value,
            "confidence": round(float(f.confidence), 4) if getattr(f, "confidence", None) is not None else None,
            "page": regions[0].page_number if regions else None,
        }
    return out or None


def merge_workbook(extracted: dict[str, Any], path: Path) -> dict[str, Any]:
    """Give a spreadsheet read by the service its cell references.

    The rows and cells come from the workbook itself. The service's layout result contributes the heading structure:
    a title or section heading it found on a worksheet labels the rows below it."""
    try:
        grid = read_workbook(path)
    except WorkbookError:
        return {"headings": [], "worksheets": []}
    headings: list[dict[str, Any]] = []
    for page in extracted["pages"]:
        gpage = next((g for g in grid["pages"] if g["page"] == page["page"]), None)
        if gpage is None:
            continue
        found = []
        for b in page["blocks"]:
            if b["type"] == "paragraph" and b.get("role") in HEADING_ROLES and b["text"].strip():
                needle = " ".join(b["text"].split()).lower()
                row_no = next(
                    (
                        gb["row"]
                        for gb in gpage["blocks"]
                        if needle in " ".join(gb["text"].split()).lower() or any(needle == " ".join(v.split()).lower() for v in gb.get("values", []))
                    ),
                    None,
                )
                if row_no is not None:
                    found.append({"row": row_no, "text": b["text"].strip()[:120], "role": b["role"]})
        headings.append({"page": page["page"], "sheet": gpage["sheet"], "headings": found})
        for gb in gpage["blocks"]:
            above = [h for h in found if h["row"] < gb["row"]]
            gb["section"] = above[-1]["text"] if above else gpage["sheet"]
    worksheets = (grid.pop("structure", {}) or {}).get("worksheets", [])
    grid["engine"], grid["model"] = "azure_di", extracted["model"]
    grid["meta"] = {**extracted["meta"], **grid["meta"]}
    extracted.clear()
    extracted.update(grid)
    return {"headings": headings, "worksheets": worksheets}


class AzureDocumentReader:
    engine = "azure_di"
    name = "Azure AI Document Intelligence"

    def __init__(
        self,
        endpoint: str,
        api_key: str,
        api_version: str = "2024-11-30",
        timeout_seconds: int = 180,
        contract_fields: bool = True,
        client: Any = None,
    ):
        self.endpoint, self.api_key, self.api_version = endpoint, api_key, api_version
        self.timeout_seconds, self.contract_fields = timeout_seconds, contract_fields
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            from azure.ai.documentintelligence import DocumentIntelligenceClient
            from azure.core.credentials import AzureKeyCredential

            self._client = DocumentIntelligenceClient(endpoint=self.endpoint, credential=AzureKeyCredential(self.api_key))
        return self._client

    def _analyze(self, model: str, data: bytes) -> Any:
        from azure.ai.documentintelligence.models import AnalyzeDocumentRequest

        try:
            poller = self._get_client().begin_analyze_document(model, AnalyzeDocumentRequest(bytes_source=data), polling_interval=2)
            poller.wait(timeout=self.timeout_seconds)
            if not poller.done():
                raise AzureReadError(f"{model} did not finish within {self.timeout_seconds} seconds")
            return poller.result()
        except AzureReadError:
            raise
        except Exception as e:  # noqa: BLE001 - every failure becomes one safe, showable message
            status = getattr(e, "status_code", None)
            code = str(getattr(getattr(e, "error", None), "code", "") or "")
            if status in (401, 403):
                raise AzureReadError("Azure AI Document Intelligence rejected the credentials (HTTP %s)." % status) from e
            if status == 429:
                raise AzureReadError("Azure AI Document Intelligence is limiting requests at the moment (HTTP 429).") from e
            if status is not None:
                detail = (getattr(e, "message", "") or "").split("\n")[0][:160]
                raise AzureReadError(
                    f"Azure AI Document Intelligence could not read the file with {model} (HTTP {status}{', ' + code if code else ''}). {detail}".strip()
                ) from e
            raise AzureReadError(f"Azure AI Document Intelligence could not be reached ({type(e).__name__}).") from e

    def read(self, path: str | Path, filename: str = "", document_type: str = "evidence") -> ReadResult:
        p = Path(path)
        ext = p.suffix.lower()
        plan = select_models(filename or p.name, document_type, self.contract_fields)
        kind = "image" if ext in IMAGE_FORMATS else ext.lstrip(".")
        data = p.read_bytes()
        try:
            layout = self._analyze(plan[0]["model"], data)
            if not list(getattr(layout, "pages", None) or []):
                raise AzureReadError(f"Azure AI Document Intelligence returned no pages for this file with {plan[0]['model']}.")
            extracted, confidence_for, tables, roles, notes = normalise_layout(layout, kind)
        except AzureReadError as e:
            return self._fallback(p, filename, document_type, str(e))

        structure: dict[str, Any] = {
            "engine": "azure_di",
            "model": plan[0]["model"],
            "models_used": [m["model"] for m in plan],
            "api_version": getattr(layout, "api_version", None) or self.api_version,
            "tables": tables,
            "paragraph_roles": roles,
            "key_fields": None,
            "ocr_confidence": None,
            "notes": notes,
        }
        if len(plan) > 1:
            try:
                structure["key_fields"] = normalise_contract(self._analyze(plan[1]["model"], data))
            except AzureReadError as e:
                structure["notes"].append(str(e))
        confidences = [pg["ocr_confidence"] for pg in extracted["pages"] if pg.get("ocr_confidence") is not None]
        if confidences:
            structure["ocr_confidence"] = {
                "mean": round(statistics.fmean(confidences), 4),
                "min": round(min(confidences), 4),
                "words": sum(pg.get("words", 0) for pg in extracted["pages"]),
                "pages": len(confidences),
            }
        if kind == "xlsx":
            merged = merge_workbook(extracted, p)
            structure["worksheets"] = merged["worksheets"]
            structure["worksheet_headings"] = merged["headings"]
            structure["cell_references"] = "Read from the workbook itself (openpyxl); the service returns text per worksheet."
        if kind == "image":
            size = image_size(p)
            extracted["page_sizes"] = [size] if size else []
        return ReadResult(extracted=extracted, structure=structure, confidence_for=confidence_for)

    def _fallback(self, p: Path, filename: str, document_type: str, reason: str) -> ReadResult:
        """Read locally when the service fails, and say so on the document."""
        result = LocalDocumentReader().read(p, filename, document_type)
        result.structure["fallback"] = {
            "from": "azure_di",
            "reason": reason,
            "label": f"Azure AI Document Intelligence was not used: {reason} The local reader read the file instead.",
        }
        result.structure["notes"] = [result.structure["fallback"]["label"], *result.structure.get("notes", [])]
        return result
