"""Free Telegram Bot API helper: document uploads and 1-click HITL approval buttons.

Uses only httpx + a bot token from @BotFather (free). When TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID
are unset every function degrades cleanly to `{"sent": False, "configured": False}` so the app
runs fully offline without Telegram.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

from config import settings

log = logging.getLogger("payguard.telegram")

# Last getUpdates offset (local-dev long-poll helper). Passing offset = last_update_id + 1 to
# Telegram confirms earlier updates so repeated /api/telegram/poll calls never replay old ones.
_poll_offset: int | None = None

# Workspace routing tokens are 10 lowercase hex characters (see workspaces.workspace_token).
TOKEN_RE = re.compile(r"^[a-f0-9]{6,32}$")
_BINDINGS_LOCK = threading.RLock()
_BINDINGS_FILENAME = "telegram_bindings.json"
_BINDINGS_RETRIES = 25
_BINDINGS_RETRY_DELAY = 0.03


def _bindings_path() -> Path:
    """Global Telegram chat → workspace routing table (routing metadata only, no tenant data)."""
    return settings.data_path / _BINDINGS_FILENAME


def _read_bindings() -> dict[str, str]:
    path = _bindings_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except (FileNotFoundError, OSError):
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    chats = data.get("chats") if isinstance(data, dict) else None
    if not isinstance(chats, dict):
        return {}
    return {str(k): str(v) for k, v in chats.items() if k and v}


def _write_bindings(chats: dict[str, str]) -> None:
    path = _bindings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"chats": chats}, fh, ensure_ascii=False, indent=2)
            fh.flush()
        for attempt in range(_BINDINGS_RETRIES):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == _BINDINGS_RETRIES - 1:
                    raise
                time.sleep(_BINDINGS_RETRY_DELAY)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def bind_chat(chat_id: Any, workspace_id: str) -> None:
    """Remember which workspace a Telegram chat is currently operating on."""
    cid = str(chat_id or "").strip()
    wid = str(workspace_id or "").strip()
    if not cid or not wid:
        return
    with _BINDINGS_LOCK:
        chats = _read_bindings()
        if chats.get(cid) == wid:
            return
        chats[cid] = wid
        _write_bindings(chats)


def bound_workspace(chat_id: Any) -> str | None:
    cid = str(chat_id or "").strip()
    if not cid:
        return None
    with _BINDINGS_LOCK:
        return _read_bindings().get(cid)


def forget_chat_bindings(workspace_id: str) -> None:
    """Drop every chat bound to `workspace_id` (called when a workspace is deleted)."""
    wid = str(workspace_id or "").strip()
    if not wid:
        return
    with _BINDINGS_LOCK:
        chats = _read_bindings()
        remaining = {k: v for k, v in chats.items() if v != wid}
        if remaining != chats:
            _write_bindings(remaining)


def clear_chat_bindings() -> None:
    """Test helper: remove every stored chat binding."""
    with _BINDINGS_LOCK:
        try:
            _bindings_path().unlink()
        except OSError:
            pass


def parse_callback_data(data: str) -> tuple[str, str | None, str]:
    """Parse `approve:<draft_id>` (legacy) or `approve:<workspace_token>:<draft_id>`."""
    parts = str(data or "").split(":")
    if len(parts) == 3:
        action, token, draft_id = parts
        if TOKEN_RE.match(token or ""):
            return action.strip(), token.strip(), draft_id.strip()
        return action.strip(), None, ":".join(parts[1:]).strip()
    if len(parts) == 2:
        return parts[0].strip(), None, parts[1].strip()
    if len(parts) > 3:
        action, token, rest = parts[0], parts[1], ":".join(parts[2:])
        if TOKEN_RE.match(token or ""):
            return action.strip(), token.strip(), rest.strip()
        return action.strip(), None, ":".join(parts[1:]).strip()
    return (parts[0].strip() if parts else ""), None, ""


def _active_token() -> str | None:
    try:
        from workspaces import active_telegram_token

        return active_telegram_token()
    except Exception:
        return None


def _active_workspace_id() -> str | None:
    try:
        from workspaces import current_workspace

        ws = current_workspace()
        return ws.id if ws is not None else None
    except Exception:
        return None


def get_poll_offset() -> int | None:
    return _poll_offset


def set_poll_offset(offset: int | None) -> None:
    global _poll_offset
    _poll_offset = int(offset) if offset is not None else None


def _api_base() -> str:
    base = (settings.telegram_api_base or "https://api.telegram.org").rstrip("/")
    return f"{base}/bot{settings.telegram_bot_token}"


def send_message(
    text: str,
    *,
    chat_id: str | None = None,
    reply_markup: dict[str, Any] | None = None,
    parse_mode: str | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Send a Telegram message (optionally with an inline keyboard). Never raises."""
    if not settings.telegram_bot_token:
        return {"sent": False, "configured": False, "message_id": None, "error": "TELEGRAM_BOT_TOKEN is not configured"}
    target = str(chat_id or settings.telegram_chat_id or "").strip()
    if not target:
        return {"sent": False, "configured": False, "message_id": None, "error": "TELEGRAM_CHAT_ID is not configured"}
    payload: dict[str, Any] = {"chat_id": target, "text": (text or "")[:4000]}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    if parse_mode:
        payload["parse_mode"] = parse_mode
    try:
        r = httpx.post(f"{_api_base()}/sendMessage", json=payload, timeout=timeout)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        ok = r.status_code == 200 and bool(data.get("ok"))
        return {
            "sent": ok,
            "configured": True,
            "message_id": (data.get("result") or {}).get("message_id") if ok else None,
            "error": None if ok else (data.get("description") or f"HTTP {r.status_code}"),
        }
    except Exception as exc:
        log.warning("Telegram sendMessage failed: %s", exc)
        return {"sent": False, "configured": True, "message_id": None, "error": f"{type(exc).__name__}: {exc}"}


