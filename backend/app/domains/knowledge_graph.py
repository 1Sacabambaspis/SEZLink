"""The SME capability knowledge graph.

Nodes are businesses, certifications, capabilities, documented practices, documents, buyer requirements, readiness
requirements, opportunities and districts. Edges are the relationships between them, and every edge stands for a row
that already exists in the relational database: a certification record, a capability record, an evidence link, a
review decision, or the target of a requirement's machine rule. The graph is built from those rows each time it is
used, so it cannot drift from the data it describes.

Why the relationships stay in the relational database rather than moving to a graph database: every question asked
here is one to three hops through foreign keys, the whole graph is a few hundred nodes, and a second store would
have to be kept in step with the first on every upload, confirmation and profile change. On PostgreSQL the same
traversals can be written as recursive queries if the data grows. The traversal layer (Graph) does not depend on
how edges are loaded.

Who meets a requirement is decided by the matching engine (`covers`), which reads the business's verified records.
The graph explains that result by naming the path: this business holds that certification, which this requirement
requires."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from ..config import get_settings
from ..demo_content import DISTRICT_NAME
from ..models import Document, EvidenceRecord, Opportunity, Requirement, RequirementReview, SME
from ..seed import get_rubric
from ..services.extraction import CHECK_CODES
from .consortium import corridor_distance
from .matching import CAPABILITY_LABEL, covers
from .profile import build_profile, iso
from .readiness import compute_readiness

RELATION_LABEL = {
    "HOLDS": "holds",
    "HAS_CAPABILITY": "has",
    "DOCUMENTS": "documents",
    "REQUIRES": "requires",
    "MEETS": "meets with evidence",
    "LACKS": "not yet evidenced",
    "MEETS_AFTER_REVIEW": "confirmed after review",
    "DOES_NOT_MEET_AFTER_REVIEW": "marked as not met after review",
    "UPLOADED": "uploaded",
    "EVIDENCE_FOR": "is evidence for",
    "HAS_REQUIREMENT": "lists",
    "SOURCE_OF": "is the source of",
    "LOCATED_IN": "is located in",
    "CAN_SUPPLY": "can supply",
}
HOLDS_RELATIONS = ("HOLDS", "HAS_CAPABILITY", "DOCUMENTS")  # edges from a business to something it has


@dataclass
class Edge:
    source: str
    target: str
    relation: str
    attrs: dict[str, Any] = field(default_factory=dict)


class Graph:
    """Adjacency lists over typed nodes. Lookups are by node key, e.g. "sme:12", "cert:ISO 9001", "req:44"."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.edges: list[Edge] = []
        self._out: dict[str, list[Edge]] = defaultdict(list)
        self._in: dict[str, list[Edge]] = defaultdict(list)

    def node(self, key: str, ntype: str, label: str, **attrs: Any) -> dict[str, Any]:
        if key not in self.nodes:
            self.nodes[key] = {"key": key, "type": ntype, "label": label, **attrs}
        return self.nodes[key]

    def edge(self, source: str, relation: str, target: str, **attrs: Any) -> None:
        e = Edge(source, target, relation, attrs)
        self.edges.append(e)
        self._out[source].append(e)
        self._in[target].append(e)

    def out(self, key: str, relation: str | None = None) -> list[tuple[Edge, dict[str, Any]]]:
        return [(e, self.nodes[e.target]) for e in self._out[key] if relation is None or e.relation == relation]

    def inc(self, key: str, relation: str | None = None) -> list[tuple[Edge, dict[str, Any]]]:
        return [(e, self.nodes[e.source]) for e in self._in[key] if relation is None or e.relation == relation]


