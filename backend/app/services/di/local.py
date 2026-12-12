"""The local document reader: PyMuPDF for PDFs, python-docx for Word files, openpyxl for Excel workbooks.
It reads the text layer that is already in the file; it does not perform OCR, so a scanned PDF without a text
layer is rejected with an explanation rather than silently producing nothing."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .canonical import ReadResult, empty_document
from .excel import WorkbookError, read_workbook

# "2.1 Supplier requirements", "1. Purpose and scope", "3.2.1 Inspection", "A. Scope": a number, then a short title with no full stop
HEADING = re.compile(r"^(?P<num>\d{1,3}(?:\.\d{1,3})*\.?|[A-Z]\.?)\s+(?P<title>[A-Z][^\n.]{2,90})$")
# A line that begins a numbered clause ("2.2 The Supplier …", "3. Quality"), a lettered heading ("A. Scope"), a
# lettered or bracketed item, or a bullet starts a new passage. A date or quantity that happens to start a wrapped
# line ("14 October …", "2.5 mm …") does not.
START = re.compile(r"^(?:(?:\d{1,3}(?:\.\d{1,3})+|\d{1,3}\.|[A-Z]\.)\s*(?=[A-Z(\"“(])|[a-zA-Z]\)|\(\w{1,3}\)|[•▪●◦◆])\s*")
LINE_GAP = 0.5  # a gap taller than half a line separates two passages; wrapped lines are closer than that


class DocumentReadError(ValueError):
    """Message is written to be shown to the person who uploaded the file."""


def _lines(page) -> list[dict[str, Any]]:
    """Text lines with their position and type size, top to bottom and left to right."""
    out = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"]).strip()
            if text:
                x0, y0, x1, y1 = line["bbox"]
                out.append({"text": text, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "size": max(span["size"] for span in line["spans"])})
    out.sort(key=lambda ln: (round(ln["y0"], 1), ln["x0"]))
    return out


def _rows(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pieces of text printed side by side and close together (the cells of a table row) are read as one row."""
    rows: list[dict[str, Any]] = []
    for line in lines:
        prev = rows[-1] if rows else None
        if (
            prev is not None
            and line["x0"] >= prev["x0"]
            and line["x0"] - prev["x1"] <= 4 * max(line["size"], 1)
            and abs(line["y0"] - prev["y0"]) <= 0.45 * max(prev["y1"] - prev["y0"], 1.0)
            and abs(line["size"] - prev["size"]) < 0.8
        ):
            prev["text"] += " " + line["text"]
            prev["x1"], prev["y1"] = max(prev["x1"], line["x1"]), max(prev["y1"], line["y1"])
            continue
        rows.append(dict(line))
    return rows


