"""Dashboard aggregation, agent activity feed, integrations overview and MSMED timeline simulator."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.tools import (
    calculate_msme_timeline,
    format_date_in,
    format_inr,
    format_inr_short,
    state_name,
)
from config import settings
from mcp_servers.tally import list_csv_files
from models import AgentRun, FollowUpDraft, InvoiceCase
from schemas import TimelineSimulateRequest, normalize_date_str
from services.accounting import PROVIDER_LABELS, ledger_summary, sync_dict
from services.errors import BadRequestError
from services.repo import load_all_cases, load_syncs
from services.serializers import agent_run_dict, case_card, iso_dt
from workspaces import active_accounting_csv_dir, current_workspace

_ATTENTION_ORDER = {
    "OVERDUE": 0, "DISPUTE_FLAGGED": 1, "BLOCKED": 2, "DRAFT": 3,
    "CLEARED": 4, "SUBMITTED": 4, "GRN_VERIFIED": 4, "AP_BOOKED": 4, "PAID": 9,
}


def _sum(cards: list[dict[str, Any]], statuses: tuple[str, ...]) -> float:
    return round(sum(float(c.get("total_value") or 0) for c in cards if c.get("status") in statuses), 2)


async def build_dashboard(session: AsyncSession, today: date | None = None) -> dict[str, Any]:
    cases = await load_all_cases(session)
    as_of = today or date.today()
    cards = [case_card(c, as_of) for c in cases]
    unpaid = [c for c in cards if c["status"] != "PAID"]
    statuses = [c["status"] for c in cards]

    status_counts: dict[str, int] = {}
    for s in statuses:
        status_counts[s] = status_counts.get(s, 0) + 1
    verdict_counts = {"PASS": 0, "FAIL": 0, "PENDING": 0}
    for c in cards:
        v = c.get("match_verdict")
        if v == "PASS":
            verdict_counts["PASS"] += 1
        elif v == "FAIL":
            verdict_counts["FAIL"] += 1
        else:
            verdict_counts["PENDING"] += 1

    total_at_risk = round(sum(float(c.get("total_value") or 0) for c in unpaid), 2)
    blocked_value = _sum(cards, ("BLOCKED",))
    disputed_value = _sum(cards, ("DISPUTE_FLAGGED",))
    overdue_value = _sum(cards, ("OVERDUE",))
    cleared_value = _sum(cards, ("CLEARED", "SUBMITTED", "GRN_VERIFIED", "AP_BOOKED"))
    paid_value = _sum(cards, ("PAID",))
    interest_accrued = round(sum(float((c.get("interest") or {}).get("interest") or 0) for c in cards), 2)
    overdue_count = sum(1 for c in cards if c["status"] == "OVERDUE")
    missing_grn_count = sum(1 for c in cards if c.get("grn_missing") and c["status"] != "PAID")
    open_disputes_count = sum(1 for c in cards if c.get("dispute") is not None)
    pending_approvals_count = sum(int(c.get("pending_drafts") or 0) for c in cards)
    high_risk_43bh = sum(1 for c in cards if c.get("risk_43bh") == "HIGH")

    # Cases needing attention (overdue → disputes → blocked → drafts → rest)
    def _has_draft(c: dict[str, Any]) -> bool:
        return bool(c.get("pending_drafts"))

    attention_cards = [c for c in cards if c["status"] != "PAID"]
    attention_cards.sort(key=lambda c: (
        _ATTENTION_ORDER.get(c["status"], 5),
        0 if _has_draft(c) else 1,
        c.get("due_date") or "9999-12-31",
        c.get("id") or 0,
    ))
    attention = [
        {
            "id": c["id"], "case_no": c["case_no"], "supplier_name": c["supplier_name"],
            "buyer_name": c["buyer_name"], "invoice_number": c["invoice_number"],
            "invoice_value": c["total_value"], "invoice_value_in": c["total_value_in"],
            "status": c["status"], "match_verdict": c["match_verdict"],
            "dispute_kind": c["dispute_kind"], "due_date": c["due_date"],
            "due_date_in": c["due_date_in"],
            "days_remaining": (c.get("timeline") or {}).get("days_remaining"),
            "days_overdue": (c.get("timeline") or {}).get("days_overdue"),
            "risk_43bh": c.get("risk_43bh"),
            "pending_drafts": c.get("pending_drafts", 0),
            "reason": (
                f"Overdue — §16 interest accruing" if c["status"] == "OVERDUE" else
                f"{str(c['dispute_kind']).replace('_', ' ').title()} dispute flagged" if c.get("dispute_kind") else
                f"Blocked by 3-way match — {c['blocker_count']} blocker(s)" if c["status"] == "BLOCKED" else
                f"{c['pending_drafts']} draft awaiting your approval" if c.get("pending_drafts") else
                f"Due {c['due_date_in'] or '—'}"
            ),
        }
        for c in attention_cards[:8]
    ]

    rate = float(settings.rbi_bank_rate)
    ws = current_workspace()
    return {
        "workspace": ws.public_dict() if ws is not None else None,
        "as_of": as_of.isoformat(),
        "as_of_in": format_date_in(as_of),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_at_risk": total_at_risk,
        "total_at_risk_in": format_inr(total_at_risk),
        "total_at_risk_short_in": format_inr_short(total_at_risk),
        "blocked_value": blocked_value,
        "blocked_value_in": format_inr(blocked_value),
        "disputed_value": disputed_value,
        "disputed_value_in": format_inr(disputed_value),
        "overdue_value": overdue_value,
        "overdue_value_in": format_inr(overdue_value),
        "cleared_value": cleared_value,
        "cleared_value_in": format_inr(cleared_value),
        "paid_value": paid_value,
        "paid_value_in": format_inr(paid_value),
        "missing_grn_count": missing_grn_count,
        "open_disputes_count": open_disputes_count,
        "pending_approvals_count": pending_approvals_count,
        "overdue_count": overdue_count,
        "high_43bh_risk_count": high_risk_43bh,
        "interest_accrued": interest_accrued,
        "interest_accrued_in": format_inr(interest_accrued),
        "case_count": len(cards),
        "unpaid_count": len(unpaid),
        "status_counts": status_counts,
        "verdict_counts": verdict_counts,
        "statutory": {
            "rbi_bank_rate_pct": rate,
            "interest_multiple": 3,
            "statutory_annual_rate_pct": round(rate * 3, 2),
            "cap_days": settings.msme_statutory_cap_days,
            "no_agreement_days": settings.msme_default_days_no_agreement,
            "sections": "MSMED Act 2006 §15 & §16 · Income-tax Act 1961 §43B(h)",
        },
        "ai": _ai_brief(),
        "attention": attention,
        "pipeline": cards,
    }


def _ai_brief() -> dict[str, Any]:
    """Compact AI runtime info (provider/mode/models/cache) for the dashboard header badge."""
    from agents.model_factory import ai_info

    return ai_info()


async def activity_feed(session: AsyncSession, limit: int = 60) -> list[dict[str, Any]]:
    stmt = (
        select(AgentRun, InvoiceCase.case_no)
        .outerjoin(InvoiceCase, AgentRun.case_id == InvoiceCase.id)
        .order_by(AgentRun.id.desc())
        .limit(max(1, min(int(limit), 200)))
    )
    rows = (await session.execute(stmt)).all()
    out: list[dict[str, Any]] = []
    for run, case_no in rows:
        d = agent_run_dict(run)
        d["case_no"] = case_no
        out.append(d)
    return out


async def simulate_timeline(req: TimelineSimulateRequest) -> dict[str, Any]:
    from agents.tools import calculate_statutory_interest

    iso_acc = normalize_date_str(req.acceptance_date) or req.acceptance_date
    try:
        acc = date.fromisoformat(iso_acc)
    except ValueError as exc:
        raise BadRequestError("acceptance_date must be a valid date (YYYY-MM-DD or DD-MM-YYYY)") from exc
    as_of_iso = normalize_date_str(req.as_of) if req.as_of else date.today().isoformat()
    paid_iso = normalize_date_str(req.paid_date) if req.paid_date else None
    if req.as_of and not as_of_iso:
        raise BadRequestError("as_of must be a valid date")
    if req.paid_date and not paid_iso:
        raise BadRequestError("paid_date must be a valid date")
    try:
        tl = calculate_msme_timeline(
            acc.isoformat(), req.credit_days, bool(req.has_written_agreement),
            as_of_iso, paid_iso or None,
        )
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    # Optional §16 interest illustration on a sample principal when the timeline is overdue
    interest = None
    days_late = int(tl.get("days_late_interest") or 0)
    principal = float(req.principal or 0)
    if tl.get("interest_eligible") and days_late > 0 and principal > 0:
        try:
            interest = calculate_statutory_interest(principal, days_late, as_of=as_of_iso)
        except ValueError:
            interest = None

    return {
        "inputs": {
            "acceptance_date": acc.isoformat(),
            "acceptance_date_in": format_date_in(acc),
            "credit_days": req.credit_days,
            "has_written_agreement": bool(req.has_written_agreement),
            "as_of": as_of_iso,
            "as_of_in": format_date_in(as_of_iso),
            "paid_date": paid_iso,
            "principal": principal or None,
        },
        "timeline": tl,
        "interest": interest,
        "statutory_rate": {
            "rbi_bank_rate_pct": float(settings.rbi_bank_rate),
            "multiple": 3,
            "annual_rate_pct": round(float(settings.rbi_bank_rate) * 3, 2),
        },
    }


async def integrations_overview(session: AsyncSession) -> dict[str, Any]:
    from agents.model_factory import ai_info
    from mcp_servers import store
    from scheduler import scheduler_status

    ledger = await ledger_summary()
    syncs = await load_syncs(session)
    comms = store.read_comms()
    outbox = comms.get("outbox", [])
    last_dispatch = max((str(m.get("sent_at") or "") for m in outbox), default="") or None
    case_count = int((await session.execute(select(func.count(InvoiceCase.id)))).scalar() or 0)
    ai = ai_info()
    ai["engine"] = ai.get("provider_label")
    ws = current_workspace()
    csv_dir = active_accounting_csv_dir()
    db_url = ws.db_url if ws is not None else settings.resolved_database_url
    return {
        "workspace": ws.public_dict() if ws is not None else None,
        "communications": {
            "name": "Corporate AP Email + WhatsApp Business (mock)",
            "transport": "FastMCP stdio server exposed to ADK via McpToolset; in-process bridge for HITL approval",
            "thread_messages": len(comms.get("threads", [])),
            "drafts_total": len(comms.get("drafts", [])),
            "drafts_pending": sum(1 for d in comms.get("drafts", []) if d.get("status") == "PENDING_APPROVAL"),
            "dispatched": len(outbox),
            "last_dispatch_at": last_dispatch,
            "hitl_guardrail": "Agents can only queue_outbound_message (PENDING_APPROVAL). approve_and_dispatch is excluded from every agent toolset.",
            "cost": "free",
            "transports": {
                "email": {
                    "send": "smtp" if settings.smtp_configured else "mock-smtp",
                    "smtp_configured": bool(settings.smtp_configured),
                    "smtp_host": settings.smtp_host if settings.smtp_configured else None,
                    "from_email": (settings.smtp_from_email or settings.smtp_username) if settings.smtp_configured else None,
                },
                "inbox": {
                    "configured": bool(settings.imap_configured),
                    "imap_host": settings.imap_host if settings.imap_configured else None,
                    "poll_minutes": int(settings.imap_poll_minutes or 15),
                },
                "whatsapp": {
                    "delivery_mode": "wa_me_deeplink",
                    "provider": "wa.me",
                    "configured": True,
                    "cost": "free",
                },
                "telegram": {
                    "configured": bool(settings.telegram_configured),
                    "bot_configured": bool(settings.telegram_bot_token),
                    "webhook_path": "/api/telegram/webhook",
                    "hitl_buttons": True,
                },
            },
        },
        "accounting": {
            "name": "Tally Prime (local XML + CSV) / Zoho Books (mock mirror)",
            "transport": "FastMCP server (payguard-accounting)",
            "providers": [{"id": p, "name": PROVIDER_LABELS[p]} for p in ("tally_prime", "zoho_books")],
            "synced_count": len(syncs),
            "synced_value": round(sum(float((r.response or {}).get("amount") or 0) for r in syncs), 2),
            "ledger": ledger,
            "syncs": [sync_dict(r) for r in syncs[:30]],
            "transports": {
                "tally_xml": {
                    "enabled": bool(settings.tally_enabled),
                    "url": settings.tally_xml_url if settings.tally_enabled else None,
                    "company": settings.tally_company_name or None,
                },
                "csv_inbox": {
                    "enabled": bool(settings.csv_watcher_enabled),
                    "directory": str(csv_dir),
                    "pending_files": len(list_csv_files(csv_dir)),
                },
                "mock_ledger": {"enabled": True},
            },
        },
        "automation": scheduler_status(),
        "database": {
            "dialect": db_url.split("://", 1)[0],
            "cases": case_count,
            "scope": "per-workspace",
            "workspace_id": ws.id if ws is not None else None,
        },
        "ai": ai,
        "statutory": {
            "msme_cap_days": settings.msme_statutory_cap_days,
            "msme_no_agreement_days": settings.msme_default_days_no_agreement,
            "rbi_bank_rate_pct": float(settings.rbi_bank_rate),
            "interest_multiple": 3,
        },
    }


__all__ = ["build_dashboard", "activity_feed", "simulate_timeline", "integrations_overview"]
