"""Generates a clean, structured Word (.docx) readiness & opportunity report using python-docx."""
from __future__ import annotations

import io
from datetime import date
from typing import Any

from docx import Document as DocxDocument
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Inches, Pt, RGBColor

INK = RGBColor(0x0B, 0x24, 0x30)
MUTED = RGBColor(0x52, 0x62, 0x6B)
TEAL = RGBColor(0x1D, 0x6B, 0x73)


def build_readiness_docx(
    sme: dict[str, Any],
    readiness: dict[str, Any],
    matches: list[dict[str, Any]],
    consortium_summary: dict[str, Any] | None = None,
    include_evidence: bool = True,
) -> bytes:
    doc = DocxDocument()
    for sec in doc.sections:
        sec.top_margin = Inches(0.85)
        sec.bottom_margin = Inches(0.85)
        sec.left_margin = Inches(0.9)
        sec.right_margin = Inches(0.9)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    normal.font.color.rgb = INK

    # Title block
    p = doc.add_paragraph()
    r = p.add_run("SEZLink — SME Readiness & Opportunity Brief")
    r.bold = True
    r.font.size = Pt(18)
    r.font.color.rgb = INK

    sub = doc.add_paragraph()
    sr = sub.add_run(
        f"{sme['company_name']} ({sme['code']})  ·  {sme['district_name']}  ·  Generated {date.today().isoformat()}"
    )
    sr.font.size = Pt(10)
    sr.font.color.rgb = MUTED

    notice = doc.add_paragraph()
    nr = notice.add_run(
        "Decision-support summary only. Uploaded documents are user-provided and not independently authenticated. "
        + ("This profile belongs to the synthetic demonstration dataset." if sme.get("is_demo") else "")
    )
    nr.italic = True
    nr.font.size = Pt(9)
    nr.font.color.rgb = MUTED

    # 1. Position summary
    _heading(doc, "1. Readiness position")
    sc = readiness["scores"]
    band = readiness["band"]["name"]
    doc.add_paragraph(
        f"Reported readiness: {sc['reported']} / 100 ({band}). "
        f"Demonstrated with evidence: {sc['demonstrated']}. Self-declared credit (at 50%): {round(sc['declared'] * 0.5, 1)}. "
        f"Claimed (if declarations were verified): {sc['claimed']}. "
        f"Evidence on file: {sc['counts']['verified']} of {sc['applicable_criteria']} applicable criteria "
        f"({round(sc['evidence_completeness'] * 100)}%)."
    )

    tbl = doc.add_table(rows=1, cols=5)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = tbl.rows[0].cells
    for cell, text in zip(hdr, ["Dimension", "Weight", "Demonstrated", "Reported", "Evidence"]):
        cell.text = text
        for run in cell.paragraphs[0].runs:
            run.bold = True
    for d in readiness["dimensions"]:
        row = tbl.add_row().cells
        row[0].text = d["name"]
        row[1].text = f"{d['weight']}%"
        row[2].text = f"{d['demonstrated']:.1f}"
        row[3].text = f"{d['reported']:.1f}"
        row[4].text = f"{d['counts']['verified']} / {d['applicable']}"

    # 2. Priority actions
    _heading(doc, "2. Priority actions")
    findings = readiness.get("findings", [])[:8]
    if not findings:
        doc.add_paragraph("No open readiness gaps recorded.")
    else:
        for i, f in enumerate(findings, start=1):
            p = doc.add_paragraph()
            r1 = p.add_run(f"{i}. {f['criterion_name']} (+{f['points']:.1f} pts potential · {f['status_label']}): ")
            r1.bold = True
            p.add_run(f["recommendation"])

    # 3. Opportunity matching
    _heading(doc, "3. Opportunity matching overview")
    mtbl = doc.add_table(rows=1, cols=5)
    mtbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, text in zip(mtbl.rows[0].cells, ["Code", "Opportunity", "District", "Mandatory", "Fit"]):
        cell.text = text
        for run in cell.paragraphs[0].runs:
            run.bold = True
    for m in matches:
        row = mtbl.add_row().cells
        row[0].text = m["code"]
        row[1].text = m["title"]
        row[2].text = m["district_name"]
        row[3].text = f"{m['mandatory_met']} / {m['mandatory_total']}"
        row[4].text = f"{m['fit']:.0f}%"

    # 4. Consortium summary (optional)
    if consortium_summary:
        _heading(doc, "4. Consortium simulation snapshot")
        doc.add_paragraph(
            f"Target opportunity: {consortium_summary['opportunity_code']} ({consortium_summary['opportunity_title']}), "
            f"required capacity {consortium_summary['required']:,.0f} {consortium_summary['unit']}."
        )
        for plan in consortium_summary.get("plans", []):
            p = doc.add_paragraph()
            # The verdict is the solver's, and "Feasible" appears only where every rule of the plan is satisfied.
            r1 = p.add_run(f"{plan['objective_label']} — {plan.get('feasibility_label', plan['feasibility'])}: ")
            r1.bold = True
            p.add_run(
                f"{plan.get('plain_summary') or plan['summary']} "
                f"Allocated {plan['total_capacity']:,.0f} of {plan['required']:,.0f} {consortium_summary['unit']}, "
                f"estimated RM {plan['estimated_cost']:,.0f}. "
                f"Solver result: {plan.get('solver_status', 'not recorded')} ({plan.get('solver', 'solver not recorded')})."
            )
            # What the plan does not satisfy is listed rule by rule, never left out.
            for c in plan.get("constraints", []):
                if c.get("status") == "unmet":
                    doc.add_paragraph(f"Not satisfied: {c['label']}. {c['detail']}")

    # 5. Evidence register (optional)
    if include_evidence:
        _heading(doc, "5. Criteria and evidence register" if consortium_summary else "4. Criteria and evidence register")
        etbl = doc.add_table(rows=1, cols=4)
        etbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        for cell, text in zip(etbl.rows[0].cells, ["Criterion", "Status", "Points", "Evidence / note"]):
            cell.text = text
            for run in cell.paragraphs[0].runs:
                run.bold = True
        for c in readiness["criteria"]:
            row = etbl.add_row().cells
            row[0].text = c["name"]
            row[1].text = c["status_label"]
            earned = c.get("demonstrated", 0.0) + 0.5 * c.get("declared", 0.0)
            row[2].text = f"{earned:.1f} / {c.get('points_possible', 0.0):.1f}"
            ev_list = c.get("evidence") or []
            if ev_list:
                first = ev_list[0]
                ev = f"{first.get('document_name', '')}" + (f" (p. {first['page']})" if first.get("page") else "")
            else:
                ev = c.get("reason") or ""
            row[3].text = ev

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _heading(doc: DocxDocument, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(12.5)
    r.font.color.rgb = TEAL