def _passages(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows grouped into passages by where they sit on the page: a new passage starts at a larger gap, a change of
    type size, or a numbered or bulleted item. A sentence wrapped over several lines stays one passage, which blank
    lines in the text layer alone cannot guarantee."""
    groups: list[list[dict[str, Any]]] = []
    for row in _rows(lines):
        prev = groups[-1][-1] if groups else None
        if prev is not None:
            height = max(prev["y1"] - prev["y0"], row["y1"] - row["y0"], 1.0)
            if row["y0"] - prev["y1"] > LINE_GAP * height or abs(row["size"] - prev["size"]) > 0.8 or START.match(row["text"]):
                groups.append([])
        if not groups:
            groups.append([])
        groups[-1].append(row)
    out = []
    for group in groups:
        out.append(
            {
                "text": " ".join(r["text"] for r in group),
                "bbox": [round(min(r["x0"] for r in group), 1), round(min(r["y0"] for r in group), 1), round(max(r["x1"] for r in group), 1), round(max(r["y1"] for r in group), 1)],
            }
        )
    return out


def _inside(box: list[float], outer: list[float]) -> bool:
    """True when the middle of `box` lies within `outer`."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return outer[0] <= cx <= outer[2] and outer[1] <= cy <= outer[3]


def _tables(page, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tables the page draws with ruled lines: each as its rows, every row with its cells and the box it occupies.

    Cell text is taken from the page's own lines rather than cut out at the cell borders, so an entry that runs
    past a border is kept whole. A page the detector cannot handle is read as plain text, as before."""
    try:
        found = page.find_tables()
    except Exception:  # noqa: BLE001 - detection is best effort; the text itself is read either way
        return []
    tables: list[dict[str, Any]] = []
    for table in found.tables:
        if table.row_count < 2 or table.col_count < 2:
            continue  # a ruled box or a pair of lines is not a table of information
        tx0, _ty0, tx1, _ty1 = table.bbox
        rows: list[dict[str, Any]] = []
        for row in table.rows:
            rx0, ry0, rx1, ry1 = row.bbox
            starts = [c[0] for c in row.cells if c]
            cells: list[list[str]] = [[] for _ in range(table.col_count)]
            for line in lines:
                cy = (line["y0"] + line["y1"]) / 2
                # Another row's line, or one that starts outside the table on either side, is not this row's.
                if not ry0 <= cy < ry1 or not rx0 - 2 <= line["x0"] <= tx1 + 2:
                    continue
                column = max(i for i, sx in enumerate(starts) if line["x0"] >= sx - 2)
                cells[column].append(line["text"])
            texts = [" ".join(c).strip() for c in cells]
            if any(texts):
                rows.append({"cells": texts, "bbox": [round(rx0, 1), round(ry0, 1), round(rx1, 1), round(ry1, 1)]})
        if len(rows) >= 2:
            tables.append({"bbox": list(table.bbox), "rows": rows})
    return tables


def read_pdf(path: Path) -> dict[str, Any]:
    import pymupdf

    try:
        doc = pymupdf.open(str(path))
    except Exception as e:
        raise DocumentReadError("The PDF could not be opened. Save it again as a standard PDF file.") from e
    pages, sizes, tables_found = [], [], []
    try:
        if doc.needs_pass:
            raise DocumentReadError("The PDF is password-protected. Remove the password and upload it again.")
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            lines = _lines(page)
            tables = _tables(page, lines)
            # Text inside a table belongs to its row; it is not read a second time as a passage.
            free = [ln for ln in lines if not any(_inside([ln["x0"], ln["y0"], ln["x1"], ln["y1"]], t["bbox"]) for t in tables)]
            items: list[tuple[float, str, dict[str, Any]]] = [
                (para["bbox"][1], "paragraph", para) for para in _passages(free)
            ]
            for ti, table in enumerate(tables):
                for ri, row in enumerate(table["rows"]):
                    items.append((row["bbox"][1], "table_row", {"table": ti, "row": ri, **row}))
                tables_found.append({"page": i, "index": ti, "rows": len(table["rows"])})
            items.sort(key=lambda item: item[0])  # top to bottom, so each row sits where the page prints it
            blocks, section, j = [], None, 0
            for _top, kind, item in items:
                if kind == "paragraph":
                    if len(item["text"].split()) <= 16 and HEADING.match(item["text"]):
                        section = item["text"][:120]
                    blocks.append(
                        {"type": "paragraph", "text": item["text"], "paragraph": j, "section": section, "row": None,
                         "locator": {"kind": "pdf", "page": i, "paragraph": j, "bbox": item["bbox"]}}
                    )
                    j += 1
                else:
                    blocks.append(
                        {"type": "table_row", "text": " | ".join(item["cells"]), "table": item["table"], "row": item["row"],
                         "section": section, "context": None, "locator": {"kind": "pdf", "page": i, "table": item["table"], "row": item["row"], "bbox": item["bbox"]}}
                    )
            pages.append({"page": i, "text": text, "blocks": blocks, "locator_kind": "page"})
            sizes.append([round(page.rect.width, 2), round(page.rect.height, 2)])
        meta = {"producer": doc.metadata.get("producer"), "title": doc.metadata.get("title")}
        total = doc.page_count
    finally:
        doc.close()
    if not any(pg["text"].strip() for pg in pages):
        raise DocumentReadError(
            "No text layer was found in this PDF. It looks like a scan: connect Azure AI Document Intelligence, "
            "which reads scanned pages, or upload the text version."
        )
    extracted = empty_document("pdf", "local", "pymupdf")
    extracted.update(pages=pages, page_count=total, page_sizes=sizes, meta=meta)
    # Tables drawn without ruled lines are not recognised locally and are read as passages.
    extracted["structure"] = {"tables": tables_found}
    return extracted


def read_docx(path: Path) -> dict[str, Any]:
    import docx
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        d = docx.Document(str(path))
    except Exception as e:
        raise DocumentReadError("The Word document could not be opened. Save it again as a standard .docx file.") from e
    blocks: list[dict[str, Any]] = []
    para_no, table_no = 0, 0
    section = None
    # Walk the body in document order so tables stay where the author put them.
    for child in d.element.body.iterchildren():
        if child.tag == qn("w:p"):
            para_no += 1
            text = Paragraph(child, d).text.strip()
            if not text:
                continue
            style = (Paragraph(child, d).style.name or "").lower()
            if style.startswith("heading") or style == "title" or (HEADING.match(text) and len(text.split()) <= 16):
                section = text[:120]
            blocks.append({"type": "paragraph", "text": text, "paragraph": para_no, "section": section, "row": None,
                           "locator": {"kind": "docx", "paragraph": para_no}})
        elif child.tag == qn("w:tbl"):
            table_no += 1
            for r, row in enumerate(Table(child, d).rows):
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    blocks.append({"type": "table_row", "text": " | ".join(cells), "table": table_no - 1, "row": r,
                                   "section": section, "locator": {"kind": "docx", "table": table_no - 1, "row": r}})
    if not blocks:
        raise DocumentReadError("No text was found in the document.")
    extracted = empty_document("docx", "local", "python-docx")
    # Word paginates only when printing, so pages are unknown: one page unit, with paragraph locators.
    extracted["pages"] = [{"page": None, "text": "\n\n".join(b["text"] for b in blocks), "blocks": blocks, "locator_kind": "paragraph"}]
    extracted["page_count"] = None
    extracted["meta"] = {"paragraphs": para_no, "tables": table_no}
    extracted["structure"] = {"tables": [{"index": t, "rows": sum(1 for b in blocks if b.get("table") == t)} for t in range(table_no)]}
    return extracted


def image_size(path: Path) -> list[float] | None:
    try:
        from PIL import Image

        with Image.open(str(path)) as im:
            return [float(im.width), float(im.height)]
    except Exception:
        return None


class LocalDocumentReader:
    engine = "local"
    name = "Local document reader"

    def read(self, path: str | Path, filename: str = "", document_type: str = "evidence") -> ReadResult:
        p = Path(path)
        ext = p.suffix.lower()
        if ext == ".pdf":
            extracted = read_pdf(p)
        elif ext == ".docx":
            extracted = read_docx(p)
        elif ext in (".xlsx", ".xlsm"):
            try:
                extracted = read_workbook(p)
            except WorkbookError as e:
                raise DocumentReadError(str(e)) from e
        else:
            raise DocumentReadError(
                "This file type cannot be read locally. Photos and scans need Azure AI Document Intelligence, "
                "which is not connected; upload a PDF, DOCX or XLSX file instead."
            )
        structure = dict(extracted.pop("structure", {}) or {})
        structure.update(engine="local", model=extracted["model"], tables=structure.get("tables", []), key_fields=None, ocr_confidence=None)
        return ReadResult(extracted=extracted, structure=structure, confidence_for=None)
