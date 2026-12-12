"""Unit tests for the deterministic decision engines and document extraction safeguards."""
from __future__ import annotations

import json
from pathlib import Path

from app.domains.consortium import _solve_enumeration, plan_consortium
from app.domains.matching import match_profile_to_opportunity
from app.domains.readiness import compute_readiness
from app.services.extraction import extract_llm, extract_rules, verify_quote

RUBRIC = json.loads((Path(__file__).resolve().parents[2] / "data" / "demo" / "rubric.json").read_text(encoding="utf-8"))


def _sample_profile():
    return {
        "id": 1,
        "code": "SME-TEST",
        "company_name": "Test Precision Sdn Bhd",
        "district": "senai",
        "capacity_value": 3200.0,
        "capacity_unit": "units/month",
        "certifications": [
            {"standard": "ISO 9001", "name": "ISO 9001:2015", "expiry_date": "2028-01-01", "status": "verified", "document_name": "iso.pdf"},
        ],
        "capabilities": [
            {"category": "cnc_machining", "name": "CNC machining", "tolerance_mm": 0.01, "status": "verified", "document_name": "mach.pdf", "page": 1},
        ],
        "machinery": [
            {"name": "5-axis CNC", "control": "cnc_5_axis", "quantity": 2, "status": "verified", "document_name": "mach.pdf", "page": 1},
        ],
        "indicators": {
            "dig_system": {"value": "ERP", "status": "declared"},
            "dig_po": {"value": "no", "status": "declared", "note": "Manual email orders"},
            "ops_capacity_records": {"value": "3200", "status": "verified", "document_name": "prod.pdf", "page": 1},
            "q_control_plan": {"value": "yes", "status": "declared"},  # unclaimable without evidence
            "esg_energy": {"value": "monthly", "status": "verified", "document_name": "energy.pdf", "page": 1},
        },
        "evidence": {},
    }


def test_readiness_distinguishes_verified_declared_missing_and_absent():
    res = compute_readiness(_sample_profile(), RUBRIC, declared_credit=0.5)
    sc = res["scores"]
    by_code = {c["code"]: c for c in res["criteria"]}
    # Verified gets full points
    assert by_code["q_iso9001"]["status"] == "verified"
    assert by_code["q_iso9001"]["demonstrated"] == by_code["q_iso9001"]["points_possible"]
    # Unclaimable criterion claimed without evidence is marked missing (not declared)
    assert by_code["q_control_plan"]["status"] == "missing"
    assert by_code["q_control_plan"]["demonstrated"] == 0.0
    assert by_code["q_control_plan"]["declared"] == 0.0
    # Explicit "no" is marked absent ("Not in place"), separate from missing evidence
    assert by_code["dig_po"]["status"] == "absent"
    assert by_code["dig_po"]["status_label"] == "Not in place"
    # Claimable declared criterion receives declared points (weighted at declared_credit=0.5 in reported score)
    assert by_code["dig_system"]["status"] == "declared"
    assert by_code["dig_system"]["declared"] == by_code["dig_system"]["points_possible"]
    # Demonstrated <= reported <= claimed
    assert sc["demonstrated"] <= sc["reported"] <= sc["claimed"]
    assert sc["counts"]["absent"] == 1


def test_matching_caps_fit_at_mandatory_coverage():
    profile = _sample_profile()
    opp = {"id": 1, "code": "OPP-T1", "title": "Enclosures", "required_capacity": 5000, "capacity_unit": "units/month"}
    reqs = [
        {"id": 1, "name": "ISO 9001", "description": "ISO 9001", "category": "certification", "level": "mandatory", "check": {"type": "certification", "standard": "ISO 9001"}},
        {"id": 2, "name": "Capacity 5000", "description": "5000 units/month", "category": "capacity", "level": "mandatory", "check": {"type": "capacity_min", "value": 5000, "unit": "units/month"}},
        {"id": 3, "name": "Digital PO", "description": "Digital PO", "category": "digital", "level": "mandatory", "check": {"type": "indicator", "code": "dig_po"}},
        {"id": 4, "name": "CNC tolerance", "description": "±0.02 mm", "category": "capability", "level": "preferred", "check": {"type": "capability", "categories": ["cnc_machining"], "tolerance_mm": 0.02}},
        {"id": 5, "name": "Energy records", "description": "Energy", "category": "esg", "level": "preferred", "check": {"type": "indicator", "code": "esg_energy"}},
    ]
    res = match_profile_to_opportunity(profile, opp, reqs)
    # Only 1 of 3 mandatory met -> mandatory coverage = 33.3%, so fit must be capped at <= 34 even though preferred are met
    assert res["mandatory"]["met"] == 1
    assert res["mandatory"]["total"] == 3
    assert res["status"] == "mandatory_gaps"
    assert res["fit"] <= 34.0
    assert res["uncapped_fit"] > res["fit"]
    assert len(res["roadmap"]) >= 2


