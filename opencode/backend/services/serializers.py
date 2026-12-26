"""Pure serialization helpers turning ORM rows into API-ready dicts (Indian ₹ / DD-MM-YYYY)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from agents.tools import (
    calculate_msme_timeline,
    calculate_statutory_interest,
    format_date_in,
    format_inr,
    generate_whatsapp_deeplink,
    state_name,
)
from models import (
    AgentRun,
    Dispute,
    Document,
    FollowUpDraft,
    InvoiceCase,
    MatchReport,
    ThreadMessage,
    utcnow,
)

# Statuses that can flip to dynamic OVERDUE when the MSMED §15 due date has passed
ACTIVE_UNPAID_STATUSES = {"CLEARED", "SUBMITTED", "GRN_VERIFIED", "AP_BOOKED", "BLOCKED", "DISPUTE_FLAGGED", "DRAFT"}


# ──────────────────────────────────────────────────────────────────────
# Primitive formatters
# ──────────────────────────────────────────────────────────────────────
def iso_dt(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat(timespec="seconds")


def iso_date(value: date | None) -> str | None:
    return value.isoformat() if value else None


def in_date(value: date | None) -> str | None:
    return format_date_in(value) if value else None


def _money(value: Any) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _money_in(value: Any) -> str:
    return format_inr(value or 0)


# ──────────────────────────────────────────────────────────────────────
# Entity serializers
# ──────────────────────────────────────────────────────────────────────
def supplier_dict(supplier: Any) -> dict[str, Any]:
    if supplier is None:
        return {}
    return {
        "id": supplier.id,
        "name": supplier.name,
        "gstin": supplier.gstin or "",
        "state_code": supplier.state_code or "",
        "state_name": state_name(supplier.state_code),
        "udyam_number": supplier.udyam_number or "",
        "udyam_registered_on": iso_date(supplier.udyam_registered_on),
        "udyam_registered_on_in": in_date(supplier.udyam_registered_on),
        "address": supplier.address or "",
        "email": supplier.contact_email or "",
        "phone": supplier.contact_phone or "",
    }


def buyer_dict(buyer: Any) -> dict[str, Any]:
    if buyer is None:
        return {}
    return {
        "id": buyer.id,
        "name": buyer.name,
        "gstin": buyer.gstin or "",
        "state_code": buyer.state_code or "",
        "state_name": buyer.state_name or state_name(buyer.state_code),
        "ap_email": buyer.ap_email or "",
        "ap_whatsapp": buyer.ap_whatsapp or "",
        "credit_days": buyer.credit_days,
        "has_written_agreement": bool(buyer.has_written_agreement),
    }


def doc_dict(doc: Document, *, include_raw: bool = False) -> dict[str, Any]:
    out = {
        "id": doc.id,
        "doc_type": doc.doc_type,
        "file_name": doc.file_name,
        "mime_type": doc.mime_type,
        "source": doc.source,
        "sha256": doc.sha256,
        "uploaded_at": iso_dt(doc.uploaded_at),
        "extraction_method": doc.extraction_method,
        "extraction_confidence": float(doc.extraction_confidence) if doc.extraction_confidence is not None else None,
        "parsed": doc.parsed_json,
    }
    if include_raw:
        out["raw_text"] = doc.raw_text
    return out


def parsed_docs_from_case(case: InvoiceCase) -> dict[str, Any]:
    """Rebuild the canonical {po, challan, eway_bill, invoice} map from stored Documents."""
    out: dict[str, Any] = {"po": None, "challan": None, "eway_bill": None, "invoice": None}
    key_by_type = {"PO": "po", "CHALLAN_GRN": "challan", "EWAY_BILL": "eway_bill", "TAX_INVOICE": "invoice"}
    for doc in sorted(case.documents, key=lambda d: d.id or 0):
        key = key_by_type.get((doc.doc_type or "").upper())
        if key and doc.parsed_json:
            out[key] = doc.parsed_json
    return out


def match_report_dict(m: MatchReport | None) -> dict[str, Any] | None:
    if m is None:
        return None
    checks = m.checks or []
    return {
        "id": m.id,
        "case_id": m.case_id,
        "verdict": m.verdict,
        "summary": m.summary,
        "checks": checks,
        "line_matches": m.line_matches or [],
        "blockers": m.blockers or [],
        "warnings": m.warnings or [],
        "counts": {
            "total": len(checks),
            "passed": sum(1 for c in checks if c.get("status") == "PASS"),
            "failed": len(m.blockers or []),
            "warnings": len(m.warnings or []),
        },
        "computed": m.computed or {},
        "engine_version": m.engine_version,
        "documents_fingerprint": m.documents_fingerprint,
        "created_at": iso_dt(m.created_at),
    }


def dispute_dict(d: Dispute) -> dict[str, Any]:
    return {
        "id": d.id,
        "case_id": d.case_id,
        "kind": d.kind,
        "source": d.source,
        "thread_id": d.thread_id,
        "message_id": d.message_id,
        "reason_text": d.reason_text,
        "evidence_refs": d.evidence_refs or [],
        "status": d.status,
        "detected_by": d.detected_by,
        "created_at": iso_dt(d.created_at),
    }


def thread_dict(t: ThreadMessage) -> dict[str, Any]:
    return {
        "id": t.id,
        "case_id": t.case_id,
        "thread_id": t.thread_id,
        "channel": t.channel,
        "direction": t.direction,
        "sender": t.sender,
        "recipient": t.recipient,
        "subject": t.subject,
        "body": t.body,
        "received_at": iso_dt(t.received_at),
        "extracted": t.extracted,
        "processed": bool(t.processed),
        "created_at": iso_dt(t.created_at),
    }


def draft_dict(d: FollowUpDraft, *, case: InvoiceCase | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": d.id,
        "draft_id": d.draft_id,
        "case_id": d.case_id,
        "channel": d.channel,
        "recipient": d.recipient,
        "subject": d.subject,
        "body": d.body,
        "milestone": d.milestone,
        "status": d.status,
        "ai_rationale": d.ai_rationale,
        "evidence_refs": d.evidence_refs or [],
        "linked_dispute_kind": d.linked_dispute_kind,
        "model_used": d.model_used,
        "edited_by_human": bool(d.edited_by_human),
        "created_at": iso_dt(d.created_at),
        "approved_at": iso_dt(d.approved_at),
        "sent_at": iso_dt(d.sent_at),
    }
    if case is not None:
        out.update({
            "case_no": case.case_no,
            "invoice_number": case.invoice_number,
            "supplier_name": case.supplier.name if case.supplier else "",
            "buyer_name": case.buyer.name if case.buyer else "",
            "buyer_ap_email": case.buyer.ap_email if case.buyer else "",
            "buyer_ap_whatsapp": case.buyer.ap_whatsapp if case.buyer else "",
            "invoice_value": _money(case.total_value),
            "invoice_value_in": _money_in(case.total_value),
            "case_status": case.status,
        })
    # Free WhatsApp click-to-chat link for any WhatsApp draft (also after approval, reflecting edits)
    wa_url: str | None = None
    if str(d.channel or "").upper() == "WHATSAPP":
        phone = d.recipient or (case.buyer.ap_whatsapp if case and case.buyer else "")
        try:
            wa_url = generate_whatsapp_deeplink(phone, d.body or "")
        except Exception:
            wa_url = None
    # Enrich with dispatch metadata (provider / SMTP message id / wa.me link / rejection reason)
    try:
        from mcp_servers import store as comms_store

        rec = comms_store.get_draft(d.draft_id) or {}
        dispatch = rec.get("dispatch")
        if isinstance(dispatch, dict) and dispatch:
            out["dispatch"] = dispatch
            if wa_url is None and dispatch.get("whatsapp_url"):
                wa_url = dispatch["whatsapp_url"]
            elif dispatch.get("whatsapp_url"):
                wa_url = dispatch["whatsapp_url"]
        if rec.get("approved_by"):
            out["approved_by"] = rec["approved_by"]
        if rec.get("rejection_reason"):
            out["rejection_reason"] = rec["rejection_reason"]
    except Exception:
        pass
    out["whatsapp_url"] = wa_url
    return out


def agent_run_dict(r: AgentRun) -> dict[str, Any]:
    return {
        "id": r.id,
        "case_id": r.case_id,
        "agent_name": r.agent_name,
        "action": r.action,
        "status": r.status,
        "model": r.model,
        "latency_ms": r.latency_ms,
        "summary": r.summary,
        "details": r.details,
        "created_at": iso_dt(r.created_at),
    }


# ──────────────────────────────────────────────────────────────────────
# Derived MSMED timeline & interest (deterministic, read-only)
# ──────────────────────────────────────────────────────────────────────
def acceptance_anchor(case: InvoiceCase) -> date | None:
    return case.acceptance_date or case.delivery_date or case.grn_date or case.invoice_date


def compute_timeline(case: InvoiceCase, today: date | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Compute (MSMED §15 timeline, §16 interest if overdue/paid-late) for a case as of `today`."""
    acc = acceptance_anchor(case)
    if acc is None:
        return None, None
    as_of = today or date.today()
    buyer = case.buyer
    has_written = bool(case.has_written_agreement) if case.has_written_agreement is not None else True
    credit = case.credit_days if case.credit_days not in (None, 0) else (buyer.credit_days if buyer else 30)
    paid_date = None
    if case.status == "PAID":
        paid_date = (case.updated_at.date() if case.updated_at else as_of)
    try:
        tl = calculate_msme_timeline(acc, credit, has_written, as_of=as_of, paid_date=paid_date)
    except ValueError:
        return None, None
    interest = None
    if tl.get("interest_eligible") and case.total_value:
        days = int(tl.get("days_late_interest") or 0)
        if days > 0:
            try:
                interest = calculate_statutory_interest(float(case.total_value), days, as_of=as_of)
            except ValueError:
                interest = None
    return tl, interest


