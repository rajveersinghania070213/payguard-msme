"""Regression tests for automation hardening.

Covers:
  • CSV inbox watcher: debounce of slow writes, no lost files during an in-flight import,
    quarantine of empty/unparseable files to failed/, real watchdog events, UTF-16/.CSV parsing.
  • IMAP poll: batch \\Seen marking, draining unmatched mail so it cannot starve the unread window,
    and retry-without-loss when triage fails after the inbound row was staged.
  • Telegram /poll: persisted offset (no replay), explicit override, invalid offset handling.
  • APScheduler: startup catch-up job for the daily MSMED follow-up scan.
"""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "ai_mode", "offline")
    from main import app

    with TestClient(app) as c:
        yield c


def seed(client: TestClient) -> None:
    r = client.post("/api/seed", json={"reset": True, "ingest": True, "live": False})
    assert r.status_code == 200, r.text


# ──────────────────────────────────────────────────────────────────────
# CSV inbox watcher
# ──────────────────────────────────────────────────────────────────────
def test_csv_watcher_debounces_retries_quarantines_and_watches(tmp_path: Path):
    from services.csv_watcher import CsvInboxWatcher

    inbox = tmp_path / "inbox"
    inbox.mkdir()
    processed = inbox / "processed"
    calls: list[list[str]] = []

    async def importer(directory: Path) -> dict[str, Any]:
        files = sorted(p.name for p in directory.glob("*.csv"))
        calls.append(files)
        rows = 0
        for name in files:
            p = directory / name
            text = p.read_text(encoding="utf-8")
            data_lines = [ln for ln in text.splitlines()[1:] if ln.strip()]
            if not data_lines:
                continue  # header-only / partial file → leave it in the inbox
            processed.mkdir(parents=True, exist_ok=True)
            p.replace(processed / name)
            rows += len(data_lines)
        return {"rows": rows, "imported_count": rows, "directory": str(directory)}

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        watcher = CsvInboxWatcher(
            loop, inbox, settle_seconds=0.35, retry_seconds=0.12, max_stuck_attempts=2, importer=importer,
        )
        try:
            assert watcher.start() is True and watcher.running() is True

            # 1) Header-only write, then the row is appended before the quiet window ends.
            #    Debounce must collapse this into ONE import that sees the complete file.
            target = inbox / "live.csv"
            target.write_text("Invoice No;Party Name;Amount\n", encoding="utf-8")
            watcher._on_event(str(target))
            await asyncio.sleep(0.1)
            with target.open("a", encoding="utf-8") as fh:
                fh.write("SG/INV/2026-27/0187;Suryodaya Heavy Industries Ltd;737500.00\n")
            watcher._on_event(str(target))
            deadline = time.monotonic() + 6
            while not (processed / "live.csv").exists() and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            assert (processed / "live.csv").exists(), "debounced CSV was not archived"
            assert calls == [["live.csv"]], f"expected exactly one settled import, got {calls}"

            # 2) A CSV dropped while an import is in-flight must still be picked up afterwards.
            gate = asyncio.Event()
            entered = asyncio.Event()
            first = inbox / "slow.csv"
            second = inbox / "during.csv"

            async def gated_importer(directory: Path) -> dict[str, Any]:
                snapshot = sorted(p for p in directory.glob("*.csv"))
                if first.name in [p.name for p in snapshot] and not gate.is_set():
                    entered.set()
                    await gate.wait()
                rows = 0
                for p in snapshot:
                    if not p.exists():
                        continue
                    processed.mkdir(parents=True, exist_ok=True)
                    p.replace(processed / p.name)
                    rows += 1
                return {"rows": rows, "imported_count": rows, "directory": str(directory)}

            watcher._importer = gated_importer
            first.write_text("Invoice No;Party Name;Amount\nSG/INV/1;A;10\n", encoding="utf-8")
            watcher._on_event(str(first))
            await asyncio.wait_for(entered.wait(), timeout=3)
            second.write_text("Invoice No;Party Name;Amount\nSG/INV/2;B;20\n", encoding="utf-8")
            watcher._on_event(str(second))
            gate.set()
            deadline = time.monotonic() + 6
            while (
                not (processed / "slow.csv").exists() or not (processed / "during.csv").exists()
            ) and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            assert (processed / "slow.csv").exists()
            assert (processed / "during.csv").exists(), "file dropped during an import was lost"

            # 3) Unparseable (header-only) CSV is retried then quarantined to failed/, not left forever.
            watcher._importer = importer
            bad = inbox / "bad.csv"
            bad.write_text("not;a;tally;header\n", encoding="utf-8")
            watcher._on_event(str(bad))
            failed = inbox / "failed" / "bad.csv"
            deadline = time.monotonic() + 6
            while not failed.exists() and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            assert failed.exists(), "invalid CSV was not quarantined"
            assert not bad.exists()

            # 4) Real watchdog event (no manual _on_event): dropping a valid file is imported automatically.
            dropped = inbox / "observed.csv"
            dropped.write_text("Invoice No;Party Name;Amount\nSG/INV/3;C;30\n", encoding="utf-8")
            deadline = time.monotonic() + 8
            while not (processed / "observed.csv").exists() and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            assert (processed / "observed.csv").exists(), "watchdog observer did not pick up a new CSV"
        finally:
            watcher.stop()
            assert watcher.running() is False

    asyncio.run(scenario())


