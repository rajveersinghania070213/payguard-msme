"""Telegram bot update processor — free document uploads + 1-click HITL approval buttons.

Supports (per workspace, multi-tenant safe):
  • callback_query `approve:<token>:<draft_id>` / `reject:<token>:<draft_id>` / `open:<token>:<draft_id>`
    (legacy `approve:<draft_id>` is still accepted and routed by chat binding / draft ownership)
  • message document/photo with caption containing case_no or invoice_number → upload + ingest
  • message voice note → optional local faster-whisper transcription → buyer-reply triage
  • `/start <workspace-code>` to link this chat to a workspace, `/pending`, `/help`

Every inbound update is restricted to `TELEGRAM_ALLOWED_CHAT_IDS` (defaults to TELEGRAM_CHAT_ID).
When several workspaces exist, an unlinked chat is asked to `/start <workspace-code>`; the code is
shown in the PayGuard dashboard (Automations card) and embedded in every draft notification button.
"""
from __future__ import annotations

import asyncio
import logging
import re
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from mcp_servers import store, telegram
from schemas import AnalyzeReplyRequest, ApproveRequest, RejectRequest
from services.approvals import approve_draft, list_pending_approvals, reject_draft
from services.cases import add_uploaded_documents
from services.errors import ConflictError, NotFoundError
from services.ingestion import ingest_case
from services.replies import analyze_reply
from services.repo import load_all_cases
from workspaces import (
    WorkspaceContext,
    active_voice_dir,
    current_workspace,
    open_session,
    workspace_by_id,
    workspace_by_token,
    workspace_scope,
)

log = logging.getLogger("payguard.telegram_bot")

_CAPTION_TOKEN_RE = re.compile(r"(?:^|[\s(])([a-f0-9]{10})(?=$|[\s),.;])")


def _chat_id(update: dict[str, Any]) -> str:
    cq = update.get("callback_query")
    if cq:
        msg = cq.get("message") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") is not None:
            return str(chat["id"])
        return str(cq.get("from", {}).get("id") or "")
    msg = update.get("message") or update.get("edited_message") or {}
    return str((msg.get("chat") or {}).get("id") or "")


async def _reply(chat_id: str, text: str, reply_markup: dict[str, Any] | None = None) -> dict[str, Any]:
    # Telegram HTTP calls use blocking httpx; keep the API event loop free.
    return await asyncio.to_thread(
        telegram.send_message, text, chat_id=chat_id or None, reply_markup=reply_markup,
    )


async def _answer(chat_id: str, cq_id: str, text: str) -> dict[str, Any]:
    return await asyncio.to_thread(telegram.answer_callback_query, cq_id, text)


def _workspace_label(ws: WorkspaceContext | None) -> str:
    if ws is None:
        return "PayGuard workspace"
    return ws.company or ws.name or ws.email or f"Workspace {ws.id[:8]}"


def _find_case_by_caption(cases: list, caption: str):
    hay = (caption or "").lower()
    if not hay:
        return None
    for c in cases:
        inv = (c.invoice_number or "").strip().lower()
        if inv and inv in hay:
            return c
    for c in cases:
        cno = (c.case_no or "").strip().lower()
        if cno and cno in hay:
            return c
    return None


def _ws_has_draft(ws: WorkspaceContext, draft_id: str) -> bool:
    try:
        with workspace_scope(ws):
            return store.get_draft(draft_id) is not None
    except Exception:
        return False


def _start_token(msg: dict[str, Any]) -> str | None:
    """For `/start <code>` / `/bind <code>` messages return the code argument."""
    text = (msg.get("text") or "").strip()
    if not text:
        return None
    parts = text.split()
    if len(parts) >= 2 and parts[0].split("@")[0].lower() in ("/start", "/bind"):
        arg = parts[1].strip().lower()
        if re.match(r"^[a-z0-9_-]{4,32}$", arg):
            return arg
    return None


def _caption_token(msg: dict[str, Any]) -> str | None:
    caption = (msg.get("caption") or "").lower()
    if not caption:
        return None
    m = _CAPTION_TOKEN_RE.search(caption)
    return m.group(1) if m else None


