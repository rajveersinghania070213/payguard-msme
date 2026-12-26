"""
DisputeAndAcceptanceAgent — LLM triage agent for inbound buyer replies (email / WhatsApp).

Responsibilities
----------------
1. Read the buyer's replies from the mock corporate AP mailbox / WhatsApp store (MCP `fetch_buyer_replies`).
2. Call `triage_buyer_replies` — deterministic extraction of GRN, SAP booking, expected payment date and
   silent-dispute detection (quality hold, short supply, rate/GST mismatch, missing GRN).
3. When a dispute is found and drafting is requested, queue an evidence-backed clarification draft for the
   supplier's approval (`queue_dispute_clarification` → always PENDING_APPROVAL, never sent by the agent).
4. Summarise the finding for the supplier in plain language.

The LLM never computes amounts, due dates or interest and never sends a message.
"""
from __future__ import annotations

import logging
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.tools import ToolContext

from agents.draft_templates import compose_dispute_clarification, evidence_refs_from_context
from agents.mcp_wiring import comms_toolset
from agents.reply_analysis import triage_messages
from agents.runtime import adk_model
from mcp_servers import store

log = logging.getLogger("payguard.dispute_agent")

_MAX_SNIPPETS = 3


# ──────────────────────────────────────────────────────────────────────
# Deterministic state helpers
# ──────────────────────────────────────────────────────────────────────
def _triage_state(state: Any, messages: list[dict[str, Any]] | None = None, *, allow_llm: bool = True) -> dict[str, Any]:
    msgs = list(messages if messages is not None else (state.get("raw_replies") or []))
    if not msgs:
        case_id = str(state.get("case_id") or "")
        if case_id:
            msgs = store.fetch_threads(case_id, include_outbound=False)
    analysis = triage_messages(msgs, match_report=state.get("match_report"), allow_llm=allow_llm)
    state["raw_replies"] = msgs
    state["reply_analysis"] = analysis
    return analysis


def _new_draft_since_snapshot(state: Any) -> dict[str, Any] | None:
    """Detect a draft already queued in this run (e.g. the model called the MCP queue tool)."""
    case_id = str(state.get("case_id") or "")
    if not case_id:
        return None
    before = set(state.get("draft_ids_before") or [])
    for draft in store.list_drafts(case_id):
        if draft.get("draft_id") not in before:
            return draft
    return None