def check_targets(check: dict[str, Any] | None) -> list[tuple[str, dict[str, Any]]]:
    """(node key, attributes) for what a machine rule requires. "any_of" marks alternatives."""
    if not isinstance(check, dict):
        return []
    t = check.get("type")
    if t == "certification" and check.get("standard"):
        return [(f"cert:{check['standard']}", {})]
    if t == "capability":
        return [(f"cap:{c}", {"tolerance_mm": check.get("tolerance_mm")}) for c in check.get("categories", [])]
    if t == "indicator" and check.get("code"):
        return [(f"ind:{check['code']}", {"min_value": check.get("min_value")})]
    if t == "capacity_min":
        return [("constraint:capacity", {"value": check.get("value"), "unit": check.get("unit", "units/month")})]
    if t == "any_of":
        subs = [s for c in check.get("checks", []) for s in check_targets(c)]
        return [(k, {**a, "any_of": True}) for k, a in subs]
    return []


def _required_node(g: Graph, key: str, ind_labels: dict[str, str]) -> None:
    """Create the node a requirement points at when no business holds it yet, so the requirement's edge can be drawn.
    It carries the same type and name the business records use, so it is the same node when they arrive."""
    if key in g.nodes:
        return
    kind, _, name = key.partition(":")
    if kind == "cert":
        g.node(key, "certification", name, standard=name)
    elif kind == "cap":
        g.node(key, "capability", CAPABILITY_LABEL.get(name, name.replace("_", " ").title()), category=name)
    elif kind == "ind":
        g.node(key, "practice", ind_labels.get(name, name.replace("_", " ").title()), code=name)


