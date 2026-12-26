"""Buyer reply analysis service: DisputeAndAcceptanceAgent + deterministic fallback & reconciliation."""
from __future__ import annotations

import copy
import logging
import uuid
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from agents.dispute_agent import build_dispute_agent, deterministic_dispute_fallback
from agents.runtime import run_agent
from config import settings
from models import InvoiceCase
from mcp_servers import store
from schemas import AnalyzeReplyRequest
from services.context import context_from_case
from services.errors import BadRequestError
from services.reconcile import apply_reply_analysis, record_run, sync_store_threads

log = logging.getLogger("payguard.services.replies")


def _match_report_brief(case: InvoiceCase) -> dict[str, Any] | None:
    m = case.latest_match_report
    if not m:
        return None
    return {"verdict": m.verdict, "blockers": m.blockers or [], "checks": m.checks or []}


def analysis_brief(analysis: dict[str, Any]) -> dict[str, Any]:
    """Supplier-UI friendly summary of a triage result (drops nothing important)."""
    facts = analysis.get("facts") or {}
    dispute = analysis.get("dispute") or {}
    return {
        "message_count": analysis.get("message_count", 0),
        "facts": {
            k: facts.get(k)
            for k in (
                "grn_number", "grn_date", "sap_booking_id", "expected_payment_date",
                "payment_scheduled", "invoice_verified", "grn_posted", "positives",
                "extraction_method", "llm_filled_fields",
            )
        },
        "per_message": facts.get("per_message") or [],
        "dispute_detected": bool(dispute.get("dispute_detected")),
        "dispute_kind": dispute.get("kind"),
        "kinds_found": dispute.get("kinds_found") or [],
        "severity": dispute.get("severity"),
        "confidence": dispute.get("confidence"),
        "reason": dispute.get("reason") or "",
        "summary": dispute.get("summary") or "",
        "primary_quote": dispute.get("primary_quote") or "",
        "evidence_snippets": dispute.get("evidence_snippets") or [],
        "requires_draft": bool(dispute.get("requires_draft")),
        "suggested_channel": dispute.get("suggested_channel"),
        "positive_notes": dispute.get("positive_notes") or [],
        "detected_by": dispute.get("detected_by"),
    }