async def resolve_update_workspace(update: dict[str, Any], chat_id: str) -> tuple[WorkspaceContext | None, str | None]:
    """Resolve which workspace a Telegram update belongs to.

    Returns `(workspace, hint)` where hint is a reason code when nothing could be resolved.
    Order: explicit token in callback data / `/start <code>` / caption → chat binding →
    draft ownership search (for callbacks) → unique workspace on this deployment.
    """
    from workspaces import list_workspaces

    cq = update.get("callback_query")
    msg = update.get("message") or update.get("edited_message") or {}

    explicit_token: str | None = None
    draft_id: str | None = None
    if cq is not None:
        _action, tok, draft_id = telegram.parse_callback_data(str(cq.get("data") or ""))
        explicit_token = tok or None
    if explicit_token:
        ws = await workspace_by_token(explicit_token)
        if ws is None:
            return None, "unknown_workspace_code"
        try:
            telegram.bind_chat(chat_id, ws.id)
        except Exception:
            pass
        return ws, None

    if msg:
        start_tok = _start_token(msg)
        if start_tok:
            ws = await workspace_by_token(start_tok)
            if ws is None:
                return None, "unknown_workspace_code"
            try:
                telegram.bind_chat(chat_id, ws.id)
            except Exception:
                pass
            return ws, None
        cap_tok = _caption_token(msg)
        if cap_tok:
            ws = await workspace_by_token(cap_tok)
            if ws is not None:
                try:
                    telegram.bind_chat(chat_id, ws.id)
                except Exception:
                    pass
                return ws, None

    bound: WorkspaceContext | None = None
    bound_id = telegram.bound_workspace(chat_id)
    if bound_id:
        try:
            bound = await workspace_by_id(bound_id)
        except Exception:
            bound = None

    if cq is not None and draft_id:
        owners: list[WorkspaceContext] = []
        for cand in await list_workspaces():
            if _ws_has_draft(cand, draft_id):
                owners.append(cand)
        if len(owners) == 1:
            ws = owners[0]
            try:
                telegram.bind_chat(chat_id, ws.id)
            except Exception:
                pass
            return ws, None
        if bound is not None and any(o.id == bound.id for o in owners):
            return bound, None
        if len(owners) > 1:
            return None, "ambiguous_draft"
        if bound is not None:
            return bound, None
        workspaces = await list_workspaces()
        if len(workspaces) == 1:
            return workspaces[0], None
        return None, "no_binding"

    if bound is not None:
        return bound, None

    workspaces = await list_workspaces()
    if len(workspaces) == 1:
        try:
            telegram.bind_chat(chat_id, workspaces[0].id)
        except Exception:
            pass
        return workspaces[0], None
    if not workspaces:
        return None, "no_workspace"
    return None, "no_binding"


async def _handle_callback(
    ws: WorkspaceContext | None, session: AsyncSession, chat_id: str, cq: dict[str, Any]
) -> dict[str, Any]:
    data = str(cq.get("data") or "")
    cq_id = str(cq.get("id") or "")
    action, token, draft_id = telegram.parse_callback_data(data)
    if token and ws is not None and token != ws.token:
        await _answer(chat_id, cq_id, "Workspace mismatch")
        return {"ok": False, "action": action, "error": "workspace token mismatch"}
    if not draft_id or action not in ("approve", "reject", "open"):
        await _answer(chat_id, cq_id, "Unknown action")
        return {"ok": False, "action": action, "error": "unknown callback action"}

    if action == "open":
        await _answer(chat_id, cq_id, "Opening in dashboard")
        rec = store.get_draft(draft_id) or {}
        url = f"{settings.dashboard_url.rstrip('/')}"
        text = (
            f"🔗 Draft {draft_id} — open the PayGuard dashboard to review/edit:\n{url}\n"
            f"Case ID: {rec.get('case_id') or '—'}"
        )
        await _reply(chat_id, text)
        return {"ok": True, "action": "open", "draft_id": draft_id, "dashboard_url": url}

    if action == "approve":
        try:
            res = await approve_draft(session, draft_id, ApproveRequest(approved_by=f"Telegram:{chat_id}"))
        except Exception as exc:  # noqa: BLE001 - report every failure back to the chat
            await _answer(chat_id, cq_id, "Could not approve")
            await _reply(chat_id, f"⚠️ Could not approve {draft_id}: {str(exc)[:300]}")
            return {"ok": False, "action": "approve", "draft_id": draft_id, "error": str(exc)}
        dispatch = res.get("dispatch") or {}
        await _answer(chat_id, cq_id, "Approved & dispatched")
        provider = dispatch.get("provider") or "comms"
        lines = [
            f"✅ Approved & dispatched {draft_id}",
            f"Channel: {res['draft'].get('channel')} → {res['draft'].get('recipient')}",
            f"Provider: {provider} ({dispatch.get('transport') or 'default'})",
        ]
        wa = dispatch.get("whatsapp_url")
        if wa:
            lines.append(f"WhatsApp link: {wa}")
        if dispatch.get("message_id"):
            lines.append(f"Message-ID: {dispatch['message_id']}")
        await _reply(chat_id, "\n".join(lines))
        return {"ok": True, "action": "approve", "draft_id": draft_id, "dispatch": dispatch}

    # reject
    try:
        res = await reject_draft(session, draft_id, RejectRequest(reason=f"Rejected via Telegram by {chat_id}"))
    except Exception as exc:  # noqa: BLE001
        await _answer(chat_id, cq_id, "Could not reject")
        await _reply(chat_id, f"⚠️ Could not reject {draft_id}: {str(exc)[:300]}")
        return {"ok": False, "action": "reject", "draft_id": draft_id, "error": str(exc)}
    await _answer(chat_id, cq_id, "Rejected")
    await _reply(chat_id, f"🗑️ Rejected draft {draft_id}. It can never be dispatched.")
    return {"ok": True, "action": "reject", "draft_id": draft_id}


