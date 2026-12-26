"""Pure helpers that turn case facts into the flat draft-context expected by templates/agents."""
from __future__ import annotations

from typing import Any

from agents.tools import format_date_in, format_inr


def _iso_in(value: Any) -> str:
    if value in (None, ""):
        return ""
    if hasattr(value, "isoformat"):
        return format_date_in(value.isoformat())
    return format_date_in(value)


def _val(value: Any) -> str:
    try:
        return str(value)
    except Exception:
        return ""


def build_draft_context(
    *,
    supplier: dict[str, Any] | None,
    buyer: dict[str, Any] | None,
    invoice_number: str | None = None,
    invoice_date: Any = None,
    po_number: str | None = None,
    po_date: Any = None,
    challan_number: str | None = None,
    grn_number: str | None = None,
    grn_date: Any = None,
    sap_booking_id: str | None = None,
    eway_bill_number: str | None = None,
    invoice_value: Any = None,
    credit_days: int | None = 30,
    has_written_agreement: bool = True,
    delivery_date: Any = None,
    expected_payment_date: Any = None,
    preferred_channel: str = "EMAIL",
) -> dict[str, Any]:
    """Flat, JSON-safe context used by draft templates and ADK session state."""
    sup = dict(supplier or {})
    buy = dict(buyer or {})
    try:
        inv_val = float(invoice_value or 0)
    except (TypeError, ValueError):
        inv_val = 0.0
    return {
        "supplier": sup,
        "buyer": buy,
        "invoice_number": invoice_number or "",
        "invoice_date": _val(invoice_date) if invoice_date else "",
        "invoice_date_in": _iso_in(invoice_date),
        "invoice_value": inv_val,
        "invoice_value_in": format_inr(inv_val),
        "po_number": po_number or "",
        "po_date_in": _iso_in(po_date),
        "challan_number": challan_number or "",
        "grn_number": grn_number or "",
        "grn_date_in": _iso_in(grn_date),
        "sap_booking_id": sap_booking_id or "",
        "eway_bill_number": eway_bill_number or "",
        "credit_days": int(credit_days) if credit_days not in (None, "") else 30,
        "has_written_agreement": bool(has_written_agreement),
        "delivery_date_in": _iso_in(delivery_date),
        "expected_payment_date_in": _iso_in(expected_payment_date),
        "preferred_channel": (preferred_channel or "EMAIL").upper(),
    }
