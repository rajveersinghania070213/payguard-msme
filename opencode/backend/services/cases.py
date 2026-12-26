"""Case seeding (golden fixtures), uploads and fixture-thread management."""
from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.parsing import canonical_doc_type, detect_document_type
from config import settings
from fixtures.loader import FIXTURE_IDS, load_fixture
from mcp_servers import store
from models import (
    AgentRun,
    Buyer,
    Dispute,
    Document,
    FollowUpDraft,
    IntegrationSync,
    InvoiceCase,
    MatchReport,
    Supplier,
    ThreadMessage,
    utcnow,
)
from services.errors import BadRequestError
from workspaces import active_uploads_dir, clear_directory_files

log = logging.getLogger("payguard.cases")

# canonical parser type → stored Document.doc_type
_STORED_BY_CANON = {
    "PO": "PO",
    "CHALLAN": "CHALLAN_GRN",
    "EWAY_BILL": "EWAY_BILL",
    "TAX_INVOICE": "TAX_INVOICE",
}
_TEXT_SUFFIXES = {".txt", ".md", ".json", ".csv", ".eml", ".html", ".xml"}
_TEXT_MIMES = {"application/json", "application/xml", "application/csv"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


def _decode_text(content: bytes, mime_type: str | None, suffix: str) -> str | None:
    textual = (
        (mime_type or "").lower().startswith("text/")
        or (mime_type or "").lower() in _TEXT_MIMES
        or suffix.lower() in _TEXT_SUFFIXES
    )
    if not textual:
        return None
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("utf-8", errors="replace")


# ──────────────────────────────────────────────────────────────────────
# Suppliers / buyers
# ──────────────────────────────────────────────────────────────────────
async def _get_or_create_supplier(session: AsyncSession, data: dict[str, Any]) -> Supplier:
    gstin = (data.get("gstin") or "").strip().upper()
    sup: Supplier | None = None
    if gstin:
        sup = (await session.execute(select(Supplier).where(Supplier.gstin == gstin))).scalars().first()
    if sup is None and data.get("name"):
        sup = (
            await session.execute(select(Supplier).where(Supplier.name == data["name"]))
        ).scalars().first()
    if sup is None:
        sup = Supplier(name=data.get("name") or "MSME Supplier")
        session.add(sup)
    sup.name = data.get("name") or sup.name
    sup.gstin = gstin or sup.gstin
    sup.state_code = str(data.get("state_code") or (gstin[:2] if gstin else "") or sup.state_code or "") or None
    sup.udyam_number = data.get("udyam_number") or sup.udyam_number
    sup.udyam_registered_on = _parse_date(data.get("udyam_registered_on")) or sup.udyam_registered_on
    sup.address = data.get("address") or sup.address
    sup.contact_email = data.get("contact_email") or data.get("email") or sup.contact_email
    sup.contact_phone = data.get("contact_phone") or data.get("phone") or sup.contact_phone
    await session.flush()
    return sup


async def _get_or_create_buyer(session: AsyncSession, data: dict[str, Any]) -> Buyer:
    gstin = (data.get("gstin") or "").strip().upper()
    buy: Buyer | None = None
    if gstin:
        buy = (await session.execute(select(Buyer).where(Buyer.gstin == gstin))).scalars().first()
    if buy is None and data.get("name"):
        buy = (await session.execute(select(Buyer).where(Buyer.name == data["name"]))).scalars().first()
    if buy is None:
        buy = Buyer(name=data.get("name") or "Corporate Buyer")
        session.add(buy)
    buy.name = data.get("name") or buy.name
    buy.gstin = gstin or buy.gstin
    buy.state_code = str(data.get("state_code") or (gstin[:2] if gstin else "") or buy.state_code or "") or None
    buy.state_name = data.get("state_name") or buy.state_name
    buy.ap_email = data.get("ap_email") or buy.ap_email
    buy.ap_whatsapp = data.get("ap_whatsapp") or buy.ap_whatsapp
    if data.get("credit_days") is not None:
        try:
            buy.credit_days = int(data["credit_days"])
        except (TypeError, ValueError):
            pass
    if data.get("has_written_agreement") is not None:
        buy.has_written_agreement = bool(data["has_written_agreement"])
    await session.flush()
    return buy


def _parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


# ──────────────────────────────────────────────────────────────────────
# Fixtures → DB rows (seeding)
# ──────────────────────────────────────────────────────────────────────
async def _delete_all(session: AsyncSession) -> None:
    for model in (
        AgentRun, IntegrationSync, FollowUpDraft, Dispute, ThreadMessage,
        MatchReport, Document, InvoiceCase, Buyer, Supplier,
    ):
        await session.execute(delete(model).execution_options(synchronize_session=False))
    session.expire_all()
    await session.flush()


async def seed_fixture(
    session: AsyncSession,
    fixture_id: str,
    *,
    today: date | None = None,
    ingest: bool = True,
    live_ingest: bool | None = None,
) -> InvoiceCase:
    """Create (or replace) the DB case + documents + mock threads for one golden fixture."""
    if fixture_id not in FIXTURE_IDS:
        raise BadRequestError(f"Unknown fixture_id '{fixture_id}'. Valid: {', '.join(FIXTURE_IDS)}")
    f = load_fixture(fixture_id, today=today)
    case_decl = f["case"]
    case_no = case_decl["case_no"]

    # Replace an existing case with the same case number (idempotent seeding)
    old = (
        await session.execute(select(InvoiceCase).where(InvoiceCase.case_no == case_no))
    ).scalars().first()
    if old is not None:
        old_id = old.id
        store.delete_case_artifacts(old_id)
        await session.execute(
            delete(IntegrationSync).where(IntegrationSync.case_id == old_id).execution_options(synchronize_session=False)
        )
        await session.delete(old)
        await session.flush()

    supplier = await _get_or_create_supplier(session, f["supplier"])
    buyer = await _get_or_create_buyer(session, f["buyer"])

    docs: list[Document] = []
    for idx, doc in enumerate(f["documents"]):
        text = doc.get("text") or ""
        raw = text.encode("utf-8")
        docs.append(Document(
            doc_type=doc.get("doc_type") or "OTHER",
            file_name=doc.get("file_name"),
            mime_type=doc.get("mime_type") or "text/plain",
            source="fixture",
            raw_text=text,
            file_path=doc.get("path"),
            sha256=sha256_bytes(raw),
            uploaded_at=utcnow(),
        ))

    case = InvoiceCase(
        case_no=case_no,
        supplier=supplier,
        buyer=buyer,
        invoice_number=case_decl.get("invoice_number"),
        po_number=case_decl.get("po_number"),
        credit_days=int(case_decl.get("credit_days") or buyer.credit_days or 30),
        has_written_agreement=bool(case_decl.get("has_written_agreement", True)),
        total_value=Decimal(str(case_decl.get("total_value") or 0)),
        taxable_value=Decimal(str(case_decl.get("taxable_value") or 0)),
        eway_bill_number=case_decl.get("eway_bill_number"),
        status="DRAFT",
        notes=f"{f['title']} — {f['story']}",
        created_at=utcnow(),
        updated_at=utcnow(),
        # Initialise collections up-front so later appends never trigger async lazy-loads
        documents=docs,
        match_reports=[],
        disputes=[],
        drafts=[],
        thread_messages=[],
        agent_runs=[],
    )
    session.add(case)
    await session.flush()

    # Mirror fixture threads into the shared mock comms store (source of truth for email/WhatsApp)
    store.delete_case_artifacts(case.id)
    for msg in f.get("threads") or []:
        store.add_thread_message(str(case.id), {
            "message_id": msg.get("message_id"),
            "thread_id": msg.get("thread_id") or f"thr-{case.id}",
            "channel": msg.get("channel") or "EMAIL",
            "direction": msg.get("direction") or "INBOUND",
            "sender": msg.get("sender") or "",
            "sender_name": msg.get("sender_name") or "",
            "recipient": msg.get("recipient") or "",
            "subject": msg.get("subject") or "",
            "body": msg.get("body") or "",
            "received_at": msg.get("received_at"),
        })
    await session.flush()

    if ingest:
        from services.ingestion import ingest_case  # lazy: avoids import cycle

        await ingest_case(session, case, today=today, live_override=live_ingest, source="seed")
    return case


async def seed_all(
    session: AsyncSession,
    *,
    reset: bool = False,
    ingest: bool = True,
    live_ingest: bool | None = None,
    fixture_ids: list[str] | None = None,
    today: date | None = None,
) -> list[InvoiceCase]:
    """Seed all (or selected) fixtures. With reset=True wipes tables and mock integration stores first."""
    if reset:
        await _delete_all(session)
        store.reset_comms()
        store.reset_accounting()
        # Uploaded files belong to the deleted Document rows — keep the workspace tidy.
        clear_directory_files(active_uploads_dir())
    ids = list(fixture_ids) if fixture_ids else list(FIXTURE_IDS)
    for fid in ids:
        await seed_fixture(session, fid, today=today, ingest=ingest, live_ingest=live_ingest)
    await session.flush()
    return list((await session.execute(select(InvoiceCase).order_by(InvoiceCase.id))).scalars().all())


# ──────────────────────────────────────────────────────────────────────
# Uploads
# ──────────────────────────────────────────────────────────────────────
async def add_uploaded_documents(
    session: AsyncSession,
    case: InvoiceCase,
    uploads: list[dict[str, Any]],
) -> list[Document]:
    """
    Persist uploaded files on disk + as Document rows.

    Each upload dict: {file_name, content(bytes), mime_type, doc_type?}. When a resolved doc type
    matches an existing document type on the case, the superseded document is replaced.
    """
    if not uploads:
        raise BadRequestError("No files were provided")
    created: list[Document] = []
    replaced_types: set[str] = set()
    for up in uploads:
        name = str(up.get("file_name") or "document.txt")
        content: bytes = up.get("content") or b""
        if not content:
            raise BadRequestError(f"Uploaded file '{name}' is empty")
        mime = up.get("mime_type") or "application/octet-stream"
        suffix = Path(name).suffix.lower() or ".txt"
        text = _decode_text(content, mime, suffix)

        declared = up.get("doc_type")
        canon = canonical_doc_type(declared) if declared else "AUTO"
        if canon == "AUTO":
            canon = detect_document_type(text or "", name)
        stored_type = _STORED_BY_CANON.get(canon, "OTHER")

        safe_stem = "".join(ch for ch in Path(name).stem if ch.isalnum() or ch in "-_")[:40] or "doc"
        dest = active_uploads_dir() / f"case{case.id}_{uuid.uuid4().hex[:8]}_{safe_stem}{suffix}"
        dest.write_bytes(content)

        doc = Document(
            case_id=case.id,
            doc_type=stored_type,
            file_name=name,
            mime_type=mime,
            source="upload",
            raw_text=text,
            file_path=str(dest),
            sha256=sha256_bytes(content),
            uploaded_at=utcnow(),
        )
        case.documents.append(doc)
        created.append(doc)
        if stored_type != "OTHER":
            replaced_types.add(stored_type)

    if replaced_types:
        for old in list(case.documents):
            if old in created:
                continue
            if (old.doc_type or "").upper() in replaced_types:
                case.documents.remove(old)
                await session.delete(old)
    await session.flush()
    return created


async def create_blank_case(
    session: AsyncSession,
    *,
    supplier: dict[str, Any],
    buyer: dict[str, Any],
    case_no: str | None = None,
    invoice_number: str | None = None,
    po_number: str | None = None,
    credit_days: int | None = None,
    has_written_agreement: bool = True,
) -> InvoiceCase:
    """Create an empty DRAFT case for document upload (optional convenience for API clients)."""
    if not supplier.get("name"):
        raise BadRequestError("supplier.name is required")
    if not buyer.get("name"):
        raise BadRequestError("buyer.name is required")
    sup = await _get_or_create_supplier(session, supplier)
    buy = await _get_or_create_buyer(session, buyer)
    if not case_no:
        count = len((await session.execute(select(InvoiceCase.id))).scalars().all())
        case_no = f"PG-{date.today().year}-{count + 1:03d}"
        while (await session.execute(select(InvoiceCase.id).where(InvoiceCase.case_no == case_no))).scalars().first():
            count += 1
            case_no = f"PG-{date.today().year}-{count + 1:03d}"
    case = InvoiceCase(
        case_no=case_no,
        supplier=sup,
        buyer=buy,
        invoice_number=invoice_number,
        po_number=po_number,
        credit_days=int(credit_days or buy.credit_days or 30),
        has_written_agreement=bool(has_written_agreement),
        status="DRAFT",
        created_at=utcnow(),
        updated_at=utcnow(),
        documents=[],
        match_reports=[],
        disputes=[],
        drafts=[],
        thread_messages=[],
        agent_runs=[],
    )
    session.add(case)
    await session.flush()
    return case


__all__ = [
    "FIXTURE_IDS", "sha256_bytes", "seed_fixture", "seed_all", "add_uploaded_documents",
    "create_blank_case",
]