def effective_status(case: InvoiceCase, timeline: dict[str, Any] | None) -> str:
    status = case.status or "DRAFT"
    if timeline and timeline.get("is_overdue") and status in ("CLEARED", "SUBMITTED", "GRN_VERIFIED", "AP_BOOKED"):
        return "OVERDUE"
    return status


def _open_dispute(case: InvoiceCase) -> Dispute | None:
    open_ones = [d for d in case.disputes if d.status == "OPEN"]
    return open_ones[-1] if open_ones else None


def _pending_drafts(case: InvoiceCase) -> list[FollowUpDraft]:
    return [d for d in case.drafts if d.status == "PENDING_APPROVAL"]


def _missing_grn(case: InvoiceCase) -> bool:
    m = case.latest_match_report
    if not m:
        return False
    codes = {b.get("code") for b in (m.blockers or [])}
    return bool(codes & {"GRN_PRESENT", "GRN_SIGNED_STAMPED"})


# ──────────────────────────────────────────────────────────────────────
# Case card (pipeline row) & full case detail
# ──────────────────────────────────────────────────────────────────────
def case_card(case: InvoiceCase, today: date | None = None) -> dict[str, Any]:
    tl, interest = compute_timeline(case, today)
    status = effective_status(case, tl)
    m = case.latest_match_report
    dispute = _open_dispute(case)
    pending = _pending_drafts(case)
    inv_date = case.invoice_date or (date.fromisoformat(m.computed["invoice_date"]) if m and m.computed.get("invoice_date") else None)
    return {
        "id": case.id,
        "case_no": case.case_no,
        "supplier_id": case.supplier_id,
        "buyer_id": case.buyer_id,
        "supplier_name": case.supplier.name if case.supplier else "",
        "buyer_name": case.buyer.name if case.buyer else "",
        "invoice_number": case.invoice_number or (m.computed.get("invoice_number") if m else "") or "",
        "invoice_date": iso_date(inv_date),
        "invoice_date_in": in_date(inv_date),
        "po_number": case.po_number or (m.computed.get("po_number") if m else "") or "",
        "po_date": iso_date(case.po_date),
        "po_date_in": in_date(case.po_date),
        "taxable_value": _money(case.taxable_value),
        "total_value": _money(case.total_value),
        "total_value_in": _money_in(case.total_value),
        "status": status,
        "stored_status": case.status,
        "match_verdict": m.verdict if m else None,
        "blocker_count": len(m.blockers or []) if m else 0,
        "warning_count": len(m.warnings or []) if m else 0,
        "top_blockers": [
            {"code": b.get("code"), "label": b.get("label"), "category": b.get("category")}
            for b in (m.blockers or [])[:4]
        ] if m else [],
        "grn_number": case.grn_number or "",
        "grn_date": iso_date(case.grn_date),
        "grn_date_in": in_date(case.grn_date),
        "grn_missing": _missing_grn(case),
        "eway_bill_number": case.eway_bill_number or "",
        "sap_booking_id": case.sap_booking_id or "",
        "dispute": (
            {"id": dispute.id, "kind": dispute.kind, "source": dispute.source, "reason_text": dispute.reason_text}
            if dispute else None
        ),
        "dispute_kind": dispute.kind if dispute else None,
        "acceptance_date": iso_date(acceptance_anchor(case)),
        "acceptance_date_in": in_date(acceptance_anchor(case)),
        "due_date": iso_date(case.due_date) if case.due_date else (tl.get("due_date") if tl else None),
        "due_date_in": in_date(case.due_date) if case.due_date else (tl.get("due_date_in") if tl else None),
        "expected_payment_date": iso_date(case.expected_payment_date),
        "expected_payment_date_in": in_date(case.expected_payment_date),
        "timeline": tl,
        "interest": interest,
        "recommended_milestone": tl.get("recommended_milestone") if tl else None,
        "risk_43bh": tl.get("section_43bh_risk") if tl else None,
        "urgency": tl.get("urgency") if tl else None,
        "pending_drafts": len(pending),
        "pending_approval_ids": [d.draft_id for d in pending],
        "created_at": iso_dt(case.created_at),
        "updated_at": iso_dt(case.updated_at),
        "last_agent_run_at": iso_dt(case.last_agent_run_at),
    }


