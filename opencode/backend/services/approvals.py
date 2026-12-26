"""
HITL approval queue service.

The ONLY code path that can dispatch an outbound buyer message is `approve_and_dispatch` on the
comms MCP server, invoked here after the supplier's explicit 1-click approval. Agents have no access
to this tool (it is excluded from every ADK toolset by tool_filter).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mcp_servers import store
from mcp_servers.bridge import comms_call
from models import DraftStatus, FollowUpDraft, InvoiceCase, ThreadMessage, utcnow
from schemas import ApproveRequest, RejectRequest
from services.errors import ConflictError, NotFoundError
from services.reconcile import record_run
from services.repo import load_all_cases, load_case, load_draft
from services.serializers import draft_dict

log = logging.getLogger("payguard.services.approvals")


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


async def list_pending_approvals(session: AsyncSession) -> list[dict[str, Any]]:
    """Every PENDING_APPROVAL draft across cases, newest first, with buyer/case display fields."""
    cases = await load_all_cases(session)
    rows: list[tuple[FollowUpDraft, InvoiceCase]] = []
    for case in cases:
        for d in case.drafts:
            if d.status == DraftStatus.PENDING_APPROVAL:
                rows.append((d, case))
    rows.sort(key=lambda pair: (pair[0].created_at or utcnow(), pair[0].id or 0), reverse=True)
    return [draft_dict(d, case=c) for d, c in rows]


async def approve_draft(
    session: AsyncSession, draft_id: str, req: ApproveRequest
) -> dict[str, Any]:
    """Supplier clicks Approve → dispatch via the comms MCP server (applies human edits first)."""
    draft = await load_draft(session, draft_id)
    if draft is None:
        raise NotFoundError(f"Unknown draft_id '{draft_id}'")
    if draft.status != DraftStatus.PENDING_APPROVAL:
        raise ConflictError(
            f"Draft {draft_id} is {draft.status}; only PENDING_APPROVAL drafts can be approved and dispatched."
        )
    approved_by = (req.approved_by or "Supplier (Founder)").strip()
    try:
        dispatch = await comms_call("approve_and_dispatch", {
            "draft_id": draft_id,
            "approved_by": approved_by,
            "subject": (req.subject or "").strip(),
            "body": req.body if req.body is not None else "",
        })
    except Exception as exc:
        current = store.get_draft(draft_id)
        if current is None:
            raise NotFoundError(f"Unknown draft_id '{draft_id}'") from exc
        if current.get("status") != "PENDING_APPROVAL":
            raise ConflictError(
                f"Draft {draft_id} is {current.get('status')}; only PENDING_APPROVAL drafts can be dispatched."
            ) from exc
        raise ConflictError(f"Dispatch rejected by comms MCP server: {exc}") from exc

    rec = store.get_draft(draft_id) or {}
    draft.status = rec.get("status") or DraftStatus.SENT
    draft.subject = rec.get("subject") or draft.subject
    draft.body = rec.get("body") or draft.body
    draft.edited_by_human = bool(rec.get("edited_by_human"))
    draft.approved_at = _parse_dt(rec.get("approved_at")) or utcnow()
    draft.sent_at = _parse_dt(rec.get("sent_at")) or draft.approved_at

    case = await load_case(session, draft.case_id)
    if case is not None:
        already = any(
            t.direction == "OUTBOUND" and (t.extracted or {}).get("draft_id") == draft_id
            for t in case.thread_messages
        )
        if not already:
            supplier = case.supplier
            sender = (
                ((supplier.contact_email if draft.channel == "EMAIL" else supplier.contact_phone) if supplier else "")
                or "supplier"
            )
            tm = ThreadMessage(
                case_id=case.id,
                thread_id=f"thr-{case.id}",
                channel=draft.channel,
                direction="OUTBOUND",
                sender=sender,
                recipient=draft.recipient,
                subject=draft.subject,
                body=draft.body,
                received_at=draft.sent_at or utcnow(),
                extracted={
                    "draft_id": draft_id,
                    "approved_by": approved_by,
                    "milestone": draft.milestone,
                    "edited_by_human": draft.edited_by_human,
                    "provider": (dispatch or {}).get("provider") if isinstance(dispatch, dict) else None,
                    "transport": (dispatch or {}).get("transport") if isinstance(dispatch, dict) else None,
                    "whatsapp_url": (dispatch or {}).get("whatsapp_url") if isinstance(dispatch, dict) else None,
                    "message_id": (dispatch or {}).get("message_id") if isinstance(dispatch, dict) else None,
                },
                processed=True,
            )
            case.thread_messages.append(tm)

    record_run(
        session,
        draft.case_id,
        agent_name="HITLApproval",
        action="approve_dispatch",
        status="OK",
        model="human-in-the-loop",
        latency_ms=0,
        summary=(
            f"Supplier approved draft {draft_id} and dispatched it via {draft.channel} to {draft.recipient}"
            + (" with human edits." if draft.edited_by_human else " (no edits).")
        ),
        details={
            "draft_id": draft_id,
            "approved_by": approved_by,
            "edited_by_human": draft.edited_by_human,
            "channel": draft.channel,
            "recipient": draft.recipient,
            "provider": (dispatch or {}).get("provider") if isinstance(dispatch, dict) else None,
            "transport": (dispatch or {}).get("transport") if isinstance(dispatch, dict) else None,
            "whatsapp_url": (dispatch or {}).get("whatsapp_url") if isinstance(dispatch, dict) else None,
            "sent_at": rec.get("sent_at"),
        },
    )
    await session.flush()

    draft_payload = draft_dict(draft, case=case) if case is not None else draft_dict(draft)
    return {
        "draft": draft_payload,
        "dispatch": dispatch if isinstance(dispatch, dict) else {"result": dispatch},
        "outbox_count": len(store.fetch_outbox(draft.case_id)),
    }


async def reject_draft(
    session: AsyncSession, draft_id: str, req: RejectRequest
) -> dict[str, Any]:
    """Supplier rejects a queued draft — it is marked REJECTED and can never be sent."""
    draft = await load_draft(session, draft_id)
    if draft is None:
        raise NotFoundError(f"Unknown draft_id '{draft_id}'")
    if draft.status != DraftStatus.PENDING_APPROVAL:
        raise ConflictError(
            f"Draft {draft_id} is {draft.status}; only PENDING_APPROVAL drafts can be rejected."
        )
    reason = (req.reason or "").strip()
    try:
        result = await comms_call("reject_queued_message", {"draft_id": draft_id, "reason": reason})
    except Exception as exc:
        current = store.get_draft(draft_id)
        if current is None:
            raise NotFoundError(f"Unknown draft_id '{draft_id}'") from exc
        raise ConflictError(f"Reject rejected by comms MCP server: {exc}") from exc

    rec = store.get_draft(draft_id) or {}
    draft.status = rec.get("status") or DraftStatus.REJECTED
    record_run(
        session,
        draft.case_id,
        agent_name="HITLApproval",
        action="reject_draft",
        status="OK",
        model="human-in-the-loop",
        latency_ms=0,
        summary=f"Supplier rejected draft {draft_id}" + (f" — reason: {reason}" if reason else "."),
        details={"draft_id": draft_id, "reason": reason},
    )
    await session.flush()
    case = await load_case(session, draft.case_id)
    return {
        "draft": draft_dict(draft, case=case) if case is not None else draft_dict(draft),
        "result": result if isinstance(result, dict) else {"result": result},
    }


__all__ = ["list_pending_approvals", "approve_draft", "reject_draft"]
