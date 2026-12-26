"""SQLAlchemy 2.0 ORM models for PayGuard MSME."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ── Status / type constants (string columns keep SQLite & PG portable) ──
class CaseStatus:
    DRAFT = "DRAFT"
    BLOCKED = "BLOCKED"          # pre-submission firewall blocked
    CLEARED = "CLEARED"          # firewall passed, ready to submit to buyer AP
    SUBMITTED = "SUBMITTED"      # submitted to corporate AP
    GRN_VERIFIED = "GRN_VERIFIED"
    AP_BOOKED = "AP_BOOKED"
    DISPUTE_FLAGGED = "DISPUTE_FLAGGED"
    OVERDUE = "OVERDUE"
    PAID = "PAID"


class DocType:
    PO = "PO"
    CHALLAN_GRN = "CHALLAN_GRN"
    EWAY_BILL = "EWAY_BILL"
    TAX_INVOICE = "TAX_INVOICE"
    EMAIL = "EMAIL"
    WHATSAPP = "WHATSAPP"
    OTHER = "OTHER"


class DraftStatus:
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    SENT = "SENT"
    REJECTED = "REJECTED"


class Milestone:
    POST_DELIVERY = "POST_DELIVERY"
    MID_CYCLE = "MID_CYCLE"
    PRE_DUE_DATE = "PRE_DUE_DATE"
    STATUTORY_THRESHOLD = "STATUTORY_THRESHOLD"
    DISPUTE_CLARIFICATION = "DISPUTE_CLARIFICATION"


class Channel:
    EMAIL = "EMAIL"
    WHATSAPP = "WHATSAPP"


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    udyam_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    udyam_registered_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    state_code: Mapped[str | None] = mapped_column(String(4), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    cases: Mapped[list["InvoiceCase"]] = relationship(back_populates="supplier")


class Buyer(Base):
    __tablename__ = "buyers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    state_code: Mapped[str | None] = mapped_column(String(4), nullable=True)
    state_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ap_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ap_whatsapp: Mapped[str | None] = mapped_column(String(40), nullable=True)
    credit_days: Mapped[int] = mapped_column(Integer, default=30)
    has_written_agreement: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    cases: Mapped[list["InvoiceCase"]] = relationship(back_populates="buyer")


class InvoiceCase(Base):
    __tablename__ = "invoice_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    buyer_id: Mapped[int] = mapped_column(ForeignKey("buyers.id"), index=True)

    invoice_number: Mapped[str | None] = mapped_column(String(80), index=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    po_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    po_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    taxable_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    total_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    credit_days: Mapped[int] = mapped_column(Integer, default=30)
    has_written_agreement: Mapped[bool] = mapped_column(Boolean, default=True)

    delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    acceptance_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expected_payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    grn_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    grn_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    sap_booking_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    eway_bill_number: Mapped[str | None] = mapped_column(String(60), nullable=True)

    status: Mapped[str] = mapped_column(String(30), default=CaseStatus.DRAFT, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_agent_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    supplier: Mapped["Supplier"] = relationship(back_populates="cases", lazy="selectin")
    buyer: Mapped["Buyer"] = relationship(back_populates="cases", lazy="selectin")
    documents: Mapped[list["Document"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", lazy="selectin"
    )
    match_reports: Mapped[list["MatchReport"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", lazy="selectin", order_by="MatchReport.id"
    )
    disputes: Mapped[list["Dispute"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", lazy="selectin", order_by="Dispute.id"
    )
    drafts: Mapped[list["FollowUpDraft"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", lazy="selectin", order_by="FollowUpDraft.id"
    )
    thread_messages: Mapped[list["ThreadMessage"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", lazy="selectin", order_by="ThreadMessage.id"
    )
    agent_runs: Mapped[list["AgentRun"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", lazy="selectin", order_by="AgentRun.id"
    )

    @property
    def latest_match_report(self) -> "MatchReport | None":
        return self.match_reports[-1] if self.match_reports else None


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("invoice_cases.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(30), default=DocType.OTHER)
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="upload")
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parsed_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    extraction_method: Mapped[str | None] = mapped_column(String(60), nullable=True)
    extraction_confidence: Mapped[float | None] = mapped_column(Numeric(5, 3), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped["InvoiceCase"] = relationship(back_populates="documents")


class MatchReport(Base):
    __tablename__ = "match_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("invoice_cases.id"), index=True)
    verdict: Mapped[str] = mapped_column(String(10))  # PASS | FAIL
    summary: Mapped[str] = mapped_column(Text, default="")
    checks: Mapped[list] = mapped_column(JSON, default=list)
    line_matches: Mapped[list] = mapped_column(JSON, default=list)
    blockers: Mapped[list] = mapped_column(JSON, default=list)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    computed: Mapped[dict] = mapped_column(JSON, default=dict)
    engine_version: Mapped[str] = mapped_column(String(30), default="1.0.0")
    documents_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped["InvoiceCase"] = relationship(back_populates="match_reports")


class Dispute(Base):
    __tablename__ = "disputes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("invoice_cases.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40), default="OTHER")
    source: Mapped[str] = mapped_column(String(20), default=Channel.EMAIL)
    thread_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reason_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_refs: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(30), default="OPEN")
    detected_by: Mapped[str] = mapped_column(String(60), default="DisputeAndAcceptanceAgent")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped["InvoiceCase"] = relationship(back_populates="disputes")


class ThreadMessage(Base):
    __tablename__ = "thread_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("invoice_cases.id"), index=True)
    thread_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    channel: Mapped[str] = mapped_column(String(20), default=Channel.EMAIL)
    direction: Mapped[str] = mapped_column(String(10), default="INBOUND")  # INBOUND | OUTBOUND
    sender: Mapped[str | None] = mapped_column(String(200), nullable=True)
    recipient: Mapped[str | None] = mapped_column(String(200), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(300), nullable=True)
    body: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    extracted: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped["InvoiceCase"] = relationship(back_populates="thread_messages")


class FollowUpDraft(Base):
    __tablename__ = "followup_drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    draft_id: Mapped[str] = mapped_column(String(60), unique=True, index=True)  # e.g. FU-2026-0001
    case_id: Mapped[int] = mapped_column(ForeignKey("invoice_cases.id"), index=True)
    channel: Mapped[str] = mapped_column(String(20), default=Channel.EMAIL)
    recipient: Mapped[str | None] = mapped_column(String(200), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(300), nullable=True)
    body: Mapped[str] = mapped_column(Text, default="")
    milestone: Mapped[str] = mapped_column(String(40), default=Milestone.POST_DELIVERY)
    status: Mapped[str] = mapped_column(String(30), default=DraftStatus.PENDING_APPROVAL, index=True)
    ai_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_refs: Mapped[list] = mapped_column(JSON, default=list)
    linked_dispute_kind: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model_used: Mapped[str | None] = mapped_column(String(80), nullable=True)
    edited_by_human: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    case: Mapped["InvoiceCase"] = relationship(back_populates="drafts")


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("invoice_cases.id"), nullable=True, index=True)
    agent_name: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="OK")
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped["InvoiceCase | None"] = relationship(back_populates="agent_runs")


class IntegrationSync(Base):
    __tablename__ = "integration_syncs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("invoice_cases.id"), nullable=True)
    provider: Mapped[str] = mapped_column(String(60))  # tally_prime | zoho_books
    external_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="SYNCED")
    response: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
