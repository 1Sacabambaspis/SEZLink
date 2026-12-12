"""The SME capability knowledge graph.

Every node and edge must stand for a stored record, and every answer must be explainable as a path through them:
which businesses complement this one and exactly what each closes, who holds a certification, who could contribute
to an opportunity, which relationships address a capability gap, and which evidence backs a requirement."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.domains import knowledge_graph as kg
from app.main import create_app
from app.models import Requirement, RequirementReview, SME
from app.seed import ensure_seeded


@pytest.fixture(scope="module", autouse=True)
def _seeded():
    ensure_seeded()


@pytest.fixture(scope="module")
def db() -> Session:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="module")
def lead(db: Session) -> SME:
    return db.query(SME).filter_by(code="SME-0142").one()


@pytest.fixture(scope="module")
def graph(db: Session, lead: SME) -> kg.Graph:
    return kg.build_graph(db)


@pytest.fixture(scope="module")
def client():
    app = create_app()
    with TestClient(app) as c:
        c.post("/api/v1/auth/demo-login", json={"role": "owner"})
        yield c


# ---------------------------------------------------------------- the graph is the stored records


def test_every_node_and_edge_is_a_stored_record(db: Session, graph: kg.Graph):
    by_type: dict[str, int] = {}
    for n in graph.nodes.values():
        by_type[n["type"]] = by_type.get(n["type"], 0) + 1
    # One node per business, certification, capability, document, opportunity and requirement row
    assert by_type["sme"] == db.query(SME).count() == 16
    assert by_type["requirement"] == db.query(Requirement).count()
    assert by_type["document"] == 22 and by_type["opportunity"] == 6 and by_type["criterion"] == 24
    assert set(by_type) == {"sme", "certification", "capability", "practice", "document", "opportunity", "requirement", "criterion", "district", "constraint"}
    # Edges only connect nodes that exist, and every edge is one of the relationships the data can support
    assert all(e.source in graph.nodes and e.target in graph.nodes for e in graph.edges)
    assert {e.relation for e in graph.edges} <= set(kg.RELATION_LABEL)
    # A "holds" edge carries the record it stands for
    lead_key = "sme:%d" % db.query(SME).filter_by(code="SME-0142").one().id
    hold, iso = next((e, n) for e, n in graph.out(lead_key, "HOLDS") if n["type"] == "certification" and n["label"] == "ISO 9001")
    assert hold.attrs["status"] == "verified" and hold.attrs["origin"] == "demo_seed" and hold.attrs["document"] == "ISO-9001-Certificate-demo.pdf"
    assert hold.attrs["certificate_no"] == "MY-QMS-0142-2024" and not kg._expired(hold.attrs)


def test_a_meeting_is_explained_as_a_path(db: Session, graph: kg.Graph, lead: SME):
    lead_key = f"sme:{lead.id}"
    iso_req = next(r for r in db.query(Requirement).all() if (r.check or {}).get("standard") == "ISO 9001")
    rkey = f"req:{iso_req.id}"
    # The requirement requires ISO 9001; the business holds ISO 9001; that is why it meets the requirement
    assert [n["key"] for _e, n in graph.out(rkey, "REQUIRES")] == ["cert:ISO 9001"]
    assert any(e.target == rkey for e, _n in graph.out(lead_key, "MEETS"))
    how = kg._how(graph, lead_key, rkey, include_private=False)
    assert how == [{"node": "ISO 9001", "node_key": "cert:ISO 9001", "kind": "certification", "relation": "HOLDS", "status": "verified", "alternative": False}]
    # The document behind the record is shown only to someone allowed to see it
    assert kg._how(graph, lead_key, rkey, include_private=True)[0]["document"] == "ISO-9001-Certificate-demo.pdf"


# ---------------------------------------------------------------- which businesses complement this one


def test_partner_suggestions_name_what_each_business_closes(graph: kg.Graph, lead: SME):
    out = kg.suggest_partners(None, lead, g=graph)
    assert out["lead"]["code"] == "SME-0142" and "key" not in out["lead"]
    assert out["partners_found"] == 3 and [p["code"] for p in out["partners"]] == ["SME-0087", "SME-0231", "SME-0309"]
    assert all(p["sme_id"] != lead.id for p in out["partners"])  # a business is not suggested to itself
    assert [p["score"] for p in out["partners"]] == sorted([p["score"] for p in out["partners"]], reverse=True)
    for p in out["partners"]:
        assert p["closes"] or p["readiness_gaps"]  # nobody is listed without a reason
        assert p["score"] == 3 * p["mandatory_closed"] + p["preferred_closed"] + 0.5 * p["readiness_gaps_closed"]
        assert "with evidence on file" in p["why"] and p["label"] in p["why"]
        for c in p["closes"]:
            assert c["level"] in ("mandatory", "preferred") and c["opportunity_code"].startswith("OPP-") and c["how"]
            assert all(h["status"] in (None, "verified") for h in c["how"])  # a partner closes something only on verified records

    aero, nadi = out["partners"][0], out["partners"][1]
    assert aero["label"] == "Aero Selatan Manufacturing" and aero["corridor_distance"] == 2
    assert {(c["requirement"], h["node"]) for c in aero["closes"] for h in c["how"] if h["kind"] == "practice"} >= {
        ("Batch or lot traceability", "Batch or lot traceability"), ("Material certificates for delivered batches", "Material certificates for delivered batches"),
    }
    assert "Preventive maintenance programme" in {r["criterion"] for r in aero["readiness_gaps"]}
    assert [(c["requirement"], c["opportunity_code"]) for c in nadi["closes"]][0] == ("Digital purchase-order handling", "OPP-0029")
    assert nadi["closes"][0]["how"][0]["relation"] == "DOCUMENTS" and nadi["corridor_distance"] == 1

    # Gaps are listed with how many businesses close them, and those nobody closes are called out
    gaps = {gp["name"]: gp for gp in out["gaps"]}
    assert gaps["Digital purchase-order handling"]["closers"] == 1 and gaps["Digital purchase-order handling"]["kind"] == "rule"
    as9100 = gaps["AS9100 certification"]
    assert as9100["closers"] == 0 and as9100 in out["gaps_no_business_meets"]  # the one AS9100 holder's certificate has expired
    assert out["needs_human_review"] and all(gp["has_rule"] is False for gp in out["needs_human_review"])
    assert out["counts"] == {"nodes": len(graph.nodes), "edges": len(graph.edges)}


def test_partner_suggestions_can_be_scoped_to_one_opportunity(db: Session, graph: kg.Graph, lead: SME):
    from app.models import Opportunity

    target = db.query(Opportunity).filter_by(code="OPP-0042").one()
    scoped = kg.suggest_partners(db, lead, opportunity_id=target.id, g=graph)
    assert scoped["scope"] == {"opportunity_id": target.id, "opportunities": ["OPP-0042"]}
    assert {gp["opportunity_code"] for gp in scoped["gaps"]} == {"OPP-0042"}
    assert {p["code"] for p in scoped["partners"] if p["score"] > 0} == {"SME-0087", "SME-0231"}
    assert all(c["opportunity_code"] == "OPP-0042" for p in scoped["partners"] for c in p["closes"])
    assert any(p["capacity_relevant"] for p in scoped["partners"])  # capacity in the right unit makes a business relevant


# ---------------------------------------------------------------- certifications, contributors and gaps


def test_certification_holders_agree_with_the_matching_engine(graph: kg.Graph, db: Session):
    iso = kg.certification_holders(db, "ISO 9001", g=graph)
    # Verified and in date: TepatTek and Sinar Meditech. The others are declared, and one verified certificate has expired.
    assert [h["code"] for h in iso["holders"]] == ["SME-0142", "SME-0309"]
    assert all(h["status"] == "verified" and h["expired"] is False and h["expiry_date"] > "2026-12-09" for h in iso["holders"])
    assert iso["not_current"] == {"declared": 10, "expired": 1} and iso["verified_only"] is True
    assert {"ISO 9001 certification", "OPP-0042", "mandatory"} <= {v for r in iso["required_by"] for v in r.values()}
    assert "document" not in iso["holders"][0]  # another business's document stays private
    everything = kg.certification_holders(db, "ISO 9001", verified_only=False, include_private=True, g=graph)
    assert len(everything["holders"]) == 13
    assert {h["code"] for h in everything["holders"] if h["expired"]} == {"SME-0087", "SME-0118", "SME-0161", "SME-0198", "SME-0287"}  # out of date, whether verified or declared
    assert all("document" in h for h in everything["holders"])  # an administrator is shown the certificate file names
    as9100 = kg.certification_holders(db, "AS9100", g=graph)
    assert as9100["holders"] == [] and as9100["not_current"] == {"declared": 0, "expired": 1}
    assert [r["label"] for r in as9100["required_by"]] == ["AS9100 certification"]


def test_contributors_lists_who_could_meet_each_requirement(db: Session, graph: kg.Graph):
    from app.models import Opportunity

    opp = db.query(Opportunity).filter_by(code="OPP-0042").one()
    out = kg.contributors(db, opp, g=graph)
    assert out["opportunity"] == {"id": opp.id, "code": "OPP-0042", "title": "Semiconductor equipment enclosures", "required_capacity": 5000.0, "capacity_unit": "units/month"}
    assert len(out["requirements"]) == 20 and {r["level"] for r in out["requirements"]} == {"mandatory", "preferred"}
    for r in out["requirements"]:
        if r["has_rule"]:
            assert all(m["how"] for m in r["met_by"])  # a business is named only with the path by which it meets the requirement
        else:
            assert r["met_by"] == []  # no machine rule: nobody is claimed to meet it with evidence
    cnc = next(r for r in out["requirements"] if r["requirement"].startswith("CNC machining"))
    assert {"SME-0087", "SME-0142", "SME-0309"} <= {m["code"] for m in cnc["met_by"]}
    assert all(m["how"][0]["node"] == "CNC machining" for m in cnc["met_by"])
    assert {s["capacity_unit"] for s in out["suppliers"]} == {"units/month"} and len(out["suppliers"]) == 10
    assert all(0 <= s["mandatory_met_alone"] <= s["mandatory_total"] == 15 for s in out["suppliers"])
    assert [s["mandatory_met_alone"] for s in out["suppliers"]] == sorted([s["mandatory_met_alone"] for s in out["suppliers"]], reverse=True)
    assert out["requirements_no_business_meets"]


def test_gap_closers_say_which_relationship_addresses_a_gap(db: Session, graph: kg.Graph, lead: SME):
    po = kg.gap_closers(db, lead, "dig_po", g=graph)
    assert po["criterion"] == {"code": "dig_po", "name": "Digital purchase-order handling"} and po["your_status"] == "Not in place"
    assert po["what_it_requires"] == [{"node": "Digital purchase-order handling", "kind": "practice", "tolerance_mm": None}]
    assert [c["code"] for c in po["businesses_that_meet_it"]] == ["SME-0231"]
    assert po["businesses_that_meet_it"][0]["how"][0]["relation"] == "DOCUMENTS"
    maintenance = kg.gap_closers(db, lead, "ops_maintenance", g=graph)
    assert maintenance["your_status"] == "Missing evidence" and [c["code"] for c in maintenance["businesses_that_meet_it"]] == ["SME-0087"]
    # A readiness requirement the business already meets is reported as met, not as a gap
    assert kg.gap_closers(db, lead, "q_iso9001", g=graph)["your_status"] == "met"


def test_evidence_for_a_requirement_names_the_source(db: Session, lead: SME):
    out = kg.evidence_for(db, lead, criterion_code="q_iso9001")
    (record,) = out["records"]
    assert (record["document_name"], record["page"], record["status"], record["origin"], record["locator"]) == (
        "ISO-9001-Certificate-demo.pdf", 1, "verified", "demo_seed", {"kind": "pdf", "page": 1},
    )
    assert "MY-QMS-0142-2024" in record["text"]


# ---------------------------------------------------------------- a person's review becomes part of the graph


def test_review_decisions_are_edges_with_the_reviewer_attached(db: Session, graph: kg.Graph, lead: SME):
    requirement = next(r for r in db.query(Requirement).filter(Requirement.level == "mandatory").all() if not r.check)
    lead_key, rkey = f"sme:{lead.id}", f"req:{requirement.id}"
    before = kg.suggest_partners(db, lead, g=graph)
    assert any(gp["requirement_id"] == requirement.id for gp in before["gaps"])  # not evidenced, and no machine rule
    try:
        db.add(RequirementReview(sme_id=lead.id, requirement_id=requirement.id, decision="supports", note="We do this on every order.", reviewed_by="Test Owner"))
        db.flush()
        g = kg.build_graph(db)
        (edge,) = [e for e, _n in g.out(lead_key, "MEETS_AFTER_REVIEW") if e.target == rkey]
        assert edge.attrs == {"note": "We do this on every order.", "reviewed_by": "Test Owner"}
        assert kg._meets(g, lead_key, rkey)
        assert {"node": "Human review", "node_key": "", "kind": "review", "relation": "MEETS_AFTER_REVIEW", "status": "reviewed", "alternative": False} in kg._how(g, lead_key, rkey, False)
        after = kg.suggest_partners(db, lead, g=g)
        assert not any(gp["requirement_id"] == requirement.id for gp in after["gaps"])  # no longer a gap for partner search
        assert not any(e.target == rkey for e, _n in g.out(lead_key, "MEETS"))  # and it is still not claimed as met with evidence
        view = kg.graph_view(db, lead, opportunity_id=requirement.opportunity_id)
        assert {(e["source"], e["target"], e["kind"], e["label"]) for e in view["edges"] if e["target"] == rkey} == {(lead_key, rkey, "reviewed", "confirmed after review")}
    finally:
        db.rollback()


def test_declining_after_review_is_shown_as_that(db: Session, lead: SME):
    requirement = next(r for r in db.query(Requirement).filter(Requirement.level == "mandatory").all() if not r.check)
    try:
        db.add(RequirementReview(sme_id=lead.id, requirement_id=requirement.id, decision="does_not_support", reviewed_by="Test Owner"))
        db.flush()
        g = kg.build_graph(db)
        assert any(e.target == f"req:{requirement.id}" for e, _n in g.out(f"sme:{lead.id}", "DOES_NOT_MEET_AFTER_REVIEW"))
        assert not kg._meets(g, f"sme:{lead.id}", f"req:{requirement.id}")
        view = kg.graph_view(db, lead, opportunity_id=requirement.opportunity_id)
        edge = next(e for e in view["edges"] if e["target"] == f"req:{requirement.id}")
        assert (edge["kind"], edge["label"]) == ("lacks", "marked as not met after review")
    finally:
        db.rollback()


# ---------------------------------------------------------------- the diagram


@pytest.mark.parametrize("code", ["OPP-0042", "OPP-0021", "OPP-0051"])
def test_diagram_nodes_and_edges_reference_each_other(db: Session, lead: SME, code: str):
    from app.models import Opportunity

    opp = db.query(Opportunity).filter_by(code=code).one()
    view = kg.graph_view(db, lead, opportunity_id=opp.id)
    keys = [n["key"] for n in view["nodes"]]
    assert len(keys) == len(set(keys)) and f"sme:{lead.id}" in keys
    assert next(n for n in view["nodes"] if n["key"] == f"sme:{lead.id}")["role"] == "lead"
    assert all(e["source"] in keys and e["target"] in keys for e in view["edges"])  # every line can be drawn
    assert {e["kind"] for e in view["edges"]} <= {"meets", "lacks", "requires", "closes", "reviewed"}
    assert {n["type"] for n in view["nodes"]} <= {"sme", "requirement", "certification", "capability", "practice", "constraint"}
    assert {e["target"] for e in view["edges"] if e["kind"] == "requires"} <= {n["key"] for n in view["nodes"] if n["type"] in ("certification", "capability", "practice", "constraint")}
    # Each requirement of the opportunity is shown once, with the lead's standing on it
    shown = [e for e in view["edges"] if e["source"] == f"sme:{lead.id}" and e["target"].startswith("req:")]
    assert len(shown) == sum(1 for r in db.query(Requirement).filter(Requirement.opportunity_id == opp.id).all() if r.level != "optional")
    assert {e["kind"] for e in shown} <= {"meets", "lacks", "reviewed"}
    # Every business suggested for this opportunity appears, with a line for what it closes
    partners = {f"sme:{p['sme_id']}" for p in view["partners"] if p["score"] > 0}
    assert partners <= set(keys) and all(any(e["source"] == p and e["kind"] == "closes" for e in view["edges"]) for p in partners)
    assert all(e["label"] for e in view["edges"])


def test_diagram_does_not_show_an_expired_certificate_as_closing_a_requirement(db: Session, lead: SME):
    from app.models import Opportunity

    opp = db.query(Opportunity).filter_by(code="OPP-0021").one()
    view = kg.graph_view(db, lead, opportunity_id=opp.id)
    assert not [e for e in view["edges"] if e["relation"] == "HOLDS" and e["target"] == "cert:AS9100"]


# ---------------------------------------------------------------- the API


def test_graph_api_returns_the_same_answers(client: TestClient):
    summary = client.get("/api/v1/graph/summary").json()
    assert summary["storage"] == "relational" and "stored record" in summary["storage_label"]
    assert summary["nodes"]["sme"] == 16 and summary["lead"]["meets_with_evidence"] > 0 and summary["edges"]["MEETS"] > 0

    partners = client.get("/api/v1/graph/partners", params={"limit": 5}).json()
    assert partners["partners_found"] == 3 and len(partners["partners"]) == 3 and partners["gaps_no_business_meets"]

    opps = client.get("/api/v1/opportunities").json()["items"]
    opp42 = next(o for o in opps if o["code"] == "OPP-0042")
    scoped = client.get("/api/v1/graph/partners", params={"opportunity_id": opp42["id"]}).json()
    assert scoped["scope"]["opportunities"] == ["OPP-0042"] and {p["code"] for p in scoped["partners"] if p["score"] > 0} == {"SME-0087", "SME-0231"}

    view = client.get("/api/v1/graph/view", params={"opportunity_id": opp42["id"]}).json()
    keys = {n["key"] for n in view["nodes"]}
    assert all(e["source"] in keys and e["target"] in keys for e in view["edges"]) and "closes" in {e["kind"] for e in view["edges"]}
    assert view["counts"] == {"nodes_shown": len(view["nodes"]), "edges_shown": len(view["edges"]), "nodes_total": summary["nodes"] and sum(summary["nodes"].values()), "edges_total": sum(summary["edges"].values())}

    holders = client.get("/api/v1/graph/certifications/ISO%209001/holders").json()
    assert [h["code"] for h in holders["holders"]] == ["SME-0142", "SME-0309"] and holders["not_current"] == {"declared": 10, "expired": 1}
    assert "document" not in holders["holders"][0]  # an owner does not see another business's documents

    contributors = client.get(f"/api/v1/graph/opportunities/{opp42['id']}/contributors").json()
    assert len(contributors["requirements"]) == 20 and contributors["requirements_no_business_meets"]

    closers = client.get("/api/v1/graph/gaps/dig_po/closers").json()
    assert closers["your_status"] == "Not in place" and [c["code"] for c in closers["businesses_that_meet_it"]] == ["SME-0231"]
    assert client.get("/api/v1/graph/opportunities/999999/contributors").status_code == 404


def test_graph_api_respects_access(client: TestClient, db: Session):
    other_id = db.query(SME).filter_by(code="SME-0087").one().id
    assert client.get("/api/v1/graph/partners", params={"sme_id": other_id}).status_code == 403  # not this user's business
    assert client.get("/api/v1/graph/view", params={"sme_id": other_id}).status_code == 403
    assert client.get("/api/v1/graph/gaps/dig_po/closers", params={"sme_id": other_id}).status_code == 403
    with TestClient(create_app()) as viewer:
        viewer.post("/api/v1/auth/demo-login", json={"role": "viewer"})
        assert viewer.get("/api/v1/graph/summary").status_code == 200  # the agency may read
        assert viewer.get("/api/v1/graph/view").status_code == 200
    with TestClient(create_app()) as anonymous:
        for path in ("summary", "partners", "view", "certifications/ISO%209001/holders", "gaps/dig_po/closers"):
            assert anonymous.get(f"/api/v1/graph/{path}").status_code == 401
