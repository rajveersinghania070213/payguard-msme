"""
Deterministic, evidence-backed draft templates for follow-ups and dispute clarifications.

Used when Gemini is offline or when the agent fails to call its save tool. Every draft is
diplomatic, non-confrontational and built strictly from verified case facts in `ctx`.
Nothing here sends a message — callers always persist drafts as PENDING_APPROVAL.
"""
from __future__ import annotations

from typing import Any

from agents.tools import format_inr

MILESTONES = ("POST_DELIVERY", "MID_CYCLE", "PRE_DUE_DATE", "STATUTORY_THRESHOLD", "DISPUTE_CLARIFICATION")

MILESTONE_SETTING = {
    "POST_DELIVERY": "Confirm GRN generation at the plant / warehouse",
    "MID_CYCLE": "Confirm ERP/SAP invoice booking and GSTR-2B reconciliation",
    "PRE_DUE_DATE": "Confirm inclusion in the upcoming payment run",
    "STATUTORY_THRESHOLD": "Diplomatic reminder referencing the MSMED Act 45-day payment timeline",
    "DISPUTE_CLARIFICATION": "Evidence-backed clarification for a buyer-flagged / silent dispute",
}


def _ctx(ctx: dict[str, Any], key: str, default: str = "") -> Any:
    val = ctx.get(key)
    return default if val in (None, "") else val


def _inr(value: Any) -> str:
    try:
        return format_inr(value or 0)
    except Exception:
        return "₹0.00"


def evidence_refs_from_context(ctx: dict[str, Any]) -> list[str]:
    """Build human-readable evidence references strictly from stored case facts."""
    refs: list[str] = []
    if ctx.get("po_number"):
        refs.append(f"PO {ctx['po_number']}" + (f" dated {ctx['po_date_in']}" if ctx.get("po_date_in") else ""))
    if ctx.get("challan_number"):
        ref = f"Delivery Challan {ctx['challan_number']}"
        if ctx.get("grn_number"):
            ref += f" / GRN {ctx['grn_number']}"
        if ctx.get("grn_date_in"):
            ref += f" dated {ctx['grn_date_in']}"
        refs.append(ref)
    elif ctx.get("grn_number"):
        refs.append(f"GRN {ctx['grn_number']}" + (f" dated {ctx['grn_date_in']}" if ctx.get("grn_date_in") else ""))
    if ctx.get("eway_bill_number"):
        refs.append(f"E-Way Bill {ctx['eway_bill_number']}")
    if ctx.get("invoice_number"):
        ref = f"Tax Invoice {ctx['invoice_number']}"
        if ctx.get("invoice_date_in"):
            ref += f" dated {ctx['invoice_date_in']}"
        if ctx.get("invoice_value_in"):
            ref += f" ({ctx['invoice_value_in']})"
        refs.append(ref)
    if ctx.get("supplier", {}).get("udyam_number"):
        u = f"Udyam Registration {ctx['supplier']['udyam_number']}"
        if ctx.get("supplier", {}).get("udyam_registered_on_in"):
            u += f" (registered {ctx['supplier']['udyam_registered_on_in']})"
        refs.append(u)
    return refs


def _salutation(ctx: dict[str, Any]) -> str:
    return "Dear Accounts Payable Team," if ctx.get("preferred_channel", "EMAIL") == "EMAIL" else "Dear Sir/Madam,"


def _signature(ctx: dict[str, Any]) -> str:
    supplier = ctx.get("supplier", {})
    lines = ["Warm regards,", supplier.get("name") or "Supplier", "Accounts Team"]
    if supplier.get("email"):
        lines.append(supplier["email"])
    if supplier.get("phone"):
        lines.append(supplier["phone"])
    return "\n".join(lines)


def _evidence_block(refs: list[str]) -> str:
    if not refs:
        return ""
    return "\nSupporting references:\n" + "\n".join(f"  • {r}" for r in refs) + "\n"


