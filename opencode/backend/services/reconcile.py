"""
State → database reconciliation for PayGuard agent runs.

Every ADK agent (or deterministic fallback) produces JSON-ish values in session state:
`parsed_docs`, `match_report`, `reply_analysis`, `queued_draft`, ... These helpers persist those
artifacts idempotently and re-derive case status / MSMED timeline deterministically.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.tools import format_date_in, format_inr
from mcp_servers import store
from models import (
    AgentRun,
    Dispute,
    Document,
    DraftStatus,
    FollowUpDraft,
    IntegrationSync,
    InvoiceCase,
    MatchReport,
    ThreadMessage,
    utcnow,
)
from services.serializers import compute_timeline, parsed_docs_from_case

log = logging.getLogger("payguard.reconcile")

_KEY_TO_DOCTYPE = {"po": "PO", "challan": "CHALLAN_GRN", "eway_bill": "EWAY_BILL", "invoice": "TAX_INVOICE"}
_TWO = Decimal("0.01")
_ACTIVE_PROGRESS = {"GRN_VERIFIED", "AP_BOOKED", "SUBMITTED"}


# ──────────────────────────────────────────────────────────────────────
# Small converters
# ──────────────────────────────────────────────────────────────────────
def _parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


def _parse_iso(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _dec(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value)).quantize(_TWO)
    except (InvalidOperation, ValueError):
        return None


def _more_specific(a: str | None, b: str | None) -> str:
    if not a:
        return b or ""
    if not b:
        return a
    a, b = str(a), str(b)
    if a in b:
        return b
    if b in a:
        return a
    return b


def docs_fingerprint(case: InvoiceCase) -> str:
    parts = [
        f"{d.doc_type}:{d.sha256 or ''}"
        for d in sorted(case.documents, key=lambda x: x.id or 0)
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


# ──────────────────────────────────────────────────────────────────────
# Timeline refresh
# ──────────────────────────────────────────────────────────────────────
def refresh_timeline(case: InvoiceCase, today: date | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Recompute MSMED §15 timeline, persist due_date, and flip active cases to OVERDUE when late."""
    tl, interest = compute_timeline(case, today)
    if tl:
        case.due_date = _parse_iso(tl["due_date"])
        if tl.get("is_overdue") and case.status in ("CLEARED", "SUBMITTED", "GRN_VERIFIED", "AP_BOOKED"):
            case.status = "OVERDUE"
    return tl, interest


# ──────────────────────────────────────────────────────────────────────
# Ingestion artifacts
# ──────────────────────────────────────────────────────────────────────
def apply_parsed_documents(case: InvoiceCase, parsed_docs: dict[str, Any]) -> None:
    """Copy parsed JSON back onto the Document rows (method, confidence, canonical doc type)."""
    meta_docs = ((parsed_docs or {}).get("meta") or {}).get("documents") or []
    by_id = {d.id: d for d in case.documents}
    for entry in meta_docs:
        doc = by_id.get(entry.get("doc_id"))
        key = entry.get("key")
        if doc is None or not key or not isinstance(parsed_docs.get(key), dict):
            continue
        doc.parsed_json = parsed_docs.get(key)
        if entry.get("method"):
            doc.extraction_method = entry["method"]
        try:
            if entry.get("confidence") is not None:
                doc.extraction_confidence = Decimal(str(round(float(entry["confidence"]), 3)))
        except Exception:
            pass
        canon_type = _KEY_TO_DOCTYPE.get(key)
        if canon_type and (doc.doc_type or "").upper() in ("OTHER", "AUTO"):
            doc.doc_type = canon_type