def build_graph(db: Session) -> Graph:
    g = Graph()
    rubric = get_rubric(db)
    criterion_names = {c["code"]: c["name"] for c in rubric["criteria"]}
    ind_labels: dict[str, str] = {c["source"]["code"]: c["name"] for c in rubric["criteria"] if c["kind"] == "indicator"}
    ind_labels.update(CHECK_CODES)
    declared_credit = get_settings().declared_credit

    docs = {d.id: d for d in db.query(Document).all()}
    reqs = db.query(Requirement).order_by(Requirement.opportunity_id, Requirement.sort_order).all()
    opps = {o.id: o for o in db.query(Opportunity).order_by(Opportunity.code).all()}
    reviews: dict[tuple[int, int], RequirementReview] = {}
    for r in db.query(RequirementReview).order_by(RequirementReview.id).all():
        reviews[(r.sme_id, r.requirement_id)] = r  # the latest row wins
    evidence = db.query(EvidenceRecord).order_by(EvidenceRecord.id).all()

    # --- static edges: records and rules --------------------------------------------------------
    for o in opps.values():
        g.node(f"opp:{o.id}", "opportunity", o.title, opportunity_id=o.id, code=o.code, industry=o.industry, required_capacity=o.required_capacity,
               capacity_unit=o.capacity_unit, location=o.location, is_demo=o.is_demo)
        g.node(f"district:{o.location}", "district", DISTRICT_NAME.get(o.location, o.location))
        g.edge(f"opp:{o.id}", "LOCATED_IN", f"district:{o.location}")
    for r in reqs:
        key = f"req:{r.id}"
        g.node(key, "requirement", r.requirement_name, requirement_id=r.id, opportunity_id=r.opportunity_id, level=r.level, category=r.requirement_category,
               page=r.source_page, has_rule=bool(r.check), source_document_id=r.source_document_id)
        g.edge(f"opp:{r.opportunity_id}", "HAS_REQUIREMENT", key, level=r.level)
        for tkey, attrs in check_targets(r.check):
            if tkey == "constraint:capacity":
                g.node(tkey, "constraint", "Monthly production capacity")
            _required_node(g, tkey, ind_labels)
            g.edge(key, "REQUIRES", tkey, **attrs)
    for c in rubric["criteria"]:
        key = f"crit:{c['code']}"
        g.node(key, "criterion", c["name"], code=c["code"], dimension=c["dimension"])
        src = c["source"]
        # The rubric names what a criterion needs: a standard, a capability category, or a practice code.
        tkey = None
        if c["kind"] == "certification":
            tkey = f"cert:{src['standard']}"
        elif c["kind"] == "capability":
            tkey = f"cap:{src['category']}"
        elif c["kind"] == "indicator":
            tkey = f"ind:{src['code']}"
        if tkey:
            _required_node(g, tkey, ind_labels)
            g.edge(key, "REQUIRES", tkey, tolerance_mm=src.get("tolerance_mm"))
    for d in docs.values():
        g.node(f"doc:{d.id}", "document", d.document_name, document_id=d.id, document_type=d.document_type, is_demo=d.is_demo, source_kind=d.source_kind)
        if d.sme_id:
            g.edge(f"sme:{d.sme_id}", "UPLOADED", f"doc:{d.id}", document_type=d.document_type)
        if d.opportunity_id:
            g.edge(f"doc:{d.id}", "SOURCE_OF", f"opp:{d.opportunity_id}")
    for ev in evidence:
        target = f"crit:{ev.criterion_code}" if ev.criterion_code and f"crit:{ev.criterion_code}" in g.nodes else (f"req:{ev.requirement_id}" if ev.requirement_id else None)
        if target and ev.document_id in docs:
            g.edge(f"doc:{ev.document_id}", "EVIDENCE_FOR", target, page=ev.page_number, status=ev.evidence_status, verified_by=ev.verified_by, origin=ev.origin)
    for (sme_id, requirement_id), rv in reviews.items():
        g.edge(f"sme:{sme_id}", "MEETS_AFTER_REVIEW" if rv.decision == "supports" else "DOES_NOT_MEET_AFTER_REVIEW", f"req:{requirement_id}", note=rv.note, reviewed_by=rv.reviewed_by)

    # --- businesses, their records, and what those records let them meet ------------------------
    for s in db.query(SME).order_by(SME.code).all():
        skey = f"sme:{s.id}"
        g.node(skey, "sme", s.company_name, sme_id=s.id, code=s.code, district=s.district, district_name=DISTRICT_NAME.get(s.district, s.district),
               sector=s.sector, capacity=s.capacity_value, capacity_unit=s.capacity_unit, unit_cost=s.unit_cost, is_demo=s.is_demo)
        g.node(f"district:{s.district}", "district", DISTRICT_NAME.get(s.district, s.district))
        g.edge(skey, "LOCATED_IN", f"district:{s.district}")
        for c in s.certifications:
            ckey = f"cert:{c.standard}"
            g.node(ckey, "certification", c.standard, standard=c.standard)
            g.edge(skey, "HOLDS", ckey, status=c.verification_status, origin=c.origin, expiry_date=iso(c.expiry_date), certificate_no=c.certificate_no,
                   document=docs[c.evidence_document_id].document_name if c.evidence_document_id in docs else None)
        for c in s.capabilities:
            ckey = f"cap:{c.capability_category}"
            g.node(ckey, "capability", CAPABILITY_LABEL.get(c.capability_category, c.capability_name.replace("_", " ").title()), category=c.capability_category)
            g.edge(skey, "HAS_CAPABILITY", ckey, status=c.verification_status, origin=c.origin, tolerance_mm=c.tolerance_mm,
                   document=docs[c.evidence_document_id].document_name if c.evidence_document_id in docs else None)
        for i in s.indicators:
            ikey = f"ind:{i.code}"
            g.node(ikey, "practice", ind_labels.get(i.code, i.code.replace("_", " ").title()), code=i.code)
            g.edge(skey, "DOCUMENTS", ikey, status=i.verification_status, origin=i.origin, value=i.value,
                   document=docs[i.evidence_document_id].document_name if i.evidence_document_id in docs else None)
        for o in opps.values():
            if s.capacity_value and o.capacity_unit and (s.capacity_unit or "").lower() == o.capacity_unit.lower():
                g.edge(skey, "CAN_SUPPLY", f"opp:{o.id}", capacity=s.capacity_value, unit=s.capacity_unit)
        profile = build_profile(db, s)
        for r in reqs:
            if covers(profile, {"check": r.check}):
                g.edge(skey, "MEETS", f"req:{r.id}")
        readiness = compute_readiness(profile, rubric, declared_credit=declared_credit)
        for c in readiness["criteria"]:
            ev = c["evidence"][0] if c.get("evidence") else {}
            if c["status"] == "verified":
                g.edge(skey, "MEETS", f"crit:{c['code']}", document=ev.get("document_name"), page=ev.get("page"))
            elif c["status"] in ("missing", "absent", "declared", "needs_verification"):
                g.edge(skey, "LACKS", f"crit:{c['code']}", status=c["status"], status_label=c["status_label"])
    return g