def case_detail(case: InvoiceCase, today: date | None = None) -> dict[str, Any]:
    card = case_card(case, today)
    tl, interest = card["timeline"], card["interest"]
    parsed = parsed_docs_from_case(case)
    buyer = case.buyer
    latest = case.latest_match_report
    comp = latest.computed if latest and latest.computed else {}
    pos_code = comp.get("place_of_supply") or ""
    threads = sorted(case.thread_messages, key=lambda t: (t.received_at or t.created_at or utcnow(), t.id or 0))
    drafts = sorted(case.drafts, key=lambda d: d.id or 0, reverse=True)
    runs = sorted(case.agent_runs, key=lambda r: r.id or 0, reverse=True)[:30]
    disputes = sorted(case.disputes, key=lambda d: d.id or 0, reverse=True)
    open_dispute = _open_dispute(case)
    return {
        **card,
        "supplier": supplier_dict(case.supplier),
        "buyer": buyer_dict(buyer),
        "invoice": {
            "number": card["invoice_number"],
            "date": card["invoice_date"],
            "date_in": card["invoice_date_in"],
            "taxable_value": _money(case.taxable_value),
            "taxable_value_in": _money_in(case.taxable_value),
            "total_value": _money(case.total_value),
            "total_value_in": _money_in(case.total_value),
            "credit_days": case.credit_days,
            "has_written_agreement": bool(case.has_written_agreement),
            "eway_bill_number": case.eway_bill_number or "",
            "place_of_supply": pos_code,
            "place_of_supply_name": state_name(pos_code) if pos_code else "",
        },
        "identifiers": {
            "po_number": card["po_number"],
            "po_date": iso_date(case.po_date),
            "po_date_in": in_date(case.po_date),
            "grn_number": case.grn_number or "",
            "grn_date": iso_date(case.grn_date),
            "grn_date_in": in_date(case.grn_date),
            "sap_booking_id": case.sap_booking_id or "",
            "eway_bill_number": case.eway_bill_number or "",
            "delivery_date": iso_date(case.delivery_date),
            "delivery_date_in": in_date(case.delivery_date),
            "acceptance_date": iso_date(case.acceptance_date),
            "acceptance_date_in": in_date(case.acceptance_date),
            "expected_payment_date": iso_date(case.expected_payment_date),
            "expected_payment_date_in": in_date(case.expected_payment_date),
            "due_date": card["due_date"],
            "due_date_in": card["due_date_in"],
        },
        "documents": [doc_dict(d, include_raw=True) for d in sorted(case.documents, key=lambda d: d.id or 0)],
        "parsed": parsed,
        "match_report": match_report_dict(latest),
        "timeline": tl,
        "interest": interest,
        "disputes": [dispute_dict(d) for d in disputes],
        "open_dispute": dispute_dict(open_dispute) if open_dispute else None,
        "threads": [thread_dict(t) for t in threads],
        "drafts": [draft_dict(d, case=case) for d in drafts],
        "pending_approvals": [draft_dict(d, case=case) for d in drafts if d.status == "PENDING_APPROVAL"],
        "agent_runs": [agent_run_dict(r) for r in runs],
        "evidence_pack_url": f"/api/cases/{case.id}/evidence-pack",
        "evidence_pack_pdf_url": f"/api/cases/{case.id}/evidence-pack?format=pdf",
    }


__all__ = [
    "ACTIVE_UNPAID_STATUSES", "iso_dt", "iso_date", "in_date", "supplier_dict", "buyer_dict", "doc_dict",
    "parsed_docs_from_case", "match_report_dict", "dispute_dict", "thread_dict", "draft_dict", "agent_run_dict",
    "acceptance_anchor", "compute_timeline", "effective_status", "case_card", "case_detail",
]
