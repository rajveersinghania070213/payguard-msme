"""Slice 3 — FastAPI endpoint tests (TestClient, offline deterministic mode, isolated temp DB)."""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient

from fixtures.loader import load_fixture


@pytest.fixture()
def client(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "ai_mode", "offline")
    from main import app

    with TestClient(app) as c:
        yield c


# ──────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────
def seed(client: TestClient, **overrides) -> dict:
    body = {"reset": True, "ingest": True, "live": False, **overrides}
    r = client.post("/api/seed", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def case_by_no(client: TestClient, case_no: str) -> dict:
    r = client.get("/api/cases")
    assert r.status_code == 200
    for c in r.json()["cases"]:
        if c["case_no"] == case_no:
            return c
    raise AssertionError(f"case {case_no} not found")


def days_from_today(n: int) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


# ──────────────────────────────────────────────────────────────────────
# Health / fixtures / seeding / dashboard
# ──────────────────────────────────────────────────────────────────────
def test_health_and_fixtures(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["app"] == "PayGuard MSME API"
    assert h["ai"]["live_ai_enabled"] is False and h["ai"]["mode"] == "offline"
    assert h["statutory"]["msme_cap_days"] == 45 and h["statutory"]["interest_multiple"] == 3
    assert h["statutory"]["rbi_bank_rate_pct"] == 5.5

    f = client.get("/api/fixtures").json()
    ids = [x["id"] for x in f["fixtures"]]
    assert ids == ["clean_flow", "mismatch_case", "missing_grn_dispute"]
    by_id = {x["id"]: x for x in f["fixtures"]}
    assert by_id["clean_flow"]["case_no"] == "PG-2026-001"
    assert by_id["clean_flow"]["expected"]["match_verdict"] == "PASS"
    assert by_id["mismatch_case"]["expected"]["blocker_ids"] == [
        "LINE_1_HSN", "LINE_1_QTY", "LINE_1_RATE", "TAX_MATH", "INVOICE_WITHIN_PO_VALUE",
    ]


def test_seed_runs_firewall_on_all_three_fixtures_and_dashboard(client):
    data = seed(client)
    assert set(data.keys()) == {"seeded", "dashboard"}
    seeded = {c["case_no"]: c for c in data["seeded"]}
    assert set(seeded) == {"PG-2026-001", "PG-2026-002", "PG-2026-003"}

    clean, mismatch, dispute = seeded["PG-2026-001"], seeded["PG-2026-002"], seeded["PG-2026-003"]
    assert clean["match_verdict"] == "PASS" and clean["status"] == "CLEARED"
    assert clean["blocker_count"] == 0 and clean["total_value"] == 737500.0
    assert clean["risk_43bh"] == "WATCH" and clean["recommended_milestone"] == "MID_CYCLE"
    assert clean["timeline"]["days_since_acceptance"] == 16
    assert clean["timeline"]["due_date"] == days_from_today(14)

    assert mismatch["match_verdict"] == "FAIL" and mismatch["status"] == "BLOCKED"
    assert mismatch["blocker_count"] == 5
    assert [b["code"] for b in mismatch["top_blockers"]] == [
        "LINE_1_HSN", "LINE_1_QTY", "LINE_1_RATE", "TAX_MATH",
    ]
    mismatch_detail = client.get(f"/api/cases/{mismatch['id']}").json()
    assert [b["code"] for b in mismatch_detail["match_report"]["blockers"]] == [
        "LINE_1_HSN", "LINE_1_QTY", "LINE_1_RATE", "TAX_MATH", "INVOICE_WITHIN_PO_VALUE",
    ]

    assert dispute["match_verdict"] == "FAIL" and dispute["status"] == "BLOCKED"
    assert dispute["grn_missing"] is True
    assert [b["code"] for b in dispute["top_blockers"]] == ["GRN_PRESENT", "GRN_SIGNED_STAMPED"]

    # No outbound messages before approval
    assert client.get("/api/integrations").json()["communications"]["dispatched"] == 0

    # ── Executive dashboard ───────────────────────────────────────
    dash = client.get("/api/dashboard").json()
    expected_total = 737500.0 + 107120.0 + 108560.0
    assert dash["case_count"] == 3 and dash["unpaid_count"] == 3
    assert dash["total_at_risk"] == expected_total
    assert dash["total_at_risk_in"] == "₹9,53,180.00"
    assert dash["missing_grn_count"] == 1
    assert dash["open_disputes_count"] == 0
    assert dash["pending_approvals_count"] == 0
    assert dash["blocked_value"] == 107120.0 + 108560.0
    assert dash["cleared_value"] == 737500.0
    assert dash["verdict_counts"] == {"PASS": 1, "FAIL": 2, "PENDING": 0}
    assert dash["high_43bh_risk_count"] == 0
    assert dash["overdue_count"] == 0
    assert len(dash["pipeline"]) == 3
    for row in dash["pipeline"]:
        assert row["timeline"] is not None and row["due_date_in"]
        assert row["risk_43bh"] in ("WATCH", "HIGH", "CLEARED")
        assert row["total_value_in"].startswith("₹")
    assert len(dash["attention"]) == 3
    # Blocked cases surface before the clean one
    assert dash["attention"][-1]["case_no"] == "PG-2026-001"

    acts = client.get("/api/activity?limit=10").json()["activity"]
    assert len(acts) == 3 and {a["agent_name"] for a in acts} == {"DocIngestionPipeline"}
    assert all(a["action"] == "ingest" and a["details"]["mode"] == "deterministic" for a in acts)


def test_seed_is_idempotent_per_case(client):
    seed(client)
    r = client.post("/api/seed", json={"reset": False, "ingest": True, "live": False})
    assert r.status_code == 200, r.text
    cases = client.get("/api/cases").json()["cases"]
    assert len(cases) == 3
    assert {c["case_no"] for c in cases} == {"PG-2026-001", "PG-2026-002", "PG-2026-003"}
    assert {c["status"] for c in cases} == {"CLEARED", "BLOCKED"}
    dash = client.get("/api/dashboard").json()
    assert dash["case_count"] == 3 and dash["total_at_risk"] == 737500.0 + 107120.0 + 108560.0
    # No duplicate approvals/disputes after re-seed
    assert client.get("/api/approvals").json()["approvals"] == []


# ──────────────────────────────────────────────────────────────────────
# Case detail, reply analysis, status transitions
# ──────────────────────────────────────────────────────────────────────
def test_clean_flow_reply_books_ap_and_extracts_acceptance_facts(client):
    seed(client)
    case = case_by_no(client, "PG-2026-001")
    detail = client.get(f"/api/cases/{case['id']}").json()
    assert detail["match_report"]["verdict"] == "PASS"
    assert len(detail["documents"]) == 4
    assert all(len(d["sha256"]) == 64 for d in detail["documents"])
    assert all(d["extraction_method"] == "heuristic-label-parser" for d in detail["documents"])
    assert detail["parsed"]["invoice"]["invoice_number"] == "SG/INV/2026-27/0187"
    assert detail["identifiers"]["grn_number"] == "GRN/2026/88412"
    assert detail["identifiers"]["eway_bill_number"] == "391827465012"
    assert detail["timeline"]["is_overdue"] is False
    assert detail["evidence_pack_url"] == f"/api/cases/{case['id']}/evidence-pack"
    assert len(detail["threads"]) == 2 and all(t["direction"] == "INBOUND" for t in detail["threads"])

    # Triage the existing buyer thread (no new message needed)
    r = client.post(f"/api/cases/{case['id']}/analyze-reply", json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["mode"] == "deterministic"
    assert out["analysis"]["dispute_detected"] is False
    assert out["analysis"]["dispute_kind"] is None
    facts = out["analysis"]["facts"]
    assert facts["grn_number"] == "GRN/2026/88412"
    assert facts["sap_booking_id"] == "5100892341"
    assert facts["expected_payment_date"] == days_from_today(10)
    assert facts["grn_date"] in ("", days_from_today(-15))
    assert out["draft"] is None
    assert out["status"] == "AP_BOOKED"
    assert out["case"]["status"] == "AP_BOOKED"
    assert out["case"]["sap_booking_id"] == "5100892341"
    assert out["case"]["expected_payment_date"] == days_from_today(10)
    assert out["case"]["disputes"] == []
    assert out["case"]["pending_approvals"] == []
    # threads stamped with per-message extraction
    assert all(t["processed"] is True for t in out["case"]["threads"])
    assert any(t["extracted"].get("sap_booking_id") == "5100892341" for t in out["case"]["threads"])

    # Nothing was sent, no approvals queued
    assert client.get("/api/approvals").json()["approvals"] == []
    assert client.get("/api/integrations").json()["communications"]["dispatched"] == 0

    # Agent run logged
    runs = out["case"]["agent_runs"]
    assert runs[0]["agent_name"] == "DisputeAndAcceptanceAgent"
    assert runs[0]["details"]["facts"]["sap_booking_id"] == "5100892341"


def test_missing_grn_dispute_queues_clarification_draft_for_human_approval(client):
    seed(client)
    case = case_by_no(client, "PG-2026-003")
    r = client.post(f"/api/cases/{case['id']}/analyze-reply", json={})
    assert r.status_code == 200, r.text
    out = r.json()
    a = out["analysis"]
    assert a["dispute_detected"] is True
    assert a["dispute_kind"] == "QUALITY_HOLD"
    assert a["severity"] == "HIGH" and a["requires_draft"] is True
    assert a["confidence"] >= 0.8
    assert a["primary_quote"] and "quality hold" in a["primary_quote"].lower() or "torn bags" in a["primary_quote"].lower()
    assert len(a["evidence_snippets"]) >= 2
    assert {e["channel"] for e in a["evidence_snippets"]} == {"EMAIL", "WHATSAPP"}
    assert out["status"] == "DISPUTE_FLAGGED"

    draft = out["draft"]
    assert draft["status"] == "PENDING_APPROVAL"
    assert draft["milestone"] == "DISPUTE_CLARIFICATION"
    assert draft["linked_dispute_kind"] == "QUALITY_HOLD"
    assert draft["channel"] == "EMAIL"
    assert draft["recipient"] == "ap@narmadacement.in"
    assert "VPP/TI/2026-27/0142" in draft["subject"] or "VPP/TI/2026-27/0142" in draft["body"]
    assert draft["evidence_refs"], "clarification draft must cite evidence"
    assert draft["approved_at"] is None and draft["sent_at"] is None
    assert draft["edited_by_human"] is False

    detail = out["case"]
    assert detail["status"] == "DISPUTE_FLAGGED"
    assert len(detail["disputes"]) == 1
    disp = detail["disputes"][0]
    assert disp["kind"] == "QUALITY_HOLD" and disp["status"] == "OPEN"
    assert disp["evidence_refs"] and any("torn" in e.lower() or "quality" in e.lower() for e in disp["evidence_refs"])
    assert detail["grn_missing"] is True
    assert detail["pending_approvals"][0]["draft_id"] == draft["draft_id"]

    # In the HITL approval queue — but NOTHING has been sent
    approvals = client.get("/api/approvals").json()["approvals"]
    assert len(approvals) == 1
    assert approvals[0]["draft_id"] == draft["draft_id"]
    assert approvals[0]["buyer_name"] == "Narmada Cement & Infra Limited"
    assert approvals[0]["invoice_value"] == 108560.0
    comms = client.get("/api/integrations").json()["communications"]
    assert comms["dispatched"] == 0 and comms["drafts_pending"] == 1

    # Dashboard reflects the open dispute + pending approval
    dash = client.get("/api/dashboard").json()
    assert dash["open_disputes_count"] == 1
    assert dash["pending_approvals_count"] == 1
    assert dash["disputed_value"] == 108560.0

    # Re-analysing with another neutral message reuses the open dispute & pending draft
    r2 = client.post(
        f"/api/cases/{case['id']}/analyze-reply",
        json={"message": "Awaiting your response on the open point.", "channel": "EMAIL"},
    )
    assert r2.status_code == 200, r2.text
    out2 = r2.json()
    assert out2["analysis"]["dispute_kind"] == "QUALITY_HOLD"
    assert out2["draft"]["draft_id"] == draft["draft_id"]
    assert len(client.get("/api/approvals").json()["approvals"]) == 1
    assert len(out2["case"]["disputes"]) == 1


def test_mismatch_case_reply_without_thread_errors_and_with_message_stays_blocked(client):
    seed(client)
    case = case_by_no(client, "PG-2026-002")
    r = client.post(f"/api/cases/{case['id']}/analyze-reply", json={})
    assert r.status_code == 400
    assert "No buyer reply" in r.json()["detail"]

    r2 = client.post(
        f"/api/cases/{case['id']}/analyze-reply",
        json={"message": "Thanks, we have noted the revised invoice.", "channel": "EMAIL"},
    )
    assert r2.status_code == 200, r2.text
    out = r2.json()
    assert out["analysis"]["dispute_detected"] is False
    assert out["status"] == "BLOCKED"
    assert out["case"]["status"] == "BLOCKED"
    assert out["draft"] is None
    assert len(out["case"]["threads"]) == 1
    assert out["message"]["message_id"].startswith("msg-")


def test_unknown_case_and_validation_errors(client):
    seed(client)
    assert client.get("/api/cases/999999").status_code == 404
    assert client.post("/api/cases/999999/analyze-reply", json={}).status_code == 404
    assert client.post("/api/cases/999999/draft-followup", json={}).status_code == 404
    assert client.post("/api/cases/999999/ingest", json={}).status_code == 404

    case = case_by_no(client, "PG-2026-001")
    bad = client.post(f"/api/cases/{case['id']}/analyze-reply", json={"message": "hi", "channel": "SMS"})
    assert bad.status_code == 400
    bad_ms = client.post(f"/api/cases/{case['id']}/draft-followup", json={"milestone": "NOPE"})
    assert bad_ms.status_code == 400
    bad_ch = client.post(f"/api/cases/{case['id']}/draft-followup", json={"channel": "FAX"})
    assert bad_ch.status_code == 400
    bad_fmt = client.get(f"/api/cases/{case['id']}/evidence-pack?format=xml")
    assert bad_fmt.status_code == 400


# ──────────────────────────────────────────────────────────────────────
# Follow-up drafting + HITL approval queue
# ──────────────────────────────────────────────────────────────────────
def test_followup_draft_and_one_click_approve_with_human_edits(client):
    from mcp_servers import store

    seed(client)
    case = case_by_no(client, "PG-2026-001")
    r = client.post(f"/api/cases/{case['id']}/draft-followup", json={"note": "Mention the SAP booking."})
    assert r.status_code == 200, r.text
    out = r.json()
    draft = out["draft"]
    assert draft["status"] == "PENDING_APPROVAL"
    assert draft["milestone"] == "MID_CYCLE"  # recommended by timeline (day 16 of 30)
    assert draft["channel"] == "EMAIL"
    assert draft["recipient"] == "ap.sharedservices@suryodayahi.in"
    assert draft["subject"] and "SG/INV/2026-27/0187" in (draft["subject"] + draft["body"])
    assert draft["body"] and len(draft["body"]) > 200
    assert draft["evidence_refs"]
    assert draft["approved_at"] is None and draft["sent_at"] is None
    assert out["case"]["status"] == "CLEARED"  # queuing a draft does not change case status
    assert out["case"]["pending_approvals"][0]["draft_id"] == draft["draft_id"]
    assert out["mode"] == "deterministic"

    # Still nothing sent
    assert store.fetch_outbox() == []
    pending = client.get("/api/approvals").json()["approvals"]
    assert len(pending) == 1 and pending[0]["draft_id"] == draft["draft_id"]

    # ── 1-click approval with human edits ─────────────────────────
    new_subject = "Payment status — Invoice SG/INV/2026-27/0187 (booked in SAP)"
    new_body = "Hello S. Menon,\n\nOur founder reviewed and edited this note.\n\nRegards,\nShree Ganesh Precision"
    ap = client.post(
        f"/api/approvals/{draft['draft_id']}/approve",
        json={"subject": new_subject, "body": new_body, "approved_by": "Amit (Founder)"},
    )
    assert ap.status_code == 200, ap.text
    res = ap.json()
    assert res["draft"]["status"] == "SENT"
    assert res["draft"]["edited_by_human"] is True
    assert res["draft"]["subject"] == new_subject and res["draft"]["body"] == new_body
    assert res["draft"]["approved_at"] is not None and res["draft"]["sent_at"] is not None
    assert res["dispatch"]["status"] == "SENT" and res["dispatch"]["provider"] == "mock-smtp"
    assert res["outbox_count"] == 1

    # Outbox + mock comms store + outbound thread mirror
    outbox = store.fetch_outbox(case["id"])
    assert len(outbox) == 1
    assert outbox[0]["body"] == new_body and outbox[0]["subject"] == new_subject
    assert outbox[0]["approved_by"] == "Amit (Founder)" and outbox[0]["edited_by_human"] is True
    stored_draft = store.get_draft(draft["draft_id"])
    assert stored_draft["status"] == "SENT" and stored_draft["approved_by"] == "Amit (Founder)"
    detail = res["case"]
    assert detail["status"] == "CLEARED"
    assert detail["pending_approvals"] == []
    sent_draft = next(d for d in detail["drafts"] if d["draft_id"] == draft["draft_id"])
    assert sent_draft["status"] == "SENT" and sent_draft["edited_by_human"] is True
    outbound = [t for t in detail["threads"] if t["direction"] == "OUTBOUND"]
    assert len(outbound) == 1
    assert outbound[0]["body"] == new_body
    assert outbound[0]["sender"] == "accounts@shreeganeshprecision.in"
    assert outbound[0]["recipient"] == "ap.sharedservices@suryodayahi.in"
    assert outbound[0]["extracted"]["draft_id"] == draft["draft_id"]
    assert detail["agent_runs"][0]["agent_name"] == "HITLApproval" and detail["agent_runs"][0]["action"] == "approve_dispatch"

    # Queue is empty; approve/reject again → 409; unknown → 404
    assert client.get("/api/approvals").json()["approvals"] == []
    again = client.post(f"/api/approvals/{draft['draft_id']}/approve", json={})
    assert again.status_code == 409
    reject_sent = client.post(f"/api/approvals/{draft['draft_id']}/reject", json={"reason": "too late"})
    assert reject_sent.status_code == 409
    assert client.post("/api/approvals/FU-9999-9999/approve", json={}).status_code == 404
    assert client.post("/api/approvals/FU-9999-9999/reject", json={}).status_code == 404
    assert len(store.fetch_outbox()) == 1  # never double-sent

    # SENT drafts visible via status filter
    sent_list = client.get("/api/approvals?status=SENT").json()["approvals"]
    assert len(sent_list) == 1 and sent_list[0]["draft_id"] == draft["draft_id"]


def test_approve_without_edits_marks_not_edited(client):
    from mcp_servers import store

    seed(client)
    case = case_by_no(client, "PG-2026-001")
    draft = client.post(f"/api/cases/{case['id']}/draft-followup", json={"milestone": "PRE_DUE_DATE"}).json()["draft"]
    assert draft["milestone"] == "PRE_DUE_DATE"
    r = client.post(f"/api/approvals/{draft['draft_id']}/approve", json={"approved_by": "Supplier (Founder)"})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["draft"]["status"] == "SENT"
    assert res["draft"]["edited_by_human"] is False
    assert res["draft"]["body"] == draft["body"]
    assert res["dispatch"]["message"].startswith("Dispatched")
    outbox = store.fetch_outbox(case["id"])
    assert len(outbox) == 1 and outbox[0]["edited_by_human"] is False


def test_reject_draft_never_sends(client):
    from mcp_servers import store

    seed(client)
    case = case_by_no(client, "PG-2026-003")
    draft = client.post(f"/api/cases/{case['id']}/draft-followup", json={}).json()["draft"]
    assert draft["milestone"] == "POST_DELIVERY"
    assert draft["status"] == "PENDING_APPROVAL"

    r = client.post(f"/api/approvals/{draft['draft_id']}/reject", json={"reason": "Too aggressive for this buyer"})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["draft"]["status"] == "REJECTED"
    assert res["draft"]["approved_at"] is None and res["draft"]["sent_at"] is None
    assert res["case"]["pending_approvals"] == []
    assert client.get("/api/approvals").json()["approvals"] == []
    assert store.fetch_outbox() == []
    assert store.get_draft(draft["draft_id"])["status"] == "REJECTED"
    assert store.get_draft(draft["draft_id"])["rejection_reason"] == "Too aggressive for this buyer"

    assert client.post(f"/api/approvals/{draft['draft_id']}/approve", json={}).status_code == 409
    assert client.post(f"/api/approvals/{draft['draft_id']}/reject", json={}).status_code == 409
    rejected = client.get("/api/approvals?status=REJECTED").json()["approvals"]
    assert len(rejected) == 1 and rejected[0]["draft_id"] == draft["draft_id"]
    assert store.fetch_outbox() == []


def test_whatsapp_followup_channel_validation_and_draft(client):
    seed(client)
    case = case_by_no(client, "PG-2026-001")
    r = client.post(
        f"/api/cases/{case['id']}/draft-followup",
        json={"milestone": "MID_CYCLE", "channel": "WHATSAPP"},
    )
    assert r.status_code == 200, r.text
    d = r.json()["draft"]
    assert d["channel"] == "WHATSAPP" and d["recipient"] == "+91 98250 77012"
    assert d["status"] == "PENDING_APPROVAL"

    ap = client.post(f"/api/approvals/{d['draft_id']}/approve", json={})
    assert ap.status_code == 200, ap.text
    assert ap.json()["dispatch"]["provider"] == "mock-whatsapp-business-api"


# ──────────────────────────────────────────────────────────────────────
# Evidence pack — JSON + PDF
# ──────────────────────────────────────────────────────────────────────
def test_evidence_pack_json_is_hashed_and_complete(client):
    seed(client)
    case = case_by_no(client, "PG-2026-003")
    client.post(f"/api/cases/{case['id']}/analyze-reply", json={})

    r = client.get(f"/api/cases/{case['id']}/evidence-pack")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    pack = r.json()
    assert pack["pack_version"] == "evidence-pack-1.0.0"
    assert "TReDS" in pack["purpose"] and "MSME ODR" in pack["purpose"]
    assert pack["case"]["case_no"] == "PG-2026-003"
    assert pack["case"]["status"] == "DISPUTE_FLAGGED"
    assert pack["supplier"]["name"] == "Vindhya Polymers & Packaging"
    assert pack["supplier"]["udyam_number"] == "UDYAM-MP-23-0067812"
    assert pack["buyer"]["name"] == "Narmada Cement & Infra Limited"
    assert pack["invoice"]["invoice_number"] == "VPP/TI/2026-27/0142"
    assert pack["invoice"]["total_value"] == 108560.0

    # 3-way firewall report
    m = pack["three_way_match"]
    assert m["verdict"] == "FAIL"
    assert [b["code"] for b in m["blockers"]] == ["GRN_PRESENT", "GRN_SIGNED_STAMPED"]
    assert m["computed"]["tax_structure"] == "INTER_STATE"
    assert m["computed"]["expected_igst"] == 16560.0
    assert len(m["checks"]) >= 20 and all("status" in c for c in m["checks"])
    assert m["documents_fingerprint"] and len(m["documents_fingerprint"]) == 64

    # Statutory position
    sp = pack["statutory_position"]
    assert sp["due_date"] == days_from_today(21)  # acceptance -9d + 30 days
    assert sp["effective_credit_days"] == 30 and sp["capped"] is False
    assert sp["status"] == "BEFORE_DUE"
    assert sp["section_43bh_risk"] == "WATCH"
    assert sp["msmed_section"].startswith("Section 15")
    assert sp["interest_claim"] is None  # not yet overdue

    # Documents with integrity hashes
    docs = pack["evidence_documents"]
    assert len(docs) == 4
    assert all(len(d["sha256"]) == 64 for d in docs)
    assert {d["doc_type"] for d in docs} == {"PO", "CHALLAN_GRN", "EWAY_BILL", "TAX_INVOICE"}

    # Communication log + dispute register + approval trail
    assert len(pack["communication_log"]) == 2
    assert pack["communication_log"][0]["body"].startswith("Dear Sir")
    assert len(pack["dispute_register"]) == 1 and pack["dispute_register"][0]["kind"] == "QUALITY_HOLD"
    dh = pack["draft_history"]
    assert len(dh) == 1 and dh[0]["status"] == "PENDING_APPROVAL"
    assert dh[0]["milestone"] == "DISPUTE_CLARIFICATION"
    assert dh[0]["linked_dispute_kind"] == "QUALITY_HOLD"

    # Integrity hash is reproducible from the pack
    integ = pack.pop("integrity")
    assert integ["algorithm"] == "SHA-256" and integ["documents_hashed"] == 4
    canonical = json.dumps(pack, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == integ["pack_hash"]

    # Download header
    dl = client.get(f"/api/cases/{case['id']}/evidence-pack?format=json&download=true")
    assert "attachment" in dl.headers["content-disposition"]
    assert "PayGuard_Evidence_PG-2026-003.json" in dl.headers["content-disposition"]


def test_evidence_pack_pdf_renders_parseable_document(client):
    from pypdf import PdfReader

    seed(client)
    case = case_by_no(client, "PG-2026-003")
    client.post(f"/api/cases/{case['id']}/analyze-reply", json={})

    r = client.get(f"/api/cases/{case['id']}/evidence-pack?format=pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert "PayGuard_Evidence_PG-2026-003.pdf" in r.headers["content-disposition"]
    assert r.content[:5] == b"%PDF-"
    assert len(r.content) > 8_000

    reader = PdfReader(BytesIO(r.content))
    assert len(reader.pages) >= 3
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    for needle in (
        "PayGuard MSME", "Pre-Litigation Evidence Dossier", "PG-2026-003",
        "VPP/TI/2026-27/0142", "Vindhya Polymers", "Narmada Cement",
        "FAIL", "GRN_PRESENT", "Rs. 1,08,560.00", "QUALITY_HOLD",
        "PENDING", "FU-", "SHA-256", "MSMED",
    ):
        assert needle in text, f"PDF missing text: {needle!r}"

    # Clean PASS case also renders
    clean = case_by_no(client, "PG-2026-001")
    r2 = client.get(f"/api/cases/{clean['id']}/evidence-pack?format=pdf")
    assert r2.status_code == 200 and r2.content[:5] == b"%PDF-"
    text2 = "\n".join((p.extract_text() or "") for p in PdfReader(BytesIO(r2.content)).pages)
    assert "PASS" in text2 and "PG-2026-001" in text2 and "SG/INV/2026-27/0187" in text2


# ──────────────────────────────────────────────────────────────────────
# Uploads & ingestion
# ──────────────────────────────────────────────────────────────────────
def test_create_case_upload_documents_and_auto_ingest(client):
    seed(client, ingest=False)  # only for supplier/buyer registry warm-up isn't needed; we reset anyway
    fx = load_fixture("clean_flow")
    create = client.post("/api/cases", json={
        "case_no": "PG-2026-101",
        "supplier": fx["supplier"],
        "buyer": fx["buyer"],
        "has_written_agreement": True,
        "credit_days": 30,
    })
    assert create.status_code == 201, create.text
    cid = create.json()["case"]["id"]
    assert create.json()["case"]["status"] == "DRAFT"
    assert create.json()["case"]["match_report"] is None

    files = [
        ("files", (d["file_name"], d["text"].encode("utf-8"), "text/plain"))
        for d in fx["documents"]
    ]
    up = client.post(f"/api/cases/{cid}/upload", files=files, data={"ingest": "true", "live": "false"})
    assert up.status_code == 200, up.text
    out = up.json()
    assert len(out["uploaded"]) == 4
    assert {d["doc_type"] for d in out["uploaded"]} == {"PO", "CHALLAN_GRN", "EWAY_BILL", "TAX_INVOICE"}
    assert all(d["source"] == "upload" and len(d["sha256"]) == 64 for d in out["uploaded"])
    assert out["ingested"] is True
    assert out["ingest"]["verdict"] == "PASS" and out["ingest"]["blocker_codes"] == []
    c = out["case"]
    assert c["status"] == "CLEARED" and c["match_verdict"] == "PASS"
    assert c["invoice_number"] == "SG/INV/2026-27/0187"
    assert c["total_value"] == 737500.0 and c["taxable_value"] == 625000.0
    assert c["identifiers"]["grn_number"] == "GRN/2026/88412"
    assert c["identifiers"]["eway_bill_number"] == "391827465012"
    assert c["identifiers"]["sap_booking_id"] == ""  # SAP booking only comes from buyer replies
    assert len(c["documents"]) == 4

    # Uploaded files are persisted on disk
    from config import settings

    for d in out["uploaded"]:
        p = settings.uploads_path / d["file_name"]
        assert any(settings.uploads_path.glob(f"*{d['file_name'].split('.')[0]}*")), p
    # Re-running ingest via its own endpoint is stable
    re_ing = client.post(f"/api/cases/{cid}/ingest", json={"live": False})
    assert re_ing.status_code == 200, re_ing.text
    assert re_ing.json()["verdict"] == "PASS"
    assert len(re_ing.json()["case"]["match_reports"] if "match_reports" in re_ing.json()["case"] else []) == 0  # detail exposes latest only
    assert re_ing.json()["case"]["match_report"]["verdict"] == "PASS"


def test_upload_replaces_same_doc_type_and_reruns_firewall(client):
    seed(client)
    mismatch = case_by_no(client, "PG-2026-002")
    before = client.get(f"/api/cases/{mismatch['id']}").json()
    assert len(before["documents"]) == 4

    # Re-upload the same invoice file explicitly typed → replaces the old TAX_INVOICE document
    fx = load_fixture("mismatch_case")
    inv_doc = next(d for d in fx["documents"] if d["doc_type"] == "TAX_INVOICE")
    raw = inv_doc["text"].encode("utf-8")
    up = client.post(
        f"/api/cases/{mismatch['id']}/upload",
        files=[("files", ("CORRECTED_INV.txt", raw, "text/plain"))],
        data={"doc_type": "TAX_INVOICE", "ingest": "true", "live": "false"},
    )
    assert up.status_code == 200, up.text
    out = up.json()
    assert len(out["uploaded"]) == 1
    assert out["uploaded"][0]["doc_type"] == "TAX_INVOICE"
    assert out["uploaded"][0]["sha256"] == hashlib.sha256(raw).hexdigest()
    c = out["case"]
    assert len(c["documents"]) == 4  # replaced, not duplicated
    inv_after = next(d for d in c["documents"] if d["doc_type"] == "TAX_INVOICE")
    assert inv_after["file_name"] == "CORRECTED_INV.txt" and inv_after["sha256"] == hashlib.sha256(raw).hexdigest()
    assert c["status"] == "BLOCKED"
    assert [b["code"] for b in c["match_report"]["blockers"]] == [
        "LINE_1_HSN", "LINE_1_QTY", "LINE_1_RATE", "TAX_MATH", "INVOICE_WITHIN_PO_VALUE",
    ]

    # Upload without ingest just stores the doc
    up2 = client.post(
        f"/api/cases/{mismatch['id']}/upload",
        files=[("files", ("notes.txt", b"Delivery scheduled for Friday.", "text/plain"))],
        data={"doc_type": "OTHER", "ingest": "false"},
    )
    assert up2.status_code == 200, up2.text
    out2 = up2.json()
    assert out2["ingested"] is False and out2["ingest"] is None
    assert len(out2["case"]["documents"]) == 5  # OTHER is appended without replacing

    # Empty file → 400
    empty = client.post(
        f"/api/cases/{mismatch['id']}/upload",
        files=[("files", ("empty.txt", b"", "text/plain"))],
        data={"ingest": "false"},
    )
    assert empty.status_code == 400


# ──────────────────────────────────────────────────────────────────────
# Root agent orchestration (offline deterministic router)
# ──────────────────────────────────────────────────────────────────────
def test_orchestrate_routes_followup_reply_accounting_ingest(client):
    seed(client)
    clean = case_by_no(client, "PG-2026-001")
    dispute = case_by_no(client, "PG-2026-003")

    # 1. Draft reminder → follow-up route → queued draft (PENDING_APPROVAL)
    r = client.post("/api/orchestrate", json={
        "case_id": clean["id"],
        "event": "Draft a polite pre-due follow-up reminder to the buyer accounts payable team",
        "payload": {"note": "Reference SAP booking 5100892341 if available."},
    })
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["mode"] == "deterministic" and out["status"] == "OK"
    rec = out["reconciled"]["followup"]
    assert out["route"] == "followup" and rec["route"] == "followup"
    assert rec["status"] == "ok" and rec["draft_id"]
    assert rec["milestone"] == "MID_CYCLE"
    assert len(out["case"]["pending_approvals"]) == 1
    assert out["case"]["agent_runs"][0]["agent_name"] == "PayGuardRootAgent"
    assert out["case"]["agent_runs"][0]["details"]["keyword_route"] == "followup"

    # 2. Buyer reply dispute → reply route → dispute + clarification draft
    r2 = client.post("/api/orchestrate", json={
        "case_id": dispute["id"],
        "event": "Buyer replied on WhatsApp raising a quality dispute",
    })
    assert r2.status_code == 200, r2.text
    out2 = r2.json()
    rec2 = out2["reconciled"]["reply"]
    assert out2["route"] == "reply" and rec2["route"] == "reply"
    assert rec2["dispute_detected"] is True
    assert rec2["dispute_kind"] == "QUALITY_HOLD"
    assert out2["case"]["status"] == "DISPUTE_FLAGGED"
    assert out2["case"]["dispute_kind"] == "QUALITY_HOLD"
    assert rec2["draft_id"] in [d["draft_id"] for d in out2["case"]["pending_approvals"]]

    # 3. Accounting sync → accounting MCP connector, idempotent
    r3 = client.post("/api/orchestrate", json={
        "case_id": clean["id"],
        "event": "Sync this invoice to Tally Prime accounting",
    })
    assert r3.status_code == 200, r3.text
    out3 = r3.json()
    rec3 = out3["reconciled"]["accounting"]
    assert out3["route"] == "accounting" and rec3["status"] == "ok"
    assert rec3["provider"] == "Tally Prime"
    voucher = rec3["voucher_no"]
    assert voucher and voucher.startswith("TALLY-SL")
    integ = client.get("/api/integrations").json()
    assert integ["accounting"]["synced_count"] == 1
    assert integ["accounting"]["syncs"][0]["case_id"] == clean["id"]
    assert integ["accounting"]["syncs"][0]["provider"] == "tally_prime"
    assert integ["accounting"]["ledger"]["by_provider"]["tally_prime"]["count"] == 1

    r3b = client.post("/api/orchestrate", json={
        "case_id": clean["id"],
        "event": "Sync this invoice to Tally Prime accounting again",
    })
    assert r3b.status_code == 200
    assert r3b.json()["reconciled"]["accounting"]["voucher_no"] == voucher
    assert client.get("/api/integrations").json()["accounting"]["synced_count"] == 1

    # 4. Re-run firewall → ingest route
    r4 = client.post("/api/orchestrate", json={
        "case_id": clean["id"],
        "event": "Re-run the 3-way match firewall on the uploaded documents",
    })
    assert r4.status_code == 200, r4.text
    out4 = r4.json()
    rec4 = out4["reconciled"]["ingest"]
    assert out4["route"] == "ingest" and rec4["verdict"] == "PASS"
    assert rec4["blocker_codes"] == []
    # Case still CLEARED (no regression, no drafts sent)
    assert out4["case"]["stored_status"] == "CLEARED"
    assert client.get("/api/integrations").json()["communications"]["dispatched"] == 0


# ──────────────────────────────────────────────────────────────────────
# MSMED timeline simulator + accounting endpoint
# ──────────────────────────────────────────────────────────────────────
def test_timeline_simulate_before_due_and_overdue_with_interest(client):
    # Written agreement, 30 days, 21 days elapsed → BEFORE_DUE
    r = client.post("/api/timeline/simulate", json={
        "acceptance_date": "2026-12-01", "credit_days": 30, "has_written_agreement": True, "as_of": "2026-12-22",
    })
    assert r.status_code == 200, r.text
    out = r.json()
    tl = out["timeline"]
    assert tl["status"] == "BEFORE_DUE" and tl["days_since_acceptance"] == 21 and tl["days_remaining"] == 9
    assert tl["due_date"] == "2026-12-31" and tl["due_date_in"] == "31-12-2026"
    assert tl["effective_credit_days"] == 30 and tl["basis"] == "WRITTEN_AGREEMENT"
    assert tl["section_43bh_risk"] == "WATCH"
    assert out["interest"] is None
    assert out["statutory_rate"]["annual_rate_pct"] == 16.5

    # No written agreement → 15-day default; overdue with §16 interest when principal supplied
    r2 = client.post("/api/timeline/simulate", json={
        "acceptance_date": "01-10-2026", "credit_days": 45, "has_written_agreement": False,
        "as_of": "2026-12-22", "principal": 100000,
    })
    assert r2.status_code == 200, r2.text
    o2 = r2.json()
    t2 = o2["timeline"]
    assert t2["effective_credit_days"] == 15 and t2["basis"] == "NO_WRITTEN_AGREEMENT_DEFAULT_15"
    assert t2["status"] == "OVERDUE" and t2["days_overdue"] == 67 and t2["is_overdue"] is True
    assert t2["interest_eligible"] is True and t2["section_43bh_risk"] == "HIGH"
    assert t2["days_late_interest"] == 67 and t2["recommended_milestone"] == "STATUTORY_THRESHOLD"
    interest = o2["interest"]
    assert interest["principal"] == 100000.0 and interest["overdue_days"] == 67
    assert interest["statutory_annual_rate_pct"] == 16.5
    assert interest["full_months"] == 2 and interest["residual_days"] == 7
    assert interest["interest"] > 0 and interest["total_payable"] == round(100000 + interest["interest"], 2)
    assert "compounded" in interest["formula"].lower() or "×" in interest["formula"] or "*" in interest["formula"]

    # Written agreement capped at 45 days
    r3 = client.post("/api/timeline/simulate", json={
        "acceptance_date": "2026-11-20", "credit_days": 60, "has_written_agreement": True, "as_of": "2026-12-22",
    })
    t3 = r3.json()["timeline"]
    assert t3["effective_credit_days"] == 45 and t3["capped"] is True and t3["basis"] == "CAPPED_AT_45_DAYS"
    assert t3["due_date"] == "2027-01-04"

    # Paid late → PAID_LATE with interest eligibility
    r4 = client.post("/api/timeline/simulate", json={
        "acceptance_date": "2026-10-01", "credit_days": 30, "has_written_agreement": True,
        "as_of": "2026-12-22", "paid_date": "2026-11-20",
    })
    t4 = r4.json()["timeline"]
    assert t4["status"] == "PAID_LATE" and t4["days_overdue"] == 20
    assert t4["section_43bh_risk"] == "HIGH"

    # Bad inputs → 400
    assert client.post("/api/timeline/simulate", json={"acceptance_date": "not-a-date"}).status_code == 400


def test_integrations_overview_and_accounting_sync_endpoint(client):
    seed(client)
    clean = case_by_no(client, "PG-2026-001")
    overview = client.get("/api/integrations").json()
    assert overview["communications"]["dispatched"] == 0
    assert overview["communications"]["thread_messages"] == 4  # 2 each on clean_flow & missing_grn_dispute
    assert overview["accounting"]["synced_count"] == 0
    assert overview["accounting"]["providers"][0]["id"] == "tally_prime"
    assert overview["ai"]["framework"].startswith("Google ADK")
    assert overview["database"]["cases"] == 3

    r = client.post(f"/api/integrations/sync/{clean['id']}", json={"provider": "zoho_books"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["new_rows"] == 1
    assert out["result"]["status"] == "SYNCED" and out["result"]["provider"] == "Zoho Books"
    assert out["result"]["voucher_no"].startswith("ZOHO-INV")
    assert len(out["syncs"]) == 1 and out["syncs"][0]["provider"] == "zoho_books"
    assert out["case"]["agent_runs"][0]["agent_name"] == "AccountingMCP"

    # Idempotent re-sync
    r2 = client.post(f"/api/integrations/sync/{clean['id']}", json={"provider": "zoho_books"})
    assert r2.status_code == 200, r2.text
    assert r2.json()["new_rows"] == 0
    assert r2.json()["result"]["voucher_no"] == out["result"]["voucher_no"]
    assert len(r2.json()["syncs"]) == 1

    # Unknown provider → 400
    bad = client.post(f"/api/integrations/sync/{clean['id']}", json={"provider": "quickbooks"})
    assert bad.status_code == 400

    # Ledger summary reflects sync
    ledger = client.get("/api/integrations").json()["accounting"]["ledger"]
    assert ledger["synced_count"] == 1 and ledger["by_provider"]["zoho_books"]["count"] == 1
    assert ledger["by_provider"]["zoho_books"]["total_value"] == 737500.0