# ---- traversal helpers --------------------------------------------------------------------------


def _expired(attrs: dict[str, Any]) -> bool:
    """Whether a certificate on file is out of date. The matching engine applies the same test, so a business is never
    shown as holding a certification its records do not currently support."""
    expiry = attrs.get("expiry_date")
    return bool(expiry and str(expiry) < date.today().isoformat())


def _meets(g: Graph, sme_key: str, target_key: str) -> bool:
    return any(e.relation in ("MEETS", "MEETS_AFTER_REVIEW") for e, _n in g.out(sme_key) if e.target == target_key)


def _how(g: Graph, sme_key: str, requirement_key: str, include_private: bool) -> list[dict[str, Any]]:
    """The paths through which a business meets a requirement: the requirement requires X; the business holds X."""
    out = []
    holds = g.out(sme_key)
    for need_edge, _need in g.out(requirement_key, "REQUIRES"):  # the requirement points at what it requires
        need_key = need_edge.target
        for hold_edge, _need in holds:
            if hold_edge.target != need_key or hold_edge.relation not in HOLDS_RELATIONS:
                continue
            a = hold_edge.attrs
            limit = need_edge.attrs.get("tolerance_mm")
            if limit is not None and (a.get("tolerance_mm") is None or a["tolerance_mm"] > limit):
                continue
            node = g.nodes[need_key]
            out.append({"node": node["label"], "node_key": need_key, "kind": node["type"], "relation": hold_edge.relation, "status": a.get("status"),
                        "alternative": bool(need_edge.attrs.get("any_of")), **({"document": a.get("document")} if include_private else {})})
    if any(e.relation == "MEETS_AFTER_REVIEW" and e.target == requirement_key for e, _n in g.out(sme_key, "MEETS_AFTER_REVIEW")):
        out.append({"node": "Human review", "node_key": "", "kind": "review", "relation": "MEETS_AFTER_REVIEW", "status": "reviewed", "alternative": False})
    return out


def _sme_public(node: dict[str, Any]) -> dict[str, Any]:
    n = dict(node)
    n.pop("key", None)
    return n