def compose_followup_draft(
    ctx: dict[str, Any],
    timeline: dict[str, Any],
    milestone: str | None = None,
    *,
    channel: str | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Deterministic milestone-aware follow-up draft (returns queue payload, not persisted)."""
    milestone = milestone or timeline.get("recommended_milestone") or "POST_DELIVERY"
    if milestone not in MILESTONES:
        milestone = "POST_DELIVERY"
    channel = (channel or ctx.get("preferred_channel") or "EMAIL").upper()
    recipient = (ctx.get("buyer", {}).get("ap_email") if channel == "EMAIL" else ctx.get("buyer", {}).get("ap_whatsapp")) or ""
    if not recipient:
        recipient = ctx.get("buyer", {}).get("ap_email") or ctx.get("buyer", {}).get("ap_whatsapp") or ""

    supplier_name = ctx.get("supplier", {}).get("name", "our organisation")
    buyer_name = ctx.get("buyer", {}).get("name", "your organisation")
    invoice_no = _ctx(ctx, "invoice_number", "—")
    po_no = _ctx(ctx, "po_number", "—")
    inv_val = _ctx(ctx, "invoice_value_in", _inr(ctx.get("invoice_value")))
    due_in = timeline.get("due_date_in", "—")
    grn_no = _ctx(ctx, "grn_number", "")
    sap_id = _ctx(ctx, "sap_booking_id", "")
    refs = evidence_refs_from_context(ctx)
    evidence_block = _evidence_block(refs)
    days_overdue = int(timeline.get("days_overdue") or 0)
    days_since = int(timeline.get("days_since_acceptance") or 0)
    effective_days = timeline.get("effective_credit_days", ctx.get("credit_days", 30))
    statutory_cap = timeline.get("statutory_cap_days", 45)
    ude = ctx.get("supplier", {}).get("udyam_number") or ""
    msme_line = (
        f"As a Udyam-registered MSME ({ude}), our supplies are covered by the payment timelines of the "
        f"MSMED Act, 2006." if ude else
        "Our supplies are covered by the payment timelines of the MSMED Act, 2006."
    )
    note_line = f"\n{note.strip()}\n" if note and note.strip() else ""

    if channel == "WHATSAPP":
        short = {
            "POST_DELIVERY": (
                f"Hello {buyer_name} AP team, this is {supplier_name}. Our invoice {invoice_no} for {inv_val} "
                f"against {po_no} was delivered on {_ctx(ctx, 'delivery_date_in', '—')}. Could you please confirm "
                f"the GRN number and date for our records? Thank you."
            ),
            "MID_CYCLE": (
                f"Hello {buyer_name} AP team, gentle status check on invoice {invoice_no} ({inv_val}, {po_no}). "
                f"GRN {grn_no or 'is in process'}. Has the invoice been booked in SAP, and do you have an expected "
                f"payment date? Thank you."
            ),
            "PRE_DUE_DATE": (
                f"Hello {buyer_name} AP team, a quick reminder on invoice {invoice_no} ({inv_val}) against {po_no}. "
                f"The MSMED payment due date is {due_in}. Could you please confirm inclusion in the upcoming payment "
                f"run? Thank you."
            ),
            "STATUTORY_THRESHOLD": (
                f"Hello {buyer_name} AP team, invoice {invoice_no} ({inv_val}) against {po_no} is now {days_overdue} "
                f"day(s) past its MSMED due date of {due_in}. Kindly share the payment status or any query so we can "
                f"resolve it promptly. Thank you."
            ),
        }.get(milestone, "")
        subject = f"Invoice {invoice_no} / PO {po_no} — payment status"
        body = short + (f"\n{note.strip()}" if note.strip() else "") + f"\n— {supplier_name}"
    elif milestone == "POST_DELIVERY":
        subject = f"Request to confirm GRN — Invoice {invoice_no} against PO {po_no}"
        body = (
            f"{_salutation(ctx)}\n\n"
            f"We hope the consignment under Invoice {invoice_no} dated {_ctx(ctx, 'invoice_date_in', '—')} "
            f"for {inv_val} against {po_no} reached your plant safely on {_ctx(ctx, 'delivery_date_in', '—')}.\n\n"
            "To keep our records aligned with your accounts, could your plant stores team kindly confirm the "
            "Goods Receipt Note (GRN) number and date generated against this delivery?\n"
            f"{evidence_block}"
            f"{note_line}\n"
            f"{msme_line} We would be grateful for the GRN confirmation at your earliest convenience so the invoice "
            f"can move smoothly through your AP process. Due date for this invoice is {due_in} "
            f"({effective_days} credit days).\n\n"
            f"{_signature(ctx)}"
        )
    elif milestone == "MID_CYCLE":
        subject = f"Goods receipt & SAP booking status — Invoice {invoice_no} / PO {po_no}"
        body = (
            f"{_salutation(ctx)}\n\n"
            f"This is a gentle status check regarding Invoice {invoice_no} dated {_ctx(ctx, 'invoice_date_in', '—')} "
            f"for {inv_val} against {po_no}."
            + (f" We understand GRN {grn_no} has been verified at your end." if grn_no else "")
            + "\n\nCould your team kindly confirm:\n"
            "  1. that the invoice has been parked/booked in SAP (and the SAP document / booking reference, if available);\n"
            "  2. whether the invoice details are reflected in your GSTR-2B reconciliation without any mismatch; and\n"
            "  3. the expected payment date in your payment run.\n"
            f"{evidence_block}"
            f"{note_line}\n"
            f"The MSMED Act payment timeline for this invoice ends on {due_in} "
            f"({effective_days} agreed credit days). Advance confirmation of booking helps us plan our working capital "
            "and avoid unnecessary follow-ups.\n\n"
            f"{_signature(ctx)}"
        )
    elif milestone == "PRE_DUE_DATE":
        subject = f"Upcoming MSMED due date {due_in} — Invoice {invoice_no} / PO {po_no}"
        body = (
            f"{_salutation(ctx)}\n\n"
            f"A polite reminder regarding Invoice {invoice_no} for {inv_val} against {po_no}."
            + (f" The GRN ({grn_no}) is verified" if grn_no else "")
            + (f" and the invoice is booked under SAP document {sap_id}" if sap_id else "")
            + f".\n\nThe MSMED Act payment due date for this invoice is {due_in}, which is {max(0, int(timeline.get('days_remaining') or 0))} "
            "day(s) away.\n\nCould you kindly confirm that the invoice is included in the upcoming payment run for "
            f"{inv_val}? If any document or vendor-code detail is pending at our end, please let us know and we will "
            "share it the same day.\n"
            f"{evidence_block}"
            f"{note_line}\n"
            f"{msme_line} Timely payment by {due_in} also protects your Income-tax Act Section 43B(h) deduction for the "
            "financial year, and avoids statutory interest under Section 16 of the MSMED Act.\n\n"
            f"{_signature(ctx)}"
        )
    elif milestone == "STATUTORY_THRESHOLD":
        subject = f"MSMED Section 15 payment timeline — Invoice {invoice_no} outstanding ({days_overdue} day(s))"
        body = (
            f"{_salutation(ctx)}\n\n"
            f"We are following up on Invoice {invoice_no} dated {_ctx(ctx, 'invoice_date_in', '—')} for {inv_val} "
            f"against {po_no}. "
            + (f"GRN {grn_no} is verified and " if grn_no else "")
            + (f"the invoice is booked under SAP document {sap_id}. " if sap_id else "")
            + f"The payment due date was {due_in}"
            + (f" and the amount has been outstanding for {days_overdue} day(s)." if days_overdue > 0 else ".")
            + "\n\n"
            f"{msme_line} Under Section 15 of the MSMED Act, 2006, payment is due within {effective_days} days as agreed "
            f"and in any event not later than {statutory_cap} days from acceptance. Section 16 provides for compound "
            "interest at three times the RBI bank rate, and Section 43B(h) of the Income-tax Act, 1961 allows the "
            "buyer's deduction only when payment is actually made within the statutory period.\n\n"
            "We would much prefer to resolve this amicably rather than pursue any statutory remedy. Could you kindly "
            "share the payment status / likely payment date, or let us know if any query is holding up the invoice "
            f"so that we can address it immediately?\n"
            f"{evidence_block}"
            f"{note_line}\n"
            f"{_signature(ctx)}"
        )
    else:
        # DISPUTE_CLARIFICATION routed through the dispute template
        return compose_dispute_clarification(ctx, "OTHER", note or "", channel=channel)

    if channel == "EMAIL":
        body = body.replace("\n\n\n", "\n\n")
    return {
        "channel": channel,
        "recipient": recipient,
        "subject": subject,
        "body": body,
        "milestone": milestone,
        "ai_rationale": (
            f"Deterministic template · {MILESTONE_SETTING.get(milestone, milestone)} · "
            f"Day {max(0, days_since)} since acceptance · due {due_in}."
        ),
        "evidence_refs": refs,
        "linked_dispute_kind": None,
        "generated_by": "deterministic-template",
    }


def compose_dispute_clarification(
    ctx: dict[str, Any],
    dispute_kind: str | None,
    reason: str = "",
    *,
    channel: str | None = None,
    evidence_refs: list[str] | None = None,
) -> dict[str, Any]:
    """Evidence-backed, non-confrontational clarification for a dispute (explicit or silent)."""
    kind = (dispute_kind or "OTHER").upper()
    channel = (channel or ctx.get("preferred_channel") or "EMAIL").upper()
    recipient = (ctx.get("buyer", {}).get("ap_email") if channel == "EMAIL" else ctx.get("buyer", {}).get("ap_whatsapp")) or ""
    if not recipient:
        recipient = ctx.get("buyer", {}).get("ap_email") or ""
    supplier_name = ctx.get("supplier", {}).get("name", "our organisation")
    buyer_name = ctx.get("buyer", {}).get("name", "your organisation")
    invoice_no = _ctx(ctx, "invoice_number", "—")
    po_no = _ctx(ctx, "po_number", "—")
    inv_val = _ctx(ctx, "invoice_value_in", _inr(ctx.get("invoice_value")))
    eway = _ctx(ctx, "eway_bill_number", "")
    grn_no = _ctx(ctx, "grn_number", "")
    udyam = ctx.get("supplier", {}).get("udyam_number", "")
    refs = evidence_refs or evidence_refs_from_context(ctx)
    evidence_block = _evidence_block(refs)
    reason_text = (reason or "").strip()
    supplier_state = ctx.get("supplier", {}).get("state_code") or "—"
    buyer_state = ctx.get("buyer", {}).get("state_code") or "—"

    kind_lines = {
        "QUALITY_HOLD": (
            "We understand from your team that the consignment is currently under quality review"
            + (f" ({reason_text})" if reason_text else "")
            + ".\n\nWe take quality compliance seriously and would like to resolve this quickly:\n"
            "  • Our lot was manufactured and packed to the agreed purchase-order specification; the batch-wise "
            "test / GSM and stitch-strength records and the pre-dispatch inspection certificate are available and "
            "we will share them immediately on request.\n"
            "  • We request a joint sampling / joint inspection with your quality team at the plant, or a mutually "
            "agreed third-party lab test, so that the findings are documented and objective.\n"
            "  • If any bags were damaged in transit or during unloading, we will arrange replacement / make-good "
            "for the affected quantity promptly once the inspection report is shared.\n"
            "  • Kindly issue the GRN for the accepted quantity or share a written rejection / objection note with "
            "specific reasons so that we can close the matter without delay."
        ),
        "SHORT_SUPPLY": (
            "We note a possible quantity concern on this delivery"
            + (f" ({reason_text})" if reason_text else "")
            + ".\n\nOur despatch records and the e-way bill match the invoiced quantity. We request a reconciliation "
            "of the challan and unloading records with your stores team:\n"
            "  • if the short-received quantity is confirmed, we will revise the invoice / issue a credit note for the "
            "unreceived quantity immediately;\n"
            "  • if the balance quantity is still required, we can arrange dispatch as soon as you confirm."
        ),
        "GST_2B_MISMATCH": (
            "We understand there may be a GST reconciliation observation"
            + (f" ({reason_text})" if reason_text else "")
            + ".\n\nWe have verified our invoice particulars against the tax invoice on record and request your team "
            "to re-check the GSTIN, invoice number, HSN and taxable value in GSTR-2B:\n"
            f"  • Supplier GSTIN: {ctx.get('supplier', {}).get('gstin', '—')}; Buyer GSTIN: {ctx.get('buyer', {}).get('gstin', '—')}.\n"
            "  • If any correction is required at our end, we will file an amendment / issue a revised invoice "
            "within 24 hours of receiving the specific mismatch detail."
        ),
        "RATE_MISMATCH": (
            "We note a possible rate / value observation"
            + (f" ({reason_text})" if reason_text else "")
            + ".\n\nOur invoice is raised strictly at the rate recorded in the purchase order. We request your team to "
            "share the specific line or rate difference:\n"
            "  • if a revised price was agreed separately, kindly share the written price revision / amended PO and we "
            "will revise the invoice accordingly;\n"
            "  • otherwise, we request release of the invoice as per PO terms."
        ),
        "MISSING_GRN": (
            "We understand that the Goods Receipt Note for this consignment is pending"
            + (f" ({reason_text})" if reason_text else "")
            + ".\n\nOur records confirm delivery of the invoiced material; we request your plant stores / quality team "
            "to favour us with the GRN number and date for the accepted quantity, or a written statement of any "
            "objection with specific reasons:\n"
            "  • if the material is accepted, kindly generate the GRN so the invoice can move to your AP queue;\n"
            "  • if anything is pending at our end (test certificate, packing list, e-way bill copy), please let us know "
            "and we will share it the same day."
        ),
    }
    detail = kind_lines.get(kind, (
        "We understand there may be an observation on this invoice"
        + (f" ({reason_text})" if reason_text else "")
        + ".\n\nTo resolve it without delay, we request you to share the specific query in writing. We will reconcile "
        "our records against the purchase order, delivery challan, e-way bill and tax invoice, and revert with the "
        "supporting documents or a revised invoice within 24 hours."
    ))

    subject = f"Clarification with supporting evidence — Invoice {invoice_no} against PO {po_no}"
    body = (
        f"{_salutation(ctx)}\n\n"
        f"Greetings from {supplier_name}. We refer to Invoice {invoice_no} dated {_ctx(ctx, 'invoice_date_in', '—')} "
        f"for {inv_val} against {po_no}"
        + (f" (consignment moved under E-Way Bill {eway})" if eway else "")
        + ".\n\n"
        + detail
        + "\n\n"
        + evidence_block
        + "\n"
        + (
            f"As a Udyam-registered MSME ({udyam}), our supplies are governed by the payment timelines under "
            "Section 15 of the MSMED Act, 2006 (45 days where there is a written agreement). We would deeply "
            "appreciate a written confirmation, GRN or objection within this window so that the invoice can be "
            "processed in the normal course and the matter resolved amicably. In the meantime, please treat this as "
            "a cooperative request for information and not a formal notice.\n\n"
            if udyam else
            "We would deeply appreciate a written confirmation, GRN or objection at the earliest so that the invoice "
            "can be processed in the normal course and the matter resolved amicably. Please treat this as a "
            "cooperative request for information.\n\n"
        )
        + f"{_signature(ctx)}"
    )
    if channel == "WHATSAPP":
        body = (
            f"Hello {buyer_name} AP team, {supplier_name} here regarding invoice {invoice_no} ({inv_val}, {po_no}). "
            f"We understand there is an open point: {reason_text or MILESTONE_SETTING['DISPUTE_CLARIFICATION']}. "
            f"We have all documents ready (PO, challan, e-way bill {eway or 'on file'}, Udyam {udyam or 'on file'}) and "
            "would like to resolve this quickly. Could your team share the specific GRN status or objection in "
            "writing so we can act the same day? Thank you."
        )

    return {
        "channel": channel,
        "recipient": recipient,
        "subject": subject,
        "body": body,
        "milestone": "DISPUTE_CLARIFICATION",
        "ai_rationale": (
            f"Dispute clarification ({kind}) · cross-referenced against the stored Evidence Pack "
            f"({len(refs)} references) to be sent before the MSMED 45-day window."
        ),
        "evidence_refs": refs,
        "linked_dispute_kind": kind,
        "generated_by": "deterministic-template",
    }
