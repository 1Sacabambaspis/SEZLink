"""Classifies uploaded SME supporting documents and extracts structured business facts as UNCONFIRMED suggestions.
AI/rules extraction is never automatically treated as verified evidence: the SME owner must review, edit, and
explicitly confirm which extracted facts to save to their profile and readiness criteria."""
from __future__ import annotations

import re
from typing import Any

from ..demo_content import DISTRICT_NAME
from .di.canonical import locator_for_text
from .extraction import CAPABILITIES, CAPABILITY_LABEL, CERTS, CHECK_CODES, TOLERANCE

DOC_TYPES: list[tuple[str, str, re.Pattern]] = [
    ("supplier_profile", "Supplier or Company Profile", re.compile(r"supplier profile|company profile|vendor profile|business profile|company registration|registration no\.?|incorporated (?:in|on)|ssm registration", re.I)),
    ("iso_certificate", "Quality or Management Certificate", re.compile(r"\b(?:ISO[\s\-]?(?:9001|14001|13485|45001)|AS[\s\-]?9100|IATF[\s\-]?16949)\b|certificate of registration", re.I)),
    ("machinery_register", "Machinery & Equipment Register", re.compile(r"machinery|equipment list|asset register|machining centre|CNC lathe|coordinate measuring", re.I)),
    ("production_records", "Production & Capacity Records", re.compile(r"production records?|monthly capacity|units completed|job cards?|output summary", re.I)),
    ("delivery_kpi", "Delivery Performance Report", re.compile(r"on-?time delivery|delivery kpi|shipment performance|OTD", re.I)),
    ("calibration_register", "Calibration Register", re.compile(r"calibration|calipers|micrometers|accredited laboratory", re.I)),
    ("maintenance_schedule", "Planned Maintenance Schedule", re.compile(r"preventive|planned maintenance|maintenance schedule|service interval|service log", re.I)),
    ("energy_records", "Energy & Emissions Records", re.compile(r"energy records?|electricity|kWh|diesel|carbon|emissions", re.I)),
    ("e_invoice", "Digital Invoicing Samples", re.compile(r"e-?invoice|validated invoice|accounting software", re.I)),
    ("quality_procedure", "Quality Control & Inspection Procedure", re.compile(r"inspection (?:record|and test|procedure)|quality control|nonconform|lot traceability|material certificates?", re.I)),
    ("digital_po", "Digital Purchase-Order Record", re.compile(r"purchase order|supplier portal|buyer portal|acknowledgement reference|\bEDI\b", re.I)),
    ("environmental_policy", "Environmental / Safety Policy", re.compile(r"environmental policy|scheduled waste|occupational safety|\bOSH\b|\bDOSH\b", re.I)),
]

CRITERION_HINTS: list[tuple[str, str, re.Pattern]] = [
    ("q_iso9001", "ISO 9001 quality management certification", re.compile(r"\bISO[\s\-]?9001\b", re.I)),
    ("esg_iso14001", "ISO 14001 environmental certification", re.compile(r"\bISO[\s\-]?14001\b", re.I)),
    ("ops_capacity_records", "Documented production capacity records", re.compile(r"monthly capacity|units completed|production records?", re.I)),
    ("ops_delivery_kpi", "Tracked on-time delivery performance", re.compile(r"on-?time delivery|delivery kpi", re.I)),
    ("ops_maintenance", "Preventive maintenance programme", re.compile(r"(?:preventive|planned|scheduled)\s+maintenance", re.I)),
    ("q_control_plan", "Documented quality control procedures", re.compile(r"inspection and test procedure|quality control procedure|control plan", re.I)),
    ("q_calibration", "Calibration of measuring equipment", re.compile(r"calibrat", re.I)),
    ("q_ncr", "Nonconformity and corrective action", re.compile(r"non-?conform|corrective action", re.I)),
    ("cap_asset_register", "Machinery and equipment list", re.compile(r"machinery|equipment list|asset register", re.I)),
    ("cap_precision", "Precision machining capability", re.compile(r"[±+]\s*0?\.\d+\s*mm|positional accuracy", re.I)),
    ("cap_automation", "CNC or automated machining equipment", re.compile(r"5-axis|3-axis|CNC|machining centre", re.I)),
    ("cap_traceability", "Batch or lot traceability", re.compile(r"traceab|heat numbers?", re.I)),
    ("dig_po", "Digital purchase-order handling", re.compile(r"supplier portal|buyer portal|digital purchase order|\bEDI\b", re.I)),
    ("dig_einvoice", "Digital invoicing (e-Invoice)", re.compile(r"e-?invoice", re.I)),
    ("dig_records", "Digital quality and production records", re.compile(r"electronic inspection|shared workbook|inspection record", re.I)),
    ("esg_energy", "Energy and emissions tracking", re.compile(r"\bkWh\b|electricity|energy records?|fuel|diesel", re.I)),
    ("esg_waste", "Waste disposal compliance", re.compile(r"waste|coolant|swarf|effluent", re.I)),
    ("esg_policy", "Environmental policy or disclosure", re.compile(r"environmental policy|environmental disclosure", re.I)),
    ("wf_safety", "Workplace safety and health compliance", re.compile(r"occupational safety|safety and health|\bOSH\b|\bDOSH\b", re.I)),
]