async def _handle_document(
    ws: WorkspaceContext | None, session: AsyncSession, chat_id: str, msg: dict[str, Any]
) -> dict[str, Any]:
    doc = msg.get("document") or None
    caption = msg.get("caption") or ""
    if doc:
        file_id = doc.get("file_id")
        file_name = doc.get("file_name") or f"telegram_{uuid.uuid4().hex[:8]}"
        mime = doc.get("mime_type") or "application/octet-stream"
    else:
        photos = msg.get("photo") or []
        largest = photos[-1] if photos else {}
        file_id = largest.get("file_id")
        file_name = f"telegram_photo_{uuid.uuid4().hex[:8]}.jpg"
        mime = "image/jpeg"
    if not file_id:
        await _reply(chat_id, "⚠️ No file found in that message.")
        return {"ok": False, "action": "upload", "error": "missing file_id"}

    cases = await load_all_cases(session)
    case = _find_case_by_caption(cases, caption)
    if case is None:
        await _reply(
            chat_id,
            "📎 Please include the case number (e.g. PG-2026-002) or invoice number in the caption "
            "so I know which invoice this document belongs to.",
        )
        return {"ok": False, "action": "upload", "error": "no matching case in caption"}

    dl = await asyncio.to_thread(telegram.download_file, str(file_id))
    if not dl.get("ok"):
        await _reply(chat_id, f"⚠️ Could not download the file from Telegram: {dl.get('error')}")
        return {"ok": False, "action": "upload", "case_no": case.case_no, "error": dl.get("error")}

    try:
        await add_uploaded_documents(session, case, [{
            "file_name": dl.get("file_name") or file_name,
            "content": dl["bytes"],
            "mime_type": mime,
            "doc_type": None,
        }])
        out = await ingest_case(session, case, source="telegram", live_override=False)
        verdict = out.get("verdict") or (out.get("match_report") or {}).get("verdict") or "—"
        blockers = out.get("blocker_codes") or []
        lines = [
            f"📥 Uploaded {dl.get('file_name') or file_name} to {case.case_no}.",
            f"3-way match verdict: {verdict}",
        ]
        if blockers:
            lines.append(f"Open blockers: {', '.join(blockers[:6])}")
        lines.append(f"{settings.dashboard_url.rstrip('/')}")
        await _reply(chat_id, "\n".join(lines))
        return {
            "ok": True, "action": "upload", "case_id": case.id, "case_no": case.case_no,
            "file_name": dl.get("file_name") or file_name, "verdict": verdict, "blockers": blockers,
        }
    except Exception as exc:
        log.warning("Telegram document ingest failed: %s", exc)
        await _reply(chat_id, f"⚠️ Upload failed: {str(exc)[:300]}")
        return {"ok": False, "action": "upload", "case_no": case.case_no, "error": str(exc)}


