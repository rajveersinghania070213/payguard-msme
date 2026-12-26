"""
PayGuard Accounting MCP Server (FastMCP) — free Tally Prime XML + CSV folder + Zoho fallback.

Exposes:
  • `sync_sales_invoices`  — pushes one sales invoice to Tally Prime via local XML gateway
    (`TALLY_ENABLED=true`, `TALLY_XML_URL=http://localhost:9000`) when available, otherwise mirrors it
    into the local mock ledger (idempotent per case + provider). `zoho_books` stays a mock mirror.
  • `fetch_ledger_summary` — reconciliation summary of invoices synced locally.
  • `preview_csv_invoices` — parse CSV files dropped into PAYGUARD_ACCOUNTING_CSV_DIR (free import).

No paid subscription/API is required; the mock ledger keeps tests and demos fully offline.
"""
from __future__ import annotations

from fastmcp import FastMCP

from config import settings
from mcp_servers import store, tally

mcp = FastMCP(
    name="payguard-accounting",
    instructions=(
        "Free accounting connector: Tally Prime local XML gateway (localhost:9000) + CSV folder import, "
        "with a local mock ledger for Zoho Books / offline demos. Use sync_sales_invoices to push a "
        "supplier's sales invoice and fetch_ledger_summary to reconcile synced vouchers."
    ),
)


@mcp.tool
def sync_sales_invoices(
    case_id: str,
    invoice_number: str = "",
    buyer_name: str = "",
    amount: float = 0.0,
    provider: str = "tally_prime",
) -> dict:
    """
    Sync one supplier sales invoice into the accounting ledger (provider: 'tally_prime' or 'zoho_books').
    Idempotent per (case_id, provider): re-syncing returns the existing voucher.
    When TALLY_ENABLED=true and provider='tally_prime', posts a Sales voucher XML to the local Tally
    gateway first; if the gateway is unreachable it falls back to the mock ledger.
    """
    prov = tally.normalize_provider(provider, default="tally_prime")
    if prov not in ("tally_prime", "zoho_books"):
        raise ValueError("provider must be 'tally_prime' or 'zoho_books'")

    extra: dict = {"transport": "mock-ledger", "configuration": "mock-ledger"}
    tally_error: str | None = None
    if prov == "tally_prime" and settings.tally_enabled:
        xml = tally.build_sales_voucher_xml(
            invoice_number=invoice_number,
            buyer_name=buyer_name,
            amount=amount,
            company_name=settings.tally_company_name,
        )
        res = tally.post_tally_xml(xml)
        if res.get("ok"):
            extra = {
                "transport": "tally-xml",
                "configuration": f"Tally Prime XML ({res.get('url')})",
                "tally_status_code": res.get("status_code"),
            }
        else:
            tally_error = str(res.get("error") or "Tally XML gateway unreachable")
            extra = {
                "transport": "mock-ledger",
                "configuration": "mock-ledger (Tally XML gateway unreachable — fallback)",
                "tally_error": tally_error,
            }

    rec = store.sync_invoice(
        case_id=str(case_id),
        invoice_number=invoice_number,
        buyer_name=buyer_name,
        amount=amount,
        provider=prov,
        extra=extra,
    )
    configuration = rec.get("configuration") or extra["configuration"]
    message = (
        f"Invoice {invoice_number or case_id} {'already synced as' if rec.get('idempotent') else 'synced as'} "
        f"{rec['voucher_no']} in {rec['provider_display']} ({rec['accounting_status']})."
    )
    if tally_error and not rec.get("idempotent"):
        message += f" Tally XML unavailable ({tally_error}); stored in local mock ledger."
    elif rec.get("transport") == "tally-xml":
        message += " Posted to Tally Prime via local XML gateway."
    return {
        "status": rec["status"],
        "provider": rec["provider_display"],
        "voucher_no": rec["voucher_no"],
        "external_id": rec["external_id"],
        "transport": rec.get("transport", "mock-ledger"),
        "configuration": configuration,
        "tally_error": rec.get("tally_error"),
        "invoice": rec,
        "message": message,
    }


@mcp.tool
def fetch_ledger_summary(provider: str = "") -> dict:
    """Return a reconciliation summary of invoices synced to the local accounting ledger."""
    prov = tally.normalize_provider(provider, default="") if provider else ""
    invoices = store.list_synced_invoices(prov or None)
    by_provider: dict[str, dict] = {}
    for inv in invoices:
        p = inv["provider_display"]
        agg = by_provider.setdefault(p, {"count": 0, "total_value": 0.0})
        agg["count"] += 1
        agg["total_value"] = round(agg["total_value"] + float(inv.get("amount") or 0), 2)
    return {
        "synced_count": len(invoices),
        "by_provider": by_provider,
        "invoices": invoices,
        "source": "tally-prime-xml-and-mock-ledger" if settings.tally_enabled else "mock-tally-prime / mock-zoho-books",
    }


@mcp.tool
def preview_csv_invoices(csv_dir: str = "") -> dict:
    """Parse CSV files in the accounting inbox folder and return canonical rows (no ledger writes)."""
    from workspaces import active_accounting_csv_dir

    rows = tally.scan_accounting_csv_dir(csv_dir or None)
    return {
        "count": len(rows),
        "rows": rows,
        "directory": str(csv_dir or active_accounting_csv_dir()),
        "expected_columns": [
            "invoice_number", "buyer_name", "amount", "case_no (optional)", "provider (optional)", "invoice_date (optional)",
        ],
    }


if __name__ == "__main__":
    mcp.run(transport="stdio", show_banner=False)