def _queue_clarification(state: Any, channel: str = "") -> dict[str, Any]:
    analysis = state.get("reply_analysis")
    if not analysis:
        analysis = _triage_state(state)
    dispute = analysis.get("dispute") or {}

    if state.get("draft_requested") is False:
        return {"queued": False, "reason": "Clarification drafting was not requested for this analysis."}
    if not dispute.get("dispute_detected"):
        return {"queued": False, "reason": "No dispute detected — no clarification draft is required."}

    # Idempotent within the run: a draft was already produced (deterministic tool or MCP queue tool)
    if state.get("queued_draft"):
        rec = state["queued_draft"]
        return {
            "queued": True, "reused": True, "draft_id": rec.get("draft_id"), "status": rec.get("status"),
            "channel": rec.get("channel"), "recipient": rec.get("recipient"), "milestone": rec.get("milestone"),
            "linked_dispute_kind": rec.get("linked_dispute_kind"),
            "message": "Draft already queued in this run as PENDING_APPROVAL — not sent.",
        }
    existing_run = _new_draft_since_snapshot(state)
    if existing_run:
        state["queued_draft"] = existing_run
        return {
            "queued": True, "reused": True, "draft_id": existing_run.get("draft_id"),
            "status": existing_run.get("status"), "channel": existing_run.get("channel"),
            "recipient": existing_run.get("recipient"), "milestone": existing_run.get("milestone"),
            "linked_dispute_kind": existing_run.get("linked_dispute_kind"),
            "message": "Draft already queued in this run as PENDING_APPROVAL — not sent.",
        }

    case_id = str(state.get("case_id") or "")
    kind = dispute.get("kind") or "OTHER"
    ch = (channel or dispute.get("suggested_channel") or "EMAIL").upper()
    ctx: dict[str, Any] = dict(state.get("case_context") or {})
    if not ctx:
        log.warning("queue_dispute_clarification called without case_context; using minimal context")
    # Reuse an existing PENDING_APPROVAL clarification of the same kind instead of duplicating
    pending = store.find_pending_draft(
        case_id, milestone="DISPUTE_CLARIFICATION", linked_dispute_kind=kind
    )
    if pending:
        state["queued_draft"] = pending
        return {
            "queued": True, "reused": True, "draft_id": pending.get("draft_id"), "status": pending.get("status"),
            "channel": pending.get("channel"), "recipient": pending.get("recipient"),
            "milestone": pending.get("milestone"), "linked_dispute_kind": pending.get("linked_dispute_kind"),
            "message": "An existing PENDING_APPROVAL clarification draft for this dispute kind was reused.",
        }

    reason = dispute.get("reason") or dispute.get("primary_quote") or ""
    spec = compose_dispute_clarification(
        ctx, kind, reason=reason, channel=ch, evidence_refs=evidence_refs_from_context(ctx),
    )
    rec = store.queue_draft(
        case_id,
        channel=spec["channel"],
        recipient=spec["recipient"],
        subject=spec["subject"],
        body=spec["body"],
        milestone="DISPUTE_CLARIFICATION",
        ai_rationale=spec["ai_rationale"],
        evidence_refs=spec["evidence_refs"],
        linked_dispute_kind=kind,
        model_used=state.get("model_label") or "deterministic-template",
    )
    state["queued_draft"] = rec
    return {
        "queued": True, "reused": False, "draft_id": rec["draft_id"], "status": rec["status"],
        "channel": rec["channel"], "recipient": rec["recipient"], "subject": rec["subject"],
        "milestone": rec["milestone"], "linked_dispute_kind": rec["linked_dispute_kind"],
        "message": (
            "Clarification draft saved as PENDING_APPROVAL. No message has been sent — the supplier must "
            "review and approve it in the HITL Approval Queue."
        ),
    }


# ──────────────────────────────────────────────────────────────────────
# ADK FunctionTools
# ──────────────────────────────────────────────────────────────────────
def triage_buyer_replies(tool_context: ToolContext) -> dict:
    """
    Deterministically triage the inbound buyer replies loaded in session.state['raw_replies'].

    Extracts GRN number/date, SAP booking reference and expected payment date, and detects explicit or
    silent buyer disputes (quality hold, short supply, rate mismatch, GST 2B mismatch, missing GRN).
    Writes the result to session.state['reply_analysis']. Call this exactly once, before deciding anything.
    """
    analysis = _triage_state(tool_context.state)
    facts = analysis["facts"]
    dispute = analysis["dispute"]
    return {
        "message_count": analysis["message_count"],
        "facts": {k: facts.get(k) for k in (
            "grn_number", "grn_date", "sap_booking_id", "expected_payment_date",
            "payment_scheduled", "invoice_verified", "grn_posted",
        )},
        "dispute_detected": dispute["dispute_detected"],
        "dispute_kind": dispute["kind"],
        "kinds_found": dispute.get("kinds_found", []),
        "severity": dispute["severity"],
        "confidence": dispute["confidence"],
        "reason": dispute["reason"],
        "summary": dispute["summary"],
        "requires_draft": dispute["requires_draft"],
        "suggested_channel": dispute["suggested_channel"],
        "evidence_quotes": [e["quote"] for e in dispute.get("evidence_snippets", [])[:_MAX_SNIPPETS]],
        "draft_requested": tool_context.state.get("draft_requested", True),
        "stored_in": "session.state['reply_analysis']",
    }


