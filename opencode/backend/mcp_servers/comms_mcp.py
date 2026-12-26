"""
PayGuard Comms MCP Server (FastMCP) — free email/WhatsApp channel.

Free transports (all optional, mockable offline):
  • EMAIL    → SMTP (Gmail/Outlook app password) when configured; otherwise `mock-smtp` outbox.
  • WHATSAPP → `https://wa.me/91...?text=...` click-to-chat deep link generated on approval (₹0,
               no WhatsApp Business API subscription); outbox provider stays `mock-whatsapp-business-api`
               for backward compatibility.
  • INBOX    → IMAP polling helper (`fetch_inbox_messages`) used by the 15-minute APScheduler job.
  • Telegram → inline 1-click HITL buttons live in `mcp_servers.telegram` (called by the API/scheduler).

Run standalone over stdio (used by ADK's McpToolset) or in-process via `fastmcp.Client(mcp)`.

HITL GUARDRAIL
--------------
Agents can only call `fetch_buyer_replies`, `queue_outbound_message`, `fetch_outbox`.
`queue_outbound_message` ALWAYS stores the draft as PENDING_APPROVAL and returns — it can never send.
`approve_and_dispatch` is the sole send path and is reserved for the supplier's 1-click approval
endpoint (excluded from every agent toolset via tool_filter).
"""
from __future__ import annotations

from fastmcp import FastMCP

from agents.tools import generate_whatsapp_deeplink
from config import settings
from mcp_servers import mail, store

mcp = FastMCP(
    name="payguard-comms",
    instructions=(
        "Free corporate AP email (SMTP/IMAP app password) + WhatsApp wa.me deep links for PayGuard MSME. "
        "Outbound messages are ALWAYS queued as PENDING_APPROVAL for the supplier to approve. "
        "This server never sends an external message without explicit supplier approval."
    ),
)


def _whatsapp_url(recipient: str, body: str) -> str | None:
    try:
        return generate_whatsapp_deeplink(recipient, body)
    except Exception:
        return None


@mcp.tool
def fetch_buyer_replies(case_id: str) -> dict:
    """Fetch inbound corporate AP email and WhatsApp replies for an invoice case (case_id as string)."""
    messages = store.fetch_threads(case_id, include_outbound=False)
    return {
        "case_id": str(case_id),
        "count": len(messages),
        "messages": messages,
        "channels": sorted({m.get("channel", "EMAIL") for m in messages}),
        "source": "free-imap-or-mock + whatsapp-wa.me",
    }


@mcp.tool
def queue_outbound_message(
    case_id: str,
    channel: str,
    recipient: str,
    subject: str,
    body: str,
    milestone: str = "POST_DELIVERY",
    ai_rationale: str = "",
    evidence_refs: str = "",
    linked_dispute_kind: str = "",
    model_used: str = "",
) -> dict:
    """
    Queue an outbound email/WhatsApp follow-up draft for the supplier's HUMAN APPROVAL.

    The draft is stored with status PENDING_APPROVAL and is NOT sent. The supplier reviews/edits it
    in the HITL Approval Queue and clicks Approve. `evidence_refs` is an optional comma-separated
    list of document/evidence references (e.g. "PO PO/NCIL/2026/0233, E-Way Bill 441028793115").
    """
    refs = [r.strip() for r in (evidence_refs or "").split(",") if r.strip()]
    draft = store.queue_draft(
        case_id,
        channel=channel,
        recipient=recipient,
        subject=subject,
        body=body,
        milestone=milestone or "POST_DELIVERY",
        ai_rationale=ai_rationale,
        evidence_refs=refs,
        linked_dispute_kind=(linked_dispute_kind or None),
        model_used=(model_used or None),
    )
    wa_url = _whatsapp_url(draft["recipient"], draft["body"]) if draft["channel"] == "WHATSAPP" else None
    return {
        "draft_id": draft["draft_id"],
        "status": draft["status"],
        "case_id": draft["case_id"],
        "channel": draft["channel"],
        "recipient": draft["recipient"],
        "subject": draft["subject"],
        "body": draft["body"],
        "milestone": draft["milestone"],
        "whatsapp_url": wa_url,
        "message": "Draft saved as PENDING_APPROVAL. No message has been sent; supplier approval is required.",
    }


@mcp.tool
def fetch_outbox(case_id: str = "") -> dict:
    """List messages already dispatched (approved by the supplier) from the outbox."""
    out = store.fetch_outbox(case_id or None)
    return {"count": len(out), "messages": out}