def suggest_partners(db: Session, sme: SME, opportunity_id: int | None = None, include_private: bool = False, limit: int = 8, g: Graph | None = None) -> dict[str, Any]:
    """Which businesses complement this one, and why: for every requirement this business has not evidenced, the
    businesses that meet it with evidence, ranked by how much they close."""
    g = g or build_graph(db)
    lead = f"sme:{sme.id}"
    lead_node = g.nodes[lead]
    scoped = [f"opp:{opportunity_id}"] if opportunity_id else [k for k, n in g.nodes.items() if n["type"] == "opportunity"]
    found: dict[str, dict[str, Any]] = {}
    gaps = []
    for okey in scoped:
        for _e, req in g.out(okey, "HAS_REQUIREMENT"):
            if req["level"] == "optional":
                continue
            rkey = req["key"]
            if _meets(g, lead, rkey):
                continue
            gaps.append({"requirement_id": req["requirement_id"], "name": req["label"], "level": req["level"], "opportunity_code": g.nodes[okey]["code"],
                         "has_rule": bool(req["has_rule"]), "kind": "capacity" if (req["category"] == "capacity") else ("rule" if req["has_rule"] else "review")})
            for _me, partner in g.inc(rkey, "MEETS"):
                pkey = partner["key"]
                if pkey == lead:
                    continue
                a = found.setdefault(pkey, _partner_row(partner, lead_node, g))
                a["closes"].append({"requirement_id": req["requirement_id"], "requirement": req["label"], "level": req["level"], "opportunity_code": g.nodes[okey]["code"],
                                    "opportunity_id": g.nodes[okey]["opportunity_id"], "how": _how(g, pkey, rkey, include_private)})
    for _e, crit in g.out(lead, "LACKS"):
        ckey = crit["key"]
        for _me, partner in g.inc(ckey, "MEETS"):
            pkey = partner["key"]
            if pkey == lead:
                continue
            a = found.setdefault(pkey, _partner_row(partner, lead_node, g))
            a["readiness_gaps"].append({"code": crit["code"], "criterion": crit["label"], "how": _how(g, pkey, ckey, include_private)})
    if opportunity_id and f"opp:{opportunity_id}" in g.nodes:
        for _e, partner in g.inc(f"opp:{opportunity_id}", "CAN_SUPPLY"):
            if partner["key"] == lead:
                continue
            a = found.setdefault(partner["key"], _partner_row(partner, lead_node, g))
            a["capacity_relevant"] = True
    rows = []
    for a in found.values():
        a["mandatory_closed"] = sum(1 for c in a["closes"] if c["level"] == "mandatory")
        a["preferred_closed"] = sum(1 for c in a["closes"] if c["level"] == "preferred")
        a["readiness_gaps_closed"] = len(a["readiness_gaps"])
        a["score"] = 3 * a["mandatory_closed"] + a["preferred_closed"] + 0.5 * a["readiness_gaps_closed"]
        a["why"] = _why_partner(a)
        if not a["closes"] and not a["readiness_gaps"]:
            a["score"] = 0
            a["why"] = "Adds production volume only: it meets none of the requirements you have not evidenced."
        rows.append(a)
    rows.sort(key=lambda r: (-r["score"], r["corridor_distance"], r["unit_cost"] if r["unit_cost"] is not None else 10**9, r["code"]))
    gap_rows = [
        {**gp, "requirement": gp["name"], "closers": sum(1 for r in rows for c in r["closes"] if c["requirement_id"] == gp["requirement_id"])} for gp in gaps
    ]
    return {
        "lead": _sme_public(lead_node),
        "scope": {"opportunity_id": opportunity_id, "opportunities": [g.nodes[k]["code"] for k in scoped]},
        "gaps": gap_rows,
        "gaps_no_business_meets": [gp for gp in gap_rows if gp["closers"] == 0],
        "needs_human_review": [
            {"requirement_id": gp["requirement_id"], "requirement": gp["name"], "level": gp["level"], "opportunity_code": gp["opportunity_code"], "has_rule": False, "kind": "review"}
            for gp in gaps
            if not gp["has_rule"]
        ],
        "partners": rows[:limit],
        "partners_found": len(rows),
        "counts": {"nodes": len(g.nodes), "edges": len(g.edges)},
    }


def _partner_row(partner: dict[str, Any], lead: dict[str, Any], g: Graph) -> dict[str, Any]:
    return {
        **_sme_public(partner),
        "corridor_distance": corridor_distance(lead.get("district"), partner.get("district")),
        "closes": [],
        "readiness_gaps": [],
        "capacity_relevant": False,
    }


