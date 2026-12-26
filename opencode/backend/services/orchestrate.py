"""
PayGuardRootAgent orchestration service.

Routes one supplier event through the ADK root agent (`PayGuardRootAgent` + sub-agents
`DocIngestionPipeline`, `DisputeAndAcceptanceAgent`, `FollowUpAgent`, plus the accounting MCP
toolset). Whatever the LLM does, the service reconciles every produced artifact back into the
database and guarantees the intent implied by the event is actually carried out:
  • live path   — run the root agent, then reconcile parsed docs/match report, reply triage,
                  drafts and accounting syncs from session state / stores.
  • offline path (or live fallback) — keyword-route the event to the same deterministic services.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from agents.root_agent import root_agent
from agents.runtime import run_agent
from config import settings
from models import InvoiceCase
from mcp_servers import store
from schemas import AnalyzeReplyRequest, DraftFollowupRequest
from services.accounting import sync_case_to_accounting
from services.context import context_from_case
from services.errors import BadRequestError
from services.followup import draft_followup
from services.ingestion import can_run_live, ingest_case, raw_docs_for_state
from services.reconcile import (
    apply_parsed_documents,
    apply_reply_analysis,
    persist_match_result,
    record_run,
    sync_accounting_rows,
    sync_drafts_from_store,
    sync_store_threads,
)
from services.replies import analyze_reply
from services.serializers import buyer_dict, compute_timeline, supplier_dict

log = logging.getLogger("payguard.services.orchestrate")

_INGEST_WORDS = (
    "upload", "document", "documents", "3-way", "three-way", "three way", "match", "firewall",
    "ingest", "parse", "verify the invoice", "verify invoice", "pre-submission", "pre submission",
)
_REPLY_WORDS = (
    "reply", "replies", "replied", "buyer message", "buyer messages", "buyer said", "whatsapp",
    "quality", "short supply", "dispute", "objection", "acceptance", "accepted", "silent",
    "triage", "analyze reply", "analyse reply", "analyse the reply", "analyze the reply",
)
_FOLLOWUP_WORDS = (
    "draft", "follow-up", "followup", "follow up", "reminder", "payment status", "nudge",
    "chase", "escalation", "escalate", "notice", "message to buyer", "email to buyer",
)
_ACCOUNTING_WORDS = ("tally", "zoho", "accounting", "ledger", "books", "voucher")


def _keyword_route(event: str, case: InvoiceCase) -> str:
    low = (event or "").lower()
    if any(w in low for w in _ACCOUNTING_WORDS):
        return "accounting"
    if any(w in low for w in _INGEST_WORDS):
        return "ingest"
    if any(w in low for w in _REPLY_WORDS):
        return "reply"
    if any(w in low for w in _FOLLOWUP_WORDS):
        return "followup"
    # sensible default based on case state
    if case.latest_match_report is None and case.documents:
        return "ingest"
    if store.fetch_threads(case.id) and case.status in ("BLOCKED", "CLEARED", "DRAFT"):
        return "reply"
    return "followup"


def _draft_ids(case_id: int | str) -> list[str]:
    return [d.get("draft_id") for d in store.list_drafts(case_id) if d.get("draft_id")]


def _synced_keys() -> set[tuple[str, str]]:
    return {
        (str(r.get("case_id")), str(r.get("provider")))
        for r in store.list_synced_invoices()
    }


async def _run_route(
    session: AsyncSession,
    case: InvoiceCase,
    route: str,
    payload: dict[str, Any],
    today: date | None,
) -> dict[str, Any]:
    """Execute one deterministic route (no LLM) and return a small outcome record."""
    try:
        if route == "ingest":
            out = await ingest_case(
                session, case, today=today, requested=str(payload.get("event") or ""),
                live_override=False, source="orchestrate",
            )
            return {"route": "ingest", "status": "ok", "verdict": out.get("verdict"), "blocker_codes": out.get("blocker_codes")}
        if route == "reply":
            out = await analyze_reply(
                session, case, AnalyzeReplyRequest(draft_clarification=True), today=today, live_override=False,
            )
            brief = out.get("analysis") or {}
            return {
                "route": "reply", "status": "ok", "dispute_detected": brief.get("dispute_detected"),
                "dispute_kind": brief.get("dispute_kind"),
                "draft_id": (out.get("draft").draft_id if out.get("draft") else None),
            }
        if route == "followup":
            req = DraftFollowupRequest(
                milestone=payload.get("milestone"),
                channel=payload.get("channel"),
                note=payload.get("note"),
            )
            out = await draft_followup(session, case, req, today=today, live_override=False)
            draft = out.get("draft")
            return {
                "route": "followup", "status": "ok",
                "draft_id": draft.draft_id if draft else None,
                "milestone": draft.milestone if draft else None,
            }
        if route == "accounting":
            out = await sync_case_to_accounting(session, case, provider=str(payload.get("provider") or "tally_prime"))
            res = out.get("result") or {}
            return {"route": "accounting", "status": "ok", "voucher_no": res.get("voucher_no"), "provider": res.get("provider")}
    except BadRequestError as exc:
        return {"route": route, "status": "skipped", "reason": str(exc)}
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Deterministic route %s failed", route)
        return {"route": route, "status": "error", "reason": f"{type(exc).__name__}: {exc}"}
    return {"route": route, "status": "skipped", "reason": "unknown route"}


async def orchestrate(
    session: AsyncSession,
    case: InvoiceCase,
    event: str,
    payload: dict[str, Any] | None = None,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    payload = dict(payload or {})
    event_text = (event or "Upload documents and run the firewall").strip() or "Upload documents and run the firewall"
    route = _keyword_route(event_text, case)
    payload.setdefault("event", event_text)

    ctx = context_from_case(case)
    timeline, _interest = compute_timeline(case, today)
    m = case.latest_match_report
    before_drafts = _draft_ids(case.id)
    before_accounting = _synced_keys()
    raw_docs = raw_docs_for_state(case)
    raw_replies = store.fetch_threads(case.id, include_outbound=False)
    milestone = str(payload.get("milestone") or (timeline or {}).get("recommended_milestone") or "POST_DELIVERY").upper()
    channel = str(payload.get("channel") or "EMAIL").upper()
    sync_requested = route == "accounting" or bool(payload.get("sync_accounting"))

    live = can_run_live(payload.get("live") if isinstance(payload.get("live"), bool) else None)
    from agents.model_factory import model_label as _model_label

    model_label = _model_label("fast", live=live)
    seed: dict[str, Any] = {
        "case_id": str(case.id),
        "case_no": case.case_no,
        "case_context": ctx,
        "supplier": supplier_dict(case.supplier),
        "buyer": buyer_dict(case.buyer),
        "timeline": timeline or {},
        "match_report": (
            {"verdict": m.verdict, "blockers": m.blockers or [], "counts": {"failed": len(m.blockers or [])}}
            if m else None
        ),
        "raw_documents": raw_docs,
        "raw_replies": raw_replies,
        "milestone": milestone,
        "channel": channel,
        "note": str(payload.get("note") or ""),
        "draft_requested": True,
        "accounting_sync_requested": sync_requested,
        "draft_ids_before": before_drafts,
        "model_label": model_label,
    }

    actions: list[str] = []
    reconciled: dict[str, Any] = {}
    state: dict[str, Any] | None = None
    res: dict[str, Any] = {}
    mode = "deterministic"
    error_note: str | None = None
    status = "OK"
    summary = ""
    tool_names: list[str] = []
    final_text = ""

    if live:
        try:
            res = await run_agent(
                root_agent,
                f"SUPPLIER EVENT: {event_text}",
                state=seed,
                app_name="payguard-root",
            )
            state = res.get("state") or {}
            mode = "live"
        except Exception as exc:  # transient failures already retried inside run_agent
            log.warning("PayGuardRootAgent live run failed (%s); routing deterministically", exc)
            error_note = f"{type(exc).__name__}: {str(exc)[:240]}"
            state = None

    if state is not None:
        tool_names = [c.get("name") for c in (res.get("tool_calls") or [])]
        final_text = (res.get("final_text") or "").strip()
        actions.append("live:PayGuardRootAgent")

        # ── Reconcile ingestion artifact ───────────────────────────────
        parsed_docs = state.get("parsed_docs")
        report = state.get("match_report")
        did_ingest = isinstance(parsed_docs, dict) and isinstance(report, dict) and bool(report.get("verdict"))
        if did_ingest:
            # Recompute the verdict deterministically from whatever was parsed (zero LLM math)
            from agents.ingestion_pipeline import run_match_into_state

            recompute_state = {"parsed_docs": parsed_docs}
            try:
                report = run_match_into_state(recompute_state)
            except Exception as exc:  # pragma: no cover - malformed parse
                log.warning("Recompute of match report failed during orchestrate (%s)", exc)
            apply_parsed_documents(case, parsed_docs)
            mr = persist_match_result(session, case, parsed_docs, report, today=today)
            reconciled["ingestion"] = {
                "verdict": report.get("verdict"),
                "blocker_codes": [b.get("code") for b in (report.get("blockers") or [])],
                "match_report_id": mr.id,
            }
            actions.append("reconciled:ingestion")
        elif route == "ingest":
            out = await _run_route(session, case, "ingest", payload, today)
            reconciled["ingestion"] = out
            actions.append(f"fallback:ingest:{out.get('status')}")

        # ── Reconcile dispute / reply-analysis artifact ────────────────
        analysis = state.get("reply_analysis")
        did_reply = isinstance(analysis, dict) and bool(analysis.get("dispute"))
        if did_reply:
            msgs = sync_store_threads(session, case)
            outcome = apply_reply_analysis(session, case, state, msgs, today=today)
            reconciled["reply"] = {
                "dispute_detected": bool((analysis.get("dispute") or {}).get("dispute_detected")),
                "dispute_kind": (analysis.get("dispute") or {}).get("kind"),
                "draft_id": outcome["draft"].draft_id if outcome.get("draft") else None,
            }
            actions.append("reconciled:reply_analysis")
        elif route == "reply":
            out = await _run_route(session, case, "reply", payload, today)
            reconciled["reply"] = out
            actions.append(f"fallback:reply:{out.get('status')}")

        # ── Reconcile drafts queued during the root run ────────────────
        sync_drafts_from_store(session, case)
        new_draft_ids = [d for d in _draft_ids(case.id) if d not in before_drafts]
        did_followup = bool(new_draft_ids)
        if did_followup:
            reconciled["followup"] = {"new_draft_ids": new_draft_ids}
            actions.append("reconciled:drafts")
        elif route == "followup":
            out = await _run_route(session, case, "followup", payload, today)
            reconciled["followup"] = out
            actions.append(f"fallback:followup:{out.get('status')}")

        # ── Reconcile accounting syncs ─────────────────────────────────
        await sync_accounting_rows(session, case)
        new_syncs = sorted(_synced_keys() - before_accounting)
        did_accounting = bool(new_syncs)
        if did_accounting:
            reconciled["accounting"] = {"new_syncs": [{"case_id": c, "provider": p} for c, p in new_syncs]}
            actions.append("reconciled:accounting")
        elif route == "accounting" or (sync_requested and not did_accounting and route != "accounting"):
            out = await _run_route(session, case, "accounting", payload, today)
            reconciled["accounting"] = out
            actions.append(f"fallback:accounting:{out.get('status')}")

        routed_from_state = []
        if did_ingest:
            routed_from_state.append("DocIngestionPipeline")
        if did_reply:
            routed_from_state.append("DisputeAndAcceptanceAgent")
        if did_followup:
            routed_from_state.append("FollowUpAgent")
        if did_accounting:
            routed_from_state.append("AccountingMCP")
        summary = final_text[:400] if final_text else f"Routed to {', '.join(routed_from_state) or route}."
    else:
        # ── Deterministic / offline path ───────────────────────────────
        mode = "deterministic"
        out = await _run_route(session, case, route, payload, today)
        reconciled[route] = out
        actions.append(f"deterministic:{route}:{out.get('status')}")
        if out.get("status") != "ok":
            status = "PARTIAL" if out.get("status") == "skipped" else "ERROR"
        tool_names = []
        final_text = (
            f"Routed '{event_text[:120]}' → {route} ({out.get('status')})."
            + (f" Note: {out.get('reason')}" if out.get("reason") else "")
        )
        summary = (
            f"Deterministic router: '{event_text[:100]}' → {route} ({out.get('status')})."
            + (f" Draft {out.get('draft_id')} queued as PENDING_APPROVAL." if out.get("draft_id") else "")
        )
        routed_from_state = []

    await session.flush()
    latency_ms = int(res.get("latency_ms") or 0)
    record_run(
        session,
        case.id,
        agent_name="PayGuardRootAgent",
        action="orchestrate",
        status=status,
        model=model_label,
        latency_ms=latency_ms,
        summary=summary,
        details={
            "event": event_text,
            "keyword_route": route,
            "mode": mode,
            "routed_to": routed_from_state,
            "actions": actions,
            "reconciled": reconciled,
            "tool_calls": tool_names,
            "final_text": final_text[:900],
            "error": error_note,
        },
    )
    await session.flush()

    return {
        "event": event_text,
        "route": route,
        "routed_to": routed_from_state,
        "mode": mode,
        "model": model_label,
        "status": status,
        "final_text": final_text,
        "tool_calls": tool_names,
        "actions": actions,
        "reconciled": reconciled,
        "latency_ms": latency_ms,
        "error": error_note,
    }


__all__ = ["orchestrate", "_keyword_route"]
