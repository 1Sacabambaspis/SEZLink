"""Seeds the database with the synthetic demonstration dataset: 16 SMEs, 15 evidence PDFs and one Excel workbook,
6 tenders run through the real extraction pipeline, evidence links, rubric settings, and synthetic historical
snapshots. Records created here are labelled as demonstration data, the same way an owner's own entries are labelled."""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .db import Base, SessionLocal, engine, ensure_schema
from .demo_content import DEMO_PASSWORD, EVIDENCE_DOCS, EVIDENCE_LINKS, HISTORY, OPPORTUNITY_DOCS, SMES, USERS
from .demo_docs import render_pdf, write_workbook
from .domains.matching import match_profile_to_opportunity
from .domains.profile import build_profile
from .domains.readiness import compute_readiness
from .models import (
    Assessment,
    AuditLog,
    Capability,
    Certification,
    Chunk,
    Consortium,
    ConsortiumMember,
    Document,
    EvidenceRecord,
    Indicator,
    Machine,
    Match,
    Opportunity,
    Requirement,
    RequirementReview,
    Setting,
    SME,
    User,
)
from .security import hash_password
from .services.pipeline import process_document


def load_default_rubric(settings: Settings | None = None) -> dict[str, Any]:
    s = settings or get_settings()
    path = Path(s.demo_data_dir) / "rubric.json"
    return json.loads(path.read_text(encoding="utf-8"))


def get_rubric(db: Session, settings: Settings | None = None) -> dict[str, Any]:
    row = db.get(Setting, "rubric")
    if row and isinstance(row.value, dict):
        return row.value
    return load_default_rubric(settings)