def _why_partner(a: dict[str, Any]) -> str:
    bits = []
    if a["mandatory_closed"]:
        bits.append(f"meets {a['mandatory_closed']} mandatory requirement{'s' if a['mandatory_closed'] != 1 else ''} you have not evidenced")
    if a["preferred_closed"]:
        bits.append(f"and {a['preferred_closed']} preferred" if bits else f"meets {a['preferred_closed']} preferred requirement{'s' if a['preferred_closed'] != 1 else ''}")
    if a["readiness_gaps_closed"]:
        bits.append(f"covers {a['readiness_gaps_closed']} readiness requirement{'s' if a['readiness_gaps_closed'] != 1 else ''} you are missing")
    if not bits:
        return "No complementary capability found."
    where = "in the same district" if a["corridor_distance"] == 0 else f"{a['corridor_distance']} corridor stop{'s' if a['corridor_distance'] != 1 else ''} away"
    cap = f", with {a['capacity']:,.0f} {a['capacity_unit']} of stated capacity" if a.get("capacity") else ""
    return f"{a['label']} ({where}) {', '.join(bits)} with evidence on file{cap}."


def certification_holders(db: Session, standard: str, verified_only: bool = True, include_private: bool = False, g: Graph | None = None) -> dict[str, Any]:
    g = g or build_graph(db)
    ckey = f"cert:{standard}"
    today = date.today().isoformat()
    holders = []
    not_current = {"declared": 0, "expired": 0}
    for e, sme in g.inc(ckey, "HOLDS"):
        expired = bool(e.attrs.get("expiry_date") and e.attrs["expiry_date"] < today)
        status = e.attrs.get("status")
        if status != "verified":
            not_current["declared"] += 1
        elif expired:
            not_current["expired"] += 1
        # The same test the matching engine applies: a certificate counts only when it is verified and in date.
        if verified_only and (status != "verified" or expired):
            continue
        holders.append({**_sme_public(sme), "status": status, "expiry_date": e.attrs.get("expiry_date"), "expired": expired,
                        **({"document": e.attrs.get("document")} if include_private else {})})
    holders.sort(key=lambda h: h["code"])
    requirements = [{"key": n["key"], "label": n["label"], "opportunity_code": g.nodes[f"opp:{n['opportunity_id']}"]["code"], "level": n["level"]}
                    for _e, n in g.inc(ckey, "REQUIRES") if n["type"] == "requirement"]
    return {"standard": standard, "verified_only": verified_only, "holders": holders, "required_by": requirements,
            "not_current": not_current, "counts": {"nodes": len(g.nodes), "edges": len(g.edges)}}


def contributors(db: Session, opportunity: Opportunity, include_private: bool = False, g: Graph | None = None) -> dict[str, Any]:
    """For one opportunity: which businesses could contribute, requirement by requirement, with evidence."""
    g = g or build_graph(db)
    okey = f"opp:{opportunity.id}"
    per_requirement = []
    for _e, req in g.out(okey, "HAS_REQUIREMENT"):
        rkey = req["key"]
        who = []
        for _me, sme in g.inc(rkey, "MEETS"):
            who.append({**_sme_public(sme), "how": _how(g, sme["key"], rkey, include_private)})
        per_requirement.append({"requirement_id": req["requirement_id"], "requirement": req["label"], "level": req["level"], "category": req["category"],
                                "has_rule": req["has_rule"], "met_by": who})
    suppliers = []
    for e, sme in g.inc(okey, "CAN_SUPPLY"):
        mandatory = [r for r in per_requirement if r["level"] == "mandatory"]
        met = sum(1 for r in mandatory if any(w["sme_id"] == sme["sme_id"] for w in r["met_by"]))
        suppliers.append({**_sme_public(sme), "mandatory_met_alone": met, "mandatory_total": len(mandatory)})
    suppliers.sort(key=lambda s: (-s["mandatory_met_alone"], s["unit_cost"] if s["unit_cost"] is not None else 10**9))
    nobody = [r for r in per_requirement if not r["met_by"]]
    return {
        "opportunity": {"id": opportunity.id, "code": opportunity.code, "title": opportunity.title, "required_capacity": opportunity.required_capacity, "capacity_unit": opportunity.capacity_unit},
        "requirements": per_requirement,
        "suppliers": suppliers,
        "requirements_no_business_meets": [{"requirement_id": r["requirement_id"], "requirement": r["requirement"], "level": r["level"]} for r in nobody],
        "counts": {"nodes": len(g.nodes), "edges": len(g.edges)},
    }


