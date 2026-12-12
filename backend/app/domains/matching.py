"""Opportunity matching: deterministic, explainable, with a mandatory gate.

Every requirement carries a machine rule ("check"). The engine evaluates that rule against the SME's profile
and records one outcome per requirement:
  met                evidence on file satisfies the requirement
  declared           stated in the profile, not evidenced
  needs_verification evidence exists but fails or cannot complete a check
  gap                known not to be met (answered "no", below a required amount, capability too coarse)
  unknown            no information on file (never reported as a missing capability)
  manual_review      the requirement has no machine rule; a person must read the source page
Score: mandatory requirements weigh 3, preferred 1, optional 0.5; met counts 1, declared and needs-verification
count 0.5, everything else 0. The fit score is the weighted share, CAPPED at mandatory coverage, so a company that
fails mandatory requirements cannot receive a misleadingly high result.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from .profile import capacity_status

LEVEL_WEIGHT = {"mandatory": 3.0, "preferred": 1.0, "optional": 0.5}
OUTCOME_VALUE = {"met": 1.0, "declared": 0.5, "needs_verification": 0.5, "gap": 0.0, "unknown": 0.0, "manual_review": 0.0, "not_applicable": 0.0}
OUTCOME_RANK = {"met": 0, "declared": 1, "needs_verification": 2, "unknown": 3, "gap": 4, "manual_review": 5, "not_applicable": 6}
OUTCOME_LABEL = {
    "met": "Met",
    "declared": "Self-declared",
    "needs_verification": "Needs verification",
    "gap": "Gap",
    "unknown": "No information",
    "manual_review": "Review needed",
    "not_applicable": "Not applicable",
}
CATEGORY_LABEL = {
    "certification": "Certification",
    "capability": "Technical capability",
    "capacity": "Capacity",
    "quality": "Quality",
    "digital": "Digital",
    "esg": "ESG",
    "delivery": "Delivery",
    "financial": "Financial",
    "compliance": "Compliance",
    "other": "Other",
}
CAPABILITY_LABEL = {
    "cnc_machining": "CNC machining",
    "sheet_metal_fabrication": "sheet-metal fabrication",
    "welding": "welding",
    "coating": "coating",
    "panel_assembly": "control-panel assembly",
    "pcba": "PCB assembly",
    "cleanroom_packing": "clean-room packing",
    "injection_moulding": "injection moulding",
    "tool_and_die": "tool and die",
    "stamping": "stamping",
    "logistics": "logistics",
    "medical_device_machining": "medical-device machining",
    "aerospace_machining": "aerospace machining",
    "semiconductor_parts": "semiconductor parts",
    "packaging": "packaging",
}


def _outcome(outcome: str, reason: str, evidence: list | None = None, shortfall: dict | None = None, matched: dict | None = None) -> dict[str, Any]:
    return {"outcome": outcome, "outcome_label": OUTCOME_LABEL[outcome], "reason": reason, "evidence": evidence or [], "shortfall": shortfall, "matched": matched}


def _evidence_ref(row: dict, status: str) -> list[dict[str, Any]]:
    """The document a matched record rests on, with the place in it that the record names (or none, when it names no place)."""
    if not row.get("document_id"):
        return []
    return [{"document_id": row["document_id"], "document_name": row.get("document_name"), "page": row.get("page"), "locator": row.get("locator"), "status": status}]


def _cert(profile: dict, check: dict) -> dict[str, Any]:
    std = check["standard"]
    rows = [x for x in profile["certifications"] if x["standard"] == std]
    verified = [x for x in rows if x["status"] == "verified"]
    if verified:
        c = verified[0]
        exp = c.get("expiry_date")
        ev = _evidence_ref(c, "verified")
        today = date.today().isoformat()
        if exp and exp < today:
            return _outcome("needs_verification", f"Certificate on file expired on {exp}.", ev, matched={"name": std, "status": "expired"})
        if check.get("valid_until") and exp and exp < check["valid_until"]:
            return _outcome("needs_verification", f"Certificate on file is valid to {exp}; the requirement asks for validity to {check['valid_until']}.", ev, matched={"name": std, "status": "expires early"})
        return _outcome("met", f"Certificate on file{', valid to ' + exp if exp else ''}.", ev, matched={"name": std, "status": "verified"})
    if any(x["status"] == "needs_verification" for x in rows):
        return _outcome("needs_verification", f"{std} is recorded, but its validity needs checking.", matched={"name": std, "status": "needs_verification"})
    if rows:
        return _outcome("declared", f"{std} is stated in the profile; no certificate on file.", matched={"name": std, "status": "declared"})
    return _outcome("gap", f"No {std} certificate in the profile.", matched={"name": std, "status": "none"})


def _capability(profile: dict, check: dict) -> dict[str, Any]:
    cats = check.get("categories", [])
    rows = [x for x in profile["capabilities"] if x["category"] in cats]
    tol = check.get("tolerance_mm")
    label = " or ".join(CAPABILITY_LABEL.get(c, c) for c in cats)
    verified = [x for x in rows if x["status"] == "verified"]
    if verified:
        good = [x for x in verified if not tol or (x.get("tolerance_mm") is not None and x["tolerance_mm"] <= tol)]
        if good:
            g = good[0]
            tol_text = f", ±{g['tolerance_mm']} mm" if g.get("tolerance_mm") is not None else ""
            return _outcome("met", f"Capability on file: {g['name']}{tol_text}.", _evidence_ref(g, "verified"), matched={"name": g["name"], "tolerance_mm": g.get("tolerance_mm"), "status": "verified"})
        if all(x.get("tolerance_mm") is not None for x in verified):
            return _outcome("gap", f"Capability on file holds ±{verified[0]['tolerance_mm']} mm; the requirement asks ±{tol} mm.", matched={"name": verified[0]["name"], "tolerance_mm": verified[0]["tolerance_mm"], "status": "verified"})
        return _outcome("needs_verification", f"{label.capitalize()} is on file; the tolerance it achieves is not stated.", matched={"name": verified[0]["name"], "tolerance_mm": None, "status": "verified"})
    if rows:
        if tol and all((x.get("tolerance_mm") or 99) > tol for x in rows):
            return _outcome("gap", f"Stated tolerance ±{rows[0].get('tolerance_mm')} mm is coarser than the ±{tol} mm required.", matched={"name": rows[0]["name"], "tolerance_mm": rows[0].get("tolerance_mm"), "status": "declared"})
        return _outcome("declared", f"{label.capitalize()} is stated in the profile; not yet evidenced.", matched={"name": rows[0]["name"], "tolerance_mm": rows[0].get("tolerance_mm"), "status": "declared"})
    return _outcome("gap", f"No {label} capability recorded.", matched={"name": None, "status": "none"})


def _capacity(profile: dict, check: dict) -> dict[str, Any]:
    need = float(check["value"])
    unit = check.get("unit", "units/month")
    have = profile.get("capacity_value")
    if have is None:
        return _outcome("unknown", "No capacity figure in the profile.", matched={"status": "none"})
    my_unit = (profile.get("capacity_unit") or "").strip().lower()
    if my_unit and unit and my_unit != unit.strip().lower():
        return _outcome("unknown", f"Capacity is recorded in {my_unit}; the requirement asks for {unit}.", matched={"value": have, "unit": my_unit, "status": "unit_mismatch"})
    status = capacity_status(profile)
    matched = {"value": have, "unit": my_unit or unit, "status": status}
    if have < need:
        return _outcome("gap", f"{have:,.0f} {unit} recorded against {need:,.0f} required.", None, {"required": need, "have": have, "short_by": round(need - have, 2), "unit": unit}, matched)
    if status == "verified":
        return _outcome("met", f"{have:,.0f} {unit} on record, against {need:,.0f} required.", None, None, matched)
    return _outcome("declared", f"{have:,.0f} {unit} is stated in the profile; records not on file.", None, None, matched)


def _indicator(profile: dict, check: dict) -> dict[str, Any]:
    code = check["code"]
    row = profile["indicators"].get(code)
    if not row or row.get("status") in (None, "missing") and row.get("value") in (None, ""):
        return _outcome("unknown", "No information in the profile.", matched={"code": code, "status": "none"})
    if str(row.get("value", "")).strip().lower() == "no":
        return _outcome("gap", "Marked as not in place in the business profile.", matched={"code": code, "status": "absent", "value": "no"})
    ev = _evidence_ref(row, row.get("status"))
    if row.get("status") == "verified":
        if check.get("min_value") is not None:
            try:
                val = float(str(row.get("value")).replace("%", "").strip())
            except (TypeError, ValueError):
                return _outcome("needs_verification", "Evidence on file; the reported figure could not be read.", ev, matched={"code": code, "value": row.get("value"), "status": "verified"})
            if val < float(check["min_value"]):
                return _outcome("gap", f"{val:g}% on record against {check['min_value']:g}% required.", ev, {"required": float(check["min_value"]), "have": val, "unit": "%"}, {"code": code, "value": val, "status": "verified"})
        return _outcome("met", "Evidence on file.", ev, matched={"code": code, "value": row.get("value"), "status": "verified"})
    if row.get("status") == "needs_verification":
        return _outcome("needs_verification", row.get("note") or "Evidence on file needs checking.", ev, matched={"code": code, "value": row.get("value"), "status": "needs_verification"})
    return _outcome("declared", "Stated in the business profile; not yet evidenced.", matched={"code": code, "value": row.get("value"), "status": "declared"})


def evaluate_check(profile: dict, check: dict | None) -> dict[str, Any]:
    if not check:
        return _outcome("manual_review", "This requirement has no machine rule. Read the source page and decide.")
    t = check.get("type")
    if t == "certification":
        return _cert(profile, check)
    if t == "capability":
        return _capability(profile, check)
    if t == "capacity_min":
        return _capacity(profile, check)
    if t == "indicator":
        return _indicator(profile, check)
    if t == "any_of":
        results = [evaluate_check(profile, c) for c in check.get("checks", [])]
        if not results:
            return _outcome("manual_review", "This requirement has no machine rule. Read the source page and decide.")
        best = min(results, key=lambda r: OUTCOME_RANK[r["outcome"]])
        others = [r["reason"] for r in results if r is not best and r["outcome"] in ("unknown", "gap")]
        return _outcome(best["outcome"], best["reason"] + (" Also: " + " ".join(others) if others and best["outcome"] in ("gap", "unknown") else ""), best["evidence"], best["shortfall"], best["matched"])
    return _outcome("manual_review", "This requirement uses an unknown rule. Read the source page and decide.")


def apply_review(result: dict[str, Any], review: dict[str, Any]) -> dict[str, Any]:
    """A person's decision where the engine alone cannot conclude.

    'supports' turns a requirement with no machine rule into one met after review; 'does_not_support' records a
    known gap. Neither is allowed to overturn a rule the engine evaluates with numbers (capacity, tolerance): those
    have to be met in the business records."""
    who = review.get("reviewed_by") or "a reviewer"
    note = f" Note: {review['note']}" if review.get("note") else ""
    if review["decision"] == "supports" and result["outcome"] == "manual_review":
        doc = review.get("document")
        return {
            **result,
            "outcome": "met",
            "outcome_label": "Met after review",
            "reason": f"Confirmed by {who} after reading the source{note}.",
            "evidence": [{"document_id": doc.get("document_id"), "document_name": doc.get("document_name"), "page": doc.get("page"), "locator": doc.get("locator"),
                          "status": "human_review", "text": doc.get("text"), "verified_by": who}] if doc else [],
            "matched": {"status": "human_review", "decision": "supports"},
        }
    if review["decision"] == "does_not_support" and result["outcome"] in ("manual_review", "unknown", "declared", "needs_verification"):
        return {
            **result,
            "outcome": "gap",
            "outcome_label": "Not met after review",
            "reason": f"Marked as not met by {who} after review{note}.",
            "matched": {"status": "human_review", "decision": "does_not_support"},
        }
    return result


def _score(requirements: list[dict[str, Any]]) -> tuple[float, float]:
    scored = [r for r in requirements if r["outcome"] != "manual_review" and r["outcome"] != "not_applicable"]
    total_w = sum(LEVEL_WEIGHT.get(r["level"], 1) for r in scored)
    if not total_w:
        return 0.0, 0.0
    raw = sum(LEVEL_WEIGHT.get(r["level"], 1) * OUTCOME_VALUE.get(r["outcome"], 0) for r in scored)
    uncapped = 100 * raw / total_w
    mandatory = [r for r in requirements if r["level"] == "mandatory"]
    coverage = 100 * sum(1 for r in mandatory if r["outcome"] == "met") / len(mandatory) if mandatory else 100
    return min(uncapped, coverage), uncapped


def match_profile_to_opportunity(profile: dict[str, Any], opportunity: dict[str, Any], requirements: list[dict[str, Any]]) -> dict[str, Any]:
    evaluated = []
    for i, r in enumerate(sorted(requirements, key=lambda x: (x.get("sort_order", 0), x.get("id", 0)))):
        res = evaluate_check(profile, r.get("check"))
        review = (profile.get("requirement_decisions") or {}).get(r.get("id"))
        res = apply_review(res, review) if review else res
        evaluated.append({**r, "position": i + 1, **res})
    fit, uncapped = _score(evaluated)
    mandatory = [r for r in evaluated if r["level"] == "mandatory"]
    met = sum(1 for r in mandatory if r["outcome"] == "met")
    unresolved = [r for r in mandatory if r["outcome"] != "met"]
    if any(r["outcome"] in ("gap", "unknown") for r in unresolved):
        status = "mandatory_gaps"
    elif any(r["outcome"] == "manual_review" for r in unresolved):
        status = "review_required"
    elif unresolved:
        status = "evidence_needed"
    else:
        status = "all_mandatory_met"

    by_category: dict[str, dict[str, int]] = {}
    for r in evaluated:
        c = by_category.setdefault(r["category"], {"met": 0, "total": 0})
        c["total"] += 1
        c["met"] += 1 if r["outcome"] == "met" else 0

    explanation = []
    if mandatory:
        explanation.append(f"{met} of {len(mandatory)} mandatory requirements are met with evidence on file.")
        if met < len(mandatory):
            explanation.append(f"The fit score is capped at {round(100 * met / len(mandatory))} because fit cannot exceed mandatory coverage.")
    else:
        explanation.append("This opportunity lists no mandatory requirements, so the fit score is uncapped.")

    roadmap = []
    order = {"declared": 0, "needs_verification": 1, "unknown": 2, "gap": 3, "manual_review": 4}
    for r in sorted(unresolved, key=lambda x: (order.get(x["outcome"], 9), x["position"])):
        if r["outcome"] in ("declared", "needs_verification"):
            action = f"Provide evidence for: {r['name']}"
        elif r["outcome"] == "gap" and r.get("shortfall"):
            s = r["shortfall"]
            action = f"Close a shortfall of {s['short_by']:,.0f} {s['unit']} for: {r['name']}"
        elif r["outcome"] == "gap":
            action = f"Put in place: {r['name']}"
        elif r["outcome"] == "manual_review":
            action = f"Review the source page for: {r['name']}"
        else:
            action = f"Add information for: {r['name']}"
        what_if = [dict(x, outcome="met") if x["id"] == r["id"] else x for x in evaluated]
        fit_after, _ = _score(what_if)
        roadmap.append({"requirement_id": r["id"], "requirement": r["name"], "outcome": r["outcome"], "action": action, "fit_before": round(fit), "fit_after": round(fit_after)})

    met_names = [r["name"] for r in mandatory if r["outcome"] == "met"]
    cap_short = next((r["shortfall"] for r in mandatory if r.get("shortfall")), None)
    # A business can bid alone only when every mandatory requirement is met with evidence on file (or confirmed
    # after a person's review). A requirement that is merely self-declared, unchecked, or waiting for review is open.
    can_independently = not unresolved
    open_left = [r for r in unresolved if not r.get("shortfall")]
    if can_independently:
        why_recommended = (
            f"Your business already satisfies {met} of {len(mandatory)} mandatory requirements"
            + (f" including {', '.join(met_names[:3])}" if met_names else "")
            + ", with no capability or volume shortfalls blocking an independent bid."
        )
    else:
        # Why each open requirement is open, with how many fall into each reason.
        OPEN_KINDS = (
            ("manual_review", "still need a person's review", "still needs a person's review"),
            ("declared", "are only self-declared so far", "is only self-declared so far"),
            ("needs_verification", "have evidence that has not been checked", "has evidence that has not been checked"),
            ("gap", "are not met", "is not met"),
            ("unknown", "have no evidence yet", "has no evidence yet"),
        )
        problems = []
        if cap_short:
            problems.append(f"capacity falls short by {cap_short['short_by']:,.0f} {cap_short['unit'].replace('/', ' per ')}")
        if len(open_left) == 1:
            reason = dict((key, singular) for key, _plural, singular in OPEN_KINDS).get(open_left[0]["outcome"], "is still open")
            problems.append(f"1 mandatory requirement is still open: {open_left[0]['name']} {reason}")
        elif open_left:
            groups = []
            for key, plural, singular in OPEN_KINDS:
                n = sum(1 for r in open_left if r["outcome"] == key)
                if n:
                    groups.append(f"{n} {plural if n > 1 else singular}")
            problems.append(
                f"{len(open_left)} mandatory requirements are still open: "
                + ", ".join(groups[:-1])
                + (" and " if len(groups) > 1 else "")
                + groups[-1]
                + f" (for example: {open_left[0]['name']})"
            )
        why_recommended = (
            f"Your business meets {met} of {len(mandatory)} mandatory requirements with evidence"
            + (f" ({', '.join(met_names[:2])})" if met_names else "")
            + ", but "
            + "; ".join(problems)
            + ". This describes what is on file, not whether a bid would be accepted."
        )

    return {
        "fit": round(fit),
        "uncapped_fit": round(uncapped),
        "mandatory": {"met": met, "total": len(mandatory), "coverage": round(100 * met / len(mandatory)) if mandatory else 100},
        "status": status,
        "status_label": STATUS_LABEL(status, met, len(mandatory)),
        "can_fulfil_independently": can_independently,
        "needs_partner_for_capacity": cap_short is not None,
        "why_recommended": why_recommended,
        "requirements": [
            {k: r.get(k) for k in ("id", "position", "name", "description", "level", "category", "outcome", "outcome_label", "reason", "evidence", "shortfall", "matched", "source_page", "source_document_id", "supporting_text", "confidence", "confidence_source", "ocr_confidence", "ocr_confidence_basis", "source_locator", "quote_verified", "extraction_method")}
            for r in evaluated
        ],
        "by_category": by_category,
        "category_labels": CATEGORY_LABEL,
        "explanation": " ".join(explanation),
        "roadmap": roadmap,
        "weights": {"levels": LEVEL_WEIGHT, "values": {"met": 1, "declared": 0.5, "needs_verification": 0.5, "other": 0}},
    }


def STATUS_LABEL(status: str, met: int, total: int) -> str:  # noqa: N802 - kept uppercase for readability at call sites
    if status == "all_mandatory_met":
        return "All mandatory requirements met with evidence" if total else "No mandatory requirements listed"
    if status == "mandatory_gaps":
        return f"{met} of {total} mandatory requirements met"
    if status == "review_required":
        return f"{met} of {total} met; one needs a person to review"
    return f"All mandatory requirements covered; {total - met} need evidence"


def covers(profile: dict[str, Any], requirement: dict[str, Any]) -> bool:
    """True when this profile meets the requirement with evidence on file (used by the consortium solver)."""
    return evaluate_check(profile, requirement.get("check"))["outcome"] == "met"
