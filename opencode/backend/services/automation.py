"""Automation service: daily MSMED milestone follow-up scan (Day 7 / 25 / 38 / 43 after acceptance).

Runs from APScheduler once a day (default 09:00 IST) or on-demand via
`POST /api/automation/followups/scan`. For each unpaid case whose `days_since_acceptance` matches
one of the cadence days, it queues a milestone-aware follow-up draft through `draft_followup`
(ALWAYS PENDING_APPROVAL — strict HITL) and optionally pushes a Telegram card with 1-click buttons.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from agents.draft_templates import MILESTONES
from config import settings
from database import session_scope
from mcp_servers import telegram
from schemas import DraftFollowupRequest
from services.errors import BadRequestError
from services.followup import draft_followup
from services.repo import load_all_cases
from services.serializers import compute_timeline, draft_dict
from workspaces import active_telegram_token, list_workspaces, open_session, workspace_scope

log = logging.getLogger("payguard.automation")

# MSMED §15 cadence: gentle nudge → acceptance check → pre-due reminder → statutory threshold
MILESTONE_DAY_MAP: dict[int, str] = {
    7: "POST_DELIVERY",
    25: "MID_CYCLE",
    38: "PRE_DUE_DATE",
    43: "STATUTORY_THRESHOLD",
}
DAY_FOR_MILESTONE: dict[str, int] = {v: k for k, v in MILESTONE_DAY_MAP.items()}
_MILESTONE_LABELS = {
    "POST_DELIVERY": "Deliverables/GRN confirmation",
    "MID_CYCLE": "Mid-cycle acceptance & AP booking check",
    "PRE_DUE_DATE": "Pre-due-date payment reminder",
    "STATUTORY_THRESHOLD": "MSMED §15 statutory threshold notice",
}


def _scheduler_now() -> datetime:
    """Current wall-clock time in the configured scheduler timezone (default Asia/Kolkata)."""
    try:
        return datetime.now(ZoneInfo(settings.scheduler_timezone))
    except Exception:
        return datetime.now().astimezone()


def milestone_for_day(days_since_acceptance: int | None) -> str | None:
    if days_since_acceptance is None:
        return None
    return MILESTONE_DAY_MAP.get(int(days_since_acceptance))


async def run_followup_scan(
    session: AsyncSession,
    *,
    today: date | None = None,
    milestone: str | None = None,
    days: int | None = None,
    live_override: bool | None = None,
    notify_telegram: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Scan all cases and queue milestone drafts for Day 7/25/38/43 (or an explicit milestone)."""
    as_of = today or _scheduler_now().date()
    explicit = (milestone or "").strip().upper() or None
    if days is not None and not explicit:
        explicit = milestone_for_day(days)
        if explicit is None:
            raise BadRequestError(
                f"days must be one of {sorted(MILESTONE_DAY_MAP)} (got {days}); "
                "or pass an explicit milestone: " + ", ".join(MILESTONES)
            )
    if explicit and explicit not in MILESTONES:
        raise BadRequestError(f"Unknown milestone '{milestone}'. Valid: {', '.join(MILESTONES)}")

    cases = await load_all_cases(session)
    queued: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    candidates = 0

    for case in cases:
        tl, _interest = compute_timeline(case, as_of)
        if tl is None:
            if explicit:
                skipped.append({"case_id": case.id, "case_no": case.case_no, "reason": "no delivery/acceptance date yet"})
            continue
        dsa = int(tl.get("days_since_acceptance") or 0)
        if case.status == "PAID" or tl.get("status") == "PAID":
            if explicit:
                skipped.append({"case_id": case.id, "case_no": case.case_no, "reason": "paid"})
            continue

        if explicit:
            target = explicit
            cadence_day = DAY_FOR_MILESTONE.get(target, dsa)
        else:
            target = milestone_for_day(dsa)
            if target is None:
                continue
            cadence_day = dsa
        candidates += 1

        existing = [d for d in case.drafts if (d.milestone or "") == target]
        if existing and not force:
            skipped.append({
                "case_id": case.id, "case_no": case.case_no, "milestone": target,
                "days_since_acceptance": dsa, "reason": "draft already exists for this milestone",
            })
            continue

        buyer = case.buyer
        if buyer and (buyer.ap_email or "").strip():
            channel = "EMAIL"
        elif buyer and (buyer.ap_whatsapp or "").strip():
            channel = "WHATSAPP"
        else:
            skipped.append({
                "case_id": case.id, "case_no": case.case_no, "milestone": target,
                "days_since_acceptance": dsa, "reason": "buyer has no email/WhatsApp on file",
            })
            continue

        note = (
            f"Scheduled MSMED cadence — Day {cadence_day} after acceptance "
            f"({_MILESTONE_LABELS.get(target, target)}). "
            f"Timeline status: {tl.get('status')} · due {tl.get('due_date_in')} · "
            f"days remaining {tl.get('days_remaining')}."
        )
        try:
            out = await draft_followup(
                session,
                case,
                DraftFollowupRequest(milestone=target, channel=channel, note=note),
                today=as_of,
                live_override=live_override,
            )
        except Exception as exc:
            log.warning("Milestone scan draft failed for %s: %s", case.case_no, exc)
            skipped.append({
                "case_id": case.id, "case_no": case.case_no, "milestone": target,
                "days_since_acceptance": dsa, "reason": f"error: {type(exc).__name__}: {str(exc)[:160]}",
            })
            continue

        row = out.get("draft")
        payload = draft_dict(row, case=case) if row is not None else None
        tg: dict[str, Any] = {"sent": False, "configured": False}
        if notify_telegram and payload:
            try:
                # Telegram uses blocking httpx; run it off the event loop so API/scan stays responsive.
                tg = await asyncio.to_thread(
                    telegram.notify_pending_draft, payload, case_no=case.case_no,
                    workspace_token=active_telegram_token(),
                )
            except Exception as exc:  # Telegram must never break scheduling
                tg = {"sent": False, "configured": bool(settings.telegram_bot_token), "error": str(exc)}
        queued.append({
            "case_id": case.id,
            "case_no": case.case_no,
            "invoice_number": case.invoice_number,
            "milestone": target,
            "cadence_day": cadence_day,
            "days_since_acceptance": dsa,
            "channel": channel,
            "draft_id": payload.get("draft_id") if payload else None,
            "draft": payload,
            "mode": out.get("mode"),
            "reused_existing": bool(out.get("reused_existing")),
            "telegram": tg,
        })
        await session.flush()

    return {
        "ok": True,
        "as_of": as_of.isoformat(),
        "cadence": MILESTONE_DAY_MAP,
        "milestone_filter": explicit,
        "case_count": len(cases),
        "candidate_count": candidates,
        "queued_count": len(queued),
        "queued": queued,
        "skipped": skipped,
        "telegram_notified": sum(1 for q in queued if (q.get("telegram") or {}).get("sent")),
        "guardrail": "All drafts are PENDING_APPROVAL — nothing is sent without supplier approval.",
    }


