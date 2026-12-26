"""Slice 3 tests — FastAPI endpoints for free channels + automation (Telegram HITL webhook,
wa.me deep links, daily MSMED follow-up scan, IMAP triage poll, CSV inbox import, APScheduler)."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "ai_mode", "offline")
    from main import app

    with TestClient(app) as c:
        yield c


def seed(client: TestClient, **overrides) -> dict:
    body = {"reset": True, "ingest": True, "live": False, **overrides}
    r = client.post("/api/seed", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def case_by_no(client: TestClient, case_no: str) -> dict:
    for c in client.get("/api/cases").json()["cases"]:
        if c["case_no"] == case_no:
            return c
    raise AssertionError(f"case {case_no} not found")


def _draft(client: TestClient, case_id: int, *, channel: str = "EMAIL", milestone: str = "MID_CYCLE") -> dict:
    r = client.post(f"/api/cases/{case_id}/draft-followup", json={"milestone": milestone, "channel": channel})
    assert r.status_code == 200, r.text
    return r.json()["draft"]


# ──────────────────────────────────────────────────────────────────────
# Dashboard / integrations expose free stack + AI mode
# ──────────────────────────────────────────────────────────────────────
def test_dashboard_and_integrations_expose_ai_and_free_transports(client):
    seed(client)
    dash = client.get("/api/dashboard").json()
    ai = dash["ai"]
    assert ai["provider"] == "offline" and ai["mode"] == "offline"
    assert ai["live_ai_enabled"] is False
    assert ai["ollama_fast_model"] and ai["free_stack"]
    assert any("Ollama" in item for item in ai["free_stack"])

    ov = client.get("/api/integrations").json()
    assert ov["ai"]["framework"].startswith("Google ADK")
    assert ov["ai"]["provider"] == "offline" and ov["ai"]["provider_label"]
    comms = ov["communications"]["transports"]
    assert comms["email"]["send"] == "mock-smtp" and comms["email"]["smtp_configured"] is False
    assert comms["whatsapp"]["delivery_mode"] == "wa_me_deeplink" and comms["whatsapp"]["cost"] == "free"
    assert comms["inbox"]["configured"] is False and comms["inbox"]["poll_minutes"] == 15
    assert "telegram" in comms and comms["telegram"]["hitl_buttons"] is True
    acc = ov["accounting"]["transports"]
    assert "tally_xml" in acc and "csv_inbox" in acc and acc["mock_ledger"]["enabled"] is True
    auto = ov["automation"]
    assert auto["enabled"] is False and auto["planned"]["daily_followup_scan"]["cadence_days"] == [7, 25, 38, 43]
    assert auto["planned"]["imap_inbox_poll"]["interval_minutes"] == 15


def test_automation_status_endpoint(client):
    seed(client)
    r = client.get("/api/automation/status")
    assert r.status_code == 200
    st = r.json()
    assert st["enabled"] is False and st["running"] is False
    assert st["timezone"] == "Asia/Kolkata"
    assert st["planned"]["daily_followup_scan"]["cadence"] == {
        "7": "POST_DELIVERY", "25": "MID_CYCLE", "38": "PRE_DUE_DATE", "43": "STATUTORY_THRESHOLD",
    }
    integ = st["integrations"]
    assert integ["ai_provider"] == "offline" and integ["csv_watcher_enabled"] is False
    for k in ("smtp_configured", "imap_configured", "telegram_configured", "tally_enabled"):
        assert k in integ


# ──────────────────────────────────────────────────────────────────────
# WhatsApp wa.me deep links
# ──────────────────────────────────────────────────────────────────────
def test_whatsapp_link_endpoint_phone_and_draft(client):
    seed(client)
    case = case_by_no(client, "PG-2026-001")

    r = client.post("/api/whatsapp/link", json={"phone": "+91 98250 77012", "message": "Invoice due 31-12-2026"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["provider"] == "wa.me" and out["delivery_mode"] == "wa_me_deeplink"
    assert out["url"] == "https://wa.me/919825077012?text=Invoice%20due%2031-12-2026"
    assert out["phone"] == "919825077012"

    blank = client.post("/api/whatsapp/link", json={"phone": "", "message": "x"})
    assert blank.status_code == 400

    draft = _draft(client, case["id"], channel="WHATSAPP")
    assert draft["whatsapp_url"].startswith("https://wa.me/919825077012?text=")
    link = client.post("/api/whatsapp/link", json={"draft_id": draft["draft_id"]})
    assert link.status_code == 200, link.text
    lj = link.json()
    assert lj["draft_id"] == draft["draft_id"] and lj["url"].startswith("https://wa.me/919825077012?text=")
    assert lj["draft_id"] in lj["note"] or "WhatsApp" in lj["note"]

    # Approve the WhatsApp draft → dispatch carries the wa.me link; provider string stays compatible
    ap = client.post(f"/api/approvals/{draft['draft_id']}/approve", json={})
    assert ap.status_code == 200, ap.text
    body = ap.json()
    assert body["dispatch"]["provider"] == "mock-whatsapp-business-api"
    assert body["dispatch"]["transport"] == "wa.me"
    assert body["dispatch"]["whatsapp_url"].startswith("https://wa.me/919825077012?text=")
    assert body["draft"]["whatsapp_url"] == body["dispatch"]["whatsapp_url"]
    assert body["draft"]["status"] == "SENT"
    # Thread message + agent run carry the link
    detail = client.get(f"/api/cases/{case['id']}").json()
    out_msg = next(t for t in detail["threads"] if t["direction"] == "OUTBOUND")
    assert out_msg["extracted"]["whatsapp_url"].startswith("https://wa.me/")
    run = next(r for r in detail["agent_runs"] if r["agent_name"] == "HITLApproval")
    assert run["details"]["whatsapp_url"].startswith("https://wa.me/")

    unknown = client.post("/api/whatsapp/link", json={"draft_id": "FU-DOES-NOT-EXIST"})
    assert unknown.status_code == 404


# ──────────────────────────────────────────────────────────────────────
# Telegram webhook: 1-click HITL approve / reject
# ──────────────────────────────────────────────────────────────────────
def _tg_env(monkeypatch, sent: list, answers: list):
    from config import settings
    from mcp_servers import telegram

    monkeypatch.setattr(settings, "telegram_bot_token", "123:ABC")
    monkeypatch.setattr(settings, "telegram_chat_id", "999")
    monkeypatch.setattr(settings, "telegram_allowed_chat_ids", "999")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "s3cret")

    def fake_send(text, *, chat_id=None, reply_markup=None, parse_mode=None, timeout=10.0):
        sent.append({"text": text, "chat_id": chat_id, "reply_markup": reply_markup})
        return {"sent": True, "configured": True, "message_id": 1}

    def fake_answer(cq_id, text="", *, show_alert=False):
        answers.append({"id": cq_id, "text": text})
        return {"ok": True, "configured": True}

    monkeypatch.setattr(telegram, "send_message", fake_send)
    monkeypatch.setattr(telegram, "answer_callback_query", fake_answer)


def _tg_callback(chat_id: int, data: str) -> dict:
    return {
        "update_id": 1,
        "callback_query": {
            "id": "cq-1",
            "from": {"id": chat_id, "first_name": "Amit"},
            "message": {"message_id": 10, "chat": {"id": chat_id, "type": "private"}},
            "data": data,
        },
    }


def test_telegram_webhook_approves_and_rejects_with_one_click(client, monkeypatch):
    sent: list = []
    answers: list = []
    _tg_env(monkeypatch, sent, answers)
    seed(client)
    case = case_by_no(client, "PG-2026-001")
    d1 = _draft(client, case["id"], milestone="MID_CYCLE")
    d2 = _draft(client, case["id"], milestone="PRE_DUE_DATE")
    assert d1["status"] == "PENDING_APPROVAL" and d2["status"] == "PENDING_APPROVAL"

    # Wrong secret → 401 and draft untouched
    r = client.post(
        "/api/telegram/webhook", json=_tg_callback(999, f"approve:{d1['draft_id']}"),
        headers={"X-Telegram-Bot-Api-Secret-Token": "nope"},
    )
    assert r.status_code == 401
    assert client.get("/api/approvals").json()["approvals"][0]["draft_id"] in {
        d1["draft_id"], d2["draft_id"],
    }

    # Disallowed chat → ignored
    r = client.post(
        "/api/telegram/webhook", json=_tg_callback(666, f"approve:{d1['draft_id']}"),
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )
    assert r.status_code == 200 and r.json()["result"]["ignored"] is True

    # 1-click Approve → dispatched via mock SMTP (no SMTP configured in tests), Telegram ack + reply
    r = client.post(
        "/api/telegram/webhook", json=_tg_callback(999, f"approve:{d1['draft_id']}"),
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["ok"] is True and res["action"] == "approve"
    assert res["dispatch"]["provider"] == "mock-smtp"
    assert res["dispatch"]["message"].startswith("Dispatched") and res["dispatch"]["status"] == "SENT"
    assert any(a["text"] == "Approved & dispatched" for a in answers)
    assert any("Approved & dispatched" in m["text"] and "mock-smtp" in m["text"] for m in sent)

    all_rows = {d["draft_id"]: d for d in client.get("/api/approvals?status=ALL").json()["approvals"]}
    assert all_rows[d1["draft_id"]]["status"] == "SENT"
    run = next(r for r in client.get(f"/api/cases/{case['id']}").json()["agent_runs"] if r["agent_name"] == "HITLApproval")
    assert run["details"]["approved_by"] == "Telegram:999"
    assert run["details"]["provider"] == "mock-smtp"

    # 1-click Reject → REJECTED, can never be approved afterwards
    r = client.post(
        "/api/telegram/webhook", json=_tg_callback(999, f"reject:{d2['draft_id']}"),
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )
    assert r.status_code == 200 and r.json()["result"]["action"] == "reject"
    all_rows = {d["draft_id"]: d for d in client.get("/api/approvals?status=ALL").json()["approvals"]}
    assert all_rows[d2["draft_id"]]["status"] == "REJECTED"
    blocked = client.post(f"/api/approvals/{d2['draft_id']}/approve", json={})
    assert blocked.status_code == 409


def test_telegram_webhook_help_and_pending_commands(client, monkeypatch):
    sent: list = []
    answers: list = []
    _tg_env(monkeypatch, sent, answers)
    seed(client)
    case = case_by_no(client, "PG-2026-002")
    _draft(client, case["id"])

    r = client.post(
        "/api/telegram/webhook",
        json={"update_id": 2, "message": {"message_id": 5, "chat": {"id": 999}, "text": "/pending"}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["action"] == "pending" and res["count"] >= 1
    # Each pending draft is pushed as a card with 1-click inline buttons
    card_msgs = [m for m in sent if m.get("reply_markup")]
    assert card_msgs, sent
    buttons = [b for row in card_msgs[0]["reply_markup"]["inline_keyboard"] for b in row]
    ws_code = client.get("/api/workspace").json()["workspace"]["telegram_code"]
    # Buttons carry the workspace routing token so taps always resolve to this workspace.
    assert any(str(b.get("callback_data", "")).startswith(f"approve:{ws_code}:FU-") for b in buttons)
    assert any(str(b.get("callback_data", "")).startswith(f"reject:{ws_code}:FU-") for b in buttons)


def test_telegram_document_upload_and_voice_note(client, monkeypatch):
    sent: list = []
    answers: list = []
    _tg_env(monkeypatch, sent, answers)
    seed(client)
    from agents import voice as voice_mod
    from mcp_servers import telegram

    monkeypatch.setattr(
        telegram, "download_file",
        lambda file_id, timeout=30.0: {
            "ok": True, "bytes": b"Bank Confirmation Letter\nAccount: Shree Ganesh Polyfab\nIFSC: HDFC0001234\n",
            "file_path": "documents/bank.txt", "file_name": "bank_letter.txt",
        },
    )
    r = client.post(
        "/api/telegram/webhook",
        json={
            "update_id": 3,
            "message": {
                "message_id": 7, "chat": {"id": 999}, "caption": "Bank letter for PG-2026-001",
                "document": {"file_id": "FILE1", "file_name": "bank_letter.txt", "mime_type": "text/plain"},
            },
        },
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["ok"] is True and res["action"] == "upload" and res["case_no"] == "PG-2026-001"
    assert res["verdict"] in ("PASS", "FAIL", "PENDING")
    assert any("Uploaded bank_letter.txt" in m["text"] for m in sent)

    # Voice note without faster-whisper → graceful reply, no crash
    monkeypatch.setattr(voice_mod, "transcribe_audio", lambda path: {"ok": False, "error": "faster-whisper not installed", "text": ""})
    r = client.post(
        "/api/telegram/webhook",
        json={
            "update_id": 4,
            "message": {
                "message_id": 8, "chat": {"id": 999}, "caption": "PG-2026-002",
                "voice": {"file_id": "VOICE1", "mime_type": "audio/ogg"},
            },
        },
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )
    assert r.status_code == 200, r.text
    vres = r.json()["result"]
    assert vres["ok"] is False and vres["action"] == "voice" and vres["transcribed"] is False
    assert any("transcription is unavailable" in m["text"] for m in sent)

    # Voice note with a local transcript → triaged against the captioned case
    monkeypatch.setattr(
        voice_mod, "transcribe_audio",
        lambda path: {"ok": True, "text": "GRN 88412 posted, payment scheduled on 30/12/2026", "language": "hi", "duration": 4.2},
    )
    r = client.post(
        "/api/telegram/webhook",
        json={
            "update_id": 5,
            "message": {
                "message_id": 9, "chat": {"id": 999}, "caption": "Buyer voice note for PG-2026-002",
                "voice": {"file_id": "VOICE2", "mime_type": "audio/ogg"},
            },
        },
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )
    assert r.status_code == 200, r.text
    vres = r.json()["result"]
    assert vres["ok"] is True and vres["transcribed"] is True and vres["case_no"] == "PG-2026-002"
    assert "dispute_detected" in vres


# ──────────────────────────────────────────────────────────────────────
# Daily MSMED follow-up scan
# ──────────────────────────────────────────────────────────────────────
def test_followup_scan_endpoint_queues_pending_drafts(client):
    seed(client)
    before = client.get("/api/approvals").json()["approvals"]
    assert before == []

    r = client.post("/api/automation/followups/scan", json={
        "milestone": "PRE_DUE_DATE", "force": True, "notify_telegram": False, "live": False,
    })
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["queued_count"] >= 1
    assert out["telegram_notified"] == 0
    assert "PENDING_APPROVAL" in out["guardrail"]
    for q in out["queued"]:
        assert q["milestone"] == "PRE_DUE_DATE" and q["cadence_day"] == 38
        assert q["draft"]["status"] == "PENDING_APPROVAL"
        assert q["channel"] in ("EMAIL", "WHATSAPP")
    queued_ids = {q["draft_id"] for q in out["queued"]}
    pending = {d["draft_id"] for d in client.get("/api/approvals").json()["approvals"]}
    assert queued_ids <= pending

    # Re-running without force skips cases that already have this milestone draft
    again = client.post("/api/automation/followups/scan", json={"milestone": "PRE_DUE_DATE", "notify_telegram": False})
    assert again.status_code == 200
    aj = again.json()
    assert aj["queued_count"] == 0 and aj["skipped"]

    # `days` maps to the cadence milestone; invalid days → 400
    d7 = client.post("/api/automation/followups/scan", json={"days": 7, "force": True, "notify_telegram": False})
    assert d7.status_code == 200, d7.text
    j7 = d7.json()
    assert j7["milestone_filter"] == "POST_DELIVERY" and j7["queued_count"] >= 1
    assert all(q["milestone"] == "POST_DELIVERY" and q["cadence_day"] == 7 for q in j7["queued"])
    bad = client.post("/api/automation/followups/scan", json={"days": 99})
    assert bad.status_code == 400
    bad2 = client.post("/api/automation/followups/scan", json={"milestone": "NOPE"})
    assert bad2.status_code == 400


def test_followup_scan_day_7_matches_acceptance_timeline(client):
    seed(client)
    cards = client.get("/api/cases").json()["cases"]
    target = next(c for c in cards if (c.get("timeline") or {}).get("acceptance_date"))
    acc = date.fromisoformat(target["timeline"]["acceptance_date"])
    day7 = (acc + timedelta(days=7)).isoformat()

    r = client.post("/api/automation/followups/scan", json={
        "today": day7, "notify_telegram": False, "live": False, "force": True,
    })
    assert r.status_code == 200, r.text
    out = r.json()
    hits = [q for q in out["queued"] if q["case_no"] == target["case_no"]]
    # Either queued at Day 7 or skipped because a POST_DELIVERY draft already exists
    if hits:
        assert hits[0]["milestone"] == "POST_DELIVERY" and hits[0]["cadence_day"] == 7
        assert hits[0]["draft"]["status"] == "PENDING_APPROVAL"
    else:
        assert any(s.get("case_no") == target["case_no"] and s.get("milestone") == "POST_DELIVERY" for s in out["skipped"])


# ──────────────────────────────────────────────────────────────────────
# IMAP poll endpoint (injected messages; no network)
# ──────────────────────────────────────────────────────────────────────
def test_imap_poll_endpoint_matches_and_triages_injected_reply(client):
    seed(client)
    msg = {
        "message_id": f"imap-reply-{date.today().isoformat()}@buyer.example",
        "channel": "EMAIL",
        "sender": "ap@bharatretail.example",
        "sender_name": "Accounts Payable",
        "subject": "Re: Invoice SG/INV/2026-27/0187",
        "body": (
            "Dear Team, your invoice SG/INV/2026-27/0187 has been verified. "
            "GRN/2026/88412 is posted in SAP and booked under SAP document 5100892341. "
            "Payment is scheduled in the upcoming run expected on 31/12/2026."
        ),
        "received_at": "2026-12-22T05:00:00+00:00",
    }
    r = client.post("/api/automation/imap/poll", json={"messages": [msg], "live": False})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["source"] == "injected" and out["polled"] == 1
    assert out["matched"] == 1 and out["processed_count"] == 1
    p = out["processed"][0]
    assert p["case_no"] == "PG-2026-001" and p["matched_by"] == "invoice_number"
    assert p["facts"]["sap_booking_id"] == "5100892341"
    assert p["facts"]["grn_number"].replace("GRN ", "GRN") in ("GRN/2026/88412", "GRN 88412") or p["facts"]["grn_number"] == "88412"
    assert p["dispute_detected"] is False

    # Same message id again → skipped (idempotent poll)
    r2 = client.post("/api/automation/imap/poll", json={"messages": [msg], "live": False})
    assert r2.status_code == 200
    o2 = r2.json()
    assert o2["processed_count"] == 0
    assert any(s["reason"] == "already processed" for s in o2["skipped"])

    # Unmatched sender/subject → skipped cleanly
    other = dict(msg, message_id="imap-other@x", subject="Newsletter", body="Weekly digest", sender="news@x.example")
    r3 = client.post("/api/automation/imap/poll", json={"messages": [other], "live": False})
    assert r3.status_code == 200
    o3 = r3.json()
    # Sender fallback may match buyer AP e-mail only if ap@bharatretail.example is registered — otherwise skipped
    assert o3["ok"] is True and o3["processed_count"] <= 1


def test_imap_poll_without_config_reports_not_configured(client, monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "imap_host", "")
    monkeypatch.setattr(settings, "imap_username", "")
    monkeypatch.setattr(settings, "imap_password", None)
    r = client.post("/api/automation/imap/poll", json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is False and out["configured"] is False and out["polled"] == 0


# ──────────────────────────────────────────────────────────────────────
# CSV inbox import (free Tally sales register export)
# ──────────────────────────────────────────────────────────────────────
def test_csv_import_endpoint_syncs_matching_case_and_archives(client, tmp_path: Path):
    seed(client)
    # Each workspace has its own private accounting inbox; the API imports only from there.
    inbox = Path(client.get("/api/automation/status").json()["csv_inbox"])
    inbox.mkdir(parents=True, exist_ok=True)
    for stale in list(inbox.glob("*.csv")):
        stale.unlink()
    (inbox / "sales_register.csv").write_text(
        "Invoice No;Party Name;Amount;Provider;Case No\n"
        "SG/INV/2026-27/0187;Suryodaya Heavy Industries Ltd;7,37,500.00;Tally;PG-2026-001\n"
        "SG/INV/UNKNOWN/999;Nobody Ltd;1000;Zoho Books;\n",
        encoding="utf-8",
    )
    r = client.post("/api/integrations/accounting/import-csv", json={"directory": str(inbox)})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["rows"] == 2
    assert out["imported_count"] == 1 and out["skipped_count"] == 1
    imp = out["imported"][0]
    assert imp["case_no"] == "PG-2026-001" and imp["provider"] == "tally_prime"
    assert imp["voucher_no"].startswith("TALLY-SL/")
    assert out["ledger"]["by_provider"]["tally_prime"] >= 1
    # File archived into processed/ so the watcher won't re-import
    assert list(inbox.glob("*.csv")) == []
    assert (inbox / "processed" / "sales_register.csv").exists()
    # Integrations overview shows the new Tally sync for the case
    ov = client.get("/api/integrations").json()
    assert any(s["case_id"] == imp["case_id"] and s["provider"] == "tally_prime" for s in ov["accounting"]["syncs"])
    assert ov["accounting"]["ledger"]["by_provider"]["tally_prime"]["count"] >= 1

    # Second run with empty inbox is a no-op
    again = client.post("/api/integrations/accounting/import-csv", json={"directory": str(inbox)})
    assert again.status_code == 200 and again.json()["rows"] == 0

    # A directory outside the caller's workspace inbox is rejected (no cross-workspace file reads).
    outside = tmp_path / "someone_elses_inbox"
    outside.mkdir()
    (outside / "leak.csv").write_text(
        "Invoice No;Party Name;Amount;Provider;Case No\nSG/INV/2026-27/0187;X;1;Tally;PG-2026-001\n",
        encoding="utf-8",
    )
    blocked = client.post("/api/integrations/accounting/import-csv", json={"directory": str(outside)})
    assert blocked.status_code == 400


# ──────────────────────────────────────────────────────────────────────
# APScheduler wiring
# ──────────────────────────────────────────────────────────────────────
def test_create_scheduler_registers_daily_scan_and_imap_jobs(monkeypatch):
    from config import settings
    from scheduler import create_scheduler

    monkeypatch.setattr(settings, "imap_host", "imap.gmail.com")
    monkeypatch.setattr(settings, "imap_username", "supplier@example.com")
    monkeypatch.setattr(settings, "imap_password", "app-password")
    monkeypatch.setattr(settings, "imap_poll_minutes", 15)
    sched = create_scheduler()
    jobs = {j.id: j for j in sched.get_jobs()}
    assert set(jobs) == {"imap_inbox_poll", "daily_followup_scan"}
    assert "15" in str(jobs["imap_inbox_poll"].trigger)
    assert "hour='9'" in str(jobs["daily_followup_scan"].trigger).replace("hour=9", "hour='9'")
    assert "minute='0'" in str(jobs["daily_followup_scan"].trigger).replace("minute=0", "minute='0'")
    assert "Kolkata" in str(jobs["daily_followup_scan"].trigger.timezone)

    # Without IMAP the daily follow-up scan is still scheduled
    monkeypatch.setattr(settings, "imap_host", "")
    sched2 = create_scheduler()
    assert [j.id for j in sched2.get_jobs()] == ["daily_followup_scan"]
