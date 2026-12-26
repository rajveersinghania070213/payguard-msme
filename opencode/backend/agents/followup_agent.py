"""
FollowUpAgent — LLM drafting agent for milestone-aware payment follow-ups.

Flow
----
1. `prepare_followup_draft` composes the deterministic, evidence-grounded draft for the milestone
   (POST_DELIVERY · MID_CYCLE · PRE_DUE_DATE · STATUTORY_THRESHOLD · DISPUTE_CLARIFICATION) into
   session.state['prepared_draft'].
2. The LLM may refine wording for tone/clarity WITHOUT changing any figure, date, fact or legal
   reference, then queue it via the comms MCP tool `queue_outbound_message` — or call
   `queue_prepared_followup` to queue the prepared draft unchanged.
3. The draft is ALWAYS saved as PENDING_APPROVAL. The agent can never send it; only the supplier's
   1-click approval endpoint dispatches it (strict HITL guardrail).
"""
from __future__ import annotations

import logging
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.tools import ToolContext

from agents.draft_templates import compose_dispute_clarification, compose_followup_draft, evidence_refs_from_context
from agents.mcp_wiring import comms_toolset
from agents.runtime import adk_model
from mcp_servers import store

log = logging.getLogger("payguard.followup_agent")


# ──────────────────────────────────────────────────────────────────────
# Deterministic state helpers
# ──────────────────────────────────────────────────────────────────────
def _compose_for_state(state: Any) -> dict[str, Any]:
    ctx: dict[str, Any] = dict(state.get("case_context") or {})
    timeline: dict[str, Any] = dict(state.get("timeline") or {})
    milestone = (state.get("milestone") or timeline.get("recommended_milestone") or "POST_DELIVERY").upper()
    channel = (state.get("channel") or ctx.get("preferred_channel") or "EMAIL").upper()
    note = state.get("note") or ""
    if milestone == "DISPUTE_CLARIFICATION":
        kind = state.get("linked_dispute_kind") or "OTHER"
        spec = compose_dispute_clarification(
            ctx, kind, reason=state.get("dispute_reason") or note,
            channel=channel, evidence_refs=evidence_refs_from_context(ctx),
        )
    else:
        spec = compose_followup_draft(ctx, timeline, milestone, channel=channel, note=note)
    spec["milestone"] = milestone
    return spec


def _new_draft_since_snapshot(state: Any) -> dict[str, Any] | None:
    case_id = str(state.get("case_id") or "")
    if not case_id:
        return None
    before = set(state.get("draft_ids_before") or [])
    for draft in store.list_drafts(case_id):
        if draft.get("draft_id") not in before:
            return draft
    return None


def _queue_prepared(state: Any) -> dict[str, Any]:
    spec = state.get("prepared_draft") or _compose_for_state(state)
    state["prepared_draft"] = spec
    if state.get("draft_requested") is False:
        return {"queued": False, "reason": "Drafting was not requested for this run."}
    if state.get("queued_draft"):
        rec = state["queued_draft"]
        return {
            "queued": True, "reused": True, "draft_id": rec.get("draft_id"), "status": rec.get("status"),
            "channel": rec.get("channel"), "recipient": rec.get("recipient"), "subject": rec.get("subject"),
            "milestone": rec.get("milestone"),
            "message": "Draft already queued in this run as PENDING_APPROVAL — not sent.",
        }
    existing_run = _new_draft_since_snapshot(state)
    if existing_run:
        state["queued_draft"] = existing_run
        return {
            "queued": True, "reused": True, "draft_id": existing_run.get("draft_id"),
            "status": existing_run.get("status"), "channel": existing_run.get("channel"),
            "recipient": existing_run.get("recipient"), "subject": existing_run.get("subject"),
            "milestone": existing_run.get("milestone"),
            "message": "A draft was already queued by the MCP queue tool in this run as PENDING_APPROVAL — not sent.",
        }

    case_id = str(state.get("case_id") or "")
    milestone = spec.get("milestone") or "POST_DELIVERY"
    linked_kind = spec.get("linked_dispute_kind")
    # Idempotent: reuse an existing PENDING_APPROVAL draft for the same case + milestone + channel + kind
    pending = store.find_pending_draft(case_id, milestone=milestone, linked_dispute_kind=linked_kind, channel=spec["channel"])
    if pending:
        state["queued_draft"] = pending
        return {
            "queued": True, "reused": True, "draft_id": pending.get("draft_id"), "status": pending.get("status"),
            "channel": pending.get("channel"), "recipient": pending.get("recipient"),
            "subject": pending.get("subject"), "milestone": pending.get("milestone"),
            "message": "An existing PENDING_APPROVAL draft for this milestone/channel was reused (no duplicate created).",
        }

    rec = store.queue_draft(
        case_id,
        channel=spec["channel"],
        recipient=spec["recipient"],
        subject=spec["subject"],
        body=spec["body"],
        milestone=milestone,
        ai_rationale=spec.get("ai_rationale", ""),
        evidence_refs=spec.get("evidence_refs", []),
        linked_dispute_kind=linked_kind,
        model_used=state.get("model_label") or "deterministic-template",
    )
    state["queued_draft"] = rec
    return {
        "queued": True, "reused": False, "draft_id": rec["draft_id"], "status": rec["status"],
        "channel": rec["channel"], "recipient": rec["recipient"], "subject": rec["subject"],
        "milestone": rec["milestone"],
        "message": (
            "Draft saved as PENDING_APPROVAL. No message has been sent — the supplier must review and "
            "approve it in the HITL Approval Queue."
        ),
    }