async def run_followup_scan_job() -> dict[str, Any]:
    """APScheduler entry point — runs the cadence scan once per workspace, each in its own
    isolated DB/comms/accounting context. Workspaces are created lazily on first sign-in, so a
    fresh deployment with nobody signed in yet is simply a no-op."""
    try:
        workspaces = await list_workspaces()
    except Exception as exc:  # pragma: no cover - discovery must not crash the scheduler
        log.warning("Could not list workspaces for follow-up scan: %s", exc)
        return {"ok": False, "workspaces": 0, "queued_count": 0, "results": [], "error": str(exc)}

    results: list[dict[str, Any]] = []
    for ws in workspaces:
        try:
            with workspace_scope(ws):
                async with open_session(ws) as session:
                    out = await run_followup_scan(session)
            results.append({
                "workspace_id": ws.id,
                "ok": True,
                "queued_count": int(out.get("queued_count") or 0),
                "candidate_count": int(out.get("candidate_count") or 0),
            })
        except Exception as exc:  # one workspace's failure must not starve the others
            log.warning("Follow-up scan failed for workspace %s: %s", ws.id, exc)
            results.append({"workspace_id": ws.id, "ok": False, "queued_count": 0, "error": f"{type(exc).__name__}: {exc}"})

    queued = sum(r.get("queued_count", 0) for r in results)
    log.info(
        "Daily MSMED follow-up scan finished — workspaces=%d queued=%d", len(workspaces), queued,
    )
    return {
        "ok": True,
        "as_of": _scheduler_now().date().isoformat(),
        "workspaces": len(workspaces),
        "queued_count": queued,
        "results": results,
    }


async def run_inbox_poll_job() -> dict[str, Any]:
    """APScheduler entry point for the 15-minute IMAP inbox triage.

    Fetches unread mail once and routes each message to the one workspace whose case matches it;
    triage runs inside that workspace's own DB + comms store context.
    """
    from services.inbox import poll_imap_all_workspaces

    if not settings.imap_configured:
        return {"ok": False, "configured": False, "reason": "IMAP not configured"}
    out = await poll_imap_all_workspaces(unread_only=True, mark_seen=True)
    log.info(
        "IMAP poll finished — polled=%d processed=%d marked_seen=%d workspaces=%d",
        out.get("polled", 0), out.get("processed_count", 0), out.get("marked_seen", 0), out.get("workspaces", 0),
    )
    return out


__all__ = [
    "MILESTONE_DAY_MAP", "DAY_FOR_MILESTONE", "milestone_for_day", "run_followup_scan",
    "run_followup_scan_job", "run_inbox_poll_job",
]
