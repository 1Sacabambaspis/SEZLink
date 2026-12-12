"""ORM models. Naming follows the specification's entity list; a few tables were added for auth, the rubric,
assessments history, settings and the audit log (as in the low-level design)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now_utc() -> datetime:
    return datetime.now()


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)


# How a business fact entered the profile. "verified" on its own does not say who confirmed it or from where.
def origin_column() -> Mapped[str]:
    """owner_declared | document_confirmed | retrieval_confirmed | demo_seed"""
    return mapped_column(String(30), default="owner_declared", server_default="owner_declared")


class User(Timestamped, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="owner")  # owner | admin | viewer
    sme_id: Mapped[int | None] = mapped_column(ForeignKey("smes.id", ondelete="SET NULL"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class SME(Timestamped, Base):
    __tablename__ = "smes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    company_name: Mapped[str] = mapped_column(String(160))
    registration_number: Mapped[str | None] = mapped_column(String(40))
    sector: Mapped[str] = mapped_column(String(80))
    business_description: Mapped[str | None] = mapped_column(Text)
    district: Mapped[str] = mapped_column(String(40), index=True)
    year_established: Mapped[int | None] = mapped_column(Integer)
    employee_count: Mapped[int | None] = mapped_column(Integer)
    capacity_value: Mapped[float | None] = mapped_column(Float)
    capacity_unit: Mapped[str | None] = mapped_column(String(60))
    product_family: Mapped[str | None] = mapped_column(String(120))
    unit_cost: Mapped[float | None] = mapped_column(Float)  # indicative, synthetic, RM per capacity unit
    # For each profile field the owner confirmed from an uploaded file: which file, where in it, and who confirmed.
    profile_sources: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)

    capabilities: Mapped[list[Capability]] = relationship(back_populates="sme", cascade="all, delete-orphan")
    machinery: Mapped[list[Machine]] = relationship(back_populates="sme", cascade="all, delete-orphan")
    certifications: Mapped[list[Certification]] = relationship(back_populates="sme", cascade="all, delete-orphan")
    indicators: Mapped[list[Indicator]] = relationship(back_populates="sme", cascade="all, delete-orphan")
    documents: Mapped[list[Document]] = relationship(back_populates="sme")


class Capability(Timestamped, Base):
    __tablename__ = "sme_capabilities"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"), index=True)
    capability_name: Mapped[str] = mapped_column(String(120))
    capability_category: Mapped[str] = mapped_column(String(40), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    tolerance_mm: Mapped[float | None] = mapped_column(Float)
    capacity: Mapped[float | None] = mapped_column(Float)
    capacity_unit: Mapped[str | None] = mapped_column(String(40))
    verification_status: Mapped[str] = mapped_column(String(20), default="declared")
    evidence_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    evidence_page: Mapped[int | None] = mapped_column(Integer)
    evidence_locator: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # page, worksheet row/cells, paragraph
    origin: Mapped[str] = origin_column()  # owner_declared | document_confirmed | retrieval_confirmed | demo_seed
    confirmed_by: Mapped[str | None] = mapped_column(String(120))

    sme: Mapped[SME] = relationship(back_populates="capabilities")


class Machine(Timestamped, Base):
    __tablename__ = "sme_machinery"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    machine_type: Mapped[str] = mapped_column(String(60))
    control: Mapped[str | None] = mapped_column(String(30))  # cnc_5_axis | cnc_3_axis | cnc_other | manual
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    year: Mapped[int | None] = mapped_column(Integer)
    specification: Mapped[str | None] = mapped_column(String(200))
    verification_status: Mapped[str] = mapped_column(String(20), default="declared")
    evidence_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    evidence_page: Mapped[int | None] = mapped_column(Integer)
    origin: Mapped[str] = origin_column()
    confirmed_by: Mapped[str | None] = mapped_column(String(120))

    sme: Mapped[SME] = relationship(back_populates="machinery")


class Certification(Timestamped, Base):
    __tablename__ = "certifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"), index=True)
    certification_name: Mapped[str] = mapped_column(String(80))
    standard: Mapped[str] = mapped_column(String(40), index=True)  # normalised key, e.g. "ISO 9001"
    issuing_body: Mapped[str | None] = mapped_column(String(120))
    certificate_no: Mapped[str | None] = mapped_column(String(60))
    issue_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    evidence_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    verification_status: Mapped[str] = mapped_column(String(20), default="declared")
    evidence_locator: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    origin: Mapped[str] = origin_column()
    confirmed_by: Mapped[str | None] = mapped_column(String(120))

    sme: Mapped[SME] = relationship(back_populates="certifications")


class Indicator(Timestamped, Base):
    """Digital, ESG, workforce, quality and operational facts. value is 'yes' | 'no' | a number | free text."""
    __tablename__ = "sme_indicators"
    __table_args__ = (UniqueConstraint("sme_id", "code", name="uq_indicator_sme_code"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40), index=True)
    dimension: Mapped[str] = mapped_column(String(20))
    value: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(String(300))
    verification_status: Mapped[str] = mapped_column(String(20), default="missing")
    evidence_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    evidence_page: Mapped[int | None] = mapped_column(Integer)
    evidence_locator: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    origin: Mapped[str] = origin_column()
    confirmed_by: Mapped[str | None] = mapped_column(String(120))

    sme: Mapped[SME] = relationship(back_populates="indicators")


class Document(Timestamped, Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sme_id: Mapped[int | None] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[int | None] = mapped_column(ForeignKey("opportunities.id", ondelete="SET NULL"), index=True)
    document_name: Mapped[str] = mapped_column(String(255))
    document_type: Mapped[str] = mapped_column(String(20))  # procurement | evidence
    storage_path: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str | None] = mapped_column(String(80))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    page_count: Mapped[int | None] = mapped_column(Integer)
    processing_status: Mapped[str] = mapped_column(String(20), default="uploaded")  # uploaded | processing | ready | failed
    processing_step: Mapped[str | None] = mapped_column(String(40))
    processing_error: Mapped[str | None] = mapped_column(Text)
    extraction_method: Mapped[str | None] = mapped_column(String(20))  # llm | rules
    processing_log: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)  # real step timings from the pipeline
    # Which reader produced the text, and what structure it found. Kept separate from extraction_method, which is
    # about how requirements were derived from that text.
    source_kind: Mapped[str | None] = mapped_column(String(20))  # pdf | docx | xlsx | image
    reader_engine: Mapped[str | None] = mapped_column(String(20))  # azure_di | local
    reader_model: Mapped[str | None] = mapped_column(String(60))  # prebuilt-layout | pymupdf | python-docx | openpyxl
    document_structure: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # tables, key fields, worksheets, OCR confidence
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    sme: Mapped[SME | None] = relationship(back_populates="documents")
    chunks: Mapped[list[Chunk]] = relationship(back_populates="document", cascade="all, delete-orphan")


class Chunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "chunk_index", name="uq_chunk_document_index"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    chunk_text: Mapped[str] = mapped_column(Text)
    page_number: Mapped[int | None] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(120))
    metadata_: Mapped[dict[str, Any] | None] = mapped_column("metadata", JSON)  # paragraph, source locator, embedding model
    embedding: Mapped[list[float] | None] = mapped_column(JSON)  # stored as JSON; pgvector column added on PostgreSQL

    document: Mapped[Document] = relationship(back_populates="chunks")


class Opportunity(Timestamped, Base):
    __tablename__ = "opportunities"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    industry: Mapped[str] = mapped_column(String(80), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    opportunity_type: Mapped[str] = mapped_column(String(40), default="supply_contract")
    location: Mapped[str] = mapped_column(String(40), index=True)
    buyer_type: Mapped[str | None] = mapped_column(String(80))
    required_capacity: Mapped[float | None] = mapped_column(Float)
    capacity_unit: Mapped[str | None] = mapped_column(String(60))
    required_by: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="open")
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL", use_alter=True, name="fk_opportunities_source_doc"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)

    requirements: Mapped[list[Requirement]] = relationship(back_populates="opportunity", cascade="all, delete-orphan")


class Requirement(Timestamped, Base):
    __tablename__ = "requirements"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    requirement_name: Mapped[str] = mapped_column(String(200))
    requirement_description: Mapped[str] = mapped_column(Text)
    requirement_category: Mapped[str] = mapped_column(String(40))
    level: Mapped[str] = mapped_column(String(12))  # mandatory | preferred | optional
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    source_page: Mapped[int | None] = mapped_column(Integer)
    supporting_text: Mapped[str | None] = mapped_column(Text)  # verbatim from the page, or empty when no verified quote
    confidence: Mapped[float | None] = mapped_column(Float)  # extraction confidence: a model's own number, or null
    confidence_source: Mapped[str | None] = mapped_column(String(40))  # model_reported | null (a rule match estimates nothing)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)  # measured confidence of the quoted words (reading service)
    ocr_confidence_basis: Mapped[str | None] = mapped_column(String(20))  # passage | page
    extraction_method: Mapped[str] = mapped_column(String(20))
    quote_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    check: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # machine rule used by the matching engine
    source_locator: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # page and polygon, or worksheet row/cells

    opportunity: Mapped[Opportunity] = relationship(back_populates="requirements")


class EvidenceRecord(Timestamped, Base):
    __tablename__ = "evidence_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"), index=True)
    requirement_id: Mapped[int | None] = mapped_column(ForeignKey("requirements.id", ondelete="SET NULL"))
    criterion_code: Mapped[str | None] = mapped_column(String(40), index=True)
    indicator_code: Mapped[str | None] = mapped_column(String(40))
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    chunk_id: Mapped[int | None] = mapped_column(ForeignKey("document_chunks.id", ondelete="SET NULL"))
    page_number: Mapped[int | None] = mapped_column(Integer)
    locator: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # where in the document (page, worksheet row/cells, paragraph)
    evidence_status: Mapped[str] = mapped_column(String(20))
    supporting_text: Mapped[str | None] = mapped_column(Text)
    verification_date: Mapped[date | None] = mapped_column(Date)
    verified_by: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(String(300))
    origin: Mapped[str] = mapped_column(String(30), default="owner_upload", server_default="owner_upload")
    # owner_upload | document_confirmed | retrieval_confirmed | demo_seed


class RequirementReview(Timestamped, Base):
    """A person's decision on a requirement that has no machine rule (or where the owner reviewed the source):
    the business supports it, or does not. The matching engine reads the latest decision per business."""
    __tablename__ = "requirement_reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"), index=True)
    requirement_id: Mapped[int] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"), index=True)
    decision: Mapped[str] = mapped_column(String(20))  # supports | does_not_support
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    evidence_record_id: Mapped[int | None] = mapped_column(ForeignKey("evidence_records.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(String(500))
    reviewed_by: Mapped[str | None] = mapped_column(String(120))


class Assessment(Base):
    __tablename__ = "assessments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"), index=True)
    rubric_version: Mapped[str] = mapped_column(String(20))
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    scores: Mapped[dict[str, Any]] = mapped_column(JSON)
    triggered_by: Mapped[str | None] = mapped_column(String(120))
    is_synthetic_snapshot: Mapped[bool] = mapped_column(Boolean, default=False)


class Match(Timestamped, Base):
    __tablename__ = "matching_results"
    __table_args__ = (UniqueConstraint("sme_id", "opportunity_id", name="uq_match_sme_opportunity"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    match_score: Mapped[float] = mapped_column(Float)
    mandatory_met: Mapped[int] = mapped_column(Integer)
    mandatory_total: Mapped[int] = mapped_column(Integer)
    assessment_status: Mapped[str] = mapped_column(String(40))
    result: Mapped[dict[str, Any]] = mapped_column(JSON)


class Consortium(Timestamped, Base):
    __tablename__ = "consortium_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    lead_sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"))
    objective: Mapped[str] = mapped_column(String(40))
    solver: Mapped[str] = mapped_column(String(20))  # ortools | enumeration
    feasibility_status: Mapped[str] = mapped_column(String(20))  # feasible | shortfall | infeasible
    solver_status: Mapped[str | None] = mapped_column(String(20))  # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN
    total_capacity: Mapped[float] = mapped_column(Float)
    required_capacity: Mapped[float] = mapped_column(Float)
    estimated_cost: Mapped[float] = mapped_column(Float)
    plan: Mapped[dict[str, Any]] = mapped_column(JSON)

    members: Mapped[list[ConsortiumMember]] = relationship(back_populates="consortium", cascade="all, delete-orphan")


class ConsortiumMember(Base):
    __tablename__ = "consortium_members"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    consortium_id: Mapped[int] = mapped_column(ForeignKey("consortium_results.id", ondelete="CASCADE"), index=True)
    sme_id: Mapped[int] = mapped_column(ForeignKey("smes.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20), default="partner", server_default="partner")  # lead | partner
    allocated_capacity: Mapped[float] = mapped_column(Float, default=0)
    unit_cost: Mapped[float | None] = mapped_column(Float)
    estimated_cost: Mapped[float] = mapped_column(Float, default=0)

    consortium: Mapped[Consortium] = relationship(back_populates="members")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sme_id: Mapped[int | None] = mapped_column(ForeignKey("smes.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(40))
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class Setting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)