async def analyze_reply(
    session: AsyncSession,
    case: InvoiceCase,
    req: AnalyzeReplyRequest,
    *,
    today: date | None = None,
    live_override: bool | None = None,
) -> dict[str, Any]:
    """
    Ingest an optional new buyer message, triage the buyer thread and reconcile the outcome.

    • Adds the inbound message to the mock comms store (Gmail/WhatsApp bridge) + DB thread.
    • Runs DisputeAndAcceptanceAgent (live) or the deterministic triage fallback (offline).
    • Persists extracted facts (GRN, SAP booking, expected payment date), detects silent disputes,
      queues an evidence-backed clarification draft as PENDING_APPROVAL when appropriate, and
      advances the case status (AP_BOOKED / GRN_VERIFIED / DISPUTE_FLAGGED / BLOCKED).
    """
    channel = (req.channel or "EMAIL").upper()
    if channel not in ("EMAIL", "WHATSAPP"):
        raise BadRequestError("channel must be EMAIL or WHATSAPP")

    added: dict[str, Any] | None = None
    text = (req.message or "").strip()
    if text:
        supplier = case.supplier
        buyer = case.buyer
        sender = req.sender or ((buyer.ap_email if channel == "EMAIL" else buyer.ap_whatsapp) if buyer else "") or ""
        recipient = (
            (supplier.contact_email if channel == "EMAIL" else supplier.contact_phone) if supplier else ""
        ) or ""
        default_subject = (
            "WhatsApp message"
            if channel == "WHATSAPP"
            else f"RE: Invoice {case.invoice_number or case.case_no}"
        )
        added = store.add_thread_message(str(case.id), {
            "message_id": f"msg-{uuid.uuid4().hex[:10]}",
            "thread_id": f"thr-{case.id}",
            "channel": channel,
            "direction": "INBOUND",
            "sender": sender,
            "sender_name": req.sender or "",
            "recipient": recipient,
            "subject": (req.subject or default_subject).strip(),
            "body": text,
            "received_at": req.received_at or store.now_iso(),
        })

    msgs = sync_store_threads(session, case)
    if not msgs:
        raise BadRequestError(
            "No buyer reply is available to analyse — provide a message in the request body first"
        )

    ctx = context_from_case(case)
    live = settings.live_ai_enabled and live_override is not False
    from agents.model_factory import model_label as _model_label

    model_label = _model_label("reasoning", live=live)
    seed: dict[str, Any] = {
        "case_id": str(case.id),
        "case_context": ctx,
        "raw_replies": msgs,
        "match_report": _match_report_brief(case),
        "draft_requested": bool(req.draft_clarification),
        "draft_ids_before": [d.get("draft_id") for d in store.list_drafts(case.id) if d.get("draft_id")],
        "model_label": model_label,
    }

    state: dict[str, Any] | None = None
    res: dict[str, Any] = {}
    mode = "deterministic"
    error_note: str | None = None
    if live:
        try:
            res = await run_agent(
                build_dispute_agent(),
                "Triage the buyer replies for this invoice case and report the acceptance facts or dispute.",
                state=seed,
                app_name="payguard-dispute",
            )
            state = res.get("state") or {}
            mode = "live"
        except Exception as exc:  # transient failures already retried inside run_agent
            log.warning("DisputeAndAcceptanceAgent live run failed (%s); using deterministic fallback", exc)
            error_note = f"{type(exc).__name__}: {str(exc)[:240]}"
            state = None
    if state is None:
        mode = "deterministic"
        state = copy.deepcopy(seed)
        res = {"final_text": "", "tool_calls": [], "latency_ms": 0}

    # Guarantee triage + approval-gated clarification draft exist (idempotent)
    deterministic_dispute_fallback(state)

    outcome = apply_reply_analysis(session, case, state, msgs, today=today)
    await session.flush()

    analysis = state.get("reply_analysis") or {}
    brief = analysis_brief(analysis)
    draft_row = outcome.get("draft")
    latency_ms = int(res.get("latency_ms") or 0)
    tool_names = [c.get("name") for c in (res.get("tool_calls") or [])]
    final_text = (res.get("final_text") or "")[:900]

    if brief["dispute_detected"]:
        run_summary = (
            f"{brief['dispute_kind']} dispute detected ({brief['severity']}) — {brief['reason']}. "
            + (f"Clarification draft {draft_row.draft_id} queued as PENDING_APPROVAL." if draft_row else "No draft queued.")
        )
    else:
        run_summary = brief["summary"] or "No dispute detected."

    record_run(
        session,
        case.id,
        agent_name="DisputeAndAcceptanceAgent",
        action="analyze_reply",
        status="OK",
        model=model_label,
        latency_ms=latency_ms,
        summary=run_summary,
        details={
            "mode": mode,
            "message_count": len(msgs),
            "dispute_detected": brief["dispute_detected"],
            "dispute_kind": brief["dispute_kind"],
            "severity": brief["severity"],
            "confidence": brief["confidence"],
            "facts": {k: brief["facts"].get(k) for k in ("grn_number", "grn_date", "sap_booking_id", "expected_payment_date")},
            "draft_id": draft_row.draft_id if draft_row else None,
            "draft_requested": bool(req.draft_clarification),
            "new_message_id": added.get("message_id") if added else None,
            "tool_calls": tool_names,
            "final_text": final_text,
            "error": error_note,
        },
    )
    await session.flush()

    return {
        "analysis": brief,
        "draft": draft_row,
        "new_drafts": outcome.get("new_drafts") or [],
        "mode": mode,
        "model": model_label,
        "latency_ms": latency_ms,
        "tool_calls": tool_names,
        "final_text": final_text,
        "error": error_note,
        "message": added,
        "status": case.status,
    }


__all__ = ["analyze_reply", "analysis_brief"]
