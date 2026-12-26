"""Build the flat draft/agent context from an InvoiceCase ORM object."""
from __future__ import annotations

from datetime import date
from typing import Any

from agents.context import build_draft_context
from models import InvoiceCase
from services.serializers import buyer_dict, effective_status, parsed_docs_from_case, supplier_dict


def context_from_case(case: InvoiceCase, *, channel: str | None = None, today: date | None = None) -> dict[str, Any]:
    parsed = parsed_docs_from_case(case)
    po = parsed.get("po") or {}
    ch = parsed.get("challan") or {}
    inv = parsed.get("invoice") or {}
    m = case.latest_match_report
    comp = m.computed if m and m.computed else {}
    buyer = buyer_dict(case.buyer)
    pref = (channel or "EMAIL").upper()
    if pref == "WHATSAPP":
        pref = "WHATSAPP" if buyer.get("ap_whatsapp") else "EMAIL"
    else:
        pref = "EMAIL"
    return build_draft_context(
        supplier=supplier_dict(case.supplier),
        buyer=buyer,
        invoice_number=case.invoice_number or inv.get("invoice_number") or comp.get("invoice_number"),
        invoice_date=case.invoice_date or inv.get("invoice_date") or comp.get("invoice_date"),
        po_number=case.po_number or po.get("po_number") or inv.get("po_number") or comp.get("po_number"),
        po_date=case.po_date or po.get("po_date"),
        challan_number=ch.get("challan_number") or inv.get("challan_number") or "",
        grn_number=case.grn_number or ch.get("grn_number") or comp.get("grn_number"),
        grn_date=case.grn_date or ch.get("grn_date"),
        sap_booking_id=case.sap_booking_id or "",
        eway_bill_number=case.eway_bill_number or comp.get("eway_number") or inv.get("eway_bill_number") or "",
        invoice_value=float(case.total_value or comp.get("invoice_total") or 0),
        credit_days=case.credit_days or (case.buyer.credit_days if case.buyer else 30),
        has_written_agreement=bool(case.has_written_agreement),
        delivery_date=case.delivery_date or ch.get("challan_date"),
        expected_payment_date=case.expected_payment_date,
        preferred_channel=pref,
    )
