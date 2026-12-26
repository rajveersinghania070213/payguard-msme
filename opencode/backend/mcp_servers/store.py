"""
File-backed mock integration stores used by the MCP servers.

Both the comms MCP subprocess (spawned by ADK's McpToolset) and the FastAPI backend
(in-process FastMCP Client) read/write the same JSON files under settings.data_path.
Writes are atomic (temp file + os.replace) and guarded by a process-level lock.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from config import settings
from workspaces import active_data_dir

_LOCK = threading.RLock()
# Windows: another process (comms MCP subprocess) or a file scanner may briefly hold a JSON store
# open; os.replace / read then fails with PermissionError. Retry a few times before giving up.
_FS_RETRIES = 25
_FS_RETRY_DELAY = 0.03


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def comms_path() -> Path:
    # Routed to the active workspace (falls back to settings.data_path outside a request scope).
    return active_data_dir() / "comms_store.json"


def accounting_path() -> Path:
    return active_data_dir() / "accounting_store.json"


def _default_comms() -> dict[str, Any]:
    return {"threads": [], "drafts": [], "outbox": [], "counter": 0}


def _default_accounting() -> dict[str, Any]:
    return {"invoices": [], "counter": 0}


def _read(path: Path, default_factory: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    if not path.exists():
        return default_factory()
    raw: str | None = None
    for attempt in range(_FS_RETRIES):
        try:
            raw = path.read_text(encoding="utf-8")
            break
        except FileNotFoundError:
            return default_factory()
        except PermissionError:
            # Brief sharing violation — do NOT treat as "empty store" (a reset would wipe data).
            if attempt == _FS_RETRIES - 1:
                raise
            time.sleep(_FS_RETRY_DELAY)
        except OSError:
            if attempt == _FS_RETRIES - 1:
                return default_factory()
            time.sleep(_FS_RETRY_DELAY)
    if raw is None:
        return default_factory()
    try:
        data = json.loads(raw)
        base = default_factory()
        if isinstance(data, dict):
            for key in base:
                if key in data:
                    base[key] = data[key]
        return base
    except Exception:
        return default_factory()


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique temp name per writer so two processes never fight over the same .tmp file.
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, ensure_ascii=False, indent=2))
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        for attempt in range(_FS_RETRIES):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == _FS_RETRIES - 1:
                    raise
                time.sleep(_FS_RETRY_DELAY)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _mutate(path: Path, default_factory: Callable[[], dict[str, Any]], fn: Callable[[dict[str, Any]], Any]) -> Any:
    with _LOCK:
        data = _read(path, default_factory)
        result = fn(data)
        _write(path, data)
        return result


# ──────────────────────────────────────────────────────────────────────
# Comms store (email / WhatsApp)
# ──────────────────────────────────────────────────────────────────────
def read_comms() -> dict[str, Any]:
    with _LOCK:
        return _read(comms_path(), _default_comms)


def add_thread_message(case_id: str | int, message: dict[str, Any]) -> dict[str, Any]:
    """Add an inbound buyer reply to the mock mailbox / WhatsApp store (dedup by message_id)."""
    cid = str(case_id)

    def _apply(data: dict[str, Any]) -> dict[str, Any]:
        msg_id = str(message.get("message_id") or f"msg-{len(data['threads']) + 1:04d}")
        for existing in data["threads"]:
            if str(existing.get("case_id")) == cid and existing.get("message_id") == msg_id:
                return existing
        rec = {
            "message_id": msg_id,
            "case_id": cid,
            "thread_id": message.get("thread_id") or f"thr-{cid}",
            "channel": (message.get("channel") or "EMAIL").upper(),
            "direction": message.get("direction", "INBOUND"),
            "sender": message.get("sender", ""),
            "sender_name": message.get("sender_name", ""),
            "recipient": message.get("recipient", ""),
            "subject": message.get("subject", ""),
            "body": message.get("body", ""),
            "received_at": message.get("received_at") or now_iso(),
            "source": "mock-gmail-whatsapp",
        }
        data["threads"].append(rec)
        return rec

    return _mutate(comms_path(), _default_comms, _apply)


def delete_thread_message(case_id: str | int, message_id: str) -> bool:
    """Remove a staged inbound message from the comms store (used to roll back a failed triage)."""
    cid = str(case_id)
    mid = str(message_id or "")
    if not mid:
        return False

    def _apply(data: dict[str, Any]) -> bool:
        before = len(data["threads"])
        data["threads"] = [
            t for t in data["threads"]
            if not (str(t.get("case_id")) == cid and str(t.get("message_id") or "") == mid)
        ]
        return len(data["threads"]) != before

    return bool(_mutate(comms_path(), _default_comms, _apply))


def fetch_threads(case_id: str | int, include_outbound: bool = False) -> list[dict[str, Any]]:
    cid = str(case_id)
    data = read_comms()
    out = [
        m for m in data["threads"]
        if str(m.get("case_id")) == cid and (include_outbound or m.get("direction", "INBOUND") == "INBOUND")
    ]
    out.sort(key=lambda m: str(m.get("received_at") or ""))
    return out


def queue_draft(
    case_id: str | int,
    *,
    channel: str,
    recipient: str,
    subject: str,
    body: str,
    milestone: str = "POST_DELIVERY",
    ai_rationale: str = "",
    evidence_refs: list[str] | None = None,
    linked_dispute_kind: str | None = None,
    model_used: str | None = None,
) -> dict[str, Any]:
    """Persist an outbound draft. ALWAYS PENDING_APPROVAL — there is no send path here."""
    cid = str(case_id)
    channel = (channel or "EMAIL").upper()
    if channel not in ("EMAIL", "WHATSAPP"):
        raise ValueError("channel must be EMAIL or WHATSAPP")
    if not (subject or "").strip() and channel == "EMAIL":
        raise ValueError("subject is required for EMAIL drafts")
    if not (body or "").strip():
        raise ValueError("body cannot be empty")

    def _apply(data: dict[str, Any]) -> dict[str, Any]:
        data["counter"] = int(data.get("counter", 0)) + 1
        year = datetime.now().year
        draft_id = f"FU-{year}-{data['counter']:04d}"
        rec = {
            "draft_id": draft_id,
            "case_id": cid,
            "channel": channel,
            "recipient": recipient,
            "subject": subject or "Payment status enquiry",
            "body": body,
            "milestone": milestone or "POST_DELIVERY",
            "status": "PENDING_APPROVAL",
            "ai_rationale": ai_rationale or "",
            "evidence_refs": evidence_refs or [],
            "linked_dispute_kind": linked_dispute_kind,
            "model_used": model_used,
            "edited_by_human": False,
            "created_at": now_iso(),
            "approved_at": None,
            "sent_at": None,
        }
        data["drafts"].append(rec)
        return rec

    return _mutate(comms_path(), _default_comms, _apply)


def get_draft(draft_id: str) -> dict[str, Any] | None:
    for d in read_comms().get("drafts", []):
        if d.get("draft_id") == draft_id:
            return d
    return None


def find_pending_draft(
    case_id: str | int,
    *,
    milestone: str | None = None,
    linked_dispute_kind: str | None = None,
    channel: str | None = None,
) -> dict[str, Any] | None:
    """Return an existing PENDING_APPROVAL draft for the case matching optional filters (latest first)."""
    cid = str(case_id)
    matches = []
    for d in read_comms().get("drafts", []):
        if str(d.get("case_id")) != cid or d.get("status") != "PENDING_APPROVAL":
            continue
        if milestone and d.get("milestone") != milestone:
            continue
        if linked_dispute_kind is not None and (d.get("linked_dispute_kind") or None) != (linked_dispute_kind or None):
            continue
        if channel and d.get("channel") != channel.upper():
            continue
        matches.append(d)
    if not matches:
        return None
    matches.sort(key=lambda d: str(d.get("created_at") or ""), reverse=True)
    return matches[0]


def delete_draft(draft_id: str) -> bool:
    """Remove a draft (used to clean duplicate drafts created in a single agent run)."""

    def _apply(data: dict[str, Any]) -> bool:
        before = len(data["drafts"])
        data["drafts"] = [d for d in data["drafts"] if d.get("draft_id") != draft_id]
        return len(data["drafts"]) != before

    return _mutate(comms_path(), _default_comms, _apply)


def list_drafts(case_id: str | int | None = None) -> list[dict[str, Any]]:
    drafts = read_comms().get("drafts", [])
    if case_id is not None:
        drafts = [d for d in drafts if str(d.get("case_id")) == str(case_id)]
    return sorted(drafts, key=lambda d: str(d.get("created_at") or ""), reverse=True)


def approve_and_dispatch(
    draft_id: str,
    approved_by: str = "Supplier (Founder)",
    subject: str | None = None,
    body: str | None = None,
    dispatch_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    HITL gate: only a PENDING_APPROVAL draft can be dispatched, and only through this explicit
    approval call (not exposed to any ADK agent toolset). Applies human edits then marks SENT.
    `dispatch_meta` records transport details (smtp / mock-smtp, message_id, whatsapp_url).
    """

    def _apply(data: dict[str, Any]) -> dict[str, Any]:
        draft = next((d for d in data["drafts"] if d.get("draft_id") == draft_id), None)
        if draft is None:
            raise ValueError(f"Unknown draft_id: {draft_id}")
        if draft["status"] != "PENDING_APPROVAL":
            raise ValueError(f"Draft {draft_id} is not pending approval (status={draft['status']})")
        changed = False
        if subject is not None and subject.strip() and subject != draft["subject"]:
            draft["subject"] = subject.strip()
            changed = True
        if body is not None and body.strip() and body != draft["body"]:
            draft["body"] = body
            changed = True
        ts = now_iso()
        meta = dict(dispatch_meta or {})
        if not meta.get("provider"):
            meta["provider"] = "mock-smtp" if draft["channel"] == "EMAIL" else "mock-whatsapp-business-api"
        draft["status"] = "SENT"
        draft["approved_at"] = ts
        draft["sent_at"] = ts
        draft["edited_by_human"] = changed
        draft["approved_by"] = approved_by
        draft["dispatch"] = meta
        outbound = {
            "message_id": f"out-{draft_id}",
            "draft_id": draft_id,
            "case_id": draft["case_id"],
            "channel": draft["channel"],
            "recipient": draft["recipient"],
            "subject": draft["subject"],
            "body": draft["body"],
            "milestone": draft.get("milestone"),
            "status": "SENT",
            "approved_by": approved_by,
            "edited_by_human": changed,
            "sent_at": ts,
        }
        outbound.update(meta)
        outbound["provider"] = meta.get("provider") or (
            "mock-smtp" if draft["channel"] == "EMAIL" else "mock-whatsapp-business-api"
        )
        data["outbox"].append(outbound)
        return draft

    return _mutate(comms_path(), _default_comms, _apply)


