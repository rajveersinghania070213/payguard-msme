"""Slice 2 tests — free MCP servers & dual-mode agents: SMTP send, IMAP parse, wa.me links,
Telegram HITL buttons, Tally XML + CSV import, and cached local-LLM extraction."""
from __future__ import annotations

import uuid
from pathlib import Path

import httpx
import pytest

from agents import model_factory
from agents.parsing import parse_document_multimodal
from config import settings
from mcp_servers import mail, store, tally, telegram
from mcp_servers.bridge import accounting_call, comms_call


def _uid() -> str:
    return uuid.uuid4().hex[:10]


# ──────────────────────────────────────────────────────────────────────
# Comms MCP: SMTP / wa.me / IMAP / Telegram
# ──────────────────────────────────────────────────────────────────────
def test_approve_email_uses_smtp_when_configured(monkeypatch):
    sent_msgs: list = []
    login_calls: list = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host, self.port = host, port

        def ehlo(self):
            pass

        def starttls(self):
            login_calls.append("starttls")

        def login(self, username, password):
            login_calls.append((username, password))

        def send_message(self, msg):
            sent_msgs.append(msg)

        def quit(self):
            pass

    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "smtp_host", "smtp.gmail.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_username", "supplier@example.com")
    monkeypatch.setattr(settings, "smtp_password", "app-password-16")
    monkeypatch.setattr(settings, "smtp_from_email", "supplier@example.com")
    monkeypatch.setattr(settings, "smtp_use_tls", True)
    monkeypatch.setattr(settings, "smtp_use_ssl", False)
    assert settings.smtp_configured is True

    draft = store.queue_draft(
        f"smtp-{_uid()}", channel="EMAIL", recipient="ap@buyer.example",
        subject="Payment reminder", body="Original body",
    )

    import asyncio

    res = asyncio.run(comms_call("approve_and_dispatch", {
        "draft_id": draft["draft_id"], "approved_by": "Amit (Founder)",
        "body": "Edited body with invoice details",
    }))
    assert res["provider"] == "smtp" and res["transport"] == "smtp"
    assert res["message"].startswith("Dispatched")
    assert res["message_id"] and res["message_id"].startswith("<")
    assert len(sent_msgs) == 1
    msg = sent_msgs[0]
    assert msg["To"] == "ap@buyer.example"
    assert "Edited body with invoice details" in msg.get_content()
    assert login_calls[0] == "starttls"
    assert login_calls[1] == ("supplier@example.com", "app-password-16")
    out = store.fetch_outbox(draft["case_id"])
    assert len(out) == 1 and out[0]["provider"] == "smtp" and out[0]["transport"] == "smtp"


def test_smtp_failure_keeps_draft_pending(monkeypatch):
    class FailingSMTP:
        def __init__(self, *a, **k):
            pass

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, u, p):
            raise OSError("535 authentication failed")

        def quit(self):
            pass

    monkeypatch.setattr(mail.smtplib, "SMTP", FailingSMTP)
    monkeypatch.setattr(settings, "smtp_host", "smtp.gmail.com")
    monkeypatch.setattr(settings, "smtp_username", "supplier@example.com")
    monkeypatch.setattr(settings, "smtp_password", "wrong")
    monkeypatch.setattr(settings, "smtp_from_email", "supplier@example.com")
    monkeypatch.setattr(settings, "smtp_use_tls", True)
    monkeypatch.setattr(settings, "smtp_use_ssl", False)

    draft = store.queue_draft(
        f"smtp-fail-{_uid()}", channel="EMAIL", recipient="ap@buyer.example",
        subject="Reminder", body="Body",
    )
    import asyncio

    with pytest.raises(Exception):
        asyncio.run(comms_call("approve_and_dispatch", {"draft_id": draft["draft_id"]}))
    assert (store.get_draft(draft["draft_id"]) or {}).get("status") == "PENDING_APPROVAL"
    assert store.fetch_outbox(draft["case_id"]) == []


