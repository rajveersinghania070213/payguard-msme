"""IMAP inbox triage service (free Gmail/Outlook app password; runs from APScheduler every N minutes).

Fetches unread buyer replies, matches them to a PayGuard case (invoice number / case no / buyer AP
e-mail), stores them in the comms store with their original Message-ID, and runs the
DisputeAndAcceptanceAgent triage (or deterministic fallback). Drafts created are PENDING_APPROVAL only.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from mcp_servers import mail, store
from models import InvoiceCase
from schemas import AnalyzeReplyRequest
from services.replies import analyze_reply
from services.repo import load_all_cases

log = logging.getLogger("payguard.inbox")


def match_case_for_message(cases: list[InvoiceCase], msg: dict[str, Any]) -> tuple[InvoiceCase | None, str]:
    sender = (msg.get("sender") or "").strip().lower()
    hay = f"{msg.get('subject') or ''}\n{msg.get('body') or ''}".lower()
    # 1) invoice number mentioned anywhere in subject/body
    for c in cases:
        inv = (c.invoice_number or "").strip().lower()
        if inv and inv in hay:
            return c, "invoice_number"
    # 2) PayGuard case number mentioned
    for c in cases:
        cno = (c.case_no or "").strip().lower()
        if cno and cno in hay:
            return c, "case_no"
    # 3) buyer AP e-mail address
    if sender:
        for c in cases:
            ap = (c.buyer.ap_email or "").strip().lower() if c.buyer else ""
            if ap and (ap == sender or ap in sender or sender in ap):
                return c, "buyer_email"
    return None, ""


def _already_seen(case: InvoiceCase, message_id: str) -> bool:
    """True only when this inbound Message-ID was fully TRIAGED and persisted.

    Merely being staged in the comms store (or an unprocessed ThreadMessage row) is not enough:
    if triage fails mid-way the IMAP message stays unseen and the next poll retries it cleanly.
    """
    if not message_id:
        return False
    for t in case.thread_messages:
        if (
            t.direction == "INBOUND"
            and str((t.extracted or {}).get("message_id") or "") == message_id
            and bool(t.processed)
        ):
            return True
    return False


def _stable_message_id(msg: dict[str, Any]) -> str:
    raw = str(msg.get("message_id") or "").strip()
    if raw:
        return raw
    basis = "\x1f".join(str(msg.get(k) or "") for k in ("sender", "subject", "body", "received_at", "imap_seq"))
    return f"imap-{hashlib.sha1(basis.encode('utf-8', errors='ignore')).hexdigest()[:16]}"


async def sync_inbox_to_cases(
    session: AsyncSession,
    *,
    messages: list[dict[str, Any]] | None = None,
    limit: int | None = None,
    unread_only: bool = True,
    mark_seen: bool = False,
    live_override: bool | None = None,
) -> dict[str, Any]:
    """
    Ingest inbox messages into matching cases and triage them.

    Pass `messages=[...]` to inject messages (tests / manual replay) without IMAP. Otherwise IMAP
    is queried when configured; if not configured returns `configured=False, processed=[]`.
    """
    configured = bool(settings.imap_configured)
    source = "injected" if messages is not None else "imap"
    if messages is None:
        if not configured:
            return {
                "ok": False, "configured": False, "source": source, "polled": 0, "matched": 0,
                "processed": [], "skipped": [], "note": "IMAP is not configured (set IMAP_HOST/USERNAME/PASSWORD)",
            }
        try:
            fetched = await asyncio.to_thread(
                mail.fetch_imap_inbox,
                limit=limit or settings.imap_max_messages or 20,
                unread_only=unread_only,
                folder=None,
            )
        except Exception as exc:  # pragma: no cover - fetch helper normally catches
            fetched = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        if not fetched.get("ok"):
            return {
                "ok": False, "configured": True, "source": source, "polled": 0, "matched": 0,
                "processed": [], "skipped": [], "error": fetched.get("error"),
            }
        messages = fetched.get("messages") or []

    cases = await load_all_cases(session)
    processed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    matched_count = 0
    to_mark_seen: list[str] = []

    def _mark_later(msg: dict[str, Any]) -> None:
        seq = msg.get("imap_seq")
        if source == "imap" and mark_seen and seq:
            to_mark_seen.append(str(seq))

    for msg in messages:
        message_id = _stable_message_id(msg)
        case, how = match_case_for_message(cases, msg)
        if case is None:
            skipped.append({
                "reason": "no matching case", "message_id": message_id,
                "subject": msg.get("subject"), "sender": msg.get("sender"),
            })
            # Mark irrelevant / unmatched mail seen too, otherwise a noisy inbox fills the unread
            # window and newer buyer replies can be starved from the 15-minute poll.
            _mark_later(msg)
            continue
        matched_count += 1
        case_id, case_no = case.id, case.case_no
        if _already_seen(case, message_id):
            skipped.append({"reason": "already processed", "message_id": message_id, "case_no": case_no})
            _mark_later(msg)
            continue
        try:
            recipient = (case.supplier.contact_email if case.supplier else "") or settings.imap_username or ""
            await asyncio.to_thread(store.add_thread_message, case.id, {
                "message_id": message_id or None,
                "thread_id": f"thr-{case.id}",
                "channel": "EMAIL",
                "direction": "INBOUND",
                "sender": msg.get("sender") or "",
                "sender_name": msg.get("sender_name") or "",
                "recipient": recipient,
                "subject": msg.get("subject") or "",
                "body": msg.get("body") or "",
                "received_at": msg.get("received_at") or store.now_iso(),
                "source": "imap",
            })
            # Per-message savepoint: if triage raises after partially writing rows, only THIS
            # message's changes are rolled back; earlier messages in the batch are kept.
            async with session.begin_nested():
                out = await analyze_reply(
                    session, case, AnalyzeReplyRequest(message=None, channel="EMAIL"), live_override=live_override
                )
            brief = out.get("analysis") or {}
            draft_row = out.get("draft")
            processed.append({
                "case_id": case_id,
                "case_no": case_no,
                "invoice_number": case.invoice_number,
                "message_id": message_id,
                "subject": msg.get("subject"),
                "matched_by": how,
                "dispute_detected": brief.get("dispute_detected"),
                "dispute_kind": brief.get("dispute_kind"),
                "facts": {
                    k: (brief.get("facts") or {}).get(k)
                    for k in ("grn_number", "grn_date", "sap_booking_id", "expected_payment_date")
                },
                "draft_id": getattr(draft_row, "draft_id", None),
                "mode": out.get("mode"),
            })
            _mark_later(msg)
        except Exception as exc:  # keep polling other messages; leave this mail unseen for retry
            log.warning("Inbox triage failed for %s: %s", message_id, exc)
            try:
                # Undo the store staging too, so a retry starts from a clean slate. The DB
                # savepoint above already rolled back any partial ThreadMessage/facts rows.
                await asyncio.to_thread(store.delete_thread_message, case_id, message_id)
            except Exception as clean_exc:  # pragma: no cover - defensive
                log.debug("Could not clean up staged store message %s: %s", message_id, clean_exc)
            skipped.append({
                "reason": f"error: {type(exc).__name__}: {str(exc)[:160]}",
                "message_id": message_id, "case_no": case_no,
            })
            # Rolling back the savepoint expires the loaded ORM graph; reload it inside the async
            # context so the remaining messages in this batch (and _already_seen) see fresh rows.
            try:
                cases = await load_all_cases(session)
            except Exception as reload_exc:  # pragma: no cover - DB unavailable: stop polling cleanly
                log.warning("Could not reload cases after triage failure: %s", reload_exc)
                break

    await session.flush()
    # Flip \Seen only after the triage work is persisted; failed messages stay unseen so the next
    # poll retries them. Unmatched / already-processed mail is flagged so it cannot starve the poll.
    marked_seen = 0
    if source == "imap" and mark_seen and configured and to_mark_seen:
        seqs = list(dict.fromkeys(to_mark_seen))
        try:
            marked_seen = int(await asyncio.to_thread(mail.mark_imap_seen_many, seqs))
        except Exception as exc:  # pragma: no cover - best effort, never fail the poll
            log.debug("Could not mark IMAP messages seen in batch: %s", exc)
            for seq in seqs:
                try:
                    if await asyncio.to_thread(mail.mark_imap_seen, seq):
                        marked_seen += 1
                except Exception as inner:
                    log.debug("Could not mark IMAP message %s seen: %s", seq, inner)
    return {
        "ok": True,
        "configured": configured,
        "source": source,
        "polled": len(messages),
        "matched": matched_count,
        "processed_count": len(processed),
        "marked_seen": marked_seen,
        "processed": processed,
        "skipped": skipped,
    }


_MATCH_RANK = {"invoice_number": 3, "case_no": 2, "buyer_email": 1}


async def poll_imap_all_workspaces(
    *,
    limit: int | None = None,
    unread_only: bool = True,
    mark_seen: bool = True,
    live_override: bool | None = None,
) -> dict[str, Any]:
    """Fetch unread IMAP mail ONCE and route each message to exactly one workspace.

    Multi-tenant isolation rules for a shared supplier mailbox:
      • A message is assigned to the workspace whose case matches most specifically
        (invoice number > case no > buyer AP email).
      • If several workspaces tie for the best match the message is treated as ambiguous: it is
        never shown to any tenant (marked seen only so it cannot starve the unread window).
      • Unmatched mail (newsletters etc.) is flagged \\Seen after all workspaces are checked.
      • Matched mail is flagged \\Seen only AFTER that workspace's triage persisted; a failed
        triage leaves it unseen so the next poll retries it.
      • Mail arriving before anyone has a workspace is left untouched.
    """
    from workspaces import WorkspaceContext, list_workspaces, open_session, workspace_scope

    if not settings.imap_configured:
        return {
            "ok": False, "configured": False, "source": "imap", "polled": 0, "matched": 0,
            "processed": [], "processed_count": 0, "skipped": [], "marked_seen": 0,
            "note": "IMAP is not configured (set IMAP_HOST/USERNAME/PASSWORD)",
        }
    try:
        fetched = await asyncio.to_thread(
            mail.fetch_imap_inbox,
            limit=limit or settings.imap_max_messages or 20,
            unread_only=unread_only,
            folder=None,
        )
    except Exception as exc:  # pragma: no cover - fetch helper normally catches
        fetched = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if not fetched.get("ok"):
        return {
            "ok": False, "configured": True, "source": "imap", "polled": 0, "matched": 0,
            "processed": [], "processed_count": 0, "skipped": [], "marked_seen": 0,
            "error": fetched.get("error"),
        }
    messages: list[dict[str, Any]] = list(fetched.get("messages") or [])
    workspaces = await list_workspaces()
    if not workspaces:
        # Nobody has claimed a workspace yet — leave the mailbox untouched for the first user.
        return {
            "ok": True, "configured": True, "source": "imap", "polled": len(messages),
            "matched": 0, "processed": [], "processed_count": 0,
            "skipped": [
                {"reason": "no workspace exists yet", "message_id": _stable_message_id(m), "subject": m.get("subject")}
                for m in messages
            ],
            "marked_seen": 0, "workspaces": 0,
        }

    # Load each workspace's cases once (within its own scope/session).
    ws_cases: list[tuple[WorkspaceContext, list[InvoiceCase]]] = []
    for ws in workspaces:
        with workspace_scope(ws):
            async with open_session(ws) as session:
                ws_cases.append((ws, await load_all_cases(session)))

    assignments: dict[str, list[dict[str, Any]]] = {ws.id: [] for ws in workspaces}
    skipped: list[dict[str, Any]] = []
    seen_seq: list[str] = []
    matched_total = 0

    def _queue_seen(msg: dict[str, Any]) -> None:
        seq = msg.get("imap_seq")
        if mark_seen and seq:
            seen_seq.append(str(seq))

    for msg in messages:
        mid = _stable_message_id(msg)
        best_rank = 0
        winners: list[WorkspaceContext] = []
        for ws, cases in ws_cases:
            case, how = match_case_for_message(cases, msg)
            if case is None:
                continue
            rank = _MATCH_RANK.get(how, 0)
            if rank > best_rank:
                best_rank, winners = rank, [ws]
            elif rank == best_rank:
                winners.append(ws)
        if not winners:
            # Unmatched everywhere → drain so newsletters can never starve the unread window.
            _queue_seen(msg)
            skipped.append({
                "reason": "no matching case", "message_id": mid,
                "subject": msg.get("subject"), "sender": msg.get("sender"),
            })
            continue
        if len(winners) > 1:
            # Same specificity in several workspaces: never leak; skip & drain.
            _queue_seen(msg)
            skipped.append({
                "reason": "ambiguous workspace match", "message_id": mid,
                "subject": msg.get("subject"), "sender": msg.get("sender"),
                "workspaces": [w.id for w in winners],
            })
            continue
        matched_total += 1
        assignments[winners[0].id].append(msg)

    processed: list[dict[str, Any]] = []
    per_workspace: list[dict[str, Any]] = []
    for ws in workspaces:
        msgs = assignments.get(ws.id) or []
        if not msgs:
            continue
        try:
            with workspace_scope(ws):
                async with open_session(ws) as session:
                    out = await sync_inbox_to_cases(
                        session, messages=msgs, mark_seen=False, live_override=live_override,
                    )
        except Exception as exc:  # one workspace's failure must not drop other workspaces' mail
            log.warning("Inbox routing failed for workspace %s: %s", ws.id, exc)
            skipped.append({"reason": f"error: {type(exc).__name__}: {str(exc)[:160]}", "workspace_id": ws.id})
            continue
        per_workspace.append({
            "workspace_id": ws.id,
            "polled": out.get("polled", 0),
            "matched": out.get("matched", 0),
            "processed_count": out.get("processed_count", 0),
        })
        ws_skipped = out.get("skipped") or []
        processed.extend({**p, "workspace_id": ws.id} for p in (out.get("processed") or []))
        skipped.extend({**s, "workspace_id": ws.id} for s in ws_skipped)
        failed_ids = {
            s.get("message_id") for s in ws_skipped
            if str(s.get("reason") or "").startswith(("error:", "inbox error"))
        }
        for m in msgs:
            if _stable_message_id(m) in failed_ids:
                continue  # leave unseen so the next poll retries this message
            _queue_seen(m)

    marked_seen = 0
    seqs = list(dict.fromkeys(seen_seq))
    if seqs:
        try:
            marked_seen = int(await asyncio.to_thread(mail.mark_imap_seen_many, seqs))
        except Exception as exc:  # pragma: no cover - best effort, never fail the poll
            log.debug("Could not mark IMAP messages seen in batch: %s", exc)
            for seq in seqs:
                try:
                    if await asyncio.to_thread(mail.mark_imap_seen, seq):
                        marked_seen += 1
                except Exception as inner:
                    log.debug("Could not mark IMAP message %s seen: %s", seq, inner)

    return {
        "ok": True,
        "configured": True,
        "source": "imap",
        "polled": len(messages),
        "matched": matched_total,
        "processed_count": len(processed),
        "marked_seen": marked_seen,
        "processed": processed,
        "skipped": skipped,
        "workspaces": len(workspaces),
        "per_workspace": per_workspace,
    }


__all__ = ["match_case_for_message", "sync_inbox_to_cases", "poll_imap_all_workspaces"]