def reject_draft(draft_id: str, reason: str = "") -> dict[str, Any]:
    def _apply(data: dict[str, Any]) -> dict[str, Any]:
        draft = next((d for d in data["drafts"] if d.get("draft_id") == draft_id), None)
        if draft is None:
            raise ValueError(f"Unknown draft_id: {draft_id}")
        if draft["status"] != "PENDING_APPROVAL":
            raise ValueError(f"Draft {draft_id} cannot be rejected (status={draft['status']})")
        draft["status"] = "REJECTED"
        draft["rejected_at"] = now_iso()
        draft["rejection_reason"] = reason
        return draft

    return _mutate(comms_path(), _default_comms, _apply)


def fetch_outbox(case_id: str | int | None = None) -> list[dict[str, Any]]:
    out = read_comms().get("outbox", [])
    if case_id is not None:
        out = [m for m in out if str(m.get("case_id")) == str(case_id)]
    return list(out)


def delete_threads_for_case(case_id: str | int) -> None:
    def _apply(data: dict[str, Any]) -> None:
        data["threads"] = [m for m in data["threads"] if str(m.get("case_id")) != str(case_id)]

    _mutate(comms_path(), _default_comms, _apply)


def delete_drafts_for_case(case_id: str | int) -> None:
    def _apply(data: dict[str, Any]) -> None:
        data["drafts"] = [d for d in data["drafts"] if str(d.get("case_id")) != str(case_id)]

    _mutate(comms_path(), _default_comms, _apply)