async def _handle_voice(
    ws: WorkspaceContext | None, session: AsyncSession, chat_id: str, msg: dict[str, Any]
) -> dict[str, Any]:
    voice = msg.get("voice") or msg.get("audio") or {}
    file_id = voice.get("file_id")
    if not file_id:
        await _reply(chat_id, "⚠️ No voice note found.")
        return {"ok": False, "action": "voice", "error": "missing file_id"}
    from agents import voice as voice_mod

    dl = await asyncio.to_thread(telegram.download_file, str(file_id))
    if not dl.get("ok"):
        await _reply(chat_id, f"⚠️ Could not download the voice note: {dl.get('error')}")
        return {"ok": False, "action": "voice", "error": dl.get("error")}
    path = active_voice_dir()
    dest = path / f"voice_{uuid.uuid4().hex[:10]}.ogg"
    dest.write_bytes(dl["bytes"])
    tr = await asyncio.to_thread(voice_mod.transcribe_audio, dest)
    if not tr.get("ok"):
        await _reply(
            chat_id,
            "🎙️ Voice note received, but local transcription is unavailable "
            f"({tr.get('error')}). Install faster-whisper or send the buyer reply as text.",
        )
        return {"ok": False, "action": "voice", "error": tr.get("error"), "transcribed": False}

    caption = msg.get("caption") or ""
    cases = await load_all_cases(session)
    case = _find_case_by_caption(cases, caption)
    if case is None:
        await _reply(chat_id, f"📝 Transcript: “{tr['text']}”\nInclude the case/invoice number in the caption to triage it.")
        return {"ok": True, "action": "voice", "transcribed": True, "transcript": tr["text"], "triage": False}
    out = await analyze_reply(session, case, AnalyzeReplyRequest(message=tr["text"], channel="WHATSAPP"))
    brief = out.get("analysis") or {}
    await _reply(
        chat_id,
        f"🎙️ Transcript triaged for {case.case_no}: "
        f"{'dispute ' + str(brief.get('dispute_kind')) if brief.get('dispute_detected') else 'no dispute detected'}.",
    )
    return {
        "ok": True, "action": "voice", "transcribed": True, "transcript": tr["text"],
        "case_id": case.id, "case_no": case.case_no, "dispute_detected": brief.get("dispute_detected"),
        "dispute_kind": brief.get("dispute_kind"),
    }


async def _process_in_workspace(
    ws: WorkspaceContext | None,
    session: AsyncSession,
    update: dict[str, Any],
    *,
    live_override: bool | None = None,
) -> dict[str, Any]:
    """Handle one update with the caller's session already bound to `ws`'s database."""
    chat_id = _chat_id(update)

    cq = update.get("callback_query")
    if cq is not None:
        return await _handle_callback(ws, session, chat_id, cq)

    msg = update.get("message") or update.get("edited_message") or {}
    if not msg:
        return {"ok": False, "ignored": True, "reason": "no callback_query or message in update"}

    if msg.get("document") or msg.get("photo"):
        return await _handle_document(ws, session, chat_id, msg)
    if msg.get("voice") or msg.get("audio"):
        return await _handle_voice(ws, session, chat_id, msg)

    text = (msg.get("text") or "").strip()
    cmd = text.split()[0].split("@")[0].lower() if text else ""
    label = _workspace_label(ws)

    if cmd in ("/start", "/bind") and len(text.split()) >= 2:
        await _reply(
            chat_id,
            f"✅ Telegram linked to your workspace: {label}.\n"
            "• /pending — list drafts awaiting approval\n"
            "• Send a document/photo with the case or invoice number in the caption\n"
            f"• Dashboard: {settings.dashboard_url}",
        )
        return {"ok": True, "action": "linked", "workspace_id": ws.id if ws else None}

    if cmd in ("/pending", "/approvals"):
        pending = await list_pending_approvals(session)
        if not pending:
            await _reply(chat_id, "✅ No drafts pending approval.")
            return {"ok": True, "action": "pending", "count": 0}
        lines = [f"🛡️ {len(pending)} draft(s) awaiting approval in {label}:"]
        for d in pending[:10]:
            lines.append(f"• {d.get('draft_id')} · {d.get('case_no') or d.get('case_id')} · {d.get('channel')} → {d.get('recipient')}")
        # Send each pending draft card to THIS chat (not just the default chat) so any allowlisted
        # approver can tap Approve/Reject. Buttons embed this workspace's routing token.
        for d in pending[:5]:
            await asyncio.to_thread(
                telegram.notify_pending_draft, d,
                case_no=str(d.get("case_no") or ""), chat_id=chat_id,
                workspace_token=ws.token if ws is not None else None,
            )
        if len(pending) > 5:
            await _reply(chat_id, "\n".join(lines[:6]) + f"\n…and {len(pending) - 5} more.")
        return {"ok": True, "action": "pending", "count": len(pending), "draft_ids": [d.get("draft_id") for d in pending]}

    if cmd in ("/start", "/help", ""):
        link_hint = ""
        if ws is not None:
            link_hint = f"• Linked workspace: {label}\n• To relink another workspace: /start {ws.token} (code changes per workspace)\n"
        await _reply(
            chat_id,
            "🛡️ PayGuard MSME bot\n"
            f"{link_hint}"
            "• /pending — list drafts awaiting approval\n"
            "• Send a document/photo with the case or invoice number in the caption to upload + run the 3-way match\n"
            "• Approve/reject drafts with the inline buttons (strict HITL — nothing is sent without your tap)\n"
            f"• Dashboard: {settings.dashboard_url}",
        )
        return {"ok": True, "action": "help"}

    # Simple text shortcut: "approve/smtp/send FU-2026-0001"
    m = re.match(r"^(approve|send)\s+(FU-[A-Za-z0-9-]+)$", text, flags=re.I)
    if m:
        draft_id = m.group(2).upper()
        prefix = f"{ws.token}:" if ws is not None else ""
        return await _handle_callback(ws, session, chat_id, {"id": "", "data": f"approve:{prefix}{draft_id}"})

    await _reply(chat_id, "I didn't understand that. Send /help for commands.")
    return {"ok": True, "action": "text", "text": text[:200]}