def _parse_date(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def seed_database(db: Session, settings: Settings | None = None, reset: bool = False) -> dict[str, int]:
    s = settings or get_settings()
    if reset:
        db.query(Opportunity).update({Opportunity.source_document_id: None})
        db.query(Document).update({Document.opportunity_id: None})
        db.flush()
        for model in (
            RequirementReview,
            AuditLog,
            ConsortiumMember,
            Consortium,
            Match,
            Assessment,
            EvidenceRecord,
            Requirement,
            Chunk,
            Indicator,
            Certification,
            Machine,
            Capability,
            Document,
            Opportunity,
            User,
            SME,
            Setting,
        ):
            db.query(model).delete(synchronize_session=False)
        db.commit()
    elif db.query(SME).count() > 0:
        return {"smes": db.query(SME).count(), "opportunities": db.query(Opportunity).count(), "documents": db.query(Document).count()}

    rubric = load_default_rubric(s)
    db.merge(Setting(key="rubric", value=rubric))
    db.merge(Setting(key="demo_notice", value={"synthetic": True, "label": "Synthetic demonstration dataset — no real companies, tenders or certificates."}))
    db.flush()

    storage_root = Path(s.storage_dir) / "demo"
    if reset and storage_root.exists():
        shutil.rmtree(storage_root)
    storage_root.mkdir(parents=True, exist_ok=True)

    # 1. Create SMEs
    sme_by_code: dict[str, SME] = {}
    for row in SMES:
        obj = SME(
            code=row["code"],
            company_name=row["company_name"],
            registration_number=f"DEMO-{row['code'].split('-')[1]}-K",
            sector=row["sector"],
            business_description=row["description"],
            district=row["district"],
            year_established=row["year"],
            employee_count=row["staff"],
            capacity_value=float(row["capacity"]) if row["capacity"] is not None else None,
            capacity_unit=row["unit"],
            product_family=row["family"],
            unit_cost=float(row["cost"]) if row["cost"] is not None else None,
            is_demo=True,
        )
        db.add(obj)
        db.flush()
        sme_by_code[row["code"]] = obj

    # 2. Users
    pw_hash = hash_password(DEMO_PASSWORD)
    users_by_role: dict[str, User] = {}
    for u in USERS:
        usr = User(
            email=u["email"],
            name=u["name"],
            password_hash=pw_hash,
            role=u["role"],
            sme_id=sme_by_code[u["sme_code"]].id if u["sme_code"] else None,
            is_demo=True,
        )
        db.add(usr)
        db.flush()
        users_by_role[u["role"]] = usr

    # 3. Render evidence documents (PDF, or an Excel workbook) & process through the same pipeline
    doc_by_file: dict[str, Document] = {}
    for ed in EVIDENCE_DOCS:
        sme_obj = sme_by_code[ed["sme"]]
        file_path = storage_root / "evidence" / ed["file"]
        if ed.get("xlsx"):
            pages = write_workbook(file_path, ed["xlsx"])
            source_kind, mime = "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            pages = render_pdf(file_path, ed["pages"], cover_title=ed["title"])
            source_kind, mime = "pdf", "application/pdf"
        doc = Document(
            sme_id=sme_obj.id,
            document_name=ed["file"],
            document_type="evidence",
            storage_path=str(file_path),
            mime_type=mime,
            source_kind=source_kind,
            size_bytes=file_path.stat().st_size,
            page_count=pages,
            processing_status="uploaded",
            is_demo=True,
            uploaded_by=users_by_role["owner"].id if sme_obj.code == "SME-0142" else users_by_role["admin"].id,
        )
        db.add(doc)
        db.flush()
        process_document(db, doc, s)
        doc_by_file[ed["file"]] = doc

    # 4. Attach SME certifications, capabilities, machinery, indicators
    dim_by_code = {c["code"]: c["dimension"] for c in rubric["criteria"]}
    for row in SMES:
        sme_obj = sme_by_code[row["code"]]
        for c in row["certs"]:
            d = doc_by_file.get(c.get("document", ""))
            db.add(
                Certification(
                    sme_id=sme_obj.id,
                    certification_name=c["name"],
                    standard=c["standard"],
                    issuing_body=c.get("body", ""),
                    certificate_no=c.get("no", ""),
                    issue_date=_parse_date(c.get("issue")),
                    expiry_date=_parse_date(c.get("expiry")),
                    evidence_document_id=d.id if d else None,
                    # A one-page certificate is its own evidence; in a longer file the page is not recorded until a person names it.
                    evidence_locator={"kind": "pdf", "page": 1} if d and d.page_count == 1 else None,
                    verification_status=c.get("status", "declared"),
                    origin="demo_seed",
                )
            )
        for cap in row["caps"]:
            d = doc_by_file.get(cap.get("document", ""))
            db.add(
                Capability(
                    sme_id=sme_obj.id,
                    capability_name=cap["name"],
                    capability_category=cap["category"],
                    description=cap.get("description", ""),
                    tolerance_mm=cap.get("tolerance"),
                    verification_status=cap.get("status", "declared"),
                    evidence_document_id=d.id if d else None,
                    evidence_page=cap.get("page"),
                    origin="demo_seed",
                )
            )
        for m in row["machines"]:
            d = doc_by_file.get(m.get("document", ""))
            db.add(
                Machine(
                    sme_id=sme_obj.id,
                    name=m["name"],
                    machine_type=m.get("type", ""),
                    control=m.get("control", "manual"),
                    quantity=m.get("qty", 1),
                    year=m.get("year"),
                    specification=m.get("spec", ""),
                    verification_status=m.get("status", "declared"),
                    evidence_document_id=d.id if d else None,
                    evidence_page=m.get("page"),
                    origin="demo_seed",
                )
            )
        for code, ind in row["indicators"].items():
            d = doc_by_file.get(ind.get("document", ""))
            db.add(
                Indicator(
                    sme_id=sme_obj.id,
                    code=code,
                    dimension=dim_by_code.get(code, "industrial"),
                    value=str(ind.get("value", "")),
                    note=ind.get("note", ""),
                    verification_status=ind.get("status", "missing"),
                    evidence_document_id=d.id if d else None,
                    evidence_page=ind.get("page"),
                    origin="demo_seed",
                )
            )
    db.flush()

    # 5. Evidence records
    for sme_code, crit_code, fname, page, quote in EVIDENCE_LINKS:
        sme_obj = sme_by_code[sme_code]
        doc = doc_by_file[fname]
        db.add(
            EvidenceRecord(
                sme_id=sme_obj.id,
                criterion_code=crit_code,
                indicator_code=crit_code,
                document_id=doc.id,
                page_number=page,
                evidence_status="verified",
                supporting_text=quote,
                verified_by="Document uploaded (demo)",
                origin="demo_seed",
                locator={"kind": "pdf", "page": page},
            )
        )
    db.flush()

    # 6. Opportunities & tender PDFs -> run through real extraction pipeline
    opps: list[Opportunity] = []
    for od in OPPORTUNITY_DOCS:
        pdf_path = storage_root / "tenders" / od["file"]
        pages = render_pdf(pdf_path, od["pages"], cover_title=od["title"])
        opp = Opportunity(
            code=od["code"],
            title=od["title"],
            industry=od["industry"],
            description=od["description"],
            opportunity_type=od["opportunity_type"],
            location=od["district"],
            buyer_type=od["buyer_type"],
            required_capacity=float(od["capacity"]),
            capacity_unit=od["unit"],
            required_by=_parse_date(od.get("required_by")),
            status="open",
            is_demo=True,
        )
        db.add(opp)
        db.flush()
        doc = Document(
            sme_id=None,
            opportunity_id=opp.id,
            document_name=od["file"],
            document_type="procurement",
            storage_path=str(pdf_path),
            mime_type="application/pdf",
            size_bytes=pdf_path.stat().st_size,
            page_count=pages,
            processing_status="uploaded",
            is_demo=True,
            uploaded_by=users_by_role["admin"].id,
        )
        db.add(doc)
        db.flush()
        process_document(db, doc, s)
        opp.source_document_id = doc.id
        opps.append(opp)
    db.flush()

    # 7. Historical synthetic snapshots + current computed assessment + matches for lead SME
    lead = sme_by_code["SME-0142"]
    for h in HISTORY:
        db.add(
            Assessment(
                sme_id=lead.id,
                rubric_version=rubric["version"],
                computed_at=datetime.fromisoformat(h["date"]),
                scores={
                    "reported": h["reported"],
                    "demonstrated": h["demonstrated"],
                    "claimed": h["claimed"],
                    "note": "Synthetic earlier snapshot for progression chart.",
                },
                triggered_by=h["triggered_by"],
                is_synthetic_snapshot=True,
            )
        )
    lead_profile = build_profile(db, lead)
    current = compute_readiness(lead_profile, rubric, declared_credit=s.declared_credit)
    db.add(
        Assessment(
            sme_id=lead.id,
            rubric_version=rubric["version"],
            scores=current,
            triggered_by="seed",
            is_synthetic_snapshot=False,
        )
    )
    for opp in opps:
        reqs = db.query(Requirement).filter(Requirement.opportunity_id == opp.id).order_by(Requirement.sort_order).all()
        req_dicts = [
            {
                "id": r.id,
                "name": r.requirement_name,
                "description": r.requirement_description,
                "category": r.requirement_category,
                "level": r.level,
                "source_page": r.source_page,
                "supporting_text": r.supporting_text,
                "confidence": r.confidence,
                "quote_verified": r.quote_verified,
                "check": r.check,
            }
            for r in reqs
        ]
        res = match_profile_to_opportunity(
            lead_profile,
            {"id": opp.id, "code": opp.code, "title": opp.title, "required_capacity": opp.required_capacity, "capacity_unit": opp.capacity_unit},
            req_dicts,
        )
        db.add(
            Match(
                sme_id=lead.id,
                opportunity_id=opp.id,
                match_score=res["fit"],
                mandatory_met=res["mandatory"]["met"],
                mandatory_total=res["mandatory"]["total"],
                assessment_status=res["status"],
                result=res,
            )
        )

    db.add(
        AuditLog(
            actor_id=users_by_role["admin"].id,
            sme_id=lead.id,
            action="seed_demo_data",
            entity_type="system",
            entity_id="demo",
            detail={"smes": len(SMES), "opportunities": len(opps), "evidence_documents": len(EVIDENCE_DOCS)},
        )
    )
    db.commit()
    return {"smes": len(SMES), "opportunities": len(opps), "documents": len(EVIDENCE_DOCS) + len(opps)}


def ensure_seeded() -> dict[str, int]:
    Base.metadata.create_all(bind=engine)
    ensure_schema()
    db = SessionLocal()
    try:
        return seed_database(db, reset=False)
    finally:
        db.close()


if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    ensure_schema()
    db = SessionLocal()
    try:
        counts = seed_database(db, reset=True)
        print("Seeded:", counts)
    finally:
        db.close()
