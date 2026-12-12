"""Builds the synthetic PDFs used in the demonstration (tenders and evidence documents) with PyMuPDF.
Each page's text is laid out from an explicit list of blocks, and the builder verifies that every block really
landed on the page it was assigned to, so page references in the data are true by construction."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pymupdf
from openpyxl.styles import Font
from openpyxl.workbook.workbook import Workbook

A4 = (595.28, 841.89)
MARGIN = 58.0
HEADER = "SYNTHETIC DEMONSTRATION DOCUMENT  ·  SEZLink  ·  not a real tender or certificate"
TOP_LEVEL = re.compile(r"^\d+\.\s+[A-Z]")
SUB_LEVEL = re.compile(r"^\d+\.\d+\s+[A-Z]")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def render_pdf(path: str | Path, pages: list[list[str]], cover_title: str | None = None) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    width, height = A4
    usable = width - 2 * MARGIN
    for pno, blocks in enumerate(pages, start=1):
        page = doc.new_page(width=width, height=height)
        page.insert_text((MARGIN, 34), HEADER[:96], fontsize=7.2, fontname="helv", color=(0.42, 0.45, 0.48))
        page.draw_line((MARGIN, 42), (width - MARGIN, 42), color=(0.72, 0.74, 0.76), width=0.6)
        y = MARGIN + 6
        for i, block in enumerate(blocks):
            text = block.strip()
            if not text:
                continue
            size, font, gap_before, leading = 10.4, "helv", 9.0, 1.42
            if pno == 1 and i == 0:
                size, font, gap_before, leading = 23, "hebo", 6, 1.12
            elif pno == 1 and i == 1:
                size, font, gap_before, leading = 15.5, "hebo", 8, 1.2
            elif pno == 1 and i == 2:
                size, font, gap_before = 10.6, "hebo", 16
            elif TOP_LEVEL.match(text) and len(text) < 90:
                size, font, gap_before = 13, "hebo", 20
            elif SUB_LEVEL.match(text) and len(text) < 90 and not text.rstrip(".").endswith((".", ":")) and _words_after_number(text) <= 9:
                size, font, gap_before = 10.8, "hebo", 14
            y += gap_before
            rect = pymupdf.Rect(MARGIN, y, MARGIN + usable, height - MARGIN)
            leftover = page.insert_textbox(rect, text, fontsize=size, fontname=font, lineheight=leading, color=(0.07, 0.14, 0.18), align=0)
            if leftover < 0:
                raise ValueError(f"{path.name} page {pno}: text does not fit (block {i}: {text[:50]}…)")
            used = (height - MARGIN - y) - leftover
            y += used
        page.insert_text((MARGIN, height - 34), f"Page {pno} of {len(pages)}", fontsize=7.5, fontname="helv", color=(0.42, 0.45, 0.48))
        page.insert_text((width - MARGIN - 150, height - 34), (cover_title or path.name)[:46], fontsize=7.5, fontname="helv", color=(0.42, 0.45, 0.48))
    doc.set_metadata({"title": cover_title or path.stem, "producer": "SEZLink demo document generator", "creator": "SEZLink (synthetic data)"})
    doc.save(str(path), garbage=3, deflate=True)
    doc.close()

    # Verification pass: every block must be findable on the page it was written to.
    check = pymupdf.open(str(path))
    for pno, blocks in enumerate(pages, start=1):
        page_text = _norm(check[pno - 1].get_text())
        for block in blocks:
            needle = _norm(block)
            if needle and needle not in page_text:
                raise AssertionError(f"{path.name} page {pno}: block not found in extracted text: {block[:60]}")
    n = check.page_count
    check.close()
    return n


def _words_after_number(text: str) -> int:
    return len(re.sub(r"^\d+(\.\d+)+", "", text).split())


def write_workbook(path: str | Path, sheets: dict[str, list[list[Any]]]) -> int:
    """Builds a synthetic Excel workbook. `sheets` maps a worksheet name to its rows (None leaves a cell empty).
    Returns the number of worksheets written."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)
    written = 0
    for title, rows in sheets.items():
        ws = wb.create_sheet(title=title[:31])
        for row in rows:
            ws.append(list(row))
        if rows:
            for cell in ws[1]:
                cell.font = Font(bold=True)
        ws.freeze_panes = "A2"
        written += 1
    wb.save(str(path))
    wb.close()
    return written
