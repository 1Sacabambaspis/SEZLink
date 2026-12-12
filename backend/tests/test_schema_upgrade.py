"""Bringing an existing database up to date.

`Base.metadata.create_all` only creates missing tables, so a database set up before a column was introduced would be
missing it. `ensure_schema` adds the missing columns in place, without touching any row, and records where the rows
that already existed came from. Alembic migrations cover managed deployments; `tests/test_schema_upgrade.py` checks
the same revision against a database at the initial revision."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, inspect, text
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base, ensure_schema, make_engine
from app.models import Capability, Chunk, Document, EvidenceRecord, SME
from app.seed import load_default_rubric

# Columns and tables introduced after the first release
ADDED = {
    "documents": ["source_kind", "reader_engine", "reader_model", "document_structure"],
    "requirements": ["confidence_source", "ocr_confidence", "ocr_confidence_basis", "source_locator"],
    "evidence_records": ["chunk_id", "locator", "origin"],
    "certifications": ["evidence_locator", "origin", "confirmed_by"],
    "sme_capabilities": ["evidence_locator", "origin", "confirmed_by"],
    "sme_indicators": ["evidence_locator", "origin", "confirmed_by"],
    "sme_machinery": ["origin", "confirmed_by"],
    "consortium_members": ["role", "unit_cost"],
    "consortium_results": ["solver_status"],
    "smes": ["profile_sources"],
}


def _old_metadata() -> MetaData:
    """The schema as it was before those columns existed."""
    old = MetaData()
    for table in Base.metadata.sorted_tables:
        if table.name == "requirement_reviews":
            continue
        table.to_metadata(old)
    for name, columns in ADDED.items():
        table = old.tables[name]
        for constraint in list(table.foreign_key_constraints):
            if any(element.parent.name in columns for element in constraint.elements):
                table.constraints.remove(constraint)  # a key to a column that does not exist yet
        for col in columns:
            table._columns.remove(table.columns[col])
    return old


def _create_old(engine, old: MetaData) -> None:
    """Create the old schema, table by table, then its indexes."""
    with engine.begin() as conn:
        for table in old.sorted_tables:
            conn.exec_driver_sql(str(CreateTable(table).compile(dialect=engine.dialect)).strip())
        for table in old.sorted_tables:
            for index in table.indexes:
                conn.exec_driver_sql(str(CreateIndex(index).compile(dialect=engine.dialect)))


def _seed_old(engine, old: MetaData) -> None:
    """Rows as they were before provenance was recorded: a demonstration business and a business of someone's own."""
    t = old.tables
    with engine.begin() as conn:
        conn.execute(t["app_settings"].insert().values(key="rubric", value=load_default_rubric()))
        conn.execute(t["app_settings"].insert().values(key="demo_notice", value={"synthetic": True}))
        conn.execute(t["smes"].insert(), [
            {"id": 1, "code": "SME-OLD", "company_name": "Old Row Pte", "sector": "Machining", "district": "senai", "is_demo": True, "capacity_value": 100, "capacity_unit": "units/month"},
            {"id": 2, "code": "SME-NEW", "company_name": "New Row Sdn Bhd", "sector": "Machining", "district": "senai", "is_demo": False, "capacity_value": 100, "capacity_unit": "units/month"},
        ])
        conn.execute(t["users"].insert().values(id=1, email="owner@example.test", name="Owner", password_hash="x", role="owner", sme_id=1, is_demo=True))
        conn.execute(t["sme_capabilities"].insert(), [
            {"sme_id": 1, "capability_name": "CNC machining", "capability_category": "cnc_machining", "verification_status": "verified"},
            {"sme_id": 2, "capability_name": "CNC machining", "capability_category": "cnc_machining", "verification_status": "declared"},
        ])
        conn.execute(t["documents"].insert().values(id=1, sme_id=1, document_name="a.pdf", document_type="evidence", storage_path="/tmp/a.pdf", mime_type="application/pdf",
                                                     size_bytes=10, page_count=1, processing_status="ready", is_demo=True, uploaded_by=1))
        conn.execute(t["document_chunks"].insert().values(document_id=1, chunk_index=0, chunk_text="A passage.", page_number=1))
        conn.execute(t["evidence_records"].insert().values(sme_id=1, criterion_code="q_iso9001", indicator_code="q_iso9001", document_id=1, page_number=1,
                                                           evidence_status="verified", supporting_text="Certificate on file."))