def test_consortium_ortools_matches_exact_enumeration_and_respects_objectives():
    lead = {"id": 1, "name": "Lead Co", "district": "senai", "capacity": 3200, "unit_cost": 78, "capacity_status": "verified", "verified_quality": True, "covers": {"r1": True, "r2": False}, "eligible": True}
    cands = [
        {"id": 2, "name": "Partner A", "district": "batu_pahat", "capacity": 2600, "unit_cost": 84, "capacity_status": "verified", "verified_quality": True, "covers": {"r1": True, "r2": True}, "eligible": True},
        {"id": 3, "name": "Partner B", "district": "pasir_gudang", "capacity": 1500, "unit_cost": 96, "capacity_status": "verified", "verified_quality": True, "covers": {"r1": True, "r2": False}, "eligible": True},
    ]
    opp = {"id": 10, "code": "OPP-42", "title": "Enclosures", "location": "pengerang", "required_capacity": 5000, "capacity_unit": "units/month"}
    mandatory = [{"id": "r1", "name": "ISO 9001"}, {"id": "r2", "name": "QC Procedure"}]
    res = plan_consortium(lead, cands, opp, mandatory, include=set(), exclude=set(), max_members=4)
    assert res["solver"] == "Google OR-Tools CP-SAT"
    plans = {p["objective"]: p for p in res["plans"]}
    assert plans["lowest_cost"]["feasibility"] == "feasible"
    assert plans["lowest_cost"]["total_capacity"] == 5000
    assert plans["lowest_cost"]["estimated_cost"] == 3200 * 78 + 1800 * 84
    assert plans["headroom_10"]["total_capacity"] == 5500
    assert plans["spread"]["feasibility"] == "feasible"
    # Spread caps any single member at 60% of 5000 = 3000
    assert all(m["allocated"] <= 3000 for m in plans["spread"]["members"])
    # Enumeration agrees with CP-SAT on lowest cost
    from app.domains.consortium import OBJECTIVES

    enum_res = _solve_enumeration(lead, cands, 5000, [{"id": "r2", "name": "QC Procedure"}], 4, OBJECTIVES[0], set())
    assert enum_res is not None
    assert {m["id"] for m in enum_res["members"]} == {m["sme_id"] for m in plans["lowest_cost"]["members"]}


def test_consortium_reports_shortfall_honestly_when_infeasible():
    lead = {"id": 1, "name": "Lead Co", "district": "senai", "capacity": 1000, "unit_cost": 78, "capacity_status": "verified", "verified_quality": True, "covers": {}, "eligible": True}
    cands = [{"id": 2, "name": "Small Co", "district": "senai", "capacity": 500, "unit_cost": 80, "capacity_status": "declared", "verified_quality": False, "covers": {}, "eligible": True}]
    opp = {"id": 11, "code": "OPP-BIG", "title": "Huge order", "location": "pengerang", "required_capacity": 9000, "capacity_unit": "units/month"}
    res = plan_consortium(lead, cands, opp, [], include=set(), exclude=set(), max_members=4)
    assert res["plans"][0]["feasibility"] == "shortfall"
    assert res["plans"][0]["shortfall"] == 7500


def test_extraction_never_fabricates_quotes_or_pages():
    pages = [
        {"page": 1, "text": "Request for Quotation. Place of delivery: Senai, Johor."},
        {"page": 2, "text": "2.1 The Supplier shall hold a valid ISO 9001 certificate.\n2.2 The Supplier shall sustain a production capacity of not fewer than 1,000 units per month."},
    ]
    # Rules path produces verified quotes on the real page
    reqs = extract_rules(pages)
    assert len(reqs) == 2
    for r in reqs:
        found, pg = verify_quote(r["supporting_text"], r["source_page"], pages)
        assert found is True
        assert pg == 2

    # Simulated LLM hallucinating a quote & wrong page gets caught by verification
    class FakeLLM:
        def complete_json(self, system, user):
            return {
                "requirements": [
                    {
                        "name": "Made up cert",
                        "description": "Supplier must have SpaceCert 9999",
                        "category": "certification",
                        "level": "mandatory",
                        "source_page": 99,
                        "supporting_text": "The Supplier shall possess SpaceCert 9999 issued on Mars.",
                        "confidence": 0.99,
                    }
                ]
            }

    llm_reqs = extract_llm(pages, [{"index": 0, "page": 2, "text": pages[1]["text"], "embedding": [0.1]}], FakeLLM())
    assert len(llm_reqs) == 1
    assert llm_reqs[0]["quote_verified"] is False
    assert llm_reqs[0]["supporting_text"] == ""


def test_evidence_extractor_identifies_type_and_marks_unconfirmed():
    from app.services.evidence_extractor import extract_evidence_suggestions

    pages = [
        {
            "page": 1,
            "text": (
                "Certificate of Registration\n"
                "ISO 9001:2015 Certificate number MY-QMS-9999-2026.\n"
                "Stated monthly capacity: 2,400 units.\n"
                "5-axis CNC machining tolerance ±0.01 mm."
            ),
        }
    ]
    out = extract_evidence_suggestions(pages, "ISO-9001-Sample.pdf")
    assert out["detected_type"] == "iso_certificate"
    assert out["requires_user_confirmation"] is True
    assert any(c["standard"] == "ISO 9001" and c["confirmed"] is False for c in out["certifications"])
    assert any(c["criterion_code"] == "q_iso9001" and c["confirmed"] is False for c in out["suggested_criteria"])
    assert any(f["field"] == "capacity_value" and f["value"] == 2400 for f in out["profile_facts"])