def gap_closers(db: Session, sme: SME, code: str, include_private: bool = False, g: Graph | None = None) -> dict[str, Any]:
    """Which business relationships help address one readiness gap."""
    g = g or build_graph(db)
    ckey = f"crit:{code}"
    lead = f"sme:{sme.id}"
    own = next((e.attrs for e, _n in g.out(lead, "LACKS") if e.target == ckey), None)
    closers = [{**_sme_public(n), "how": _how(g, n["key"], ckey, include_private)}
               for _e, n in g.inc(ckey, "MEETS") if n["key"] != lead]
    requires = [{"node": n["label"], "kind": n["type"], **e.attrs} for e, n in g.out(ckey, "REQUIRES")]
    return {"criterion": {"code": code, "name": g.nodes.get(ckey, {}).get("label", code)}, "your_status": (own or {}).get("status_label", "met" if _meets(g, lead, ckey) else None),
            "what_it_requires": requires, "businesses_that_meet_it": closers}


def evidence_for(db: Session, sme: SME, requirement_id: int | None = None, criterion_code: str | None = None) -> dict[str, Any]:
    """Which evidence supports a requirement: the records on file, with their source references, and whether the
    engine counts the requirement as met."""
    q = db.query(EvidenceRecord).filter(EvidenceRecord.sme_id == sme.id)
    if requirement_id is not None:
        q = q.filter(EvidenceRecord.requirement_id == requirement_id)
    if criterion_code:
        q = q.filter(EvidenceRecord.criterion_code == criterion_code)
    docs = {d.id: d for d in db.query(Document).all()}
    records = []
    for ev in q.order_by(EvidenceRecord.id.desc()).all():
        d = docs.get(ev.document_id)
        if not d:
            continue
        records.append({"id": ev.id, "document_id": d.id, "document_name": d.document_name, "page": ev.page_number, "locator": ev.locator,
                        "status": ev.evidence_status, "origin": ev.origin, "verified_by": ev.verified_by, "verification_date": iso(ev.verification_date),
                        "text": ev.supporting_text, "note": ev.note, "source_kind": d.source_kind})
    out: dict[str, Any] = {"records": records}
    if requirement_id is not None:
        r = db.get(Requirement, requirement_id)
        profile = build_profile(db, sme)
        if r:
            out["met_with_evidence"] = covers(profile, {"check": r.check})
        review = db.query(RequirementReview).filter(RequirementReview.sme_id == sme.id, RequirementReview.requirement_id == requirement_id).order_by(RequirementReview.id.desc()).first()
        out["human_review"] = {"decision": review.decision, "note": review.note, "reviewed_by": review.reviewed_by} if review else None
    return out


