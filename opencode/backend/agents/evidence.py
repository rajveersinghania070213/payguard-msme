"""
PayGuard MSME — TReDS / MSME ODR evidence dossier.

Compiles everything the supplier needs to (a) pursue a corporate buyer through TReDS / MSMED
Samadhaan / MSME ODR and (b) prove the invoice was pre-verified, delivered, accepted or disputed
and chased on time:

  • invoice & parties snapshot             • deterministic 3-way match firewall report
  • MSMED §15 timeline + §43B(h) exposure  • MSMED §16 compound interest computation
  • SHA-256 hashed source documents        • buyer communications & silent-dispute evidence
  • dispute register + supplier approval trail

`build_evidence_pack(case_detail)` returns a JSON-serialisable dict with an integrity hash.
`render_evidence_pack_pdf(pack)` renders the same dossier as a print-ready A4 PDF (reportlab).
All figures/dates come verbatim from the deterministic Python engine — the LLM never computes.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

PACK_VERSION = "evidence-pack-1.0.0"


# ──────────────────────────────────────────────────────────────────────
# JSON pack builder
# ──────────────────────────────────────────────────────────────────────
def _trim_thread(t: dict[str, Any]) -> dict[str, Any]:
    return {
        "channel": t.get("channel"),
        "direction": t.get("direction"),
        "sender": t.get("sender"),
        "recipient": t.get("recipient"),
        "subject": t.get("subject"),
        "body": t.get("body"),
        "received_at": t.get("received_at"),
        "processed": bool(t.get("processed")),
        "extracted": t.get("extracted"),
    }


def _doc_entry(d: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": d.get("id"),
        "doc_type": d.get("doc_type"),
        "file_name": d.get("file_name"),
        "mime_type": d.get("mime_type"),
        "source": d.get("source"),
        "sha256": d.get("sha256"),
        "extraction_method": d.get("extraction_method"),
        "extraction_confidence": d.get("extraction_confidence"),
        "uploaded_at": d.get("uploaded_at"),
        "parsed": d.get("parsed"),
    }


def build_evidence_pack(case_detail: dict[str, Any], *, generated_at: str | None = None) -> dict[str, Any]:
    """Compile a TReDS / MSME ODR ready JSON evidence dossier from a serialized case detail."""
    now = generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    tl = case_detail.get("timeline") or {}
    interest = case_detail.get("interest")
    mr = case_detail.get("match_report") or {}
    docs = [_doc_entry(d) for d in (case_detail.get("documents") or [])]
    threads = [_trim_thread(t) for t in (case_detail.get("threads") or [])]
    invoice = case_detail.get("invoice") or {}
    ids = case_detail.get("identifiers") or {}
    supplier = case_detail.get("supplier") or {}
    buyer = case_detail.get("buyer") or {}

    pack: dict[str, Any] = {
        "pack_version": PACK_VERSION,
        "document": "PayGuard MSME — Pre-Litigation Evidence Dossier",
        "purpose": (
            "Evidence pack for TReDS / MSMED Samadhaan / MSME ODR (Mediation) proceedings and "
            "buyer-side §43B(h) Income-tax Act follow-up."
        ),
        "generated_at": now,
        "generated_by": "PayGuard MSME — deterministic evidence compiler (zero-LLM arithmetic)",
        "case": {
            "id": case_detail.get("id"),
            "case_no": case_detail.get("case_no"),
            "status": case_detail.get("status"),
            "match_verdict": case_detail.get("match_verdict"),
            "dispute_kind": case_detail.get("dispute_kind") or None,
            "recommended_milestone": case_detail.get("recommended_milestone"),
        },
        "supplier": {
            "name": supplier.get("name"),
            "gstin": supplier.get("gstin"),
            "state_code": supplier.get("state_code"),
            "state_name": supplier.get("state_name"),
            "udyam_number": supplier.get("udyam_number"),
            "udyam_registered_on": supplier.get("udyam_registered_on"),
            "address": supplier.get("address"),
            "email": supplier.get("email"),
            "phone": supplier.get("phone"),
        },
        "buyer": {
            "name": buyer.get("name"),
            "gstin": buyer.get("gstin"),
            "state_code": buyer.get("state_code"),
            "state_name": buyer.get("state_name"),
            "ap_email": buyer.get("ap_email"),
            "ap_whatsapp": buyer.get("ap_whatsapp"),
            "credit_days": buyer.get("credit_days"),
            "has_written_agreement": buyer.get("has_written_agreement"),
        },
        "invoice": {
            "invoice_number": invoice.get("number") or case_detail.get("invoice_number"),
            "invoice_date": invoice.get("date"),
            "invoice_date_in": invoice.get("date_in"),
            "taxable_value": invoice.get("taxable_value"),
            "taxable_value_in": invoice.get("taxable_value_in"),
            "total_value": invoice.get("total_value"),
            "total_value_in": invoice.get("total_value_in"),
            "credit_days": invoice.get("credit_days"),
            "has_written_agreement": invoice.get("has_written_agreement"),
            "eway_bill_number": invoice.get("eway_bill_number"),
            "place_of_supply": invoice.get("place_of_supply"),
            "place_of_supply_name": invoice.get("place_of_supply_name"),
        },
        "identifiers": ids,
        "statutory_position": {
            "msmed_section": tl.get("msmed_section") or "Section 15, MSMED Act 2006",
            "acceptance_date": tl.get("acceptance_date"),
            "acceptance_date_in": tl.get("acceptance_date_in"),
            "as_of": tl.get("as_of"),
            "as_of_in": tl.get("as_of_in"),
            "credit_days_claimed": tl.get("credit_days_claimed"),
            "effective_credit_days": tl.get("effective_credit_days"),
            "statutory_cap_days": tl.get("statutory_cap_days"),
            "capped": tl.get("capped"),
            "basis": tl.get("basis"),
            "basis_note": tl.get("basis_note"),
            "due_date": tl.get("due_date"),
            "due_date_in": tl.get("due_date_in"),
            "statutory_limit_date": tl.get("statutory_limit_date"),
            "statutory_limit_date_in": tl.get("statutory_limit_date_in"),
            "days_since_acceptance": tl.get("days_since_acceptance"),
            "days_remaining": tl.get("days_remaining"),
            "days_overdue": tl.get("days_overdue"),
            "status": tl.get("status"),
            "is_overdue": tl.get("is_overdue"),
            "interest_eligible": tl.get("interest_eligible"),
            "days_late_interest": tl.get("days_late_interest"),
            "section_43bh": tl.get("section_43bh"),
            "section_43bh_risk": tl.get("section_43bh_risk"),
            "interest_claim": interest,
            "computed_by": tl.get("computed_by") or "deterministic-python",
        },
        "three_way_match": {
            "verdict": mr.get("verdict"),
            "summary": mr.get("summary"),
            "counts": mr.get("counts"),
            "blockers": mr.get("blockers") or [],
            "warnings": mr.get("warnings") or [],
            "computed": mr.get("computed") or {},
            "checks": mr.get("checks") or [],
            "line_matches": mr.get("line_matches") or [],
            "engine_version": mr.get("engine_version"),
            "documents_fingerprint": mr.get("documents_fingerprint"),
            "generated_at": mr.get("created_at"),
        },
        "evidence_documents": docs,
        "dispute_register": case_detail.get("disputes") or [],
        "communication_log": threads,
        "draft_history": [
            {
                "draft_id": d.get("draft_id"),
                "channel": d.get("channel"),
                "recipient": d.get("recipient"),
                "subject": d.get("subject"),
                "milestone": d.get("milestone"),
                "status": d.get("status"),
                "linked_dispute_kind": d.get("linked_dispute_kind"),
                "edited_by_human": d.get("edited_by_human"),
                "created_at": d.get("created_at"),
                "approved_at": d.get("approved_at"),
                "sent_at": d.get("sent_at"),
                "ai_rationale": d.get("ai_rationale"),
                "evidence_refs": d.get("evidence_refs") or [],
                "body": d.get("body"),
            }
            for d in (case_detail.get("drafts") or [])
        ],
        "provenance": {
            "arithmetic": "deterministic-python (no LLM math)",
            "statutory_clock": "MSMED Act 2006 §15 / §16; Income-tax Act 1961 §43B(h)",
            "hitl": "No outbound buyer message is sent without recorded supplier approval.",
            "match_engine": mr.get("engine_version"),
        },
    }
    canonical = json.dumps(pack, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    pack["integrity"] = {
        "algorithm": "SHA-256",
        "scope": "entire pack excluding this integrity block (canonical JSON, sorted keys)",
        "pack_hash": hashlib.sha256(canonical).hexdigest(),
        "documents_hashed": len(docs),
    }
    return pack


# ──────────────────────────────────────────────────────────────────────
# PDF renderer (reportlab)
# ──────────────────────────────────────────────────────────────────────
def _pdf_safe(value: Any) -> str:
    s = "" if value is None else str(value)
    for bad, good in (
        ("₹", "Rs. "), ("→", "->"), ("←", "<-"), ("≤", "<="), ("≥", ">="), ("−", "-"),
        ("×", "x"), ("…", "..."), ("\u00a0", " "), ("\u200b", ""),
    ):
        s = s.replace(bad, good)
    return s


def _esc(value: Any) -> str:
    return escape(_pdf_safe(value))


def _fmt_pct(value: Any) -> str:
    try:
        return f"{float(value):.2f}%"
    except (TypeError, ValueError):
        return "—"


def render_evidence_pack_pdf(pack: dict[str, Any]) -> bytes:
    """Render the evidence dossier as a print-ready A4 PDF."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    navy = colors.HexColor("#0B1B3A")
    blue = colors.HexColor("#1D4ED8")
    slate = colors.HexColor("#334155")
    muted = colors.HexColor("#64748B")
    line = colors.HexColor("#CBD5E1")
    zebra = colors.HexColor("#F1F5F9")
    green = colors.HexColor("#15803D")
    red = colors.HexColor("#B91C1C")
    amber = colors.HexColor("#B45309")

    base = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle("pg-title", parent=base["Title"], fontName="Helvetica-Bold", fontSize=19,
                                leading=23, textColor=navy, alignment=TA_LEFT, spaceAfter=2),
        "subtitle": ParagraphStyle("pg-sub", parent=base["Normal"], fontName="Helvetica", fontSize=10,
                                   leading=13, textColor=muted, spaceAfter=8),
        "h2": ParagraphStyle("pg-h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12,
                             leading=15, textColor=navy, spaceBefore=12, spaceAfter=5),
        "h3": ParagraphStyle("pg-h3", parent=base["Heading3"], fontName="Helvetica-Bold", fontSize=9.5,
                             leading=12, textColor=blue, spaceBefore=6, spaceAfter=3),
        "body": ParagraphStyle("pg-body", parent=base["Normal"], fontName="Helvetica", fontSize=9.2,
                               leading=13, textColor=slate, spaceAfter=4),
        "small": ParagraphStyle("pg-small", parent=base["Normal"], fontName="Helvetica", fontSize=7.6,
                                leading=10, textColor=muted),
        "cell": ParagraphStyle("pg-cell", parent=base["Normal"], fontName="Helvetica", fontSize=8.1,
                               leading=10.2, textColor=slate),
        "cellb": ParagraphStyle("pg-cellb", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.1,
                                leading=10.2, textColor=navy),
        "cellr": ParagraphStyle("pg-cellr", parent=base["Normal"], fontName="Helvetica", fontSize=8.1,
                                leading=10.2, textColor=slate, alignment=TA_RIGHT),
        "head": ParagraphStyle("pg-head", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.8,
                               leading=10, textColor=colors.white),
        "quote": ParagraphStyle("pg-quote", parent=base["Normal"], fontName="Helvetica-Oblique", fontSize=8.6,
                                leading=12, textColor=slate, leftIndent=8, spaceAfter=3),
        "label": ParagraphStyle("pg-label", parent=base["Normal"], fontName="Helvetica", fontSize=8.1,
                                leading=10.2, textColor=muted),
        "value": ParagraphStyle("pg-value", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.1,
                                leading=10.2, textColor=navy),
    }

    def P(text: Any, style: str = "cell") -> Paragraph:
        return Paragraph(_esc(text), styles[style])

    def status_para(status: str) -> Paragraph:
        st = (status or "").upper()
        color = green if st in ("PASS", "PAID_ON_TIME", "CLEARED", "SENT", "APPROVED") else (
            red if st in ("FAIL", "BLOCKED", "OVERDUE", "PAID_LATE", "HIGH", "REJECTED", "DISPUTE_FLAGGED") else amber
        )
        return Paragraph(f'<font color="{color.hexval().replace("0x", "#")}"><b>{_esc(st or "—")}</b></font>', styles["cell"])

    def kv_table(rows: list[tuple[str, Any]], col1: float = 52 * mm) -> Table:
        data = [[P(k, "label"), v if isinstance(v, Paragraph) else P(v, "value")] for k, v in rows]
        t = Table(data, colWidths=[col1, 118 * mm], hAlign="LEFT")
        t.setStyle(TableStyle([
            ("LINEBELOW", (0, 0), (-1, -1), 0.35, line),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3.2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]))
        return t

    def grid_table(header: list[str], rows: list[list[Any]], widths: list[float], aligns: list[str] | None = None) -> Table:
        data: list[list[Any]] = [[Paragraph(_esc(h), styles["head"]) for h in header]]
        for r in rows:
            data.append([c if isinstance(c, Paragraph) else P(c, "cell") for c in r])
        t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), navy),
            ("GRID", (0, 0), (-1, -1), 0.3, line),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3.2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]
        for i in range(1, len(data)):
            if i % 2 == 0:
                style.append(("BACKGROUND", (0, i), (-1, i), zebra))
        if aligns:
            for col, al in enumerate(aligns):
                if al == "R":
                    style.append(("ALIGN", (col, 0), (col, -1), "RIGHT"))
        t.setStyle(TableStyle(style))
        return t

    story: list[Any] = []
    case = pack.get("case") or {}
    inv = pack.get("invoice") or {}
    sup = pack.get("supplier") or {}
    buy = pack.get("buyer") or {}
    ids = pack.get("identifiers") or {}
    stat = pack.get("statutory_position") or {}
    match = pack.get("three_way_match") or {}
    docs = pack.get("evidence_documents") or []
    threads = pack.get("communication_log") or []
    disputes = pack.get("dispute_register") or []
    drafts = pack.get("draft_history") or []
    integrity = pack.get("integrity") or {}
    verdict = match.get("verdict") or "—"

    # ── Cover / header ─────────────────────────────────────────
    story.append(P("PayGuard MSME", "subtitle"))
    story.append(P("Pre-Litigation Evidence Dossier", "title"))
    story.append(P(
        f"Case {case.get('case_no') or '—'}  ·  Invoice {inv.get('invoice_number') or '—'} dated "
        f"{inv.get('invoice_date_in') or '—'}  ·  Generated {pack.get('generated_at') or '—'}",
        "subtitle",
    ))
    banner = Table(
        [[
            Paragraph(
                f'<font color="#FFFFFF"><b>3-WAY MATCH FIREWALL: {_esc(verdict)}</b></font><br/>'
                f'<font color="#CBD5E1" size="8">{_esc(match.get("summary") or "")}</font>',
                ParagraphStyle("banner", parent=styles["cell"], textColor=colors.white, leading=11.5),
            ),
            Paragraph(
                f'<font color="#FFFFFF"><b>MSMED §15 DUE: {_esc(stat.get("due_date_in") or "—")}</b></font><br/>'
                f'<font color="#CBD5E1" size="8">§43B(h) exposure: {_esc(stat.get("section_43bh_risk") or "—")} · '
                f'Status: {_esc(stat.get("status") or "—")}</font>',
                ParagraphStyle("banner2", parent=styles["cell"], textColor=colors.white, leading=11.5),
            ),
        ]],
        colWidths=[112 * mm, 58 * mm],
        hAlign="LEFT",
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), red if verdict == "FAIL" else green),
        ("BACKGROUND", (1, 0), (1, 0), navy),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(banner)
    story.append(Spacer(1, 6))
    story.append(P(_pdf_safe(pack.get("purpose") or ""), "body"))

    # ── 1. Parties & invoice snapshot ──────────────────────────
    story.append(P("1. Parties & Invoice Snapshot", "h2"))
    story.append(P("Supplier (MSME creditor)", "h3"))
    story.append(kv_table([
        ("Legal name", sup.get("name") or "—"),
        ("GSTIN / State", f"{sup.get('gstin') or '—'} · {sup.get('state_name') or ''} ({sup.get('state_code') or '—'})"),
        ("Udyam registration", f"{sup.get('udyam_number') or '—'} · registered {sup.get('udyam_registered_on') or '—'}"),
        ("Address", sup.get("address") or "—"),
        ("Contact", f"{sup.get('email') or '—'} · {sup.get('phone') or '—'}"),
    ]))
    story.append(P("Corporate buyer (MSME debtor)", "h3"))
    story.append(kv_table([
        ("Legal name", buy.get("name") or "—"),
        ("GSTIN / State", f"{buy.get('gstin') or '—'} · {buy.get('state_name') or ''} ({buy.get('state_code') or '—'})"),
        ("AP contact", f"{buy.get('ap_email') or '—'} · {buy.get('ap_whatsapp') or '—'}"),
        ("Agreed credit", f"{buy.get('credit_days') if buy.get('credit_days') is not None else '—'} days "
                         f"({'written agreement' if buy.get('has_written_agreement') else 'no written agreement'})"),
    ]))
    story.append(P("Invoice & delivery identifiers", "h3"))
    story.append(kv_table([
        ("Invoice", f"{inv.get('invoice_number') or '—'} dated {inv.get('invoice_date_in') or '—'}"),
        ("PO", f"{ids.get('po_number') or '—'} dated {ids.get('po_date_in') or '—'}"),
        ("Delivery challan / dates", f"Delivered {ids.get('delivery_date_in') or '—'} · accepted {ids.get('acceptance_date_in') or '—'}"),
        ("GRN", f"{ids.get('grn_number') or 'NOT RAISED / NOT AVAILABLE'}"
                + (f" dated {ids.get('grn_date_in')}" if ids.get("grn_date_in") else "")),
        ("SAP booking reference", ids.get("sap_booking_id") or "—"),
        ("E-Way Bill", ids.get("eway_bill_number") or "—"),
        ("Taxable value", inv.get("taxable_value_in") or "—"),
        ("Invoice total", inv.get("total_value_in") or "—"),
        ("Place of supply", f"{inv.get('place_of_supply_name') or '—'} ({inv.get('place_of_supply') or '—'})"),
        ("Expected payment date", ids.get("expected_payment_date_in") or "—"),
    ]))

    # ── 2. Statutory position ──────────────────────────────────
    story.append(P("2. Statutory Position — MSMED Act §15 / §16 and Income-tax Act §43B(h)", "h2"))
    story.append(P(stat.get("basis_note") or "", "body"))
    story.append(kv_table([
        ("Acceptance (appointed day)", f"{stat.get('acceptance_date_in') or '—'} (position as of {stat.get('as_of_in') or '—'})"),
        ("Credit period", f"claimed {stat.get('credit_days_claimed') if stat.get('credit_days_claimed') is not None else '—'} days · "
                          f"effective {stat.get('effective_credit_days')} days (statutory cap {stat.get('statutory_cap_days')} days"
                          + (", capped)" if stat.get("capped") else ")")),
        ("Statutory due date", f"{stat.get('due_date_in') or '—'}  ·  outer §15 limit {stat.get('statutory_limit_date_in') or '—'}"),
        ("Position", f"{stat.get('status') or '—'} · {abs(int(stat.get('days_overdue') or 0))} day(s) overdue"
                     if int(stat.get("days_overdue") or 0) > 0 else
                     f"{stat.get('status') or '—'} · {stat.get('days_remaining')} day(s) remaining"),
        ("§43B(h) Income-tax risk", (stat.get("section_43bh") or {}).get("risk_level") or "—"),
        ("§43B(h) note", (stat.get("section_43bh") or {}).get("note") or "—"),
    ]))
    interest = stat.get("interest_claim")
    if isinstance(interest, dict):
        story.append(P("MSMED Act §16 statutory interest claim (compounded monthly at 3× RBI bank rate)", "h3"))
        story.append(kv_table([
            ("Principal", interest.get("principal_in") or "—"),
            ("Overdue days", f"{interest.get('overdue_days')} days — {interest.get('full_months')} full month(s) + "
                             f"{interest.get('residual_days')} residual day(s)"),
            ("Rate", f"RBI bank rate {_fmt_pct(interest.get('rbi_bank_rate_pct'))} × 3 = "
                     f"{_fmt_pct(interest.get('statutory_annual_rate_pct'))} p.a. · monthly {interest.get('monthly_rate_pct')}%"),
            ("Compounding factor", str(interest.get("compounding_factor"))),
            ("Interest claimed", interest.get("interest_in") or "—"),
            ("Total payable (principal + interest)", interest.get("total_payable_in") or "—"),
            ("Formula", interest.get("formula") or "—"),
            ("Legal basis", interest.get("legal_basis") or "—"),
        ]))
    else:
        story.append(P("No §16 interest amount is accrued as of this position (invoice within the §15 window or already paid).", "body"))

    # ── 3. Three-way match ─────────────────────────────────────
    story.append(P("3. Deterministic 3-Way Match Firewall Report", "h2"))
    comp = match.get("computed") or {}
    if comp:
        story.append(grid_table(
            ["Computed field", "Value", "Computed field", "Value"],
            [
                [P("Tax structure", "label"), P(comp.get("tax_structure") or "—", "cell"),
                 P("Place of supply", "label"), P(f"{comp.get('place_of_supply_name') or ''} ({comp.get('place_of_supply') or '—'})", "cell")],
                [P("PO value", "label"), P(comp.get("po_value"), "cell"),
                 P("Invoice total (as billed)", "label"), P(comp.get("invoice_total"), "cell")],
                [P("Taxable value", "label"), P(comp.get("invoice_taxable"), "cell"),
                 P("Expected tax (CGST+SGST+IGST)", "label"),
                 P(f"{(comp.get('expected_cgst') or 0):,.2f} + {(comp.get('expected_sgst') or 0):,.2f} + {(comp.get('expected_igst') or 0):,.2f} = {(comp.get('expected_tax') or 0):,.2f}", "cell")],
                [P("Declared tax (CGST+SGST+IGST)", "label"),
                 P(f"{(comp.get('declared_cgst') or 0):,.2f} + {(comp.get('declared_sgst') or 0):,.2f} + {(comp.get('declared_igst') or 0):,.2f}", "cell"),
                 P("Exposure at risk", "label"), P(comp.get("exposure_amount"), "cell")],
                [P("E-Way Bill", "label"),
                 P(f"required={comp.get('eway_required')} · no. {comp.get('eway_number') or '—'}", "cell"),
                 P("Engine / docs fingerprint", "label"),
                 P(f"{match.get('engine_version') or '—'} · {str(match.get('documents_fingerprint') or '')[:16]}…", "cell")],
            ],
            widths=[30 * mm, 50 * mm, 38 * mm, 52 * mm],
        ))
        story.append(Spacer(1, 4))
    blockers = match.get("blockers") or []
    if blockers:
        story.append(P(f"Blockers ({len(blockers)})", "h3"))
        story.append(grid_table(
            ["Code", "Category", "Finding"],
            [[P(b.get("code"), "cellb"), P(b.get("category"), "cell"), P(b.get("detail"), "cell")] for b in blockers],
            widths=[33 * mm, 24 * mm, 113 * mm],
        ))
    warnings = match.get("warnings") or []
    if warnings:
        story.append(P(f"Warnings ({len(warnings)})", "h3"))
        story.append(grid_table(
            ["Code", "Category", "Warning"],
            [[P(w.get("code"), "cellb"), P(w.get("category"), "cell"), P(w.get("detail"), "cell")] for w in warnings],
            widths=[33 * mm, 24 * mm, 113 * mm],
        ))
    checks = match.get("checks") or []
    if checks:
        story.append(P(f"Full check ledger ({len(checks)} deterministic checks)", "h3"))
        story.append(grid_table(
            ["Check", "Status", "Expected", "Actual / finding"],
            [
                [P(f"{c.get('label')}  ({c.get('id')})", "cell"), status_para(str(c.get("status") or "")),
                 P(c.get("expected"), "cell"), P(c.get("actual"), "cell")]
                for c in checks
            ],
            widths=[46 * mm, 16 * mm, 34 * mm, 74 * mm],
        ))

    # ── 4. Evidence documents ──────────────────────────────────
    story.append(P("4. Evidence Documents & SHA-256 Integrity Hashes", "h2"))
    if docs:
        story.append(grid_table(
            ["Type", "File", "Extraction", "SHA-256"],
            [
                [P(d.get("doc_type"), "cellb"), P(d.get("file_name"), "cell"),
                 P(d.get("extraction_method") or "—", "cell"), P(d.get("sha256") or "—", "small")]
                for d in docs
            ],
            widths=[22 * mm, 40 * mm, 36 * mm, 72 * mm],
        ))
    else:
        story.append(P("No documents attached.", "body"))

    # ── 5. Buyer communications ────────────────────────────────
    story.append(P("5. Buyer Communications (Email / WhatsApp) & Acceptance Facts", "h2"))
    if not threads:
        story.append(P("No buyer communications recorded.", "body"))
    for t in threads:
        ex = t.get("extracted") or {}
        facts_bits = []
        for key, label in (("grn_number", "GRN"), ("grn_date", "GRN date"), ("sap_booking_id", "SAP doc"),
                           ("expected_payment_date", "Expected payment")):
            if ex.get(key):
                facts_bits.append(f"{label}: {ex[key]}")
        if ex.get("dispute_kind") or ex.get("dispute_signal"):
            facts_bits.append(f"Dispute signal: {ex.get('dispute_kind') or 'yes'}")
        head = (
            f"[{t.get('channel')}] {t.get('direction')} · {t.get('sender') or '—'} -> {t.get('recipient') or '—'} "
            f"· {t.get('received_at') or '—'}"
        )
        story.append(P(head, "cellb"))
        if t.get("subject"):
            story.append(P(f"Subject: {t.get('subject')}", "small"))
        story.append(P((t.get("body") or "")[:1800], "body"))
        if facts_bits:
            story.append(P("Extracted facts — " + " · ".join(facts_bits), "small"))
        story.append(Spacer(1, 3))

    # ── 6. Dispute register ────────────────────────────────────
    story.append(P("6. Dispute / Objection Register", "h2"))
    if disputes:
        story.append(grid_table(
            ["Kind", "Source", "Status", "Reason & evidence"],
            [
                [P(d.get("kind"), "cellb"), P(d.get("source"), "cell"), status_para(str(d.get("status") or "")),
                 P((d.get("reason_text") or "") + ("\n" + "\n".join("• " + str(r) for r in (d.get("evidence_refs") or []))
                                                   if d.get("evidence_refs") else ""), "cell")]
                for d in disputes
            ],
            widths=[27 * mm, 18 * mm, 20 * mm, 105 * mm],
        ))
    else:
        story.append(P("No buyer dispute recorded.", "body"))

    # ── 7. Approval trail ──────────────────────────────────────
    story.append(P("7. Supplier Approval & Dispatch Trail (HITL)", "h2"))
    if drafts:
        story.append(grid_table(
            ["Draft", "Milestone", "Channel / recipient", "Status", "Timestamps"],
            [
                [P(d.get("draft_id"), "cellb"), P(d.get("milestone"), "cell"),
                 P(f"{d.get('channel')} · {d.get('recipient')}\n{d.get('subject') or ''}", "cell"),
                 status_para(str(d.get("status") or "")),
                 P(f"created {d.get('created_at') or '—'}\n"
                   + (f"approved {d.get('approved_at')}\n" if d.get("approved_at") else "")
                   + (f"sent {d.get('sent_at')}" if d.get("sent_at") else ""), "small")]
                for d in drafts
            ],
            widths=[24 * mm, 27 * mm, 46 * mm, 20 * mm, 53 * mm],
        ))
    else:
        story.append(P("No follow-up drafts prepared yet.", "body"))

    # ── 8. Integrity ───────────────────────────────────────────
    story.append(P("8. Integrity & Provenance", "h2"))
    story.append(kv_table([
        ("Pack hash (SHA-256)", integrity.get("pack_hash") or "—"),
        ("Hash scope", integrity.get("scope") or "—"),
        ("Pack version", pack.get("pack_version") or "—"),
        ("Arithmetic", (pack.get("provenance") or {}).get("arithmetic") or "deterministic-python"),
        ("Statutory basis", (pack.get("provenance") or {}).get("statutory_clock") or "—"),
        ("Human-in-the-loop", (pack.get("provenance") or {}).get("hitl") or "—"),
    ], col1=40 * mm))
    story.append(Spacer(1, 6))
    story.append(P(
        "This dossier was compiled by PayGuard MSME. Every amount, tax, timeline and interest figure was "
        "computed by the deterministic Python engine — never by a language model. Source documents are "
        "identified by their SHA-256 digests. Outbound drafts listed above are sent to the buyer only after "
        "explicit supplier approval in the HITL Approval Queue.",
        "small",
    ))

    buf = BytesIO()
    case_no = case.get("case_no") or "case"

    def _footer(canvas, doc_obj):
        canvas.saveState()
        canvas.setStrokeColor(line)
        canvas.setLineWidth(0.4)
        canvas.line(16 * mm, 13 * mm, A4[0] - 16 * mm, 13 * mm)
        canvas.setFont("Helvetica", 7.2)
        canvas.setFillColor(muted)
        canvas.drawString(16 * mm, 9 * mm, _pdf_safe(
            f"PayGuard MSME · Pre-litigation evidence dossier · {case_no} · {inv.get('invoice_number') or ''}"
        ))
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {doc_obj.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=17 * mm,
        rightMargin=17 * mm,
        topMargin=15 * mm,
        bottomMargin=19 * mm,
        title=f"PayGuard MSME Evidence Dossier — {case_no}",
        author="PayGuard MSME",
        subject="TReDS / MSME ODR pre-litigation evidence pack",
    )
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()


__all__ = ["build_evidence_pack", "render_evidence_pack_pdf", "PACK_VERSION"]