def test_approve_whatsapp_returns_wa_me_link(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    draft = store.queue_draft(
        f"wa-{_uid()}", channel="WHATSAPP", recipient="+91 98765 43210",
        subject="WhatsApp", body="Namaste, invoice SG/INV/1 is due on 31-12-2026. Please confirm.",
    )
    import asyncio

    res = asyncio.run(comms_call("approve_and_dispatch", {"draft_id": draft["draft_id"]}))
    assert res["provider"] == "mock-whatsapp-business-api"
    assert res["transport"] == "wa.me"
    assert res["whatsapp_url"].startswith("https://wa.me/919876543210?text=")
    assert "Namaste%2C%20invoice" in res["whatsapp_url"]
    out = store.fetch_outbox(draft["case_id"])
    assert out and out[0]["whatsapp_url"] == res["whatsapp_url"]

    link = asyncio.run(comms_call("build_whatsapp_link", {"phone": "9876543210", "message": "Hello"}))
    assert link["ok"] is True and link["url"] == "https://wa.me/919876543210?text=Hello"


def test_imap_inbox_parse_rfc822_and_mcp_tool(monkeypatch):
    raw = (
        b"From: Accounts Payable <ap@buyer.example>\r\n"
        b"To: supplier@example.com\r\n"
        b"Subject: Re: Invoice SG/INV/2026-27/0187\r\n"
        b"Date: Tue, 22 Dec 2026 10:30:00 +0530\r\n"
        b"Message-ID: <reply-001@buyer.example>\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
        b"GRN 2026/88412 posted and invoice booked under SAP 5100892341. "
        b"Payment scheduled on 30/12/2026.\r\n"
    )

    class FakeIMAP:
        def __init__(self, host, port, timeout=None):
            self.host, self.port = host, port

        def login(self, username, password):
            assert username == "supplier@example.com" and password == "app-password"
            return ("OK", [b"Logged in"])

        def select(self, box, readonly=True):
            return ("OK", [b"1"])

        def search(self, charset, criteria):
            return ("OK", [b"1"])

        def fetch(self, msg_id, spec):
            return ("OK", [(b"1 (RFC822 {%d}" % len(raw), raw), b")"])

        def logout(self):
            return ("BYE", [b"bye"])

    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setattr(settings, "imap_host", "imap.gmail.com")
    monkeypatch.setattr(settings, "imap_port", 993)
    monkeypatch.setattr(settings, "imap_username", "supplier@example.com")
    monkeypatch.setattr(settings, "imap_password", "app-password")
    monkeypatch.setattr(settings, "imap_use_ssl", True)
    assert settings.imap_configured is True

    parsed = mail.parse_rfc822(raw, uid="1")
    assert parsed["sender"] == "ap@buyer.example" and parsed["sender_name"] == "Accounts Payable"
    assert parsed["subject"] == "Re: Invoice SG/INV/2026-27/0187"
    assert "GRN 2026/88412 posted" in parsed["body"]
    assert parsed["message_id"] == "reply-001@buyer.example"

    out = mail.fetch_imap_inbox(limit=5)
    assert out["ok"] is True and out["count"] == 1
    assert out["messages"][0]["subject"].startswith("Re: Invoice")

    import asyncio

    tool = asyncio.run(comms_call("fetch_inbox_messages", {"limit": 5}))
    assert tool["ok"] is True and tool["count"] == 1


def test_imap_unconfigured_is_graceful(monkeypatch):
    monkeypatch.setattr(settings, "imap_host", "")
    monkeypatch.setattr(settings, "imap_username", "")
    monkeypatch.setattr(settings, "imap_password", None)
    out = mail.fetch_imap_inbox()
    assert out["ok"] is False and out["configured"] is False and out["messages"] == []


def test_telegram_message_and_hitl_keyboard(monkeypatch):
    calls: list[dict] = []

    class FakeResp:
        status_code = 200
        headers = {"content-type": "application/json"}

        def json(self):
            return {"ok": True, "result": {"message_id": 77}}

    def fake_post(url, json=None, timeout=None, **kw):
        calls.append({"url": url, "json": json})
        return FakeResp()

    monkeypatch.setattr(telegram.httpx, "post", fake_post)
    monkeypatch.setattr(settings, "telegram_bot_token", "123:ABC")
    monkeypatch.setattr(settings, "telegram_chat_id", "999")
    monkeypatch.setattr(settings, "telegram_allowed_chat_ids", "999,111")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "s3cret")

    res = telegram.send_message("hello")
    assert res["sent"] is True and res["message_id"] == 77
    assert calls[0]["url"] == "https://api.telegram.org/bot123:ABC/sendMessage"

    draft = {
        "draft_id": "FU-2026-0009", "case_no": "PG-2026-001", "channel": "WHATSAPP",
        "recipient": "919876543210", "milestone": "PRE_DUE_DATE", "subject": "WhatsApp",
        "body": "Invoice due soon", "whatsapp_url": "https://wa.me/919876543210?text=Invoice%20due%20soon",
    }
    sent = telegram.notify_pending_draft(draft, case_no="PG-2026-001")
    assert sent["sent"] is True
    payload = calls[-1]["json"]
    assert payload["chat_id"] == "999"
    kb = payload["reply_markup"]["inline_keyboard"]
    flat = [b for row in kb for b in row]
    approve_btn = next(b for b in flat if b["callback_data"] == "approve:FU-2026-0009")
    reject_btn = next(b for b in flat if b["callback_data"] == "reject:FU-2026-0009")
    assert "Approve" in approve_btn["text"] and "Reject" in reject_btn["text"]
    assert any(b.get("url", "").startswith("https://wa.me/") for b in flat)
    assert telegram.chat_allowed("999") and not telegram.chat_allowed("666")
    assert telegram.webhook_secret_ok("s3cret") and not telegram.webhook_secret_ok("wrong")