def persist_match_result(
    session: AsyncSession,
    case: InvoiceCase,
    parsed_docs: dict[str, Any],
    report: dict[str, Any],
    *,
    today: date | None = None,
) -> MatchReport:
    """Persist a new MatchReport, update case facts from the parsed documents, and set status."""
    po = parsed_docs.get("po") or {}
    ch = parsed_docs.get("challan") or {}
    inv = parsed_docs.get("invoice") or {}
    ew = parsed_docs.get("eway_bill") or {}
    comp = report.get("computed") or {}

    inv_number = inv.get("invoice_number") or comp.get("invoice_number")
    if inv_number:
        case.invoice_number = inv_number
    inv_date = _parse_iso(inv.get("invoice_date") or comp.get("invoice_date"))
    if inv_date:
        case.invoice_date = inv_date
    po_number = po.get("po_number") or inv.get("po_number") or comp.get("po_number")
    if po_number:
        case.po_number = po_number
    po_date = _parse_iso(po.get("po_date"))
    if po_date:
        case.po_date = po_date

    taxable = _dec(comp.get("invoice_taxable") if comp.get("invoice_taxable") is not None else inv.get("taxable_value"))
    if taxable is not None:
        case.taxable_value = taxable
    total = _dec(comp.get("invoice_total") if comp.get("invoice_total") is not None else inv.get("total_value"))
    if total is not None:
        case.total_value = total

    credit = inv.get("credit_days") or po.get("credit_days") or 0
    try:
        if int(credit) > 0:
            case.credit_days = int(credit)
    except (TypeError, ValueError):
        pass
    if po:
        case.has_written_agreement = bool(po.get("has_written_agreement", True))

    ch_date = _parse_iso(ch.get("challan_date"))
    grn_date = _parse_iso(ch.get("grn_date"))
    if ch_date:
        case.delivery_date = ch_date
        # MSMED §15 clock starts from the day of delivery / acceptance (challan date)
        case.acceptance_date = ch_date
    elif grn_date and not case.acceptance_date:
        case.acceptance_date = grn_date
    if ch.get("grn_number"):
        case.grn_number = str(ch["grn_number"]).strip()
    if grn_date:
        case.grn_date = grn_date
    ew_no = comp.get("eway_number") or ew.get("eway_bill_number") or inv.get("eway_bill_number")
    if ew_no:
        case.eway_bill_number = str(ew_no).strip()

    mr = MatchReport(
        case_id=case.id,
        verdict=report.get("verdict") or "FAIL",
        summary=report.get("summary") or "",
        checks=report.get("checks") or [],
        line_matches=report.get("line_matches") or [],
        blockers=report.get("blockers") or [],
        warnings=report.get("warnings") or [],
        computed=report.get("computed") or {},
        engine_version=report.get("engine_version") or "",
        documents_fingerprint=docs_fingerprint(case),
        created_at=utcnow(),
    )
    case.match_reports.append(mr)

    # Status after (re)ingestion — a human-verified booked state is not regressed by a PASS
    has_open_dispute = any(d.status == "OPEN" for d in case.disputes)
    if case.status == "PAID":
        pass
    elif has_open_dispute:
        case.status = "DISPUTE_FLAGGED"
    elif mr.verdict == "PASS":
        if case.status not in _ACTIVE_PROGRESS:
            case.status = "CLEARED"
    else:
        case.status = "BLOCKED"
    case.last_agent_run_at = utcnow()

    refresh_timeline(case, today)
    session.add(mr)
    return mr


# ──────────────────────────────────────────────────────────────────────
# Buyer reply artifacts
# ──────────────────────────────────────────────────────────────────────
def sync_store_threads(session: AsyncSession, case: InvoiceCase) -> list[dict[str, Any]]:
    """Mirror inbound messages from the mock comms store into ThreadMessage rows; return store msgs."""
    msgs = store.fetch_threads(case.id, include_outbound=False)
    inbound_rows = [t for t in case.thread_messages if t.direction == "INBOUND"]
    # Primary identity is the store Message-ID; two different replies can share identical text.
    existing_mids = {str((t.extracted or {}).get("message_id") or "") for t in inbound_rows} - {""}
    legacy_keys = {
        (t.thread_id, (t.channel or "EMAIL").upper(), t.sender or "", t.body or "")
        for t in inbound_rows if not str((t.extracted or {}).get("message_id") or "")
    }
    for m in msgs:
        ch = str(m.get("channel") or "EMAIL").upper()
        mid = str(m.get("message_id") or "")
        key = (m.get("thread_id"), ch, m.get("sender") or "", m.get("body") or "")
        if (mid and mid in existing_mids) or (not mid and key in legacy_keys):
            continue
        tm = ThreadMessage(
            case_id=case.id,
            thread_id=m.get("thread_id"),
            channel=ch,
            direction="INBOUND",
            sender=m.get("sender"),
            recipient=m.get("recipient"),
            subject=m.get("subject"),
            body=m.get("body") or "",
            received_at=_parse_dt(m.get("received_at")) or utcnow(),
            extracted={"message_id": m.get("message_id")},
            processed=False,
        )
        case.thread_messages.append(tm)
        if mid:
            existing_mids.add(mid)
        else:
            legacy_keys.add(key)
    return msgs


