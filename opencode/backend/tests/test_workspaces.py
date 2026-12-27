"""Multi-tenant workspace isolation tests.

Covers:
  • Bearer-token gating when the test auth override is removed + Supabase /auth/v1/user verification.
  • Every workspace starts empty and personalized (own DB, comms/accounting stores, uploads, cache).
  • Cross-workspace isolation of cases, drafts, approvals, uploads, CSV inbox, stores and AI cache.
  • Telegram routing by workspace token / chat binding / draft ownership.
  • APScheduler fan-out across workspaces (daily scan queues drafts per workspace only).
  • IMAP routing across workspaces (highest-specificity match, ambiguous mail never leaks).
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "ai_mode", "offline")
    from main import app

    with TestClient(app) as c:
        yield c


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _seed(client: TestClient, headers: dict[str, str], **overrides) -> dict:
    body = {"reset": True, "ingest": True, "live": False, **overrides}
    r = client.post("/api/seed", json=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _case_by_no(client: TestClient, headers: dict[str, str], case_no: str) -> dict:
    r = client.get("/api/cases", headers=headers)
    assert r.status_code == 200, r.text
    for c in r.json()["cases"]:
        if c["case_no"] == case_no:
            return c
    raise AssertionError(f"case {case_no} not found")


def _draft(client: TestClient, headers: dict[str, str], case_id: int, **overrides) -> dict:
    body = {"milestone": "MID_CYCLE", "channel": "EMAIL", **overrides}
    r = client.post(f"/api/cases/{case_id}/draft-followup", json=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["draft"]


def _ws_info(client: TestClient, headers: dict[str, str]) -> dict:
    r = client.get("/api/workspace", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["workspace"]


def _create_case(client: TestClient, headers: dict[str, str], *, name: str, invoice: str, buyer_email: str) -> dict:
    r = client.post(
        "/api/cases",
        json={
            "supplier": {"name": f"{name} Precision Pvt Ltd", "state_code": "27", "gstin": "27AABCS1429B1ZX"},
            "buyer": {"name": f"{name} Buyer Ltd", "state_code": "27", "ap_email": buyer_email},
            "case_no": f"{name.upper()}-CASE-001",
            "invoice_number": invoice,
            "po_number": f"PO-{name.upper()}-1",
            "credit_days": 30,
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["case"]


# ──────────────────────────────────────────────────────────────────────
# Auth gating + Supabase token verification
# ──────────────────────────────────────────────────────────────────────
def test_protected_routes_require_bearer_when_auth_override_removed(client, monkeypatch):
    from auth import require_workspace
    from config import settings
    from main import app

    saved = app.dependency_overrides.pop(require_workspace, None)
    try:
        # Public endpoints stay reachable without a token.
        assert client.get("/api/health").status_code == 200
        assert client.get("/health").status_code == 200
        assert client.get("/openapi.json").status_code == 200

        protected = [
            ("get", "/api/workspace"),
            ("get", "/api/dashboard"),
            ("get", "/api/cases"),
            ("get", "/api/approvals"),
            ("get", "/api/activity"),
            ("get", "/api/integrations"),
            ("get", "/api/fixtures"),
            ("get", "/api/automation/status"),
            ("post", "/api/seed"),
            ("post", "/api/timeline/simulate"),
            ("post", "/api/whatsapp/link"),
            ("post", "/api/telegram/poll"),
            ("post", "/api/automation/followups/scan"),
            ("post", "/api/integrations/accounting/import-csv"),
        ]
        for method, path in protected:
            r = client.post(path, json={}) if method == "post" else client.get(path)
            assert r.status_code == 401, (method, path, r.status_code, r.text[:200])
            assert "bearer" in (r.headers.get("www-authenticate") or "").lower()

        # Malformed Authorization headers are rejected without hitting Supabase.
        assert client.get("/api/cases", headers={"Authorization": "Basic dXNlcjpwYXNz"}).status_code == 401
        assert client.get("/api/cases", headers={"Authorization": "Bearer "}).status_code == 401

        # Expired/invalid Supabase token → 401 from the real dependency path.
        async def fake_verify(token: str):
            from auth import AuthUser
            from fastapi import HTTPException

            if token == "valid-access-token":
                return AuthUser(id="auth-smoke-id", email="valid@msme.test", name="Valid User", company="Valid Co")
            raise HTTPException(status_code=401, detail="Your session is invalid or has expired. Sign in again.")

        monkeypatch.setattr("auth.verify_supabase_token", fake_verify)
        bad = client.get("/api/workspace", headers={"Authorization": "Bearer garbage-token"})
        assert bad.status_code == 401

        # A valid token lazily creates the user's empty private workspace.
        wid = _uid("auth-ws")
        async def fake_verify_isolated(token: str):
            from auth import AuthUser
            from fastapi import HTTPException

            if token == "valid-access-token":
                return AuthUser(id=wid, email="asha@msme.test", name="Asha Rao", company="Asha Precision", role="owner")
            raise HTTPException(status_code=401, detail="invalid")

        monkeypatch.setattr("auth.verify_supabase_token", fake_verify_isolated)
        ok = client.get("/api/workspace", headers={"Authorization": "Bearer valid-access-token"})
        assert ok.status_code == 200, ok.text
        info = ok.json()["workspace"]
        assert info["id"] == wid and info["email"] == "asha@msme.test"
        assert info["name"] == "Asha Rao" and info["company"] == "Asha Precision"
        assert info["is_empty"] is True and info["case_count"] == 0
        assert client.get("/api/cases", headers={"Authorization": "Bearer valid-access-token"}).json()["cases"] == []
        assert (settings.workspaces_root / wid / "payguard.db").exists()
        assert (settings.workspaces_root / wid / "uploads").is_dir()
        assert (settings.workspaces_root / wid / "accounting_inbox").is_dir()
        assert (settings.workspaces_root / wid / "workspace.json").exists()

        # Clean up the lazily-created workspace.
        from workspaces import remove_workspace
        asyncio.run(remove_workspace(wid))
    finally:
        if saved is not None:
            app.dependency_overrides[require_workspace] = saved


def test_verify_supabase_token_uses_auth_user_endpoint_and_caches(monkeypatch):
    from fastapi import HTTPException

    import auth as auth_mod
    from config import settings

    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "supabase_anon_key", "public-anon-key")
    monkeypatch.setattr(settings, "auth_cache_ttl_s", 30.0)
    auth_mod.clear_token_cache()

    calls: list[tuple[str, dict]] = []

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict:
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, headers=None):
            calls.append((url, dict(headers or {})))
            if (headers or {}).get("Authorization") == "Bearer valid-access-token":
                return FakeResponse(200, {
                    "id": "user-uuid-123",
                    "email": "owner@msme.test",
                    "user_metadata": {"full_name": "Meera Iyer", "company_name": "Meera Components", "role": "Owner"},
                })
            return FakeResponse(401, {"msg": "invalid JWT"})

    monkeypatch.setattr(auth_mod.httpx, "AsyncClient", FakeAsyncClient)
    try:
        user = asyncio.run(auth_mod.verify_supabase_token("valid-access-token"))
        assert user.id == "user-uuid-123" and user.email == "owner@msme.test"
        assert user.name == "Meera Iyer" and user.company == "Meera Components" and user.role == "owner"
        assert calls[0][0] == "https://demo-project.supabase.co/auth/v1/user"
        assert calls[0][1]["apikey"] == "public-anon-key"
        assert calls[0][1]["Authorization"] == "Bearer valid-access-token"
        # Cached briefly: a second verify does not call Supabase again.
        again = asyncio.run(auth_mod.verify_supabase_token("valid-access-token"))
        assert again == user and len(calls) == 1

        with pytest.raises(HTTPException) as ei:
            asyncio.run(auth_mod.verify_supabase_token("bad-token"))
        assert ei.value.status_code == 401
        assert len(calls) == 2
    finally:
        auth_mod.clear_token_cache()


def test_concurrent_token_verifications_single_flight(monkeypatch):
    """A dashboard fires several API calls at once; they must share one Supabase verification."""
    import auth as auth_mod
    from config import settings

    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "supabase_anon_key", "public-anon-key")
    monkeypatch.setattr(settings, "auth_cache_ttl_s", 30.0)
    auth_mod.clear_token_cache()
    calls: list[str] = []

    class SlowResponse:
        status_code = 200

        def json(self) -> dict:
            return {
                "id": "user-single-flight",
                "email": "parallel@msme.test",
                "user_metadata": {"full_name": "Parallel Owner", "company_name": "Parallel Works"},
            }

    class SlowAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, headers=None):
            calls.append(url)
            await asyncio.sleep(0.05)
            return SlowResponse()

    monkeypatch.setattr(auth_mod.httpx, "AsyncClient", SlowAsyncClient)

    async def scenario():
        return await asyncio.gather(
            *[auth_mod.verify_supabase_token("same-access-token") for _ in range(8)]
        )

    try:
        users = asyncio.run(scenario())
        assert len(calls) == 1, f"expected one Supabase call, saw {len(calls)}"
        assert {u.id for u in users} == {"user-single-flight"}
        assert all(u.company == "Parallel Works" for u in users)
    finally:
        auth_mod.clear_token_cache()


def test_token_verification_transport_failure_retries_then_503_without_caching(monkeypatch):
    """A slow/flaky Supabase edge gets one quick retry; a persistent failure is 503 and never cached."""
    import httpx
    from fastapi import HTTPException

    import auth as auth_mod
    from config import settings

    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "supabase_anon_key", "public-anon-key")
    monkeypatch.setattr(settings, "auth_cache_ttl_s", 30.0)
    auth_mod.clear_token_cache()
    attempts: list[str] = []
    fail_until = {"remaining": 2}

    class FakeResponse:
        status_code = 200

        def json(self) -> dict:
            return {"id": "user-flaky", "email": "flaky@msme.test", "user_metadata": {}}

    class FlakyAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, headers=None):
            attempts.append(url)
            if fail_until["remaining"] > 0:
                fail_until["remaining"] -= 1
                raise httpx.ReadTimeout("timed out")
            return FakeResponse()

    monkeypatch.setattr(auth_mod.httpx, "AsyncClient", FlakyAsyncClient)
    try:
        # Two consecutive transport errors use up the retry and fail with 503.
        with pytest.raises(HTTPException) as ei:
            asyncio.run(auth_mod.verify_supabase_token("flaky-token"))
        assert ei.value.status_code == 503
        assert len(attempts) == 2
        assert auth_mod.peek_user_from_token("flaky-token") is None

        # A failed verification is not cached: once Supabase recovers the token verifies on retry.
        user = asyncio.run(auth_mod.verify_supabase_token("flaky-token"))
        assert user.id == "user-flaky"
        assert len(attempts) == 3
        assert auth_mod.peek_user_from_token("flaky-token") == user
    finally:
        auth_mod.clear_token_cache()


# ──────────────────────────────────────────────────────────────────────
# Empty, personalized workspaces + isolation
# ──────────────────────────────────────────────────────────────────────
def test_every_new_workspace_starts_empty_and_personalized(client, isolated_workspaces):
    h_a = isolated_workspaces.headers(_uid("ws-a"))
    h_b = isolated_workspaces.headers(_uid("ws-b"))
    wid_a = h_a["X-Test-Workspace"]
    wid_b = h_b["X-Test-Workspace"]
    assert wid_a != wid_b

    tokens = set()
    for headers, wid in ((h_a, wid_a), (h_b, wid_b)):
        info = _ws_info(client, headers)
        assert info["id"] == wid and info["is_empty"] is True and info["case_count"] == 0
        assert info["email"] == f"{wid}@payguard.test"
        assert info["company"] == f"{wid} Works"
        assert info["telegram_start"] == f"/start {info['telegram_code']}"
        tokens.add(info["telegram_code"])

        dash = client.get("/api/dashboard", headers=headers).json()
        assert dash["case_count"] == 0 and dash["pipeline"] == [] and dash["attention"] == []
        assert dash["pending_approvals_count"] == 0 and dash["total_at_risk"] == 0
        assert dash["workspace"]["id"] == wid and dash["workspace"]["email"] == info["email"]
        assert client.get("/api/cases", headers=headers).json()["cases"] == []
        assert client.get("/api/approvals", headers=headers).json()["approvals"] == []
        assert client.get("/api/activity", headers=headers).json()["activity"] == []

        integ = client.get("/api/integrations", headers=headers).json()
        assert integ["workspace"]["id"] == wid
        assert integ["communications"]["drafts_total"] == 0
        assert integ["communications"]["thread_messages"] == 0
        assert integ["communications"]["dispatched"] == 0
        assert integ["accounting"]["synced_count"] == 0
        assert integ["database"]["workspace_id"] == wid

        st = client.get("/api/automation/status", headers=headers).json()
        assert st["workspace"]["id"] == wid
        assert st["csv_watcher"]["workspace_id"] == wid
        assert st["csv_inbox"].replace("\\", "/").endswith(f"/workspaces/{wid}/accounting_inbox")
        assert st["telegram"]["routing_code"] == info["telegram_code"]

    assert len(tokens) == 2


def test_cases_drafts_uploads_and_resets_stay_inside_the_workspace(client, isolated_workspaces):
    wid_a = _uid("ws-iso-a")
    wid_b = _uid("ws-iso-b")
    h_a = isolated_workspaces.headers(wid_a)
    h_b = isolated_workspaces.headers(wid_b)

    # Alice loads demo fixtures; Bob's brand-new workspace stays completely empty.
    _seed(client, h_a)
    assert len(client.get("/api/cases", headers=h_a).json()["cases"]) == 3
    assert client.get("/api/cases", headers=h_b).json()["cases"] == []
    assert client.get("/api/dashboard", headers=h_b).json()["case_count"] == 0

    a_case = _case_by_no(client, h_a, "PG-2026-001")
    a_draft = _draft(client, h_a, a_case["id"], milestone="MID_CYCLE", channel="WHATSAPP")
    assert a_draft["status"] == "PENDING_APPROVAL"
    assert len(client.get("/api/approvals", headers=h_a).json()["approvals"]) == 1
    assert client.get("/api/approvals", headers=h_b).json()["approvals"] == []

    # Bob cannot see, approve, or build links from Alice's draft.
    assert client.post(f"/api/approvals/{a_draft['draft_id']}/approve", json={}, headers=h_b).status_code == 404
    assert client.post(f"/api/approvals/{a_draft['draft_id']}/reject", json={}, headers=h_b).status_code == 404
    assert client.post("/api/whatsapp/link", json={"draft_id": a_draft["draft_id"]}, headers=h_b).status_code == 404
    # Alice's draft is untouched by Bob's attempts.
    a_status = {d["draft_id"]: d["status"] for d in client.get("/api/approvals?status=ALL", headers=h_a).json()["approvals"]}
    assert a_status[a_draft["draft_id"]] == "PENDING_APPROVAL"

    # Bob creates his own case (case id 1 in HIS database, not Alice's case 1).
    b_case = _create_case(client, h_b, name="bob", invoice="BOB/INV/2026-27/0001", buyer_email="ap@bobbuyer.example")
    assert b_case["case_no"] == "BOB-CASE-001"
    a_same_id = client.get(f"/api/cases/{b_case['id']}", headers=h_a).json()
    b_same_id = client.get(f"/api/cases/{b_case['id']}", headers=h_b).json()
    assert a_same_id["case_no"] == "PG-2026-001" and b_same_id["case_no"] == "BOB-CASE-001"

    # Uploads are stored inside the caller's workspace uploads folder only.
    up = client.post(
        f"/api/cases/{b_case['id']}/upload",
        files=[("files", ("bob_private_po.txt", b"Purchase Order\nPO Number: PO-BOB-1\nBuyer: Bob Buyer Ltd\n", "text/plain"))],
        data={"ingest": "false"},
        headers=h_b,
    )
    assert up.status_code == 200, up.text
    assert up.json()["uploaded"][0]["file_name"] == "bob_private_po.txt"
    uploads_a = Path(client.get("/api/automation/status", headers=h_a).json()["csv_inbox"]).parent / "uploads"
    uploads_b = Path(client.get("/api/automation/status", headers=h_b).json()["csv_inbox"]).parent / "uploads"
    stored_files = list(uploads_b.glob("*bob_private_po*"))
    assert len(stored_files) == 1 and stored_files[0].exists()
    assert stored_files[0].resolve().is_relative_to(uploads_b.resolve())
    assert not any(uploads_a.glob("*bob_private_po*"))
    assert not any(uploads_b.glob("*PG-2026-001*"))

    # Alice resetting her demo data never touches Bob's case or upload.
    _seed(client, h_a, ingest=False)
    b_after = client.get(f"/api/cases/{b_case['id']}", headers=h_b).json()
    assert b_after["case_no"] == "BOB-CASE-001" and stored_files[0].exists()

    # Alice's approvals/drafts remain entirely separate after re-seeding.
    a_after_reset = client.get("/api/approvals", headers=h_a).json()["approvals"]
    b_after_approvals = client.get("/api/approvals", headers=h_b).json()["approvals"]
    assert a_after_reset == [] and b_after_approvals == []


def test_ai_cache_and_store_files_are_per_workspace(client, isolated_workspaces):
    from agents import ai_cache
    from mcp_servers import store
    from workspaces import open_workspace, workspace_scope

    wid_a = _uid("ws-cache-a")
    wid_b = _uid("ws-cache-b")
    h_a = isolated_workspaces.headers(wid_a)
    h_b = isolated_workspaces.headers(wid_b)
    # Touch both workspaces through the API so they exist with metadata.
    _ws_info(client, h_a)
    _ws_info(client, h_b)

    async def scenario():
        ws_a = await open_workspace(wid_a, ensure_watcher=False)
        ws_b = await open_workspace(wid_b, ensure_watcher=False)
        key = ai_cache.make_key("unit_test", "shared-model", {"prompt": "identical prompt"})
        with workspace_scope(ws_a):
            ai_cache.put(key, kind="unit_test", model="shared-model", provider="offline", data={"answer": "alice-only"}, method="unit")
            cached_a = ai_cache.get(key)
            assert cached_a and cached_a["data"]["answer"] == "alice-only"
            store.queue_draft("case-a", channel="EMAIL", recipient="ap@buyer.example", subject="A", body="Alice only")
            assert len(store.list_drafts()) == 1
        with workspace_scope(ws_b):
            # Identical prompt/model must MISS in Bob's workspace (separate cache DB) …
            assert ai_cache.get(key) is None
            # … and Bob's comms store is empty.
            assert store.list_drafts() == []
            store.queue_draft("case-b", channel="EMAIL", recipient="ap@buyer.example", subject="B", body="Bob only")
            assert [d["body"] for d in store.list_drafts()] == ["Bob only"]
        with workspace_scope(ws_a):
            assert [d["body"] for d in store.list_drafts()] == ["Alice only"]
        return ws_a, ws_b

    ws_a, ws_b = asyncio.run(scenario())
    assert ws_a.ai_cache_path.exists() and ws_b.ai_cache_path.exists()
    assert ws_a.ai_cache_path != ws_b.ai_cache_path
    assert ws_a.db_path.exists() and ws_b.db_path.exists() and ws_a.db_path != ws_b.db_path
    cache_a = json.loads((ws_a.data_dir / "comms_store.json").read_text(encoding="utf-8"))
    cache_b = json.loads((ws_b.data_dir / "comms_store.json").read_text(encoding="utf-8"))
    assert [d["body"] for d in cache_a["drafts"]] == ["Alice only"]
    assert [d["body"] for d in cache_b["drafts"]] == ["Bob only"]


# ──────────────────────────────────────────────────────────────────────
# CSV inbox isolation
# ──────────────────────────────────────────────────────────────────────
def test_csv_accounting_inbox_is_workspace_local(client, isolated_workspaces):
    wid_a = _uid("ws-csv-a")
    wid_b = _uid("ws-csv-b")
    h_a = isolated_workspaces.headers(wid_a)
    h_b = isolated_workspaces.headers(wid_b)
    _seed(client, h_a)
    _seed(client, h_b)

    inbox_a = Path(client.get("/api/automation/status", headers=h_a).json()["csv_inbox"])
    inbox_b = Path(client.get("/api/automation/status", headers=h_b).json()["csv_inbox"])
    assert inbox_a != inbox_b and inbox_a.is_dir() and inbox_b.is_dir()
    (inbox_a / "sales_register.csv").write_text(
        "Invoice No;Party Name;Amount;Provider;Case No\n"
        "SG/INV/2026-27/0187;Suryodaya Heavy Industries Ltd;7,37,500.00;Tally;PG-2026-001\n",
        encoding="utf-8",
    )

    # Bob importing from his own inbox sees nothing; pointing at Alice's inbox is rejected.
    r_b = client.post("/api/integrations/accounting/import-csv", json={}, headers=h_b)
    assert r_b.status_code == 200 and r_b.json()["rows"] == 0 and r_b.json()["imported_count"] == 0
    r_cross = client.post("/api/integrations/accounting/import-csv", json={"directory": str(inbox_a)}, headers=h_b)
    assert r_cross.status_code == 400
    assert (inbox_a / "sales_register.csv").exists(), "Bob must not be able to archive Alice's CSV"

    # Alice imports from her inbox (default directory) → synced only in her workspace.
    r_a = client.post("/api/integrations/accounting/import-csv", json={}, headers=h_a)
    assert r_a.status_code == 200, r_a.text
    out_a = r_a.json()
    assert out_a["rows"] == 1 and out_a["imported_count"] == 1
    assert Path(out_a["directory"]) == inbox_a.resolve() or Path(out_a["directory"]).resolve() == inbox_a.resolve()
    assert (inbox_a / "processed" / "sales_register.csv").exists()
    assert list(inbox_b.glob("*.csv")) == []

    integ_a = client.get("/api/integrations", headers=h_a).json()
    integ_b = client.get("/api/integrations", headers=h_b).json()
    assert integ_a["accounting"]["synced_count"] == 1
    assert integ_b["accounting"]["synced_count"] == 0
    assert integ_b["communications"]["dispatched"] == 0


# ──────────────────────────────────────────────────────────────────────
# Telegram routing across workspaces
# ──────────────────────────────────────────────────────────────────────
def _tg_callback(update_id: int, chat_id: int, data: str) -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cq-{update_id}",
            "from": {"id": chat_id, "first_name": "Owner"},
            "message": {"message_id": 10, "chat": {"id": chat_id, "type": "private"}},
            "data": data,
        },
    }


def _tg_text(update_id: int, chat_id: int, text: str) -> dict:
    return {"update_id": update_id, "message": {"message_id": update_id, "chat": {"id": chat_id}, "text": text}}


def test_telegram_routes_callbacks_and_commands_to_the_right_workspace(client, isolated_workspaces, monkeypatch):
    from config import settings
    from mcp_servers import telegram

    monkeypatch.setattr(settings, "telegram_bot_token", "123:ABC")
    monkeypatch.setattr(settings, "telegram_chat_id", "999")
    monkeypatch.setattr(settings, "telegram_allowed_chat_ids", "999")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "s3cret")

    sent: list[dict] = []
    answers: list[dict] = []

    def fake_send(text, *, chat_id=None, reply_markup=None, parse_mode=None, timeout=10.0):
        sent.append({"text": text, "chat_id": chat_id, "reply_markup": reply_markup})
        return {"sent": True, "configured": True, "message_id": len(sent)}

    def fake_answer(cq_id, text="", *, show_alert=False):
        answers.append({"id": cq_id, "text": text})
        return {"ok": True, "configured": True}

    monkeypatch.setattr(telegram, "send_message", fake_send)
    monkeypatch.setattr(telegram, "answer_callback_query", fake_answer)
    telegram.clear_chat_bindings()

    wid_a = _uid("ws-tg-a")
    wid_b = _uid("ws-tg-b")
    h_a = isolated_workspaces.headers(wid_a)
    h_b = isolated_workspaces.headers(wid_b)
    try:
        _seed(client, h_a)
        _seed(client, h_b)
        token_a = _ws_info(client, h_a)["telegram_code"]
        token_b = _ws_info(client, h_b)["telegram_code"]
        assert token_a != token_b

        a_case = _case_by_no(client, h_a, "PG-2026-001")
        b_case = _case_by_no(client, h_b, "PG-2026-001")
        a_d1 = _draft(client, h_a, a_case["id"], milestone="MID_CYCLE")
        b_d1 = _draft(client, h_b, b_case["id"], milestone="MID_CYCLE")

        headers = {"X-Telegram-Bot-Api-Secret-Token": "s3cret"}

        # 1) `/start <token>` binds this chat to Bob's workspace.
        r = client.post("/api/telegram/webhook", json=_tg_text(1, 999, f"/start {token_b}"), headers=headers)
        assert r.status_code == 200 and r.json()["result"]["action"] == "linked"
        assert r.json()["result"]["workspace_id"] == wid_b
        assert telegram.bound_workspace("999") == wid_b

        # 2) Alice's tokenized button tapped from a chat currently bound to Bob → approves ALICE's draft.
        r = client.post(
            "/api/telegram/webhook",
            json=_tg_callback(2, 999, f"approve:{token_a}:{a_d1['draft_id']}"),
            headers=headers,
        )
        assert r.status_code == 200, r.text
        res = r.json()["result"]
        assert res["ok"] is True and res["action"] == "approve" and res["workspace_id"] == wid_a
        a_rows = {d["draft_id"]: d["status"] for d in client.get("/api/approvals?status=ALL", headers=h_a).json()["approvals"]}
        b_rows = {d["draft_id"]: d["status"] for d in client.get("/api/approvals?status=ALL", headers=h_b).json()["approvals"]}
        assert a_rows[a_d1["draft_id"]] == "SENT"
        assert b_rows[b_d1["draft_id"]] == "PENDING_APPROVAL"
        assert client.get("/api/integrations", headers=h_a).json()["communications"]["dispatched"] == 1
        assert client.get("/api/integrations", headers=h_b).json()["communications"]["dispatched"] == 0

        # 3) Alice's token with Bob's draft id → fails inside Alice's workspace; Bob's draft never changes.
        r = client.post(
            "/api/telegram/webhook",
            json=_tg_callback(3, 999, f"approve:{token_a}:{b_d1['draft_id']}"),
            headers=headers,
        )
        assert r.status_code == 200 and r.json()["result"]["ok"] is False
        b_rows = {d["draft_id"]: d["status"] for d in client.get("/api/approvals?status=ALL", headers=h_b).json()["approvals"]}
        assert b_rows[b_d1["draft_id"]] == "PENDING_APPROVAL"

        # 4) Legacy 2-part callback (no token) is routed by the chat's binding → Bob's workspace.
        #    (Rebind to Bob first: Alice's tokenized tap in step 2 rebound the chat to Alice.)
        rb = client.post("/api/telegram/webhook", json=_tg_text(40, 999, f"/start {token_b}"), headers=headers)
        assert rb.status_code == 200 and rb.json()["result"]["action"] == "linked"
        assert telegram.bound_workspace("999") == wid_b
        r = client.post("/api/telegram/webhook", json=_tg_callback(4, 999, f"approve:{b_d1['draft_id']}"), headers=headers)
        assert r.status_code == 200, r.text
        res = r.json()["result"]
        assert res["ok"] is True and res["workspace_id"] == wid_b
        b_rows = {d["draft_id"]: d["status"] for d in client.get("/api/approvals?status=ALL", headers=h_b).json()["approvals"]}
        assert b_rows[b_d1["draft_id"]] == "SENT"
        assert client.get("/api/integrations", headers=h_b).json()["communications"]["dispatched"] == 1

        # 5) `/pending` from the Bob-bound chat lists only Bob's pending draft, with Bob's token in buttons.
        a_d2 = _draft(client, h_a, a_case["id"], milestone="PRE_DUE_DATE")
        b_d2 = _draft(client, h_b, b_case["id"], milestone="PRE_DUE_DATE")
        sent.clear()
        r = client.post("/api/telegram/webhook", json=_tg_text(5, 999, "/pending"), headers=headers)
        assert r.status_code == 200, r.text
        res = r.json()["result"]
        assert res["action"] == "pending" and res["workspace_id"] == wid_b
        assert res["count"] == 1 and res["draft_ids"] == [b_d2["draft_id"]]
        cards = [m for m in sent if m.get("reply_markup")]
        assert cards
        btns = [b for row in cards[0]["reply_markup"]["inline_keyboard"] for b in row]
        assert any(b.get("callback_data") == f"approve:{token_b}:{b_d2['draft_id']}" for b in btns)
        # Draft ids are per-workspace counters, so buttons must be scoped by Bob's routing token.
        cb_data = [str(b.get("callback_data", "")) for b in btns if b.get("callback_data")]
        assert cb_data and all(f":{token_b}:" in c for c in cb_data)
        assert not any(f":{token_a}:" in c for c in cb_data)

        # 6) Unknown workspace code replies with guidance and does not rebind the chat.
        sent.clear()
        r = client.post("/api/telegram/webhook", json=_tg_text(6, 999, "/start 0badc0ffee"), headers=headers)
        assert r.status_code == 200
        assert r.json()["result"]["ok"] is False and r.json()["result"]["action"] == "start"
        assert telegram.bound_workspace("999") == wid_b
        assert any("Unknown workspace code" in m["text"] for m in sent)

        # 7) Disallowed chats are ignored entirely.
        r = client.post("/api/telegram/webhook", json=_tg_callback(7, 666, f"approve:{token_a}:{a_d2['draft_id']}"), headers=headers)
        assert r.status_code == 200 and r.json()["result"]["ignored"] is True

        # 8) Wrong webhook secret is rejected before routing.
        bad = client.post(
            "/api/telegram/webhook",
            json=_tg_callback(8, 999, f"approve:{token_a}:{a_d2['draft_id']}"),
            headers={"X-Telegram-Bot-Api-Secret-Token": "nope"},
        )
        assert bad.status_code == 401

        # Alice's second draft is still pending.
        a_rows = {d["draft_id"]: d["status"] for d in client.get("/api/approvals?status=ALL", headers=h_a).json()["approvals"]}
        assert a_rows[a_d2["draft_id"]] == "PENDING_APPROVAL"
    finally:
        telegram.clear_chat_bindings()


def test_telegram_multi_workspace_requires_link_for_unbound_chat(client, isolated_workspaces, monkeypatch):
    from config import settings
    from mcp_servers import telegram

    monkeypatch.setattr(settings, "telegram_bot_token", "123:ABC")
    monkeypatch.setattr(settings, "telegram_chat_id", "998")
    monkeypatch.setattr(settings, "telegram_allowed_chat_ids", "998")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "s3cret")
    sent: list[dict] = []
    monkeypatch.setattr(
        telegram, "send_message",
        lambda text, *, chat_id=None, reply_markup=None, parse_mode=None, timeout=10.0: sent.append({"text": text, "chat_id": chat_id})
        or {"sent": True, "configured": True, "message_id": 1},
    )
    telegram.clear_chat_bindings()
    h_a = isolated_workspaces.headers(_uid("ws-tgl-a"))
    h_b = isolated_workspaces.headers(_uid("ws-tgl-b"))
    try:
        _ws_info(client, h_a)
        _ws_info(client, h_b)
        r = client.post(
            "/api/telegram/webhook",
            json=_tg_text(21, 998, "/pending"),
            headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
        )
        assert r.status_code == 200
        res = r.json()["result"]
        assert res["ok"] is False and res["ignored"] is True and "no workspace resolved" in res["reason"]
        assert any("/start" in m["text"] for m in sent)
        assert telegram.bound_workspace("998") is None
    finally:
        telegram.clear_chat_bindings()


# ──────────────────────────────────────────────────────────────────────
# Scheduler fan-out
# ──────────────────────────────────────────────────────────────────────
def test_daily_followup_scan_job_queues_drafts_per_workspace(client, isolated_workspaces, monkeypatch):
    import services.automation as automation_mod
    from services.automation import run_followup_scan_job

    wid_a = _uid("ws-scan-a")
    wid_b = _uid("ws-scan-b")
    h_a = isolated_workspaces.headers(wid_a)
    h_b = isolated_workspaces.headers(wid_b)
    _seed(client, h_a)
    _seed(client, h_b)

    a_cases = client.get("/api/cases", headers=h_a).json()["cases"]
    with_acc = next(c for c in a_cases if (c.get("timeline") or {}).get("acceptance_date"))
    acc = date.fromisoformat(with_acc["timeline"]["acceptance_date"])
    target_day = acc + timedelta(days=7)
    fixed_now = datetime(target_day.year, target_day.month, target_day.day, 9, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(automation_mod, "_scheduler_now", lambda: fixed_now)

    out = asyncio.run(run_followup_scan_job())
    assert out["ok"] is True
    by_ws = {r["workspace_id"]: r for r in out["results"]}
    assert by_ws[wid_a]["ok"] is True and by_ws[wid_a]["queued_count"] >= 1
    assert by_ws[wid_b]["ok"] is True and by_ws[wid_b]["queued_count"] >= 1
    assert out["queued_count"] >= 2

    a_pending = client.get("/api/approvals", headers=h_a).json()["approvals"]
    b_pending = client.get("/api/approvals", headers=h_b).json()["approvals"]
    assert len(a_pending) >= 1 and len(b_pending) >= 1
    assert all(d["status"] == "PENDING_APPROVAL" for d in a_pending + b_pending)
    # Draft IDs are unique per workspace (each workspace's store has its own counter).
    a_ids = {d["draft_id"] for d in a_pending}
    b_ids = {d["draft_id"] for d in b_pending}
    assert a_ids and b_ids

    # Re-running the same day is idempotent per workspace (existing milestone drafts are skipped).
    again = asyncio.run(run_followup_scan_job())
    again_by_ws = {r["workspace_id"]: r for r in again["results"]}
    assert again_by_ws[wid_a]["queued_count"] == 0 and again_by_ws[wid_b]["queued_count"] == 0
    assert len(client.get("/api/approvals", headers=h_a).json()["approvals"]) == len(a_pending)
    assert len(client.get("/api/approvals", headers=h_b).json()["approvals"]) == len(b_pending)


# ──────────────────────────────────────────────────────────────────────
# IMAP routing across workspaces
# ──────────────────────────────────────────────────────────────────────
def test_imap_router_assigns_each_mail_to_one_workspace_and_never_leaks(client, isolated_workspaces, monkeypatch):
    from config import settings
    from services import inbox as inbox_mod

    wid_a = _uid("ws-imap-a")
    wid_b = _uid("ws-imap-b")
    h_a = isolated_workspaces.headers(wid_a)
    h_b = isolated_workspaces.headers(wid_b)
    a_case = _create_case(client, h_a, name="alice", invoice="ALICE/INV/9001", buyer_email="ap@alicebuyer.example")
    b_case = _create_case(client, h_b, name="bob", invoice="BOB/INV/9002", buyer_email="ap@bobuyer.example")

    monkeypatch.setattr(settings, "imap_host", "imap.example.test")
    monkeypatch.setattr(settings, "imap_username", "supplier@example.test")
    monkeypatch.setattr(settings, "imap_password", "app-password")

    def msg(seq: str, sender: str, subject: str, body: str, mid: str) -> dict:
        return {
            "imap_seq": seq, "message_id": mid, "channel": "EMAIL",
            "sender": sender, "sender_name": "Accounts Payable",
            "subject": subject, "body": body, "received_at": "2026-12-24T10:00:00+05:30",
        }

    messages = [
        msg("11", "ap@alicebuyer.example", "Re: Invoice ALICE/INV/9001",
            "Invoice ALICE/INV/9001 verified. GRN 771 posted, payment expected on 30/12/2026.", "imap-a@buyer.example"),
        msg("12", "ap@bobuyer.example", "Re: Invoice BOB/INV/9002",
            "Invoice BOB/INV/9002 verified. GRN 882 posted, payment expected on 31/12/2026.", "imap-b@buyer.example"),
        msg("13", "news@vendor.example", "Weekly newsletter", "No invoices here.", "imap-news@vendor.example"),
        msg("14", "ap@alicebuyer.example", "Re: Invoice ALICE/INV/9001 and BOB/INV/9002",
            "Mentions both ALICE/INV/9001 and BOB/INV/9002 — ambiguous ownership.", "imap-amb@buyer.example"),
    ]
    seen_calls: list[list[str]] = []

    def fake_fetch(**kwargs):
        return {"ok": True, "messages": messages, "count": len(messages)}

    def fake_mark_many(seqs):
        seen_calls.append([str(s) for s in seqs])
        return len(seen_calls[-1])

    monkeypatch.setattr(inbox_mod.mail, "fetch_imap_inbox", fake_fetch)
    monkeypatch.setattr(inbox_mod.mail, "mark_imap_seen_many", fake_mark_many)
    monkeypatch.setattr(inbox_mod.mail, "mark_imap_seen", lambda seq: True)

    # Real IMAP poll through the API (no injected messages) → router across every workspace.
    r = client.post("/api/automation/imap/poll", json={"live": False}, headers=h_a)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["source"] == "imap"
    assert out["polled"] == 4 and out["matched"] == 2 and out["processed_count"] == 2
    assert out["workspaces"] >= 2

    processed = {(p["message_id"], p["workspace_id"], p["case_no"]) for p in out["processed"]}
    assert ("imap-a@buyer.example", wid_a, "ALICE-CASE-001") in processed
    assert ("imap-b@buyer.example", wid_b, "BOB-CASE-001") in processed
    assert not any(p["message_id"] == "imap-a@buyer.example" and p["workspace_id"] == wid_b for p in out["processed"])
    assert not any(p["message_id"] == "imap-b@buyer.example" and p["workspace_id"] == wid_a for p in out["processed"])

    skipped = {s.get("message_id"): s for s in out["skipped"]}
    assert skipped["imap-news@vendor.example"]["reason"] == "no matching case"
    assert skipped["imap-amb@buyer.example"]["reason"] == "ambiguous workspace match"
    assert set(skipped["imap-amb@buyer.example"]["workspaces"]) == {wid_a, wid_b}

    # All four messages are flagged seen in one batch: 2 routed + newsletter + ambiguous (drained).
    assert out["marked_seen"] == 4
    assert len(seen_calls) == 1 and sorted(seen_calls[0]) == ["11", "12", "13", "14"]

    # Thread data lives strictly in the owning workspace.
    a_detail = client.get(f"/api/cases/{a_case['id']}", headers=h_a).json()
    b_detail = client.get(f"/api/cases/{b_case['id']}", headers=h_b).json()
    a_mids = {(t.get("extracted") or {}).get("message_id") for t in a_detail["threads"] if t["direction"] == "INBOUND"}
    b_mids = {(t.get("extracted") or {}).get("message_id") for t in b_detail["threads"] if t["direction"] == "INBOUND"}
    assert "imap-a@buyer.example" in a_mids and "imap-b@buyer.example" not in a_mids
    assert "imap-b@buyer.example" in b_mids and "imap-a@buyer.example" not in b_mids
    assert "imap-amb@buyer.example" not in a_mids and "imap-amb@buyer.example" not in b_mids

    a_store = json.loads((Path(client.get("/api/automation/status", headers=h_a).json()["csv_inbox"]).parent / "comms_store.json").read_text(encoding="utf-8"))
    b_store = json.loads((Path(client.get("/api/automation/status", headers=h_b).json()["csv_inbox"]).parent / "comms_store.json").read_text(encoding="utf-8"))
    a_thread_mids = {m.get("message_id") for m in a_store.get("threads", [])}
    b_thread_mids = {m.get("message_id") for m in b_store.get("threads", [])}
    assert "imap-b@buyer.example" not in a_thread_mids and "imap-a@buyer.example" not in b_thread_mids
    assert "imap-a@buyer.example" in a_thread_mids and "imap-b@buyer.example" in b_thread_mids


def test_imap_router_leaves_mail_untouched_when_no_workspace_exists(monkeypatch):
    """Not reachable via API without a workspace; checked directly on an empty workspaces registry."""
    from config import settings
    from services import inbox as inbox_mod
    from workspaces import list_workspaces

    monkeypatch.setattr(settings, "imap_host", "imap.example.test")
    monkeypatch.setattr(settings, "imap_username", "supplier@example.test")
    monkeypatch.setattr(settings, "imap_password", "app-password")

    real_list = list_workspaces
    before = {w.id for w in asyncio.run(real_list())}

    async def no_workspaces():
        return []

    monkeypatch.setattr("workspaces.list_workspaces", no_workspaces)
    fetched = {"ok": True, "messages": [{"imap_seq": "1", "message_id": "m1@x", "subject": "hi", "sender": "a@b.c", "body": "x"}]}
    marked: list[list[str]] = []
    monkeypatch.setattr(inbox_mod.mail, "fetch_imap_inbox", lambda **kw: fetched)
    monkeypatch.setattr(inbox_mod.mail, "mark_imap_seen_many", lambda seqs: marked.append(list(seqs)) or len(seqs))
    out = asyncio.run(inbox_mod.poll_imap_all_workspaces())
    assert out["ok"] is True and out["workspaces"] == 0
    assert out["processed_count"] == 0 and out["marked_seen"] == 0
    assert out["polled"] == 1 and out["skipped"][0]["reason"] == "no workspace exists yet"
    assert marked == []
    # Polling never creates or claims a workspace on behalf of an anonymous mailbox.
    after = {w.id for w in asyncio.run(real_list())}
    assert after == before


def test_workspace_database_is_reinitialised_after_out_of_band_reset(client, isolated_workspaces):
    """A workspace directory deleted/reset outside remove_workspace() must not leave stale schema state."""
    import shutil
    import time

    from config import settings

    wid = _uid("ws-reinit")
    headers = isolated_workspaces.headers(wid)
    _seed(client, headers, ingest=False)
    assert client.get("/api/dashboard", headers=headers).json()["case_count"] == 3
    ws_dir = settings.workspaces_root / wid
    assert (ws_dir / "payguard.db").exists()

    # Delete the workspace behind the backend's back (cached engine + schema-ready stamp stay in memory).
    for _ in range(20):
        try:
            shutil.rmtree(ws_dir)
            break
        except OSError:
            time.sleep(0.05)
    assert not ws_dir.exists()
    # Even if an empty DB shell is left behind, the next request must recreate all tables.
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / "payguard.db").write_bytes(b"")

    info = _ws_info(client, headers)
    assert info["id"] == wid and info["is_empty"] is True and info["case_count"] == 0
    assert client.get("/api/cases", headers=headers).json()["cases"] == []
    assert client.get("/api/dashboard", headers=headers).json()["case_count"] == 0
    assert _seed(client, headers, ingest=False)["seeded"]
    assert client.get("/api/dashboard", headers=headers).json()["case_count"] == 3


def test_concurrent_first_requests_initialise_schema_without_race(isolated_workspaces, monkeypatch):
    """A brand-new workspace's dashboard fires several API calls at once; schema init must be single-flight."""
    from sqlalchemy import text

    import workspaces as ws_mod

    wid = _uid("ws-race")
    isolated_workspaces.headers(wid)  # registers the workspace for guaranteed cleanup

    real_create = ws_mod._create_schema
    create_calls: list[str] = []

    async def slow_create(ws):
        # Widen the window between "stamp not ready" and "tables created" so a missing lock races.
        create_calls.append(ws.id)
        await asyncio.sleep(0.05)
        await real_create(ws)

    monkeypatch.setattr(ws_mod, "_create_schema", slow_create)

    async def scenario():
        return await asyncio.gather(
            *[
                ws_mod.open_workspace(
                    wid,
                    email="race@msme.test",
                    name="Race Owner",
                    company="Race Works",
                    ensure_watcher=False,
                )
                for _ in range(8)
            ],
            return_exceptions=True,
        )

    results = asyncio.run(scenario())
    errors = [r for r in results if isinstance(r, BaseException)]
    assert errors == [], [repr(e) for e in errors]
    assert create_calls == [wid], f"schema creation ran {len(create_calls)} times, expected 1"
    ws = results[0]

    async def count_cases() -> int:
        async with ws.engine.connect() as conn:
            return int((await conn.execute(text("SELECT COUNT(*) FROM invoice_cases"))).scalar_one())

    # All core tables exist and the fresh workspace has zero rows.
    assert asyncio.run(count_cases()) == 0