def test_telegram_unconfigured_returns_not_sent(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", None)
    res = telegram.send_message("hi")
    assert res["sent"] is False and res["configured"] is False


# ──────────────────────────────────────────────────────────────────────
# Accounting MCP: Tally XML + CSV inbox
# ──────────────────────────────────────────────────────────────────────
def test_tally_xml_sync_and_fallback(monkeypatch):
    posted: list[bytes] = []

    class FakeResp:
        status_code = 200
        text = "<RESPONSE><CREATED>1</CREATED></RESPONSE>"

    def fake_post(url, content=None, headers=None, timeout=None, **kw):
        posted.append(content or b"")
        return FakeResp()

    monkeypatch.setattr(tally.httpx, "post", fake_post)
    monkeypatch.setattr(settings, "tally_enabled", True)
    monkeypatch.setattr(settings, "tally_xml_url", "http://localhost:9000")
    monkeypatch.setattr(settings, "tally_company_name", "Shree Ganesh Polyfab Pvt Ltd")
    xml = tally.build_sales_voucher_xml(
        invoice_number="SG/INV/2026-27/0187", buyer_name="Bharat Retail Ltd", amount=737500.0,
    )
    assert "<TALLYREQUEST>Import Data</TALLYREQUEST>" in xml
    assert "<VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>" in xml
    assert "737500.00" in xml and "SG/INV/2026-27/0187" in xml

    import asyncio

    res = asyncio.run(accounting_call("sync_sales_invoices", {
        "case_id": f"tally-{_uid()}", "invoice_number": "SG/INV/2026-27/0187",
        "buyer_name": "Bharat Retail Ltd", "amount": 737500.0, "provider": "tally_prime",
    }))
    assert res["status"] == "SYNCED" and res["transport"] == "tally-xml"
    assert res["voucher_no"].startswith("TALLY-SL")
    assert len(posted) == 1 and b"TALLYREQUEST" in posted[0]

    # Gateway unreachable → graceful fallback to local mock ledger
    def fail_post(*a, **k):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(tally.httpx, "post", fail_post)
    res2 = asyncio.run(accounting_call("sync_sales_invoices", {
        "case_id": f"tally-fb-{_uid()}", "invoice_number": "SG/INV/2",
        "buyer_name": "Bharat Retail Ltd", "amount": 1000.0, "provider": "tally_prime",
    }))
    assert res2["status"] == "SYNCED" and res2["transport"] == "mock-ledger"
    assert "Tally XML unavailable" in res2["message"] and res2["tally_error"]


def test_csv_parse_and_preview_tool(tmp_path: Path):
    csv_file = tmp_path / "sales_register.csv"
    csv_file.write_text(
        "Invoice No;Party Name;Amount;Provider;Case No\n"
        "SG/INV/2026-27/0187;Bharat Retail Ltd;7,37,500.00;Tally;PG-2026-001\n"
        "SG/INV/2026-27/0201;Metro Packaging;108560;Zoho Books;\n",
        encoding="utf-8",
    )
    rows = tally.parse_accounting_csv(csv_file)
    assert len(rows) == 2
    assert rows[0]["invoice_number"] == "SG/INV/2026-27/0187"
    assert rows[0]["buyer_name"] == "Bharat Retail Ltd"
    assert rows[0]["amount"] == 737500.0
    assert rows[0]["provider"] == "tally_prime"
    assert rows[0]["case_no"] == "PG-2026-001"
    assert rows[1]["provider"] == "zoho_books"

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert tally.scan_accounting_csv_dir(empty_dir) == []

    import asyncio

    prev = asyncio.run(accounting_call("preview_csv_invoices", {"csv_dir": str(tmp_path)}))
    assert prev["count"] == 2 and "invoice_number" in prev["expected_columns"]


# ──────────────────────────────────────────────────────────────────────
# Local LLM extraction through model_factory with cache
# ──────────────────────────────────────────────────────────────────────
def test_local_mode_document_extraction_uses_cache(monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "local")
    monkeypatch.setattr(settings, "ai_cache_enabled", True)
    monkeypatch.setattr(type(settings), "ollama_reachable", lambda self, **kw: True)
    calls = {"n": 0}

    def fake_local(tier, prompt, schema_cls, system_instruction, timeout_s):
        calls["n"] += 1
        return {
            "doc_type": "TAX_INVOICE",
            "invoice_number": "SG/INV/LOCAL/001",
            "invoice_date": "2026-12-01",
            "total_value": 1180.0,
            "taxable_value": 1000.0,
            "line_items": [],
        }, 1

    monkeypatch.setattr(model_factory, "_local_generate", fake_local)
    text = f"TAX INVOICE no SG/INV/LOCAL/001 total 1180 unique-{_uid()}"
    first = parse_document_multimodal("TAX_INVOICE", raw_text=text)
    second = parse_document_multimodal("TAX_INVOICE", raw_text=text)
    assert first["method"] == f"ollama:{settings.ollama_fast_model}"
    assert first["parsed"]["invoice_number"] == "SG/INV/LOCAL/001"
    assert first["parsed"]["total_value"] == 1180.0
    assert "cache hit" not in first["warnings"]
    assert second["method"] == first["method"]
    assert "cache hit" in second["warnings"]
    assert calls["n"] == 1
    monkeypatch.setattr(settings, "ai_mode", "offline")