def test_tally_csv_reader_handles_utf16_uppercase_and_lock_files(tmp_path: Path):
    from mcp_servers import tally

    f = tmp_path / "SALES.CSV"
    text = (
        "Invoice No;Party Name;Amount;Provider;Case No\r\n"
        "SG/INV/2026-27/0187;Suryodaya Heavy Industries Ltd;7,37,500.00;Tally;PG-2026-001\r\n"
    )
    f.write_bytes(b"\xff\xfe" + text.encode("utf-16-le"))
    (tmp_path / "~$SALES.CSV").write_text("excel lock file", encoding="utf-8")

    rows = tally.parse_accounting_csv(f)
    assert len(rows) == 1
    assert rows[0]["invoice_number"] == "SG/INV/2026-27/0187"
    assert rows[0]["amount"] == 737500.0 and rows[0]["provider"] == "tally_prime"
    assert rows[0]["case_no"] == "PG-2026-001"

    scanned = tally.scan_accounting_csv_dir(tmp_path)
    assert [r["invoice_number"] for r in scanned] == ["SG/INV/2026-27/0187"]
    assert tally.list_csv_files(tmp_path) == [f]


# ──────────────────────────────────────────────────────────────────────
# IMAP poll — fake IMAP server with real fetch/store plumbing
# ──────────────────────────────────────────────────────────────────────
def _raw_mail(sender: str, subject: str, body: str, msg_id: str) -> bytes:
    return (
        f"From: {sender}\r\n"
        f"To: supplier@example.com\r\n"
        f"Subject: {subject}\r\n"
        f"Date: Tue, 22 Dec 2026 10:30:00 +0530\r\n"
        f"Message-ID: <{msg_id}>\r\n"
        f"Content-Type: text/plain; charset=utf-8\r\n\r\n"
        f"{body}\r\n"
    ).encode("utf-8")


def _install_fake_imap(monkeypatch, raw_by_seq: dict[str, bytes]) -> dict[str, Any]:
    state: dict[str, Any] = {"unseen": list(raw_by_seq), "stores": [], "connections": 0}

    class FakeIMAP:
        def __init__(self, host, port, timeout=None):
            state["connections"] += 1

        def login(self, username, password):
            return ("OK", [b"Logged in"])

        def select(self, box, readonly=True):
            return ("OK", [b"1"])

        def search(self, charset, criteria):
            ids = state["unseen"]
            return ("OK", [" ".join(ids).encode("ascii")]) if ids else ("OK", [b""])

        def fetch(self, msg_id, spec):
            seq = msg_id.decode() if isinstance(msg_id, bytes) else str(msg_id)
            raw = raw_by_seq.get(seq)
            if raw is None:
                return ("NO", [])
            return ("OK", [(b"5 (RFC822 {%d}" % len(raw), raw), b")"])

        def store(self, seq, cmd, flags):
            s = seq.decode() if isinstance(seq, bytes) else str(seq)
            state["stores"].append((s, cmd, flags))
            if s in state["unseen"]:
                state["unseen"].remove(s)
            return ("OK", [b"1"])

        def logout(self):
            return ("BYE", [b"bye"])

    from config import settings
    from mcp_servers import mail

    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setattr(settings, "imap_host", "imap.gmail.com")
    monkeypatch.setattr(settings, "imap_port", 993)
    monkeypatch.setattr(settings, "imap_username", "supplier@example.com")
    monkeypatch.setattr(settings, "imap_password", "app-password")
    monkeypatch.setattr(settings, "imap_use_ssl", True)
    return state