def delete_outbox_for_case(case_id: str | int) -> None:
    def _apply(data: dict[str, Any]) -> None:
        data["outbox"] = [m for m in data["outbox"] if str(m.get("case_id")) != str(case_id)]

    _mutate(comms_path(), _default_comms, _apply)


def delete_case_artifacts(case_id: str | int) -> None:
    """Remove every comms-store artifact belonging to a case (used when resetting/seed-resetting a case)."""
    def _apply(data: dict[str, Any]) -> None:
        cid = str(case_id)
        data["threads"] = [m for m in data["threads"] if str(m.get("case_id")) != cid]
        data["drafts"] = [d for d in data["drafts"] if str(d.get("case_id")) != cid]
        data["outbox"] = [m for m in data["outbox"] if str(m.get("case_id")) != cid]

    _mutate(comms_path(), _default_comms, _apply)


def reset_comms(keep_threads: bool = False) -> None:
    def _apply(data: dict[str, Any]) -> None:
        threads = data.get("threads", []) if keep_threads else []
        data.clear()
        data.update({"threads": threads, "drafts": [], "outbox": [], "counter": 0})

    _mutate(comms_path(), _default_comms, _apply)


# ──────────────────────────────────────────────────────────────────────
# Accounting store (Tally Prime / Zoho Books mock)
# ──────────────────────────────────────────────────────────────────────
_PROVIDERS = {
    "tally_prime": {"display": "Tally Prime", "prefix": "TALLY-SL"},
    "zoho_books": {"display": "Zoho Books", "prefix": "ZOHO-INV"},
}


