"""Excel workbooks as documents. Each worksheet is a page and each non-empty row is a block that remembers its
worksheet, row number and cell range. The references come from the workbook itself, which is the authoritative
source for them: a reading service may return text per worksheet, but the cell addresses live in the file."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .canonical import empty_document


class WorkbookError(ValueError):
    """Message is written to be shown to the person who uploaded the file."""


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, dt.datetime):
        return (value.date() if value.time() == dt.time(0, 0) else value).isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (int, float)):
        return f"{value:g}"
    return str(value).strip()


def _rows(ws) -> list[tuple[int, list[tuple[int, str]]]]:
    """Non-empty rows as (row number, [(column index, text)]), in sheet order."""
    out: list[tuple[int, list[tuple[int, str]]]] = []
    for r, values in enumerate(ws.iter_rows(values_only=True), start=1):
        cells = [(ci, _cell_text(v)) for ci, v in enumerate(values, start=1) if v is not None and _cell_text(v)]
        if cells:
            out.append((r, cells))
    return out


def _range(cells: list[tuple[int, str]], row: int) -> str:
    first, last = get_column_letter(cells[0][0]), get_column_letter(cells[-1][0])
    return f"{first}{row}" if first == last else f"{first}{row}:{last}{row}"


def read_sheet(ws, page: int) -> dict[str, Any]:
    """One worksheet as a canonical page. The first row with two or more entries is treated as the header row of a
    table; rows above it are text. A sheet whose rows all have a single entry is read as prose."""
    name = ws.title
    rows = _rows(ws)
    blocks: list[dict[str, Any]] = []
    header_row = next((i for i, (_r, cells) in enumerate(rows) if len(cells) >= 2), None)
    def text_block(r: int, cells: list[tuple[int, str]]) -> dict[str, Any]:
        return {
            "type": "sheet_text",
            "text": " | ".join(txt for _ci, txt in cells),
            "row": r,
            "cols": [ci for ci, _txt in cells],
            "cells": _range(cells, r),
            "section": name,
            "locator": {"kind": "xlsx", "page": page, "sheet": name, "row": r, "cells": _range(cells, r)},
        }

    if header_row is not None:
        for r, cells in rows[:header_row]:  # a title or a note written above the table
            blocks.append(text_block(r, cells))
        hr, hcells = rows[header_row]
        names = {ci: txt for ci, txt in hcells}
        header_text = " | ".join(txt for _ci, txt in hcells)
        blocks.append(
            {
                "type": "sheet_header",
                "text": header_text,
                "values": [txt for _ci, txt in hcells],
                "row": hr,
                "cols": [ci for ci, _txt in hcells],
                "cells": _range(hcells, hr),
                "section": name,
                "locator": {"kind": "xlsx", "page": page, "sheet": name, "row": hr, "cells": _range(hcells, hr)},
            }
        )
        for i, (r, cells) in enumerate(rows):
            if i <= header_row:
                continue
            parts = [f"{names.get(ci, get_column_letter(ci))}: {txt}" for ci, txt in cells]
            blocks.append(
                {
                    "type": "sheet_row",
                    "text": " | ".join(parts),
                    "values": [txt for _ci, txt in cells],
                    "cols": [ci for ci, _txt in cells],
                    "row": r,
                    "cells": _range(cells, r),
                    "section": name,
                    "context": header_text,
                    "locator": {"kind": "xlsx", "page": page, "sheet": name, "row": r, "cells": _range(cells, r)},
                }
            )
    else:
        for r, cells in rows:
            blocks.append(text_block(r, cells))
    return {
        "page": page,
        "sheet": name,
        "text": "\n".join(b["text"] for b in blocks),
        "blocks": blocks,
        "locator_kind": "worksheet",
        "data_rows": sum(1 for b in blocks if b["type"] == "sheet_row"),
        "columns": [txt for _ci, txt in rows[header_row][1]] if header_row is not None else [],
    }


def read_workbook(path: str | Path) -> dict[str, Any]:
    try:
        wb = load_workbook(str(path), read_only=True, data_only=True)
    except Exception as e:  # openpyxl raises several unrelated types for a damaged or non-xlsx file
        raise WorkbookError("The Excel workbook could not be opened. Save it again as a standard .xlsx file.") from e
    extracted = empty_document("xlsx", "local", "openpyxl")
    try:
        sheets = []
        for idx, ws in enumerate(wb.worksheets, start=1):
            page = read_sheet(ws, idx)
            extracted["pages"].append(page)
            sheets.append(
                {"page": idx, "name": ws.title, "blocks": len(page["blocks"]), "data_rows": page["data_rows"], "columns": page["columns"]}
            )
        extracted["page_count"] = len(extracted["pages"])
        extracted["meta"] = {"worksheets": [s["name"] for s in sheets]}
        extracted["structure"] = {"worksheets": sheets}
    finally:
        wb.close()
    if not extracted["pages"]:
        raise WorkbookError("The workbook has no worksheets.")
    if not any(p["text"].strip() for p in extracted["pages"]):
        raise WorkbookError("No values were found in the workbook.")
    return extracted


def sheet_view(path: str | Path, page_number: int) -> dict[str, Any]:
    """Rows of one worksheet for the source viewer, with their cell references."""
    wb = load_workbook(str(path), read_only=True, data_only=True)
    try:
        if not 1 <= page_number <= len(wb.worksheets):
            raise WorkbookError(f"Worksheet {page_number} does not exist in this workbook.")
        page = read_sheet(wb.worksheets[page_number - 1], page_number)
    finally:
        wb.close()
    return {
        "page": page_number,
        "sheet": page["sheet"],
        "columns": page["columns"],
        # The row that was read as the table header, so the viewer shows which row it took the column names from.
        "header_row": next((b["row"] for b in page["blocks"] if b["type"] == "sheet_header"), None),
        # `cells_detail` keeps each value with its column number, so a viewer can line up a row that has gaps.
        "rows": [
            {
                "row": b["row"],
                "kind": b["type"],
                "cells": b["cells"],
                "text": b["text"],
                "values": b.get("values", [b["text"]]),
                "cells_detail": [[ci, txt] for ci, txt in zip(b.get("cols", []), b.get("values", [b["text"]]))],
            }
            for b in page["blocks"]
        ],
    }