def queue_dispute_clarification(tool_context: ToolContext, channel: str = "") -> dict:
    """
    Persist an evidence-backed dispute-clarification draft for the supplier's 1-click approval.

    Call this at most once, and ONLY when `triage_buyer_replies` reported dispute_detected=true and
    draft_requested=true. `channel` may be "EMAIL" (default / suggested) or "WHATSAPP". The draft is
    ALWAYS saved with status PENDING_APPROVAL — this tool never sends anything to the buyer.
    """
    return _queue_clarification(tool_context.state, channel=channel)


# ──────────────────────────────────────────────────────────────────────
# After-agent callback: guarantee the state invariants even if the model skips a tool
# ──────────────────────────────────────────────────────────────────────
def _ensure_dispute_state(callback_context: CallbackContext) -> None:
    state = callback_context.state
    if not state.get("reply_analysis"):
        log.info("DisputeAgent callback: reply_analysis missing — running deterministic triage")
        _triage_state(state)
    analysis = state["reply_analysis"]
    dispute = analysis.get("dispute") or {}
    if state.get("draft_requested", True) and dispute.get("requires_draft"):
        if not state.get("queued_draft") and not _new_draft_since_snapshot(state):
            log.info("DisputeAgent callback: clarification draft missing — queueing deterministic draft")
            _queue_clarification(state)
    return None


def deterministic_dispute_fallback(state: dict[str, Any]) -> dict[str, Any]:
    """
    Guarantee the dispute-agent invariants without any LLM call (offline mode / live fallback).

    Runs deterministic triage if missing, then queues the clarification draft when a dispute is
    detected and drafting was requested (always PENDING_APPROVAL, idempotent per kind).
    """
    if not state.get("reply_analysis"):
        _triage_state(state, allow_llm=False)
    dispute = (state.get("reply_analysis") or {}).get("dispute") or {}
    if state.get("draft_requested", True) and dispute.get("requires_draft"):
        _queue_clarification(state)
    return state


# ──────────────────────────────────────────────────────────────────────
# Agent factory
# ──────────────────────────────────────────────────────────────────────
def build_dispute_agent() -> LlmAgent:
    return LlmAgent(
        name="DisputeAndAcceptanceAgent",
        model=adk_model("reasoning"),
        description=(
            "Analyse inbound corporate buyer replies (email/WhatsApp) for invoice acceptance, GRN/SAP booking "
            "facts and explicit or silent disputes (quality hold, short supply, rate/GST mismatch, missing GRN). "
            "Queues an evidence-backed clarification draft as PENDING_APPROVAL for supplier approval."
        ),
        instruction=(
            "You are DisputeAndAcceptanceAgent for PayGuard MSME (Indian MSME supplier-side receivables firewall).\n\n"
            "Session state has 'case_id', 'case_context' (supplier, buyer, invoice, PO, GRN, E-way bill, Udyam), "
            "'raw_replies' (inbound buyer email/WhatsApp messages) and optionally 'draft_requested' (bool).\n\n"
            "Do exactly this:\n"
            "1. Call `triage_buyer_replies` once — it deterministically extracts facts and detects disputes.\n"
            "2. If tool output shows dispute_detected=true AND draft_requested=true, call "
            "`queue_dispute_clarification` once with the suggested channel (usually EMAIL).\n"
            "3. Never call `queue_outbound_message`. Never claim a message was sent — drafts stay PENDING_APPROVAL "
            "until the supplier approves them.\n"
            "4. If no dispute is detected, do not queue any draft.\n\n"
            "Hard rules: NEVER calculate tax, interest, due dates or totals yourself — quote facts only from the "
            "tool output. Do not invent GRN numbers, SAP documents, dates or legal citations. Be concise and factual.\n\n"
            "Finish with a short supplier-facing triage note (3–6 lines): Dispute detected (Yes/No) · Kind · "
            "Severity · Key buyer facts (GRN, SAP booking, expected payment date) · Action taken (draft queued "
            "for your approval / no draft needed)."
        ),
        tools=[
            comms_toolset(tool_filter=["fetch_buyer_replies", "fetch_outbox"]),
            triage_buyer_replies,
            queue_dispute_clarification,
        ],
        after_agent_callback=_ensure_dispute_state,
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
    )