def test_imap_poll_marks_seen_in_one_session_and_drains_unmatched(client, monkeypatch):
    seed(client)
    raw = {
        "1": _raw_mail("news@x.example", "Weekly digest", "No invoice here", "news-1@x.example"),
        "2": _raw_mail(
            "ap@bharatretail.example",
            "Re: Invoice SG/INV/2026-27/0187",
            "GRN 2026/88412 posted and invoice booked under SAP 5100892341. Payment scheduled on 31/12/2026.",
            "reply-001@buyer.example",
        ),
        "3": _raw_mail("someone@other.example", "Invoice reminder for XX/999", "Nothing matched", "other-3@x.example"),
    }
    state = _install_fake_imap(monkeypatch, raw)

    r = client.post("/api/automation/imap/poll", json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["source"] == "imap" and out["polled"] == 3
    assert out["matched"] == 1 and out["processed_count"] == 1
    assert out["processed"][0]["case_no"] == "PG-2026-001" and out["processed"][0]["matched_by"] == "invoice_number"
    # Unmatched newsletters are marked \Seen too, so they cannot starve the unread window.
    assert out["marked_seen"] == 3
    assert sorted(seq for seq, _cmd, _flags in state["stores"]) == ["1", "2", "3"]
    assert all(flags == "(\\Seen)" for _seq, _cmd, flags in state["stores"])
    assert state["unseen"] == []
    # 3 messages fetched + 1 batched mark-seen session = 2 connections total (not 4).
    assert state["connections"] == 2

    # Second poll sees an empty unread window → nothing reprocessed.
    r2 = client.post("/api/automation/imap/poll", json={})
    assert r2.status_code == 200, r2.text
    out2 = r2.json()
    assert out2["polled"] == 0 and out2["processed_count"] == 0 and out2["marked_seen"] == 0


def test_imap_poll_triage_failure_stays_unseen_and_retries_without_duplicates(client, monkeypatch):
    seed(client)
    msg_id = "retry-7@buyer.example"
    raw = {
        "7": _raw_mail(
            "ap@bharatretail.example",
            "Re: Invoice SG/INV/2026-27/0187",
            "GRN 2026/88412 posted and invoice booked under SAP 5100892341. Payment scheduled on 31/12/2026.",
            msg_id,
        )
    }
    state = _install_fake_imap(monkeypatch, raw)
    from services import inbox as inbox_mod
    from services.reconcile import sync_store_threads

    real_analyze = inbox_mod.analyze_reply
    attempts = {"n": 0}

    async def flaky_analyze(session, case, req, **kw):
        attempts["n"] += 1
        if attempts["n"] == 1:
            # Fail AFTER the inbound message was staged in the store and DB row.
            sync_store_threads(session, case)
            await session.flush()
            raise RuntimeError("transient triage failure")
        return await real_analyze(session, case, req, **kw)

    monkeypatch.setattr(inbox_mod, "analyze_reply", flaky_analyze)

    from mcp_servers import store

    case = next(c for c in client.get("/api/cases").json()["cases"] if c["case_no"] == "PG-2026-001")
    runs_before = len(client.get(f"/api/cases/{case['id']}").json().get("agent_runs", []))

    r1 = client.post("/api/automation/imap/poll", json={})
    assert r1.status_code == 200, r1.text
    o1 = r1.json()
    assert o1["processed_count"] == 0 and o1["marked_seen"] == 0
    assert state["stores"] == [] and state["unseen"] == ["7"], "failed message must stay unseen for retry"
    assert any("transient triage failure" in (s.get("reason") or "") for s in o1["skipped"])
    # Savepoint + store cleanup: no half-triaged rows and no staged store message survive the failure.
    assert not any(str(m.get("message_id")) == msg_id for m in store.fetch_threads(case["id"])), (
        "staged store message must be rolled back after a failed triage"
    )
    after_fail = client.get(f"/api/cases/{case['id']}").json()
    assert not any(
        t["direction"] == "INBOUND" and (t.get("extracted") or {}).get("message_id") == msg_id
        for t in after_fail["threads"]
    ), "partial ThreadMessage rows must be rolled back after a failed triage"
    assert len(after_fail.get("agent_runs", [])) == runs_before, "failed triage must not leave an AgentRun row"

    r2 = client.post("/api/automation/imap/poll", json={})
    assert r2.status_code == 200, r2.text
    o2 = r2.json()
    assert o2["processed_count"] == 1 and o2["marked_seen"] == 1
    assert o2["processed"][0]["case_no"] == "PG-2026-001"
    assert [seq for seq, _cmd, _flags in state["stores"]] == ["7"] and state["unseen"] == []

    detail = client.get(f"/api/cases/{case['id']}").json()
    rows = [
        t for t in detail["threads"]
        if t["direction"] == "INBOUND" and (t.get("extracted") or {}).get("message_id") == msg_id
    ]
    assert len(rows) == 1 and rows[0]["processed"] is True
    assert any(str(m.get("message_id")) == msg_id for m in store.fetch_threads(case["id"]))


def test_imap_poll_same_body_replies_get_distinct_processed_rows(client):
    seed(client)
    body = "GRN 2026/88412 posted and invoice booked under SAP 5100892341. Payment scheduled on 31/12/2026."
    messages = [
        {
            "message_id": "dup-body-1@buyer.example", "channel": "EMAIL",
            "sender": "ap@bharatretail.example", "sender_name": "Accounts Payable",
            "subject": "Re: Invoice SG/INV/2026-27/0187", "body": body,
            "received_at": "2026-12-25T10:00:00+05:30",
        },
        {
            "message_id": "dup-body-2@buyer.example", "channel": "EMAIL",
            "sender": "ap@bharatretail.example", "sender_name": "Accounts Payable",
            "subject": "Re: Invoice SG/INV/2026-27/0187", "body": body,
            "received_at": "2026-12-25T10:05:00+05:30",
        },
    ]
    r = client.post("/api/automation/imap/poll", json={"messages": messages, "live": False})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["source"] == "injected" and out["processed_count"] == 2
    case = next(c for c in client.get("/api/cases").json()["cases"] if c["case_no"] == "PG-2026-001")
    detail = client.get(f"/api/cases/{case['id']}").json()
    rows = {
        (t.get("extracted") or {}).get("message_id"): t
        for t in detail["threads"]
        if t["direction"] == "INBOUND"
        and (t.get("extracted") or {}).get("message_id") in {"dup-body-1@buyer.example", "dup-body-2@buyer.example"}
    }
    assert set(rows) == {"dup-body-1@buyer.example", "dup-body-2@buyer.example"}
    assert all(t["processed"] is True for t in rows.values())


# ──────────────────────────────────────────────────────────────────────
# Store resilience (Windows sharing violations)
# ──────────────────────────────────────────────────────────────────────
def test_store_write_retries_permission_error_and_uses_unique_tmp(tmp_path: Path, monkeypatch):
    from mcp_servers import store

    path = tmp_path / "comms_store.json"
    monkeypatch.setattr(store, "_FS_RETRY_DELAY", 0.001)
    real_replace = store.os.replace
    calls = {"n": 0, "sources": []}

    def flaky_replace(src, dst):
        calls["n"] += 1
        calls["sources"].append(Path(src).name)
        if calls["n"] <= 2:
            raise PermissionError(13, "Access is denied", str(dst))
        return real_replace(src, dst)

    monkeypatch.setattr(store.os, "replace", flaky_replace)
    store._write(path, {"threads": [], "drafts": [], "outbox": [], "counter": 7})
    assert calls["n"] == 3
    assert store._read(path, store._default_comms)["counter"] == 7
    assert Path(calls["sources"][0]).name != "comms_store.json.tmp"  # per-writer unique temp name
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")], "temp file must be cleaned up"


def test_store_read_retries_permission_error_instead_of_returning_empty(tmp_path: Path, monkeypatch):
    from mcp_servers import store

    path = tmp_path / "comms_store.json"
    path.write_text('{"threads": [{"message_id": "keep-me"}], "drafts": [], "outbox": [], "counter": 3}', encoding="utf-8")
    monkeypatch.setattr(store, "_FS_RETRY_DELAY", 0.001)
    real_read_text = Path.read_text
    calls = {"n": 0}

    def flaky_read_text(self, *args, **kwargs):
        if self == path and calls["n"] < 2:
            calls["n"] += 1
            raise PermissionError(13, "The process cannot access the file", str(self))
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", flaky_read_text)
    data = store._read(path, store._default_comms)
    assert calls["n"] == 2
    assert data["counter"] == 3 and data["threads"][0]["message_id"] == "keep-me"


# ──────────────────────────────────────────────────────────────────────
# Telegram /poll — no replay of already-handled updates
# ──────────────────────────────────────────────────────────────────────
def test_telegram_poll_tracks_offset_and_never_replays(client, monkeypatch):
    from config import settings
    from mcp_servers import telegram

    monkeypatch.setattr(settings, "telegram_bot_token", "123:ABC")
    monkeypatch.setattr(settings, "telegram_chat_id", "999")
    monkeypatch.setattr(settings, "telegram_allowed_chat_ids", "999")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "s3cret")
    sent: list = []
    monkeypatch.setattr(
        telegram, "send_message",
        lambda text, *, chat_id=None, reply_markup=None, parse_mode=None, timeout=10.0: sent.append(text)
        or {"sent": True, "configured": True, "message_id": 1},
    )
    seed(client)

    updates = [
        {"update_id": 500, "message": {"message_id": 1, "chat": {"id": 999}, "text": "/help"}},
        {"update_id": 501, "message": {"message_id": 2, "chat": {"id": 999}, "text": "/start"}},
    ]
    seen_offsets: list[int | None] = []

    def fake_get_updates(offset=None, *, timeout=0, limit=20):
        seen_offsets.append(offset)
        return [u for u in updates if offset is None or u["update_id"] >= offset]

    monkeypatch.setattr(telegram, "get_updates", fake_get_updates)
    telegram.set_poll_offset(None)
    try:
        r1 = client.post("/api/telegram/poll", json={})
        assert r1.status_code == 200, r1.text
        o1 = r1.json()
        assert o1["ok"] is True and o1["count"] == 2 and o1["offset"] == 502
        assert seen_offsets == [None]
        assert [p["action"] for p in o1["processed"]] == ["help", "help"]
        assert any("PayGuard MSME bot" in t for t in sent)

        # Second poll without payload confirms the stored offset → Telegram returns nothing.
        r2 = client.post("/api/telegram/poll", json={})
        o2 = r2.json()
        assert o2["count"] == 0 and o2["offset"] == 502 and seen_offsets == [None, 502]

        # Explicit offset override still works (e.g. re-fetch for manual replay).
        r3 = client.post("/api/telegram/poll", json={"offset": 501})
        assert r3.status_code == 200 and r3.json()["count"] == 1 and seen_offsets[-1] == 501

        bad = client.post("/api/telegram/poll", json={"offset": "not-a-number"})
        assert bad.status_code == 400
    finally:
        telegram.set_poll_offset(None)