# ──────────────────────────────────────────────────────────────────────
# ADK FunctionTools
# ──────────────────────────────────────────────────────────────────────
def prepare_followup_draft(tool_context: ToolContext) -> dict:
    """
    Compose the evidence-grounded follow-up draft for the milestone in session.state['milestone']
    (or the timeline's recommended milestone), write it to session.state['prepared_draft'], and return it.

    The returned draft (channel, recipient, subject, body, milestone, ai_rationale, evidence_refs) is grounded
    in stored PO / GRN / E-way bill / invoice / Udyam facts. Call this first, exactly once.
    """
    state = tool_context.state
    spec = _compose_for_state(state)
    state["prepared_draft"] = spec
    return {
        "case_id": str(state.get("case_id") or ""),
        "milestone": spec["milestone"],
        "channel": spec["channel"],
        "recipient": spec["recipient"],
        "subject": spec["subject"],
        "body": spec["body"],
        "ai_rationale": spec.get("ai_rationale", ""),
        "evidence_refs": spec.get("evidence_refs", []),
        "linked_dispute_kind": spec.get("linked_dispute_kind"),
        "draft_requested": state.get("draft_requested", True),
        "next_step": (
            "Either call queue_outbound_message (MCP) with this content (optionally refined without changing "
            "any fact, figure, date or legal reference) or call queue_prepared_followup to queue it unchanged."
        ),
    }


def queue_prepared_followup(tool_context: ToolContext) -> dict:
    """
    Queue session.state['prepared_draft'] as a PENDING_APPROVAL follow-up draft for the supplier's 1-click
    approval. Call at most once. Never sends anything. Use this if you do not need to reword the prepared draft.
    """
    return _queue_prepared(tool_context.state)


# ──────────────────────────────────────────────────────────────────────
# After-agent callback: guarantee a draft exists (deterministic fallback)
# ──────────────────────────────────────────────────────────────────────
def _ensure_followup_draft(callback_context: CallbackContext) -> None:
    state = callback_context.state
    if not state.get("prepared_draft"):
        log.info("FollowUpAgent callback: prepared_draft missing — composing deterministic template")
        state["prepared_draft"] = _compose_for_state(state)
    if state.get("draft_requested", True) and not state.get("queued_draft") and not _new_draft_since_snapshot(state):
        log.info("FollowUpAgent callback: no draft queued by model — queueing prepared deterministic draft")
        _queue_prepared(state)
    return None


def deterministic_followup_fallback(state: dict[str, Any]) -> dict[str, Any]:
    """Guarantee a PENDING_APPROVAL follow-up draft without any LLM call (offline / live fallback)."""
    if not state.get("prepared_draft"):
        state["prepared_draft"] = _compose_for_state(state)
    if state.get("draft_requested", True) and not state.get("queued_draft"):
        _queue_prepared(state)
    return state


# ──────────────────────────────────────────────────────────────────────
# Agent factory
# ──────────────────────────────────────────────────────────────────────
def build_followup_agent() -> LlmAgent:
    return LlmAgent(
        name="FollowUpAgent",
        model=adk_model("fast"),
        description=(
            "Draft milestone-aware, evidence-grounded payment follow-up messages to the corporate buyer's AP "
            "team (email/WhatsApp) and queue them as PENDING_APPROVAL drafts for the supplier's 1-click approval. "
            "Milestones: POST_DELIVERY, MID_CYCLE, PRE_DUE_DATE, STATUTORY_THRESHOLD, DISPUTE_CLARIFICATION."
        ),
        instruction=(
            "You are FollowUpAgent for PayGuard MSME (Indian MSME supplier-side receivables firewall).\n\n"
            "Session state holds 'case_id', 'case_context', 'timeline' (deterministic MSMED §15 clock + §43B(h) "
            "risk), 'milestone', 'channel', 'note' (optional supplier note) and 'draft_requested'.\n\n"
            "Do exactly this:\n"
            "1. Call `prepare_followup_draft` once to obtain the evidence-grounded draft.\n"
            "2. If you want to polish the wording for tone and clarity, you may lightly edit it while preserving "
            "EVERY fact, number, date, reference and legal citation exactly, then call the comms MCP tool "
            "`queue_outbound_message` once with: case_id (string), channel, recipient, subject, body, milestone, "
            "ai_rationale (one line on why this milestone), evidence_refs (comma-separated), linked_dispute_kind "
            "(empty on email follow-ups), model_used. Otherwise call `queue_prepared_followup` once.\n"
            "3. Never queue more than one draft. Never claim it was sent — it is saved as PENDING_APPROVAL until "
            "the supplier approves it. You do NOT have any send tool.\n\n"
            "Hard rules: NEVER invent, calculate or alter any amount, tax, interest, date, GRN, SAP document or "
            "statutory citation. Keep the message polite, concise, factual and non-confrontational. MSMED Act §15 "
            "payment timelines and Income-tax Act §43B(h) must only be cited as stated in the prepared draft.\n\n"
            "Finish with a short note to the supplier: which milestone/channel the draft targets, the draft_id, "
            "and that it awaits their approval."
        ),
        tools=[
            comms_toolset(tool_filter=["fetch_buyer_replies", "queue_outbound_message", "fetch_outbox"]),
            prepare_followup_draft,
            queue_prepared_followup,
        ],
        after_agent_callback=_ensure_followup_draft,
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
    )