def graph_view(db: Session, sme: SME, opportunity_id: int | None = None, include_private: bool = False, max_partners: int = 6) -> dict[str, Any]:
    """Nodes and edges for the relationship diagram: this business, the requirements of one opportunity, what each
    requires, and the partners that meet what this business has not."""
    g = build_graph(db)
    lead = f"sme:{sme.id}"
    sugg = suggest_partners(db, sme, opportunity_id=opportunity_id, include_private=include_private, limit=max_partners, g=g)
    partners = sugg["partners"] if opportunity_id is None else [p for p in sugg["partners"] if p["closes"] or p["capacity_relevant"]]
    partner_ids = {f"sme:{p['sme_id']}" for p in partners if p["score"] > 0}
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []

    def put(key: str, **extra: Any) -> None:
        nodes[key] = {**g.nodes[key], **extra}

    put(lead, role="lead")
    okeys = [f"opp:{opportunity_id}"] if opportunity_id else [k for k, n in g.nodes.items() if n["type"] == "opportunity"]
    for okey in okeys:
        for _e, req in g.out(okey, "HAS_REQUIREMENT"):
            rkey = req["key"]
            put(rkey, opportunity_code=g.nodes[okey]["code"])
            lead_meets = _meets(g, lead, rkey)
            declined = next((e for e, _n in g.out(lead, "DOES_NOT_MEET_AFTER_REVIEW") if e.target == rkey), None)
            reviewed = next((e for e, _n in g.out(lead, "MEETS_AFTER_REVIEW") if e.target == rkey), None)
            if declined:
                edges.append({"source": lead, "target": rkey, "relation": "DOES_NOT_MEET_AFTER_REVIEW", "kind": "lacks", "label": "marked as not met after review"})
            elif reviewed:
                edges.append({"source": lead, "target": rkey, "relation": "MEETS_AFTER_REVIEW", "kind": "reviewed", "label": "confirmed after review"})
            else:
                edges.append({"source": lead, "target": rkey, "relation": "MEETS" if lead_meets else "LACKS", "kind": "meets" if lead_meets else "lacks",
                              "label": "meets with evidence" if lead_meets else "not yet evidenced"})
            for e, target in g.out(rkey, "REQUIRES"):
                tkey = target["key"]
                if tkey not in nodes:
                    put(tkey)
                edges.append({"source": rkey, "target": tkey, "relation": "REQUIRES", "kind": "requires", "label": "requires" + (" (one of)" if e.attrs.get("any_of") else "")})
                for se, partner in g.inc(tkey):
                    if se.relation in HOLDS_RELATIONS and partner["key"] in partner_ids and se.attrs.get("status") == "verified" and not _expired(se.attrs):
                        if e.attrs.get("tolerance_mm") is not None and (se.attrs.get("tolerance_mm") is None or se.attrs["tolerance_mm"] > e.attrs["tolerance_mm"]):
                            continue
                        put(partner["key"], role="partner")
                        edges.append({"source": partner["key"], "target": tkey, "relation": se.relation, "kind": "closes", "label": RELATION_LABEL[se.relation],
                                      "status": se.attrs.get("status"), "document": se.attrs.get("document") if include_private else None})
            for _me, partner in g.inc(rkey, "MEETS"):
                if partner["key"] in partner_ids and not any(ed["source"] == partner["key"] and ed["target"] == rkey for ed in edges):
                    put(partner["key"], role="partner")
                    edges.append({"source": partner["key"], "target": rkey, "relation": "MEETS", "kind": "closes", "label": "meets with evidence"})
    return {"nodes": list(nodes.values()), "edges": edges, "partners": partners[:max_partners], "gaps": sugg["gaps"],
            "counts": {"nodes_shown": len(nodes), "edges_shown": len(edges), "nodes_total": sugg["counts"]["nodes"], "edges_total": sugg["counts"]["edges"]}}


def summary(db: Session, sme: SME, g: Graph | None = None) -> dict[str, Any]:
    g = g or build_graph(db)
    by_type: dict[str, int] = defaultdict(int)
    for n in g.nodes.values():
        by_type[n["type"]] += 1
    by_relation: dict[str, int] = defaultdict(int)
    for e in g.edges:
        by_relation[e.relation] += 1
    lead = f"sme:{sme.id}"
    return {
        "nodes": dict(by_type),
        "edges": dict(by_relation),
        "lead": {"meets_with_evidence": len(g.out(lead, "MEETS")), "not_yet_evidenced": len(g.out(lead, "LACKS")), "documents": len(g.out(lead, "UPLOADED"))},
        "storage": "relational",
        "storage_label": "Relational database: every relationship is a stored record",
    }