@pytest.fixture
def old_db(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    old = _old_metadata()
    _create_old(engine, old)
    _seed_old(engine, old)
    yield engine
    engine.dispose()


def test_old_schema_really_lacks_the_columns(old_db):
    insp = inspect(old_db)
    assert "origin" not in {c["name"] for c in insp.get_columns("sme_capabilities")} and "requirement_reviews" not in insp.get_table_names()


def test_ensure_schema_adds_what_is_missing_and_keeps_every_row(old_db):
    added = ensure_schema(old_db)
    assert sorted(added) == sorted(f"{t}.{c}" for t, cols in ADDED.items() for c in cols)  # reported, one line per column
    insp = inspect(old_db)
    for table, columns in ADDED.items():
        assert set(columns) <= {c["name"] for c in insp.get_columns(table)}
    assert "requirement_reviews" not in insp.get_table_names()  # new tables are created by create_all, not by this
    assert ensure_schema(old_db) == []  # a second run has nothing to do
    with Session(old_db) as db:
        # Every row survived, and the ones from the demonstration dataset say so
        assert db.get(SME, 1).company_name == "Old Row Pte" and db.get(SME, 2).company_name == "New Row Sdn Bhd"
        demo_cap, own_cap = db.query(Capability).order_by(Capability.id).all()
        assert demo_cap.origin == "demo_seed" and own_cap.origin == "owner_declared"  # a business's own record is not labelled as demonstration data
        assert db.query(EvidenceRecord).one().origin == "demo_seed" and db.query(Chunk).one().chunk_text == "A passage."
        # New columns can be written and read
        doc = db.query(Document).one()
        doc.reader_engine, doc.reader_model, doc.document_structure = "local", "pymupdf", {"tables": []}
        db.get(SME, 2).profile_sources = {"employee_count": {"document_id": 1, "page": 1}}
        demo_cap.evidence_locator, demo_cap.confirmed_by = {"kind": "pdf", "page": 1}, "Someone"
        db.commit()
    with Session(old_db) as db:
        assert db.query(Document).one().document_structure == {"tables": []} and db.query(Capability).order_by(Capability.id).first().confirmed_by == "Someone"
        assert db.get(SME, 2).profile_sources == {"employee_count": {"document_id": 1, "page": 1}}


def test_added_foreign_key_behaves_like_the_model(old_db):
    ensure_schema(old_db)
    with Session(old_db) as db, db.begin():
        chunk = db.query(Chunk).one()
        record = EvidenceRecord(sme_id=1, criterion_code="q_iso9001", indicator_code="q_iso9001", document_id=1, chunk_id=chunk.id, page_number=1,
                                evidence_status="verified", supporting_text="x", origin="retrieval_confirmed")
        db.add(record)
        db.flush()
        record_id = record.id
        db.delete(chunk)  # the passage is gone; the record that pointed at it stays, without the pointer
    with Session(old_db) as db:
        assert db.get(EvidenceRecord, record_id).chunk_id is None


def test_fresh_database_needs_nothing_added(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'new.db'}")
    Base.metadata.create_all(engine)
    assert ensure_schema(engine) == []
    insp = inspect(engine)
    assert "origin" in {c["name"] for c in insp.get_columns("sme_indicators")} and "requirement_reviews" in insp.get_table_names()
    engine.dispose()


def test_migrations_reach_the_same_schema(tmp_path):
    """Alembic: a database at the first revision is upgraded to the head and compared with the models, then taken back."""
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))

    # alembic/env.py reads the application's settings, which are cached: point them at this test's own database
    previous = os.environ.get("SEZLINK_DATABASE_URL")
    os.environ["SEZLINK_DATABASE_URL"] = url
    get_settings.cache_clear()
    try:
        command.upgrade(cfg, "803609922a1f")
        insp = inspect(make_engine(url))
        assert "origin" not in {c["name"] for c in insp.get_columns("sme_capabilities")} and "requirement_reviews" not in insp.get_table_names()
        command.upgrade(cfg, "head")
        insp = inspect(make_engine(url))
        for table, columns in ADDED.items():
            assert set(columns) <= {c["name"] for c in insp.get_columns(table)}
        assert "requirement_reviews" in insp.get_table_names()
        with make_engine(url).connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "b7f2c9d41e58"
        command.downgrade(cfg, "803609922a1f")
        insp = inspect(make_engine(url))
        assert "origin" not in {c["name"] for c in insp.get_columns("sme_capabilities")} and "requirement_reviews" not in insp.get_table_names()
        assert "profile_sources" not in {c["name"] for c in insp.get_columns("smes")}
        # The revision is complete: upgrading it again reaches the schema the models describe
        command.upgrade(cfg, "head")
    finally:
        if previous is None:
            os.environ.pop("SEZLINK_DATABASE_URL", None)
        else:
            os.environ["SEZLINK_DATABASE_URL"] = previous
        get_settings.cache_clear()