def apply_reply_analysis(
    session: AsyncSession,
    case: InvoiceCase,
    state: dict[str, Any],
    store_messages: list[dict[str, Any]],
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """Persist facts, dispute finding and status transition produced by DisputeAndAcceptanceAgent."""
    analysis = state.get("reply_analysis") or {}
    facts = analysis.get("facts") or {}
    dispute = analysis.get("dispute") or {}
    per_msg = {p.get("message_id"): p for p in (facts.get("per_message") or [])}

    # 1. Stamp per-message extraction results
    for m in store_messages:
        ch = str(m.get("channel") or "EMAIL").upper()
        mid = str(m.get("message_id") or "")
        inbound = [
            t for t in case.thread_messages
            if t.direction == "INBOUND" and (t.channel or "EMAIL").upper() == ch
        ]
        # Prefer the stable Message-ID; fall back to channel+body only for legacy rows staged
        # without one, so two distinct replies with identical text never share a row.
        row = next(
            (t for t in inbound if mid and str((t.extracted or {}).get("message_id") or "") == mid),
            None,
        )
        if row is None:
            row = next(
                (
                    t for t in inbound
                    if not str((t.extracted or {}).get("message_id") or "")
                    and (t.body or "") == (m.get("body") or "")
                ),
                None,
            )
        if row is None:
            continue
        pm = per_msg.get(m.get("message_id")) or {}
        row.processed = True
        row.extracted = {
            "message_id": m.get("message_id"),
            "grn_number": pm.get("grn_number") or "",
            "grn_date": pm.get("grn_date") or "",
            "sap_booking_id": pm.get("sap_booking_id") or "",
            "expected_payment_date": pm.get("expected_payment_date") or "",
            "dispute_kind": pm.get("dispute_kind"),
            "dispute_signal": bool(pm.get("dispute_signal")),
            "signals": pm.get("signals") or [],
            "positives": pm.get("positives") or [],
            "extraction_method": facts.get("extraction_method") or "heuristic",
        }

    # 2. Apply extracted acceptance facts to the case
    if facts.get("grn_number"):
        case.grn_number = _more_specific(case.grn_number, facts["grn_number"]) or None
    grn_date = _parse_iso(facts.get("grn_date"))
    if grn_date:
        case.grn_date = grn_date
    if facts.get("sap_booking_id"):
        case.sap_booking_id = str(facts["sap_booking_id"]).strip()
    exp_date = _parse_iso(facts.get("expected_payment_date"))
    if exp_date:
        case.expected_payment_date = exp_date

    # 3. Dispute bookkeeping
    latest_msg = store_messages[-1] if store_messages else {}
    if dispute.get("dispute_detected"):
        kind = dispute.get("kind") or "OTHER"
        ev = dispute.get("evidence_snippets") or []
        primary = ev[0] if ev else {}
        existing = next((d for d in case.disputes if d.status == "OPEN" and d.kind == kind), None)
        reason_text = dispute.get("reason") or dispute.get("primary_quote") or ""
        evidence_refs = [
            f"{e.get('channel', 'EMAIL')} · {e.get('sender', '')} · \"{e.get('quote', '')}\""
            for e in ev[:5]
        ]
        if existing is None:
            existing = Dispute(
                case_id=case.id,
                kind=kind,
                source=primary.get("channel") or str(latest_msg.get("channel") or "EMAIL").upper(),
                thread_id=latest_msg.get("thread_id"),
                message_id=primary.get("message_id") or latest_msg.get("message_id"),
                reason_text=reason_text,
                evidence_refs=evidence_refs,
                status="OPEN",
                detected_by=dispute.get("detected_by") or "DisputeAndAcceptanceAgent",
                created_at=utcnow(),
            )
            case.disputes.append(existing)
        else:
            existing.reason_text = reason_text
            existing.evidence_refs = evidence_refs
            existing.source = primary.get("channel") or existing.source
            existing.message_id = primary.get("message_id") or existing.message_id
            existing.thread_id = latest_msg.get("thread_id") or existing.thread_id
        if case.status != "PAID":
            case.status = "DISPUTE_FLAGGED"
    elif case.status != "PAID":
        m = case.latest_match_report
        verdict = m.verdict if m else None
        if verdict == "PASS":
            if facts.get("sap_booking_id"):
                case.status = "AP_BOOKED"
            elif facts.get("grn_number") or case.grn_number:
                if case.status not in ("AP_BOOKED",):
                    case.status = "GRN_VERIFIED"
        elif verdict == "FAIL":
            if case.status not in _ACTIVE_PROGRESS:
                case.status = "BLOCKED"

    refresh_timeline(case, today)

    # 4. Mirror any new drafts queued by the agent (store is the source of truth for drafts)
    new_drafts = sync_drafts_from_store(session, case)
    queued_id = (state.get("queued_draft") or {}).get("draft_id")
    draft_row = next((d for d in case.drafts if d.draft_id == queued_id), None)
    return {
        "dispute": existing_dispute(case, dispute),
        "draft": draft_row,
        "new_drafts": new_drafts,
    }


def existing_dispute(case: InvoiceCase, dispute: dict[str, Any]) -> Dispute | None:
    if not dispute.get("dispute_detected"):
        return None
    kind = dispute.get("kind") or "OTHER"
    return next((d for d in reversed(case.disputes) if d.status == "OPEN" and d.kind == kind), None)


# ──────────────────────────────────────────────────────────────────────
# Drafts (store → DB)
# ──────────────────────────────────────────────────────────────────────
def sync_drafts_from_store(session: AsyncSession, case: InvoiceCase) -> list[FollowUpDraft]:
    """Create DB FollowUpDraft rows for drafts queued in the comms store; returns newly created rows."""
    rows = {d.draft_id: d for d in case.drafts}
    created: list[FollowUpDraft] = []
    for sd in store.list_drafts(case.id):
        did = sd.get("draft_id")
        if not did:
            continue
        if did in rows:
            row = rows[did]
            # keep terminal status/dates in sync if changed outside the API (e.g. direct MCP use)
            if sd.get("status") and row.status != sd["status"]:
                row.status = sd["status"]
                row.approved_at = _parse_dt(sd.get("approved_at")) or row.approved_at
                row.sent_at = _parse_dt(sd.get("sent_at")) or row.sent_at
                row.edited_by_human = bool(sd.get("edited_by_human", row.edited_by_human))
            continue
        row = FollowUpDraft(
            draft_id=did,
            case_id=case.id,
            channel=sd.get("channel") or "EMAIL",
            recipient=sd.get("recipient"),
            subject=sd.get("subject"),
            body=sd.get("body") or "",
            milestone=sd.get("milestone") or "POST_DELIVERY",
            status=sd.get("status") or DraftStatus.PENDING_APPROVAL,
            ai_rationale=sd.get("ai_rationale"),
            evidence_refs=sd.get("evidence_refs") or [],
            linked_dispute_kind=sd.get("linked_dispute_kind"),
            model_used=sd.get("model_used"),
            edited_by_human=bool(sd.get("edited_by_human")),
            created_at=_parse_dt(sd.get("created_at")) or utcnow(),
            approved_at=_parse_dt(sd.get("approved_at")),
            sent_at=_parse_dt(sd.get("sent_at")),
        )
        case.drafts.append(row)
        rows[did] = row
        created.append(row)
    return created


# ──────────────────────────────────────────────────────────────────────
# Accounting syncs (store → DB)
# ──────────────────────────────────────────────────────────────────────
async def sync_accounting_rows(session: AsyncSession, case: InvoiceCase, provider: str | None = None) -> list[IntegrationSync]:
    stmt = select(IntegrationSync).where(IntegrationSync.case_id == case.id)
    existing = list((await session.execute(stmt)).scalars().all())
    seen = {(r.provider, r.external_id) for r in existing}
    created: list[IntegrationSync] = []
    for rec in store.list_synced_invoices(provider):
        if str(rec.get("case_id")) != str(case.id):
            continue
        key = (rec.get("provider"), rec.get("voucher_no"))
        if key in seen:
            continue
        row = IntegrationSync(
            case_id=case.id,
            provider=rec.get("provider") or "tally_prime",
            external_id=rec.get("voucher_no"),
            status=rec.get("status") or "SYNCED",
            response=rec,
            synced_at=_parse_dt(rec.get("synced_at")) or utcnow(),
        )
        session.add(row)
        seen.add(key)
        created.append(row)
    return created


# ──────────────────────────────────────────────────────────────────────
# Agent run log
# ──────────────────────────────────────────────────────────────────────
def record_run(
    session: AsyncSession,
    case_id: int | None,
    *,
    agent_name: str,
    action: str,
    status: str = "OK",
    model: str | None = None,
    latency_ms: int | None = None,
    summary: str = "",
    details: dict[str, Any] | None = None,
) -> AgentRun:
    run = AgentRun(
        case_id=case_id,
        agent_name=agent_name,
        action=action,
        status=status,
        model=model,
        latency_ms=latency_ms,
        summary=summary,
        details=details or {},
        created_at=utcnow(),
    )
    session.add(run)
    return run