def sync_invoice(
    *,
    case_id: str,
    invoice_number: str,
    buyer_name: str,
    amount: float,
    provider: str = "tally_prime",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    provider = (provider or "tally_prime").strip().lower()
    if provider not in _PROVIDERS:
        raise ValueError("provider must be 'tally_prime' or 'zoho_books'")
    meta = _PROVIDERS[provider]

    def _apply(data: dict[str, Any]) -> dict[str, Any]:
        for existing in data["invoices"]:
            if existing["case_id"] == str(case_id) and existing["provider"] == provider:
                existing["idempotent"] = True
                return existing
        data["counter"] = int(data.get("counter", 0)) + 1
        voucher_no = f"{meta['prefix']}/{datetime.now().year}-{(datetime.now().year + 1) % 100:02d}/{data['counter']:04d}"
        ledgers = {
            "tally_prime": {
                "voucher_type": "Sales",
                "sales_ledger": "Sales Accounts – MSME Supplies",
                "party_ledger": f"Sundry Debtors – {buyer_name or 'Buyer'}",
                "gst_ledger": "Output IGST / CGST / SGST",
            },
            "zoho_books": {
                "voucher_type": "Invoice",
                "sales_ledger": "Sales – Domestic",
                "party_ledger": f"Accounts Receivable – {buyer_name or 'Buyer'}",
                "gst_ledger": "GST Output",
            },
        }[provider]
        rec = {
            "case_id": str(case_id),
            "provider": provider,
            "provider_display": meta["display"],
            "voucher_no": voucher_no,
            "external_id": voucher_no.replace("/", "-"),
            "invoice_number": invoice_number,
            "buyer_name": buyer_name,
            "amount": round(float(amount or 0), 2),
            "ledgers": ledgers,
            "status": "SYNCED",
            "accounting_status": "BOOKED" if provider == "tally_prime" else "AUTHORISED",
            "synced_at": now_iso(),
            "idempotent": False,
        }
        if extra:
            rec.update(extra)
        data["invoices"].append(rec)
        return rec

    return _mutate(accounting_path(), _default_accounting, _apply)


def list_synced_invoices(provider: str | None = None) -> list[dict[str, Any]]:
    inv = read_accounting().get("invoices", [])
    if provider:
        inv = [i for i in inv if i.get("provider") == provider]
    return [dict(i) for i in inv]


def read_accounting() -> dict[str, Any]:
    with _LOCK:
        return _read(accounting_path(), _default_accounting)


def reset_accounting() -> None:
    def _apply(data: dict[str, Any]) -> None:
        data.clear()
        data.update(_default_accounting())

    _mutate(accounting_path(), _default_accounting, _apply)
