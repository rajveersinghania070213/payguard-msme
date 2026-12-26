"""Free e-mail transport: SMTP send + IMAP inbox reader using only the Python standard library.

Uses a Gmail / Outlook **app password** (free, no paid API). When SMTP is not configured,
`send_via_smtp` reports `configured=False` so the comms MCP server keeps its `mock-smtp` behaviour
and nothing leaves the machine.
"""
from __future__ import annotations

import email
import imaplib
import logging
import smtplib
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr, parsedate_to_datetime
from typing import Any

from config import settings

log = logging.getLogger("payguard.mail")


# ──────────────────────────────────────────────────────────────────────
# SMTP send
# ──────────────────────────────────────────────────────────────────────
def build_email_message(to: str, subject: str, body: str) -> EmailMessage:
    from_addr = settings.smtp_from_email or settings.smtp_username
    from_name = settings.smtp_from_name or from_addr
    msg = EmailMessage()
    msg["From"] = formataddr((from_name, from_addr))
    msg["To"] = to
    msg["Subject"] = subject or "Payment follow-up"
    domain = from_addr.split("@", 1)[1] if "@" in from_addr else None
    msg["Message-ID"] = make_msgid(domain=domain)
    msg.set_content(body or "")
    return msg


def send_via_smtp(to: str, subject: str, body: str, *, timeout: float = 20.0) -> dict[str, Any]:
    """
    Send an email through the configured SMTP server (STARTTLS 587 or SSL 465).

    Returns {"configured": False, "sent": False, "provider": "mock-smtp", "message_id": ...}
    when SMTP is not configured. Raises on a configured server that rejects/fails so the draft
    stays PENDING_APPROVAL for a retry.
    """
    recipient = (to or "").strip()
    if not recipient or "@" not in recipient or any(c in recipient for c in "\r\n"):
        raise ValueError("A valid buyer e-mail recipient is required for SMTP dispatch")
    if not settings.smtp_configured:
        return {
            "configured": False,
            "sent": False,
            "provider": "mock-smtp",
            "message_id": f"mock-smtp-{abs(hash((recipient, subject, body))) % 10**10}",
            "to": recipient,
        }
    msg = build_email_message(recipient, subject, body)
    host = settings.smtp_host
    port = int(settings.smtp_port or 587)
    if settings.smtp_use_ssl:
        server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=timeout)
    else:
        server = smtplib.SMTP(host, port, timeout=timeout)
    try:
        server.ehlo()
        if settings.smtp_use_tls and not settings.smtp_use_ssl:
            server.starttls()
            server.ehlo()
        server.login(settings.smtp_username, settings.smtp_password or "")
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            try:
                server.close()
            except Exception:
                pass
    return {
        "configured": True,
        "sent": True,
        "provider": "smtp",
        "message_id": msg["Message-ID"],
        "to": recipient,
        "smtp_host": host,
    }


# ──────────────────────────────────────────────────────────────────────
# IMAP inbox reader
# ──────────────────────────────────────────────────────────────────────
def _decode_header(value: Any) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(str(value))))
    except Exception:
        return str(value)


def _extract_body(msg: email.message.Message) -> str:
    """Prefer text/plain; fall back to de-tagged text/html. Never raises."""
    try:
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_disposition() == "attachment":
                    continue
                if part.get_content_type() == "text/plain":
                    raw = part.get_payload(decode=True) or b""
                    return raw.decode(part.get_content_charset() or "utf-8", errors="ignore").strip()
            for part in msg.walk():
                if part.get_content_type() == "text/html":
                    raw = part.get_payload(decode=True) or b""
                    html = raw.decode(part.get_content_charset() or "utf-8", errors="ignore")
                    return _strip_html(html)
            return ""
        raw = msg.get_payload(decode=True)
        if raw is None:
            return str(msg.get_payload() or "").strip()
        text = raw.decode(msg.get_content_charset() or "utf-8", errors="ignore")
        return _strip_html(text) if msg.get_content_type() == "text/html" else text.strip()
    except Exception as exc:  # pragma: no cover - malformed MIME
        log.debug("could not decode message body: %s", exc)
        return ""


def _strip_html(html: str) -> str:
    import re

    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?is)<br\s*/?>|</p>|</div>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _received_iso(date_header: str | None) -> str:
    if date_header:
        try:
            dt = parsedate_to_datetime(date_header)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
        except Exception:
            pass
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_rfc822(raw: bytes, *, uid: str = "") -> dict[str, Any]:
    """Turn a raw RFC-822 message into the comms-store inbound message shape."""
    msg = email.message_from_bytes(raw)
    sender_raw = _decode_header(msg.get("From", ""))
    sender_name, sender_addr = parseaddr(sender_raw)
    recipient_name, recipient_addr = parseaddr(_decode_header(msg.get("To", "")))
    subject = _decode_header(msg.get("Subject", ""))
    message_id = (msg.get("Message-ID") or "").strip().strip("<>") or f"imap-{uid or abs(hash(raw)) % 10**10}"
    return {
        "message_id": message_id,
        "uid": str(uid),
        "channel": "EMAIL",
        "sender": sender_addr or sender_raw,
        "sender_name": sender_name or "",
        "recipient": recipient_addr or "",
        "subject": subject,
        "body": _extract_body(msg),
        "received_at": _received_iso(msg.get("Date")),
        "source": "imap",
    }