CERT_NO = re.compile(r"certificate(?:\s+number|\s+no\.?)?[:\s]+([A-Z0-9\-]{5,30})", re.I)
CAP_STATED = re.compile(r"(?:stated\s+)?monthly\s+capacity[:\s]+(\d[\d,]*)\s*(units|panels|pieces|sets|parts)?", re.I)
# "On-time delivery: 96%", "OTD rate 95 percent", "on-time delivery for 2025: 96 percent"
OTD_PCT = re.compile(r"(?:on-?time delivery|OTD)\s*(?:rate|performance|target|for\s+\d{4}|in\s+\d{4})?\s*[:\-]?\s*(\d{2,3})\s*(?:%|percent)", re.I)
# Business details a supplier or company profile states about itself.
EMPLOYEES = re.compile(r"\b(\d{1,6})\s*(?:employees|staff|workers|personnel)\b|\bworkforce of\s*(\d{1,6})", re.I)
REGISTRATION = re.compile(r"(?:company\s+|ssm\s+|business\s+)?registration\s*(?:no\.?|number)\s*[:\-]?\s*([0-9]{6,20}[A-Z]?|[A-Z]{1,3}[- ]?\d{6,20})", re.I)
ESTABLISHED = re.compile(r"\b(?:established|incorporated|founded)\s+(?:in\s+|on\s+)?(1[89]\d{2}|20\d{2})\b|\bsince\s+(1[89]\d{2}|20\d{2})\b", re.I)
DISTRICT_MENTION = re.compile(r"\b(" + "|".join(re.escape(name) for name in DISTRICT_NAME.values()) + r")\b", re.I)


def _snippet_around(text: str, match: re.Match) -> str:
    start = max(0, text.rfind("\n", 0, match.start()) + 1)
    end = text.find("\n", match.end())
    if end == -1:
        end = len(text)
    line = re.sub(r"\s+", " ", text[start:end]).strip()
    return line[:260]


