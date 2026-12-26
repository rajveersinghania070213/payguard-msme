"""In-process APScheduler automation (no Redis / Celery / paid queue).

Jobs:
  • `imap_inbox_poll`   — every IMAP_POLL_MINUTES (default 15 min) when IMAP is configured:
                          fetch unread buyer emails, match to cases, triage disputes (PENDING drafts).
  • `daily_followup_scan` — every day at PAYGUARD_FOLLOWUP_HOUR:MINUTE (default 09:00 Asia/Kolkata):
                          scan cases at MSMED Day 7 / 25 / 38 / 43 after acceptance, queue follow-up
                          drafts and push Telegram cards with 1-click HITL buttons.

Disabled with PAYGUARD_SCHEDULER_ENABLED=false (tests/CI).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from config import settings

log = logging.getLogger("payguard.scheduler")

_scheduler: AsyncIOScheduler | None = None


def create_scheduler() -> AsyncIOScheduler:
    """Build (but do not start) the configured APScheduler instance."""
    from services.automation import run_followup_scan_job, run_inbox_poll_job

    sched = AsyncIOScheduler(timezone=settings.scheduler_timezone)
    if settings.imap_configured:
        sched.add_job(
            run_inbox_poll_job,
            trigger=IntervalTrigger(minutes=max(1, int(settings.imap_poll_minutes or 15))),
            id="imap_inbox_poll",
            name="IMAP inbox triage (every 15 min)",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=120,
        )
    sched.add_job(
        run_followup_scan_job,
        trigger=CronTrigger(
            hour=int(settings.scheduler_followup_hour),
            minute=int(settings.scheduler_followup_minute),
            timezone=settings.scheduler_timezone,
        ),
        id="daily_followup_scan",
        name="Daily MSMED Day 7/25/38/43 follow-up scan",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    return sched


def start_scheduler() -> AsyncIOScheduler | None:
    global _scheduler
    if not settings.scheduler_enabled:
        log.info("Scheduler disabled (PAYGUARD_SCHEDULER_ENABLED=false)")
        return None
    if _scheduler is not None and _scheduler.running:
        return _scheduler
    try:
        from services.automation import run_followup_scan_job

        sched = create_scheduler()
        sched.start()
        _scheduler = sched
        # Catch-up: if the machine/API was offline at the scheduled 09:00 run, scan once shortly
        # after boot. The scan is idempotent (skips milestones that already have a draft), so
        # running it on every start is safe and keeps local desktops from missing a cadence day.
        tz = sched.timezone
        sched.add_job(
            run_followup_scan_job,
            trigger=DateTrigger(run_date=datetime.now(tz) + timedelta(seconds=2), timezone=tz),
            id="daily_followup_scan_startup",
            name="Startup catch-up — MSMED Day 7/25/38/43 scan",
            replace_existing=True,
            max_instances=1,
            misfire_grace_time=300,
        )
        log.info(
            "APScheduler started — jobs=%s tz=%s (IMAP configured=%s)",
            [j.id for j in sched.get_jobs()], settings.scheduler_timezone, settings.imap_configured,
        )
        return sched
    except Exception as exc:
        log.warning("Could not start APScheduler: %s", exc)
        if _scheduler is not None and _scheduler.running:
            try:
                _scheduler.shutdown(wait=False)
            except Exception:
                pass
        _scheduler = None
        return None


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        try:
            if _scheduler.running:
                _scheduler.shutdown(wait=False)
        except Exception as exc:  # pragma: no cover
            log.debug("Scheduler shutdown: %s", exc)
        _scheduler = None


def scheduler_status() -> dict[str, Any]:
    from services.automation import MILESTONE_DAY_MAP

    running = bool(_scheduler is not None and _scheduler.running)
    jobs: list[dict[str, Any]] = []
    if _scheduler is not None:
        for job in _scheduler.get_jobs():
            nrt = getattr(job, "next_run_time", None)
            jobs.append({
                "id": job.id,
                "name": job.name,
                "next_run_at": nrt.isoformat() if nrt else None,
            })
    return {
        "enabled": bool(settings.scheduler_enabled),
        "running": running,
        "timezone": settings.scheduler_timezone,
        "jobs": jobs,
        "planned": {
            "imap_inbox_poll": {
                "enabled": bool(settings.imap_configured),
                "interval_minutes": int(settings.imap_poll_minutes or 15),
            },
            "daily_followup_scan": {
                "enabled": True,
                "at": f"{int(settings.scheduler_followup_hour):02d}:{int(settings.scheduler_followup_minute):02d} {settings.scheduler_timezone}",
                "cadence_days": sorted(MILESTONE_DAY_MAP),
                "cadence": MILESTONE_DAY_MAP,
            },
        },
    }


__all__ = ["create_scheduler", "start_scheduler", "shutdown_scheduler", "scheduler_status"]