def fetch_imap_inbox(
    *, limit: int | None = None, unread_only: bool = False, folder: str | None = None
) -> dict[str, Any]:
    """Fetch recent messages from the configured IMAP INBOX (free Gmail/Outlook app password)."""
    if not settings.imap_configured:
        return {"ok": False, "configured": False, "count": 0, "messages": [], "error": "IMAP is not configured"}
    host = settings.imap_host
    port = int(settings.imap_port or 993)
    box = folder or settings.imap_folder or "INBOX"
    max_n = int(limit or settings.imap_max_messages or 20)
    messages: list[dict[str, Any]] = []
    conn: imaplib.IMAP4 | None = None
    try:
        if settings.imap_use_ssl:
            conn = imaplib.IMAP4_SSL(host, port, timeout=20)
        else:
            conn = imaplib.IMAP4(host, port, timeout=20)
        conn.login(settings.imap_username, settings.imap_password or "")
        typ, _ = conn.select(box, readonly=True)
        if typ != "OK":
            return {"ok": False, "configured": True, "count": 0, "messages": [], "error": f"Could not select folder {box}"}
        criteria = "UNSEEN" if unread_only else "ALL"
        typ, data = conn.search(None, criteria)
        if typ != "OK":
            return {"ok": False, "configured": True, "count": 0, "messages": [], "error": "IMAP search failed"}
        ids = (data[0] or b"").split()
        # newest messages last in sequence order — take the tail up to limit
        for uid_bytes in ids[-max_n:]:
            uid = uid_bytes.decode("ascii", errors="ignore")
            typ, fetched = conn.fetch(uid_bytes, "(RFC822)")
            if typ != "OK" or not fetched:
                continue
            raw = next((part[1] for part in fetched if isinstance(part, tuple) and len(part) > 1 and part[1]), None)
            if not raw:
                continue
            parsed = parse_rfc822(raw, uid=uid)
            # Gmail/IMAP SEARCH returns sequence numbers; expose them as uid/seq for marking seen on triage
            parsed["imap_seq"] = uid
            messages.append(parsed)
        return {"ok": True, "configured": True, "count": len(messages), "messages": messages, "folder": box}
    except Exception as exc:
        log.warning("IMAP fetch failed: %s", exc)
        return {"ok": False, "configured": True, "count": 0, "messages": [], "error": f"{type(exc).__name__}: {exc}"}
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:
                pass


def mark_imap_seen_many(seqs: list[str] | tuple[str, ...] | set[str], *, folder: str | None = None) -> int:
    """Mark fetched messages as \\Seen in ONE IMAP session. Returns how many were flagged."""
    if not settings.imap_configured:
        return 0
    ordered = list(dict.fromkeys(str(s).strip() for s in (seqs or []) if str(s).strip()))
    if not ordered:
        return 0
    conn: imaplib.IMAP4 | None = None
    marked = 0
    try:
        if settings.imap_use_ssl:
            conn = imaplib.IMAP4_SSL(settings.imap_host, int(settings.imap_port or 993), timeout=15)
        else:
            conn = imaplib.IMAP4(settings.imap_host, int(settings.imap_port or 993), timeout=15)
        conn.login(settings.imap_username, settings.imap_password or "")
        typ, _ = conn.select(folder or settings.imap_folder or "INBOX", readonly=False)
        if typ != "OK":
            return 0
        for seq in ordered:
            try:
                typ, _ = conn.store(seq, "+FLAGS", "(\\Seen)")
                if typ == "OK":
                    marked += 1
            except Exception as exc:
                log.debug("could not mark IMAP message %s seen: %s", seq, exc)
        return marked
    except Exception as exc:
        log.debug("could not mark IMAP messages seen: %s", exc)
        return marked
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:
                pass


def mark_imap_seen(seq: str, *, folder: str | None = None) -> bool:
    """Mark a fetched message as \\Seen after it has been ingested, so the 15-min poll doesn't repeat it."""
    if not settings.imap_configured or not seq:
        return False
    return mark_imap_seen_many([str(seq)], folder=folder) >= 1


__all__ = [
    "build_email_message", "send_via_smtp", "parse_rfc822", "fetch_imap_inbox",
    "mark_imap_seen", "mark_imap_seen_many",
]