def answer_callback_query(callback_query_id: str, text: str = "", *, show_alert: bool = False) -> dict[str, Any]:
    if not settings.telegram_bot_token or not callback_query_id:
        return {"ok": False, "configured": bool(settings.telegram_bot_token)}
    try:
        r = httpx.post(
            f"{_api_base()}/answerCallbackQuery",
            json={"callback_query_id": callback_query_id, "text": text[:200], "show_alert": show_alert},
            timeout=8.0,
        )
        return {"ok": r.status_code == 200, "configured": True}
    except Exception as exc:
        return {"ok": False, "configured": True, "error": str(exc)}


def get_updates(offset: int | None = None, *, timeout: int = 0, limit: int = 20) -> list[dict[str, Any]]:
    """Long-poll / fetch pending updates (used for local dev without a public webhook)."""
    if not settings.telegram_bot_token:
        return []
    payload: dict[str, Any] = {"timeout": timeout, "limit": limit, "allowed_updates": ["message", "callback_query"]}
    if offset is not None:
        payload["offset"] = offset
    try:
        r = httpx.post(f"{_api_base()}/getUpdates", json=payload, timeout=(timeout + 10))
        data = r.json() if r.status_code == 200 else {}
        return list(data.get("result") or [])
    except Exception as exc:
        log.debug("Telegram getUpdates failed: %s", exc)
        return []


def download_file(file_id: str, *, timeout: float = 30.0) -> dict[str, Any]:
    """Resolve a Telegram file_id and download its bytes (documents, photos, voice notes)."""
    if not settings.telegram_bot_token:
        return {"ok": False, "error": "TELEGRAM_BOT_TOKEN is not configured"}
    try:
        r = httpx.get(f"{_api_base()}/getFile", params={"file_id": file_id}, timeout=timeout)
        data = r.json() if r.status_code == 200 else {}
        file_path = (data.get("result") or {}).get("file_path")
        if not file_path:
            return {"ok": False, "error": data.get("description") or "getFile failed"}
        base = (settings.telegram_api_base or "https://api.telegram.org").rstrip("/")
        fr = httpx.get(f"{base}/file/bot{settings.telegram_bot_token}/{file_path}", timeout=timeout)
        if fr.status_code != 200:
            return {"ok": False, "error": f"file download HTTP {fr.status_code}"}
        return {"ok": True, "bytes": fr.content, "file_path": file_path, "file_name": file_path.rsplit("/", 1)[-1]}
    except Exception as exc:
        log.warning("Telegram download_file failed: %s", exc)
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def webhook_secret_ok(header_value: str | None) -> bool:
    """Validate X-Telegram-Bot-Api-Secret-Token against the configured secret (if any)."""
    secret = (settings.telegram_webhook_secret or "").strip()
    if not secret:
        return True
    return (header_value or "") == secret