@mcp.tool
def build_whatsapp_link(phone: str, message: str = "") -> dict:
    """Build a `https://wa.me/91...?text=...` click-to-chat link (free WhatsApp dispatch)."""
    try:
        url = generate_whatsapp_deeplink(phone, message)
        return {"ok": True, "url": url, "phone": phone, "provider": "wa.me", "cost": "free"}
    except Exception as exc:
        return {"ok": False, "url": None, "error": str(exc)}


@mcp.tool
def fetch_inbox_messages(limit: int = 10, unread_only: bool = False, folder: str = "") -> dict:
    """Fetch recent messages from the supplier's IMAP inbox (free Gmail/Outlook app password)."""
    return mail.fetch_imap_inbox(limit=limit, unread_only=unread_only, folder=folder or None)


@mcp.tool
def approve_and_dispatch(
    draft_id: str,
    approved_by: str = "Supplier (Founder)",
    subject: str = "",
    body: str = "",
) -> dict:
    """
    [SUPPLIER-APPROVAL ONLY — not exposed to ADK agents] Dispatch a PENDING_APPROVAL draft after
    1-click human approval. Optionally applies edited subject/body before sending.

    EMAIL    → sent via SMTP when configured, else `mock-smtp` (queued locally).
    WHATSAPP → returns `whatsapp_url` (wa.me deep link with the final message); provider remains
               `mock-whatsapp-business-api` for compatibility. Provider `smtp` when a real e-mail
               leaves the machine.
    """
    draft = store.get_draft(draft_id)
    if draft is None:
        raise ValueError(f"Unknown draft_id: {draft_id}")
    if draft.get("status") != "PENDING_APPROVAL":
        raise ValueError(f"Draft {draft_id} is not pending approval (status={draft.get('status')})")

    final_subject = subject.strip() if subject and subject.strip() else draft.get("subject", "")
    final_body = body if body and body.strip() else draft.get("body", "")
    channel = str(draft.get("channel") or "EMAIL").upper()
    meta: dict[str, object] = {}

    if channel == "EMAIL":
        result = mail.send_via_smtp(draft.get("recipient", ""), final_subject, final_body)
        if result.get("configured"):
            meta = {
                "provider": "smtp",
                "transport": "smtp",
                "message_id": result.get("message_id"),
                "smtp_host": result.get("smtp_host"),
            }
        else:
            meta = {
                "provider": "mock-smtp",
                "transport": "mock-smtp",
                "message_id": result.get("message_id"),
            }
    else:
        wa_url = _whatsapp_url(draft.get("recipient", ""), final_body)
        meta = {
            "provider": "mock-whatsapp-business-api",
            "transport": "wa.me",
            "delivery_mode": "click_to_chat",
            "whatsapp_url": wa_url,
        }

    updated = store.approve_and_dispatch(
        draft_id,
        approved_by=approved_by or "Supplier (Founder)",
        subject=final_subject if final_subject else None,
        body=final_body if final_body else None,
        dispatch_meta=meta,
    )
    provider = str((updated.get("dispatch") or {}).get("provider") or meta.get("provider") or "mock-smtp")
    via = "SMTP" if provider == "smtp" else ("wa.me WhatsApp link" if channel == "WHATSAPP" else "mock SMTP outbox")
    return {
        "draft_id": updated["draft_id"],
        "status": updated["status"],
        "sent_at": updated["sent_at"],
        "channel": updated["channel"],
        "recipient": updated["recipient"],
        "subject": updated["subject"],
        "body": updated["body"],
        "edited_by_human": updated["edited_by_human"],
        "provider": provider,
        "transport": (updated.get("dispatch") or {}).get("transport"),
        "message_id": (updated.get("dispatch") or {}).get("message_id"),
        "whatsapp_url": (updated.get("dispatch") or {}).get("whatsapp_url"),
        "message": f"Dispatched to buyer via {via} after supplier approval.",
    }


@mcp.tool
def reject_queued_message(draft_id: str, reason: str = "") -> dict:
    """[SUPPLIER-APPROVAL ONLY] Reject a PENDING_APPROVAL draft so it is never sent."""
    draft = store.reject_draft(draft_id, reason=reason)
    return {"draft_id": draft["draft_id"], "status": draft["status"]}


if __name__ == "__main__":
    mcp.run(transport="stdio", show_banner=False)
