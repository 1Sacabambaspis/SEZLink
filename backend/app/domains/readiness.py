"""Readiness assessment: a transparent, configurable weighted score.

Rules, stated on screen wherever the score appears:
  * each dimension carries a weight (defaults sum to 100);
  * criteria inside a dimension share its weight equally;
  * a criterion backed by a document on file is "verified" and scores in full (demonstrated);
  * a criterion the SME states but has not evidenced is "self-declared" and scores `declared_credit` of its points;
  * evidence on file that fails a check (expired, tolerance not stated) is "needs verification" and scores like a declaration;
  * a documented-practice criterion claimed without any document is "missing evidence";
  * an answer of "no" is "not in place" (a known gap), kept distinct from "no information";
  * not-applicable criteria leave the denominator: the remaining criteria share the weight.
Reported score = demonstrated + declared_credit x (self-declared + needs verification).
"Claimed" = what the score would be if every declaration were evidenced.
"""
from __future__ import annotations

from datetime import date
from typing import Any

STATUS_LABELS = {
    "verified": "Verified",
    "declared": "Self-declared",
    "needs_verification": "Needs verification",
    "missing": "Missing evidence",
    "absent": "Not in place",
    "not_applicable": "Not applicable",
}

# The points a non-verified criterion would gain if resolved, as a share of its possible points.
GAIN_SHARE = {"declared": None, "needs_verification": None, "missing": 1.0, "absent": 1.0}  # None = filled with declared_credit


def _r(x: float, n: int = 2) -> float:
    return round(x + 1e-9, n)


def _today() -> date:
        return date.today()


def _evaluate(c: dict[str, Any], profile: dict[str, Any], today: date) -> dict[str, Any]:
    kind = c["kind"]
    src = c["source"]
    status, reason, claimed_without_document = "missing", "", False

    if kind == "certification":
        rows = [x for x in profile["certifications"] if x["standard"] == src["standard"]]
        verified = [x for x in rows if x["status"] == "verified"]
        if verified:
            exp = min((x["expiry_date"] for x in verified if x["expiry_date"]), default=None)
            if exp and date.fromisoformat(exp) < today:
                status, reason = "needs_verification", f"Certificate on file expired on {exp}."
            else:
                status = "verified"
                reason = f"Certificate on file, valid to {exp}." if exp else "Certificate on file."
        elif any(x["status"] == "needs_verification" for x in rows):
            status, reason = "needs_verification", "Certificate recorded, but its validity needs checking."
        elif rows:
            status, reason = "declared", "Certificate stated in the profile; no certificate on file."
        else:
            status, reason = "missing", f"No {src['standard']} certificate recorded."

    elif kind == "indicator":
        row = profile["indicators"].get(src["code"])
        if row is None or (row.get("value") in (None, "") and row.get("status") in (None, "missing")):
            status, reason = "missing", "No information yet."
        elif row.get("status") == "not_applicable":
            status, reason = "not_applicable", ""
        elif str(row.get("value", "")).strip().lower() == "no":
            status, reason = "absent", "Marked as not in place in the business profile."
        elif row.get("status") == "verified":
            status, reason = "verified", "Document on file."
        elif row.get("status") == "needs_verification":
            status, reason = "needs_verification", row.get("note") or "Evidence on file needs checking."
        else:
            claimed_without_document = not c.get("claimable", True)
            status = "missing" if claimed_without_document else "declared"
            reason = (
                "Claimed in the profile; no document on file."
                if claimed_without_document
                else "Stated in the business profile; not yet evidenced."
            )

    elif kind == "capability":
        rows = [x for x in profile["capabilities"] if x["category"] == src["category"]]
        tol = src.get("tolerance_mm")
        verified = [x for x in rows if x["status"] == "verified"]
        if verified:
            if tol:
                good = [x for x in verified if x.get("tolerance_mm") is not None and x["tolerance_mm"] <= tol]
                if good:
                    status, reason = "verified", f"{good[0]['name']}: tolerance ±{good[0]['tolerance_mm']} mm, document on file."
                elif all(x.get("tolerance_mm") is not None for x in verified):
                    status, reason = "absent", f"Capability on file holds ±{verified[0]['tolerance_mm']} mm; the criterion asks ±{tol} mm."
                else:
                    status, reason = "needs_verification", "Capability on file; the tolerance it achieves is not stated."
            else:
                status, reason = "verified", f"{verified[0]['name']}: document on file."
        elif rows:
            if tol and all((x.get("tolerance_mm") or 99) > tol for x in rows):
                status, reason = "absent", f"Stated tolerance ±{rows[0].get('tolerance_mm')} mm is coarser than ±{tol} mm."
            else:
                status, reason = "declared", "Stated in the business profile; not yet evidenced."
        else:
            status, reason = "missing", "No matching capability recorded."

    return status, reason, claimed_without_document