def chat_allowed(chat_id: Any) -> bool:
    """Allowlist check so random Telegram users cannot approve drafts."""
    allowed = settings.telegram_allowed_ids
    if not allowed:
        return False
    return str(chat_id) in allowed


def draft_keyboard(
    draft: dict[str, Any], *, case_no: str = "", workspace_token: str | None = None
) -> dict[str, Any]:
    """Inline keyboard: 1-tap Approve / Reject + WhatsApp deep link (HITL buttons).

    When the callback carries a workspace token (`approve:<token>:<draft_id>`), the bot can route
    the tap to the exact workspace that owns the draft even if several workspaces share one chat.
    """
    draft_id = str(draft.get("draft_id") or "")
    token = workspace_token if workspace_token is not None else _active_token()
    prefix = f"{token}:" if token else ""
    channel = str(draft.get("channel") or "EMAIL").upper()
    approve_label = "✅ Approve & Email via SMTP" if channel == "EMAIL" else "✅ Approve & Dispatch"
    rows: list[list[dict[str, Any]]] = [
        [
            {"text": approve_label, "callback_data": f"approve:{prefix}{draft_id}"},
            {"text": "❌ Reject", "callback_data": f"reject:{prefix}{draft_id}"},
        ]
    ]
    wa_url = draft.get("whatsapp_url")
    if channel == "WHATSAPP" and wa_url:
        rows.append([{"text": "📱 Open WhatsApp", "url": wa_url}])
    rows.append([{"text": "🔗 Open dashboard", "callback_data": f"open:{prefix}{draft_id}"}])
    return {"inline_keyboard": rows}


def format_pending_draft_message(draft: dict[str, Any], *, case_no: str = "") -> str:
    channel = "Email" if str(draft.get("channel")).upper() == "EMAIL" else "WhatsApp"
    lines = [
        "🛡️ PayGuard MSME — draft awaiting your approval",
        "",
        f"Case: {case_no or draft.get('case_no') or draft.get('case_id')}",
        f"Draft: {draft.get('draft_id')} · {channel} · {draft.get('milestone') or 'FOLLOW_UP'}",
        f"To: {draft.get('recipient') or '—'}",
    ]
    if draft.get("subject"):
        lines.append(f"Subject: {draft.get('subject')}")
    body = str(draft.get("body") or "")
    lines += ["", body[:900] + ("…" if len(body) > 900 else ""), "", "Nothing is sent until you tap Approve."]
    return "\n".join(lines)


def notify_pending_draft(
    draft: dict[str, Any], *, case_no: str = "", chat_id: str | None = None,
    workspace_token: str | None = None,
) -> dict[str, Any]:
    """Send a draft card with inline HITL buttons to the supplier's Telegram chat.

    Inside a workspace context the callback buttons automatically embed that workspace's routing
    token and the chat is bound to the workspace so later free-text commands resolve correctly.
    """
    if not settings.telegram_bot_token:
        return {"sent": False, "configured": False, "error": "Telegram not configured"}
    text = format_pending_draft_message(draft, case_no=case_no)
    token = workspace_token if workspace_token is not None else _active_token()
    markup = draft_keyboard(draft, case_no=case_no, workspace_token=token)
    res = send_message(text, chat_id=chat_id, reply_markup=markup)
    if res.get("sent"):
        ws_id = _active_workspace_id()
        target = str(chat_id or settings.telegram_chat_id or "").strip()
        if ws_id and target:
            try:
                bind_chat(target, ws_id)
            except Exception as exc:  # pragma: no cover - binding must never break notifications
                log.debug("Could not bind Telegram chat %s: %s", target, exc)
    return res


__all__ = [
    "send_message", "answer_callback_query", "get_updates", "download_file", "webhook_secret_ok",
    "chat_allowed", "draft_keyboard", "format_pending_draft_message", "notify_pending_draft",
    "get_poll_offset", "set_poll_offset", "parse_callback_data", "bind_chat", "bound_workspace",
    "forget_chat_bindings", "clear_chat_bindings", "TOKEN_RE",
]