# ──────────────────────────────────────────────────────────────────────
# Scheduler startup catch-up
# ──────────────────────────────────────────────────────────────────────
def test_scheduler_startup_runs_catch_up_scan_once(monkeypatch):
    from config import settings
    import scheduler as scheduler_mod
    from services import automation as automation_mod

    fired: list[str] = []

    async def fake_scan_job():
        fired.append("scan")
        return {"queued_count": 0}

    monkeypatch.setattr(settings, "scheduler_enabled", True)
    monkeypatch.setattr(settings, "imap_host", "")
    monkeypatch.setattr(automation_mod, "run_followup_scan_job", fake_scan_job)

    async def scenario() -> None:
        sched = scheduler_mod.start_scheduler()
        assert sched is not None and sched.running
        try:
            ids = {j.id for j in sched.get_jobs()}
            assert "daily_followup_scan" in ids and "daily_followup_scan_startup" in ids
            deadline = time.monotonic() + 6
            while not fired and time.monotonic() < deadline:
                await asyncio.sleep(0.05)
            assert fired == ["scan"], "startup catch-up scan did not run"
            # One-shot job disappears after firing; the daily cron remains.
            await asyncio.sleep(0.1)
            ids_after = {j.id for j in sched.get_jobs()}
            assert "daily_followup_scan" in ids_after and "daily_followup_scan_startup" not in ids_after
        finally:
            scheduler_mod.shutdown_scheduler()
        assert scheduler_mod.scheduler_status()["running"] is False

    asyncio.run(scenario())