def compute_readiness(profile: dict[str, Any], rubric: dict[str, Any], declared_credit: float = 0.5) -> dict[str, Any]:
    today = _today()
    dims = rubric["dimensions"]
    criteria = rubric["criteria"]

    evaluated: list[dict[str, Any]] = []
    for c in criteria:
        status, reason, claimed_wo = _evaluate(c, profile, today)
        ev = profile.get("evidence", {}).get(c["code"], [])
        if not ev and c["kind"] == "indicator":
            row = profile["indicators"].get(c["source"]["code"]) or {}
            if row.get("document_id"):
                ev = [{"document_id": row["document_id"], "document_name": row.get("document_name"), "page": row.get("page"), "text": None, "status": "verified"}]
        if not ev and c["kind"] == "certification":
            for x in profile["certifications"]:
                if x["standard"] == c["source"]["standard"] and x.get("document_id"):
                    ev = [{"document_id": x["document_id"], "document_name": x.get("document_name"), "page": None, "text": None, "status": x["status"]}]
                    break
        evaluated.append({**c, "status": status, "status_label": STATUS_LABELS[status], "reason": reason, "claimed_without_document": claimed_wo, "evidence": ev})

    dim_out = []
    for d in dims:
        items = [e for e in evaluated if e["dimension"] == d["key"]]
        applicable = [e for e in items if e["status"] != "not_applicable"]
        share = (d["weight"] / len(applicable)) if applicable else 0
        for e in items:
            e["points_possible"] = share if e["status"] != "not_applicable" else 0
            if e["status"] == "verified":
                e["demonstrated"], e["declared"], e["unscored"] = share, 0.0, 0.0
            elif e["status"] in ("declared", "needs_verification"):
                e["demonstrated"], e["declared"], e["unscored"] = 0.0, share, 0.0
            elif e["status"] == "not_applicable":
                e["demonstrated"], e["declared"], e["unscored"] = 0.0, 0.0, 0.0
            else:
                e["demonstrated"], e["declared"], e["unscored"] = 0.0, 0.0, share
        applicable_weight = d["weight"] if applicable else 0
        scale = (d["weight"] / applicable_weight) if applicable_weight else 0
        dem = sum(e["demonstrated"] for e in items) * scale
        dec = sum(e["declared"] for e in items) * scale
        uns = sum(e["unscored"] for e in items) * scale
        v_count = sum(1 for e in items if e["status"] == "verified")
        d_count = sum(1 for e in items if e["status"] == "declared")
        ratio = (v_count / len(applicable)) if applicable else 0.0
        if len(applicable) == 0:
            plain_status = "Not applicable"
        elif ratio >= 1.0:
            plain_status = "Fully demonstrated"
        elif ratio >= 0.75:
            plain_status = "Nearing completion"
        elif ratio >= 0.5:
            plain_status = "Needs improvement"
        elif v_count > 0 or d_count > 0:
            plain_status = "Limited evidence"
        else:
            plain_status = "Documents needed"
        dim_out.append(
            {
                "key": d["key"],
                "name": d["name"],
                "weight": d["weight"],
                "applicable": len(applicable),
                "demonstrated": _r(dem),
                "declared": _r(dec),
                "unscored": _r(uns),
                "reported": _r(dem + declared_credit * dec),
                "claimed": _r(dem + dec),
                "plain_status": plain_status,
                "counts": {s: sum(1 for e in items if e["status"] == s) for s in STATUS_LABELS},
                "criteria": [{k: e[k] for k in ("code", "name", "status", "status_label", "demonstrated", "declared", "unscored", "points_possible")} for e in items],
            }
        )

    total_weight = sum(d["weight"] for d in dim_out if d["applicable"])
    norm = (100 / total_weight) if total_weight else 0
    demonstrated = sum(d["demonstrated"] for d in dim_out) * norm
    declared = sum(d["declared"] for d in dim_out) * norm
    unscored = sum(d["unscored"] for d in dim_out) * norm
    reported = demonstrated + declared_credit * declared
    claimed = demonstrated + declared
    applicable_count = sum(1 for e in evaluated if e["status"] != "not_applicable")
    verified_count = sum(1 for e in evaluated if e["status"] == "verified")
    counts = {s: sum(1 for e in evaluated if e["status"] == s) for s in STATUS_LABELS}
    bands = rubric["bands"]
    band = next((b for b in bands if b["min"] <= reported <= b["max"]), bands[-1])
    nxt = next((b for b in bands if b["min"] > reported), None)

    for e in evaluated:
        for k in ("points_possible", "demonstrated", "declared", "unscored"):
            e[k] = _r(e[k] * norm)

    findings = []
    for e in evaluated:
        if e["status"] in ("verified", "not_applicable"):
            continue
        if e["status"] in ("declared", "needs_verification"):
            gain = declared_credit * e["points_possible"]
            action = "Upload evidence" if e["status"] == "declared" else "Check the evidence"
        else:
            gain = e["points_possible"] * (1 if e["status"] == "absent" else 1)
            action = "Put in place" if e["status"] == "absent" else "Add information"
        findings.append(
            {
                "criterion_code": e["code"],
                "criterion_name": e["name"],
                "dimension": e["dimension"],
                "status": e["status"],
                "status_label": e["status_label"],
                "points": _r(gain),
                "action": action,
                "evidence_hint": e["evidence"],
                "recommendation": e["recommendation"],
                "reason": e["reason"],
            }
        )
    # Most points first; where points tie, an upload comes before building something new.
    order = {"declared": 0, "needs_verification": 1, "missing": 2, "absent": 3}
    findings.sort(key=lambda f: (-f["points"], order.get(f["status"], 9)))

    plain_summary = (
        f"Your business has demonstrated {_r(demonstrated, 1)} points through uploaded supporting evidence "
        f"({verified_count} of {applicable_count} applicable requirements). "
        f"Another {_r(declared, 1)} points come from information you declared yourself, which receives "
        f"{int(declared_credit * 100)}% partial credit until verified with documents — bringing your overall "
        f"readiness score to {_r(reported, 1)} out of 100 ({band['name']})."
    )

    return {
        "rubric_version": rubric["version"],
        "computed_on": today.isoformat(),
        "plain_summary": plain_summary,
        "rules": {
            "declared_credit": declared_credit,
            "weights": {d["key"]: d["weight"] for d in dims},
            "text": (
                f"Each dimension carries a weight; its criteria share it equally. A verified criterion scores in full. "
                f"A self-declared criterion scores {int(declared_credit * 100)}% until evidenced. "
                f"No information scores nothing and is never treated as a missing capability."
            ),
        },
        "scores": {
            "demonstrated": _r(demonstrated, 1),
            "declared": _r(declared, 1),
            "reported": _r(reported, 1),
            "claimed": _r(claimed, 1),
            "unscored": _r(unscored, 1),
            "evidence_completeness": _r(verified_count / applicable_count, 4) if applicable_count else 0.0,
            "applicable_criteria": applicable_count,
            "counts": counts,
        },
        "band": band,
        "next_band": {**nxt, "points_to": _r(nxt["min"] - reported, 1)} if nxt else None,
        "dimensions": dim_out,
        "criteria": [
            {k: e[k] for k in ("code", "dimension", "name", "description", "evidence", "status", "status_label", "reason", "claimed_without_document", "points_possible", "demonstrated", "declared", "unscored", "recommendation")}
            for e in evaluated
        ],
        "findings": findings,
    }
