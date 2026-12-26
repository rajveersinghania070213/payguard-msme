"""Follow-up drafting service: FollowUpAgent + deterministic fallback; drafts always PENDING_APPROVAL."""
from __future__ import annotations

import copy
import logging
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from agents.draft_templates import MILESTONES
from agents.followup_agent import build_followup_agent, deterministic_followup_fallback
from agents.runtime import run_agent
from config import settings
from models import FollowUpDraft, InvoiceCase
from mcp_servers import store
from schemas import DraftFollowupRequest
from services.context import context_from_case
from services.errors import BadRequestError
from services.reconcile import record_run, sync_drafts_from_store
from services.serializers import compute_timeline

log = logging.getLogger("payguard.services.followup")


async def draft_followup(
    session: AsyncSession,
    case: InvoiceCase,
    req: DraftFollowupRequest,
    *,
    today: date | None = None,
    live_override: bool | None = None,
) -> dict[str, Any]:
    """
    Draft a milestone-aware, evidence-grounded follow-up for the supplier's 1-click approval.

    The draft is queued in the shared comms store (and mirrored to the DB) with status
    PENDING_APPROVAL. Nothing is sent until POST /api/approvals/{draft_id}/approve is called.
    """
    tl, _interest = compute_timeline(case, today)
    if tl is None:
        raise BadRequestError("This case has no delivery/acceptance date yet — run document ingestion first")

    milestone = (req.milestone or tl.get("recommended_milestone") or "POST_DELIVERY").upper()
    if milestone not in MILESTONES:
        raise BadRequestError(f"Unknown milestone '{milestone}'. Valid milestones: {', '.join(MILESTONES)}")
    channel = (req.channel or "EMAIL").upper()
    if channel not in ("EMAIL", "WHATSAPP"):
        raise BadRequestError("channel must be EMAIL or WHATSAPP")

    ctx = context_from_case(case, channel=channel)
    if channel == "WHATSAPP" and not (ctx.get("buyer") or {}).get("ap_whatsapp"):
        raise BadRequestError("Buyer has no WhatsApp number on file — use EMAIL")

    open_dispute = next((d for d in reversed(case.disputes) if d.status == "OPEN"), None)
    live = settings.live_ai_enabled and live_override is not False
    from agents.model_factory import model_label as _model_label

    model_label = _model_label("fast", live=live)
    seed: dict[str, Any] = {
        "case_id": str(case.id),
        "case_context": ctx,
        "timeline": tl,
        "milestone": milestone,
        "channel": channel,
        "note": (req.note or "").strip(),
        "draft_requested": True,
        "linked_dispute_kind": open_dispute.kind if open_dispute else None,
        "dispute_reason": (open_dispute.reason_text if open_dispute else "") or "",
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
                build_followup_agent(),
                f"Draft the {milestone} follow-up for this invoice case and queue it for my approval.",
                state=seed,
                app_name="payguard-followup",
            )
            state = res.get("state") or {}
            mode = "live"
        except Exception as exc:  # transient failures already retried inside run_agent
            log.warning("FollowUpAgent live run failed (%s); using deterministic fallback", exc)
            error_note = f"{type(exc).__name__}: {str(exc)[:240]}"
            state = None
    if state is None:
        mode = "deterministic"
        state = copy.deepcopy(seed)
        res = {"final_text": "", "tool_calls": [], "latency_ms": 0}

    # Guarantee a PENDING_APPROVAL draft exists (composes + queues deterministically if the model skipped it)
    deterministic_followup_fallback(state)

    created_rows = sync_drafts_from_store(session, case)
    await session.flush()

    queued = state.get("queued_draft") or {}
    draft_id = queued.get("draft_id")
    row: FollowUpDraft | None = next((d for d in case.drafts if d.draft_id == draft_id), None)
    if row is None:
        pending = [d for d in case.drafts if d.status == "PENDING_APPROVAL"]
        row = sorted(pending, key=lambda d: d.id or 0)[-1] if pending else None
    if row is None:
        raise RuntimeError("Follow-up drafting did not produce a draft")

    latency_ms = int(res.get("latency_ms") or 0)
    tool_names = [c.get("name") for c in (res.get("tool_calls") or [])]
    final_text = (res.get("final_text") or "")[:900]
    record_run(
        session,
        case.id,
        agent_name="FollowUpAgent",
        action="draft_followup",
        status="OK",
        model=model_label,
        latency_ms=latency_ms,
        summary=(
            f"{milestone} follow-up draft {row.draft_id} ({row.channel}) queued as PENDING_APPROVAL for "
            f"supplier approval — nothing sent."
        ),
        details={
            "mode": mode,
            "milestone": milestone,
            "channel": row.channel,
            "recipient": row.recipient,
            "draft_id": row.draft_id,
            "reused_existing": bool(queued.get("reused")),
            "new_drafts": [d.draft_id for d in created_rows],
            "tool_calls": tool_names,
            "final_text": final_text,
            "note": seed["note"],
            "error": error_note,
        },
    )
    await session.flush()

    return {
        "draft": row,
        "mode": mode,
        "model": model_label,
        "latency_ms": latency_ms,
        "tool_calls": tool_names,
        "final_text": final_text,
        "error": error_note,
        "reused_existing": bool(queued.get("reused")),
        "timeline": tl,
    }


__all__ = ["draft_followup"]
