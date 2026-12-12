"""What the matching engine says a business can do on its own.

"Can bid independently" is a claim about evidence, so it holds only when every mandatory requirement is met with
evidence on file or confirmed after review. A requirement that is self-declared, unchecked, or waiting for a
person's review keeps that claim false, and the recommendation must say why."""
from __future__ import annotations

from app.domains.matching import match_profile_to_opportunity

OPP = {"id": 1, "code": "OPP-T", "title": "Enclosures", "required_capacity": 2000, "capacity_unit": "units/month"}


def _profile(**indicators):
    return {
        "id": 1,
        "code": "SME-TEST",
        "company_name": "Test Precision Sdn Bhd",
        "district": "senai",
        "capacity_value": 3200.0,
        "capacity_unit": "units/month",
        "certifications": [{"standard": "ISO 9001", "name": "ISO 9001:2015", "expiry_date": "2028-01-01", "status": "verified", "document_name": "iso.pdf"}],
        "capabilities": [],
        "machinery": [],
        "indicators": {"ops_capacity_records": {"value": "3200", "status": "verified", "document_name": "prod.pdf", "page": 1}, **indicators},
        "evidence": {},
    }


CAPACITY = {"id": 1, "name": "Capacity 2000", "description": "2,000 units/month", "category": "capacity", "level": "mandatory", "check": {"type": "capacity_min", "value": 2000, "unit": "units/month"}}
ISO = {"id": 2, "name": "ISO 9001", "description": "ISO 9001", "category": "certification", "level": "mandatory", "check": {"type": "certification", "standard": "ISO 9001"}}
SYSTEM = {"id": 3, "name": "System in use", "description": "A system is used", "category": "digital", "level": "mandatory", "check": {"type": "indicator", "code": "dig_system"}}
REVIEW = {"id": 4, "name": "Customer audits", "description": "The supplier shall allow audits", "category": "practice", "level": "mandatory", "check": None}


def test_a_business_meets_everything_with_evidence_can_bid_alone():
    res = match_profile_to_opportunity(_profile(dig_system={"value": "ERP", "status": "verified", "document_name": "erp.pdf"}), OPP, [CAPACITY, ISO, SYSTEM])
    assert res["can_fulfil_independently"] is True and res["status"] == "all_mandatory_met"
    assert "no capability or volume shortfalls" in res["why_recommended"]


def test_a_self_declared_mandatory_requirement_keeps_the_business_from_bidding_alone():
    res = match_profile_to_opportunity(_profile(dig_system={"value": "ERP", "status": "declared"}), OPP, [CAPACITY, ISO, SYSTEM])
    assert res["can_fulfil_independently"] is False and res["needs_partner_for_capacity"] is False
    assert "only self-declared" in res["why_recommended"] and "System in use" in res["why_recommended"]


def test_a_requirement_waiting_for_review_keeps_the_business_from_bidding_alone():
    res = match_profile_to_opportunity(_profile(dig_system={"value": "ERP", "status": "verified", "document_name": "erp.pdf"}), OPP, [CAPACITY, ISO, SYSTEM, REVIEW])
    assert res["can_fulfil_independently"] is False and res["status"] == "review_required"
    assert "1 mandatory requirement is still open: Customer audits still needs a person's review" in res["why_recommended"]


def test_a_review_confirmed_requirement_counts_as_met():
    profile = _profile(dig_system={"value": "ERP", "status": "verified", "document_name": "erp.pdf"})
    profile["requirement_decisions"] = {4: {"decision": "supports", "note": None, "reviewed_by": "Owner", "document": None}}
    res = match_profile_to_opportunity(profile, OPP, [CAPACITY, ISO, SYSTEM, REVIEW])
    assert res["can_fulfil_independently"] is True
    assert next(r for r in res["requirements"] if r["id"] == 4)["outcome_label"] == "Met after review"


def test_a_capacity_shortfall_is_named_with_its_unit():
    small = dict(OPP, required_capacity=5200)
    capacity = dict(CAPACITY, check={"type": "capacity_min", "value": 5200, "unit": "units/month"})
    res = match_profile_to_opportunity(_profile(dig_system={"value": "ERP", "status": "verified", "document_name": "erp.pdf"}), small, [capacity, ISO, SYSTEM])
    assert res["can_fulfil_independently"] is False and res["needs_partner_for_capacity"] is True
    assert "capacity falls short by 2,000 units per month" in res["why_recommended"]


def test_a_met_requirement_names_the_place_in_the_document_its_record_points_at():
    profile = _profile(dig_system={"value": "ERP", "status": "verified", "document_id": 7, "document_name": "erp.pdf", "page": 2, "locator": {"kind": "pdf", "page": 2, "paragraph": 3}})
    profile["certifications"] = [
        {"standard": "ISO 9001", "name": "ISO 9001:2015", "expiry_date": "2028-01-01", "status": "verified", "document_id": 4, "document_name": "iso.pdf", "locator": {"kind": "pdf", "page": 1}}
    ]
    profile["capabilities"] = [
        {"category": "cnc_machining", "name": "CNC machining", "tolerance_mm": 0.01, "status": "verified", "document_id": 5, "document_name": "asset.pdf", "page": 3, "locator": {"kind": "pdf", "page": 3}}
    ]
    capability = {"id": 5, "name": "CNC machining", "description": "CNC machining", "category": "capability", "level": "mandatory", "check": {"type": "capability", "categories": ["cnc_machining"]}}
    by_id = {r["id"]: r for r in match_profile_to_opportunity(profile, OPP, [CAPACITY, ISO, SYSTEM, capability])["requirements"]}
    assert by_id[2]["evidence"] == [{"document_id": 4, "document_name": "iso.pdf", "page": None, "locator": {"kind": "pdf", "page": 1}, "status": "verified"}]
    assert by_id[3]["outcome"] == "met" and by_id[3]["evidence"] == [
        {"document_id": 7, "document_name": "erp.pdf", "page": 2, "locator": {"kind": "pdf", "page": 2, "paragraph": 3}, "status": "verified"}
    ]
    assert by_id[5]["outcome"] == "met" and by_id[5]["evidence"][0]["page"] == 3 and by_id[5]["evidence"][0]["locator"] == {"kind": "pdf", "page": 3}


def test_a_record_naming_no_place_names_none():
    profile = _profile()
    profile["certifications"] = [{"standard": "ISO 9001", "name": "ISO 9001:2015", "expiry_date": "2028-01-01", "status": "verified", "document_id": 4, "document_name": "iso.pdf"}]
    by_id = {r["id"]: r for r in match_profile_to_opportunity(profile, OPP, [CAPACITY, ISO, SYSTEM])["requirements"]}
    assert by_id[2]["outcome"] == "met" and by_id[2]["evidence"] == [{"document_id": 4, "document_name": "iso.pdf", "page": None, "locator": None, "status": "verified"}]
    # A record with no document behind it names no evidence at all, even when a file name was typed beside it
    assert by_id[3]["evidence"] == []