def extract_evidence_suggestions(pages: list[dict[str, Any]], filename: str = "", extracted: dict[str, Any] | None = None) -> dict[str, Any]:
    """Identify document type and extract structured candidate facts from SME evidence text.
    Every returned item is flagged confirmed=False so the user explicitly reviews before saving, and every item
    carries a locator (page, worksheet row and cells, or paragraph) for where the wording was found."""
    full_text = "\n".join(p.get("text", "") for p in pages)
    search_blob = f"{filename}\n{full_text}"

    def where(p: dict[str, Any], line: str) -> dict[str, Any] | None:
        return locator_for_text(extracted, p.get("page"), line) if extracted is not None else None

    # 1. Classify document type
    doc_type_key, doc_type_label, best_hits = "general_evidence", "General Supporting Document", 0
    for key, label, pat in DOC_TYPES:
        hits = len(pat.findall(search_blob))
        if hits > best_hits:
            doc_type_key, doc_type_label, best_hits = key, label, hits

    # 2. Extract certifications
    certs: list[dict[str, Any]] = []
    seen_certs: set[str] = set()
    for p in pages:
        txt = p.get("text", "")
        for std, pat in CERTS:
            m = pat.search(txt)
            if m and std not in seen_certs:
                seen_certs.add(std)
                no_m = CERT_NO.search(txt)
                certs.append({
                    "standard": std,
                    "certification_name": std,
                    "certificate_no": no_m.group(1) if no_m else None,
                    "page": p.get("page") or 1,
                    "quote": _snippet_around(txt, m),
                    "locator": where(p, _snippet_around(txt, m)),
                    "confirmed": False,
                })

    # 3. Extract capabilities & tolerances
    capabilities: list[dict[str, Any]] = []
    seen_caps: set[str] = set()
    for p in pages:
        txt = p.get("text", "")
        tol_m = TOLERANCE.search(txt)
        tol_val = float(tol_m.group(1)) if tol_m else None
        for key, pat in CAPABILITIES:
            m = pat.search(txt)
            if m and key not in seen_caps:
                seen_caps.add(key)
                capabilities.append({
                    "category": key,
                    "name": CAPABILITY_LABEL.get(key, key.replace("_", " ").title()),
                    "tolerance_mm": tol_val if key == "cnc_machining" else None,
                    "page": p.get("page") or 1,
                    "quote": _snippet_around(txt, m),
                    "locator": where(p, _snippet_around(txt, m)),
                    "confirmed": False,
                })

    # 4. Extract capacity & delivery KPI figures
    profile_facts: list[dict[str, Any]] = []
    for p in pages:
        txt = p.get("text", "")
        cm = CAP_STATED.search(txt)
        if cm:
            val = int(cm.group(1).replace(",", ""))
            unit = f"{(cm.group(2) or 'units').lower()}/month"
            profile_facts.append({
                "field": "capacity_value",
                "label": "Stated monthly production capacity",
                "value": val,
                "unit": unit,
                "page": p.get("page") or 1,
                "quote": _snippet_around(txt, cm),
                "locator": where(p, _snippet_around(txt, cm)),
                "confirmed": False,
            })
            break
    for p in pages:
        txt = p.get("text", "")
        om = OTD_PCT.search(txt)
        if om:
            profile_facts.append({
                "field": "ops_delivery_kpi",
                "label": "On-time delivery performance",
                "value": f"{om.group(1)}%",
                "unit": "%",
                "page": p.get("page") or 1,
                "quote": _snippet_around(txt, om),
                "locator": where(p, _snippet_around(txt, om)),
                "confirmed": False,
            })
            break

    # 4b. Business details stated in a supplier or company profile: staff count, location, registration, year
    def fact(field: str, label: str, value: Any, unit: str | None, page: dict[str, Any], m: re.Match) -> None:
        quote = _snippet_around(page.get("text", ""), m)
        profile_facts.append({"field": field, "label": label, "value": value, "unit": unit, "page": page.get("page") or 1, "quote": quote,
                              "locator": where(page, quote), "confirmed": False})

    for code, pattern, label, unit in (
        ("employee_count", EMPLOYEES, "Employees", "employees"),
        ("district", DISTRICT_MENTION, "Business location", None),
        ("registration_number", REGISTRATION, "Business registration number", None),
        ("year_established", ESTABLISHED, "Year established", None),
    ):
        for p in pages:
            m = pattern.search(p.get("text", ""))
            if not m:
                continue
            found = next(g for g in m.groups() if g)
            if code == "district":
                value = next(name for name in DISTRICT_NAME.values() if name.lower() == found.lower())
            elif code in ("employee_count", "year_established"):
                value = int(found.replace(",", ""))
            else:
                value = found.upper().replace(" ", "-")
            fact(code, label, value, unit, p, m)
            break

    # 5. Match to readiness criteria
    suggested_criteria: list[dict[str, Any]] = []
    seen_crit: set[str] = set()
    for p in pages:
        txt = p.get("text", "")
        for code, name, pat in CRITERION_HINTS:
            m = pat.search(txt)
            if m and code not in seen_crit:
                seen_crit.add(code)
                suggested_criteria.append({
                    "criterion_code": code,
                    "criterion_name": CHECK_CODES.get(code, name),
                    "page": p.get("page") or 1,
                    "quote": _snippet_around(txt, m),
                    "locator": where(p, _snippet_around(txt, m)),
                    "confirmed": False,
                })

    return {
        "detected_type": doc_type_key,
        "detected_type_label": doc_type_label,
        "requires_user_confirmation": True,
        "summary": (
            f"Identified as {doc_type_label}. Found {len(suggested_criteria)} relevant readiness "
            f"criterion link(s), {len(certs)} certification(s), {len(capabilities)} capability reference(s), "
            f"and {len(profile_facts)} business detail(s) stated in the file. "
            "Review and confirm below before saving to your business profile."
        ),
        "certifications": certs,
        "capabilities": capabilities,
        "profile_facts": profile_facts,
        "suggested_criteria": suggested_criteria,
    }