async def dispatch_telegram_update(
    update: dict[str, Any], *, live_override: bool | None = None
) -> dict[str, Any]:
    """Entry point for webhook / polling: validates the chat allowlist, routes to the owning
    workspace, opens that workspace's DB session and processes the update. Never raises."""
    chat_id = _chat_id(update)
    if not telegram.chat_allowed(chat_id):
        return {"ok": False, "ignored": True, "reason": "chat not in TELEGRAM_ALLOWED_CHAT_IDS", "chat_id": chat_id}

    try:
        ws, hint = await resolve_update_workspace(update, chat_id)
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("Telegram workspace resolution failed: %s", exc)
        ws, hint = None, "resolution_error"

    if ws is None:
        msg = update.get("message") or update.get("edited_message") or {}
        if hint == "unknown_workspace_code":
            await _reply(
                chat_id,
                "⚠️ Unknown workspace code. Open PayGuard → Automations to copy your Telegram code, "
                "then send /start <code>.",
            )
            return {"ok": False, "action": "start", "reason": "unknown workspace code", "chat_id": chat_id}
        if update.get("callback_query"):
            cq = update["callback_query"]
            if cq.get("id"):
                try:
                    await _answer(chat_id, str(cq.get("id")), "Workspace not linked")
                except Exception:
                    pass
        await _reply(
            chat_id,
            "🔗 This chat isn't linked to a single workspace yet.\n"
            "Send /start <workspace-code> (copy the code from PayGuard → Automations) to link it.",
        )
        return {"ok": False, "ignored": True, "reason": f"no workspace resolved ({hint or 'none'})", "chat_id": chat_id}

    try:
        with workspace_scope(ws):
            async with open_session(ws) as session:
                result = await _process_in_workspace(ws, session, update, live_override=live_override)
    except Exception as exc:  # pragma: no cover - keep Telegram webhook 200 so updates aren't retried forever
        log.warning("Telegram update processing failed for workspace %s: %s", ws.id, exc)
        return {"ok": False, "workspace_id": ws.id, "error": f"{type(exc).__name__}: {exc}"}
    if isinstance(result, dict):
        result.setdefault("workspace_id", ws.id)
    return result


async def process_telegram_update(
    session: AsyncSession, update: dict[str, Any], *, live_override: bool | None = None
) -> dict[str, Any]:
    """Legacy entry point: process `update` against the active workspace bound to `session`."""
    chat_id = _chat_id(update)
    if not telegram.chat_allowed(chat_id):
        return {"ok": False, "ignored": True, "reason": "chat not in TELEGRAM_ALLOWED_CHAT_IDS", "chat_id": chat_id}
    return await _process_in_workspace(current_workspace(), session, update, live_override=live_override)


__all__ = ["process_telegram_update", "dispatch_telegram_update", "resolve_update_workspace"]
