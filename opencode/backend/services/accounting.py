"""Mock accounting MCP integration service (Tally Prime / Zoho Books connector)."""
from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from mcp_servers.bridge import accounting_call
from mcp_servers.tally import normalize_provider, scan_accounting_csv_dir
from models import IntegrationSync, InvoiceCase
from services.errors import BadRequestError
from services.reconcile import record_run, sync_accounting_rows
from services.serializers import iso_dt
from workspaces import active_accounting_csv_dir

log = logging.getLogger("payguard.services.accounting")

PROVIDERS = ("tally_prime", "zoho_books")
PROVIDER_LABELS = {"tally_prime": "Tally Prime", "zoho_books": "Zoho Books"}


def sync_dict(row: IntegrationSync) -> dict[str, Any]:
    return {
        "id": row.id,
        "case_id": row.case_id,
        "provider": row.provider,
        "provider_label": PROVIDER_LABELS.get(row.provider, row.provider),
        "provider_display": PROVIDER_LABELS.get(row.provider, row.provider),
        "external_id": row.external_id,
        "status": row.status,
        "response": row.response or {},
        "synced_at": iso_dt(row.synced_at),
    }


async def sync_case_to_accounting(
    session: AsyncSession, case: InvoiceCase, provider: str = "tally_prime"
) -> dict[str, Any]:
    """Call the accounting MCP server tool `sync_sales_invoices` and mirror the result into DB."""
    prov = (provider or "tally_prime").strip().lower()
    if prov not in PROVIDERS:
        raise BadRequestError(f"Unknown provider '{provider}'. Valid: {', '.join(PROVIDERS)}")
    if not case.invoice_number:
        raise BadRequestError("This case has no invoice number yet — run document ingestion first")
    try:
        result = await accounting_call("sync_sales_invoices", {
            "case_id": str(case.id),
            "invoice_number": case.invoice_number,
            "buyer_name": case.buyer.name if case.buyer else "",
            "amount": float(case.total_value or 0),
            "provider": prov,
        })
    except Exception as exc:
        log.warning("Accounting MCP sync failed: %s", exc)
        raise BadRequestError(f"Accounting MCP sync failed: {exc}") from exc
    if not isinstance(result, dict):
        result = {"result": result}

    rows = await sync_accounting_rows(session, case, prov)
    await session.flush()
    record_run(
        session,
        case.id,
        agent_name="AccountingMCP",
        action="accounting_sync",
        status="OK",
        model="mcp:payguard-accounting",
        latency_ms=0,
        summary=str(result.get("message") or f"Invoice synced to {PROVIDER_LABELS.get(prov, prov)}."),
        details={
            "provider": prov,
            "voucher_no": result.get("voucher_no"),
            "external_id": result.get("external_id"),
            "idempotent": bool((result.get("invoice") or {}).get("idempotent")),
            "new_rows": len(rows),
        },
    )
    await session.flush()
    return {"result": result, "new_rows": len(rows)}


async def ledger_summary(provider: str = "") -> dict[str, Any]:
    try:
        res = await accounting_call("fetch_ledger_summary", {"provider": provider or ""})
        res = res if isinstance(res, dict) else {"result": res}
        # Normalise the MCP summary so `by_provider` is keyed by provider id (tally_prime /
        # zoho_books) — the same key used by `providers[].id` and `syncs[].provider`.
        by_display = res.get("by_provider") or {}
        if isinstance(by_display, dict):
            by_id: dict[str, Any] = {}
            for key, agg in by_display.items():
                pid = key if key in PROVIDERS else next(
                    (p for p, label in PROVIDER_LABELS.items() if label == key), key
                )
                by_id[pid] = agg
            res["by_provider"] = by_id
        res.setdefault("synced_count", 0)
        res.setdefault("by_provider", {})
        res.setdefault("invoices", [])
        return res
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("fetch_ledger_summary failed: %s", exc)
        return {"synced_count": 0, "by_provider": {}, "invoices": [], "error": str(exc)}


async def import_csv_folder(session: AsyncSession, directory: str | None = None) -> dict[str, Any]:
    """
    Free CSV inbox import: read CSV files in `PAYGUARD_ACCOUNTING_CSV_DIR`, match each row to a
    PayGuard case (by case_no or invoice_number) and sync it to the selected accounting provider.
    Processed files are moved into `<dir>/processed/` so the watcher never re-imports them.
    """
    base = Path(directory) if directory else active_accounting_csv_dir()
    base.mkdir(parents=True, exist_ok=True)
    rows = scan_accounting_csv_dir(base)
    imported: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    files_seen: set[Path] = set()
    for row in rows:
        src = row.get("source_path")
        if src:
            files_seen.add(Path(src))
        case_no = (row.get("case_no") or "").strip()
        inv_no = (row.get("invoice_number") or "").strip()
        conds = []
        if case_no:
            conds.append(InvoiceCase.case_no == case_no)
        if inv_no:
            conds.append(InvoiceCase.invoice_number == inv_no)
        case = None
        if conds:
            case = (await session.execute(select(InvoiceCase).where(or_(*conds)).limit(1))).scalar_one_or_none()
        if case is None:
            skipped.append({
                "invoice_number": inv_no, "case_no": case_no, "reason": "no matching PayGuard case", "source_file": row.get("source_file"),
            })
            continue
        prov = row.get("provider") or normalize_provider(row.get("provider"), default="tally_prime")
        if prov not in PROVIDERS:
            prov = "tally_prime"
        try:
            out = await sync_case_to_accounting(session, case, prov)
            imported.append({
                "case_id": case.id,
                "case_no": case.case_no,
                "invoice_number": inv_no or case.invoice_number,
                "provider": prov,
                "voucher_no": (out.get("result") or {}).get("voucher_no"),
                "source_file": row.get("source_file"),
            })
        except Exception as exc:
            skipped.append({
                "invoice_number": inv_no, "case_no": case_no, "reason": str(exc), "source_file": row.get("source_file"),
            })
    # Archive processed files
    processed_dir = base / "processed"
    moved: list[str] = []
    for f in sorted(files_seen):
        if not f.exists():
            continue
        try:
            processed_dir.mkdir(parents=True, exist_ok=True)
            target = processed_dir / f.name
            if target.exists():
                target = processed_dir / f"{f.stem}-{uuid.uuid4().hex[:8]}{f.suffix}"
            f.replace(target)
            moved.append(target.name)
        except Exception as exc:
            log.warning("Could not archive CSV %s: %s", f, exc)
    await session.flush()
    remaining = [p.name for p in sorted(base.glob("*.csv")) if p.is_file()]
    return {
        "ok": True,
        "directory": str(base),
        "rows": len(rows),
        "imported_count": len(imported),
        "skipped_count": len(skipped),
        "imported": imported,
        "skipped": skipped,
        "archived_files": moved,
        "remaining_files": remaining,
    }


__all__ = [
    "PROVIDERS", "PROVIDER_LABELS", "sync_dict", "sync_case_to_accounting", "ledger_summary",
    "import_csv_folder",
]
