"""
PayGuard MSME — deterministic Python engines.

CRITICAL GUARDRAIL: no LLM ever performs arithmetic, GST math, 3-way matching,
statutory date calculation or interest computation. Every number returned by
this module is produced by the pure Python functions below.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from config import settings
from schemas import (
    ChallanDoc,
    EWayBillDoc,
    InvoiceDoc,
    PODoc,
    normalize_date_str,
)

ENGINE_VERSION = "payguard-3way-1.0.0"
EWAY_BILL_THRESHOLD = Decimal("50000")
TOL_LINE = Decimal("0.01")
TOL_TAX = Decimal("1.00")
TWO_PLACES = Decimal("0.01")

# ──────────────────────────────────────────────────────────────────────
# Reference data
# ──────────────────────────────────────────────────────────────────────
# GST state code -> (state name, ISO 3166-2:IN code used in Udyam numbers)
STATES: dict[str, tuple[str, str]] = {
    "01": ("Jammu & Kashmir", "JK"), "02": ("Himachal Pradesh", "HP"),
    "03": ("Punjab", "PB"), "04": ("Chandigarh", "CH"), "05": ("Uttarakhand", "UK"),
    "06": ("Haryana", "HR"), "07": ("Delhi", "DL"), "08": ("Rajasthan", "RJ"),
    "09": ("Uttar Pradesh", "UP"), "10": ("Bihar", "BR"), "11": ("Sikkim", "SK"),
    "12": ("Arunachal Pradesh", "AR"), "13": ("Nagaland", "NL"), "14": ("Manipur", "MN"),
    "15": ("Mizoram", "MZ"), "16": ("Tripura", "TR"), "17": ("Meghalaya", "ML"),
    "18": ("Assam", "AS"), "19": ("West Bengal", "WB"), "20": ("Jharkhand", "JH"),
    "21": ("Odisha", "OD"), "22": ("Chhattisgarh", "CG"), "23": ("Madhya Pradesh", "MP"),
    "24": ("Gujarat", "GJ"), "25": ("Daman & Diu", "DD"), "26": ("Dadra & Nagar Haveli", "DN"),
    "27": ("Maharashtra", "MH"), "28": ("Andhra Pradesh (old)", "AP"),
    "29": ("Karnataka", "KA"), "30": ("Goa", "GA"), "31": ("Lakshadweep", "LD"),
    "32": ("Kerala", "KL"), "33": ("Tamil Nadu", "TN"), "34": ("Puducherry", "PY"),
    "35": ("Andaman & Nicobar Islands", "AN"), "36": ("Telangana", "TS"),
    "37": ("Andhra Pradesh", "AP"), "38": ("Ladakh", "LA"), "97": ("Other Territory", "OT"),
}
GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
UDYAM_RE = re.compile(r"^UDYAM-([A-Z]{2})-(\d{2})-(\d{7})$")


# ──────────────────────────────────────────────────────────────────────
# Small numeric helpers (Decimal based — no float arithmetic)
# ──────────────────────────────────────────────────────────────────────
def to_dec(value: Any) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).replace(",", "").replace("₹", "").strip())
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def q2(value: Any) -> Decimal:
    return to_dec(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _f(value: Decimal | float | int | None, places: int = 2) -> float:
    if value is None:
        return 0.0
    return round(float(value), places)


def _parse_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    iso = normalize_date_str(value)
    if not iso:
        return None
    try:
        return date.fromisoformat(iso)
    except ValueError:
        return None


# ──────────────────────────────────────────────────────────────────────
# Indian formatting helpers
# ──────────────────────────────────────────────────────────────────────
def _indian_group(digits: str) -> str:
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    parts: list[str] = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def format_inr(amount: Any, *, decimals: bool = True, symbol: bool = True) -> str:
    """Format in Indian numbering system: ₹7,37,500.00 / ₹12,34,56,789.00."""
    d = to_dec(amount)
    sign = "-" if d < 0 else ""
    d = abs(d)
    quant = d.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if decimals:
        int_part, frac = f"{quant:.2f}".split(".")
        body = _indian_group(int_part) + "." + frac
    else:
        rounded = int(d.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        body = _indian_group(str(rounded))
    prefix = "₹" if symbol else ""
    return f"{sign}{prefix}{body}"


def format_inr_short(amount: Any) -> str:
    """Compact Indian display: ₹7.38 Lakh / ₹1.25 Crore / ₹99,120."""
    d = abs(to_dec(amount))
    if d >= Decimal("10000000"):
        return f"₹{(d / Decimal('10000000')):.2f} Crore"
    if d >= Decimal("100000"):
        return f"₹{(d / Decimal('100000')):.2f} Lakh"
    return format_inr(d, decimals=False)


def format_date_in(value: Any) -> str:
    """DD-MM-YYYY (Indian statutory convention)."""
    d = _parse_date(value)
    return d.strftime("%d-%m-%Y") if d else ""


def format_qty(value: Any) -> str:
    d = to_dec(value)
    if d == d.to_integral_value():
        return _indian_group(str(int(d)))
    return f"{d.normalize():f}"


# ──────────────────────────────────────────────────────────────────────
# GSTIN / Udyam validation (pure Python, statutory checksum)
# ──────────────────────────────────────────────────────────────────────
def validate_gstin(gstin: str | None) -> dict[str, Any]:
    """Validate GSTIN structure + Mod-36 check digit. Returns detailed result."""
    raw = re.sub(r"\s+", "", str(gstin or "")).upper()
    result: dict[str, Any] = {
        "input": raw, "valid": False, "state_code": "", "state_name": "",
        "pan": "", "reason": "",
    }
    if not raw:
        result["reason"] = "GSTIN is empty"
        return result
    if not GSTIN_RE.match(raw):
        result["reason"] = "GSTIN must be 15 characters (2-digit state code, 10-char PAN, entity code, 'Z', check digit)"
        return result
    state_code = raw[:2]
    if state_code not in STATES:
        result["reason"] = f"Unknown GST state code '{state_code}'"
        return result
    total = 0
    for idx, ch in enumerate(raw[:14]):
        val = GSTIN_CHARS.index(ch)
        factor = 1 if idx % 2 == 0 else 2
        prod = val * factor
        total += prod // 36 + prod % 36
    check_val = (36 - total % 36) % 36
    if GSTIN_CHARS[check_val] != raw[14]:
        result["reason"] = "GSTIN check digit is invalid (Mod-36 checksum failed)"
        result["state_code"] = state_code
        result["state_name"] = STATES[state_code][0]
        result["pan"] = raw[2:12]
        return result
    result.update({
        "valid": True, "state_code": state_code, "state_name": STATES[state_code][0],
        "pan": raw[2:12], "iso_state": STATES[state_code][1],
    })
    return result


def state_name(state_code: str | None) -> str:
    return STATES.get(str(state_code or "").zfill(2), ("Unknown", ""))[0] if state_code else ""


def validate_udyam(udyam_number: str | None, registered_on: Any = None,
                   as_of: Any = None, state_code: str | None = None) -> dict[str, Any]:
    """Validate Udyam Registration Number format, state consistency and that it predates supply."""
    raw = re.sub(r"\s+", "", str(udyam_number or "")).upper()
    res: dict[str, Any] = {"input": raw, "valid": False, "reason": "", "registered_on": ""}
    if not raw:
        res["reason"] = "Udyam Registration Number is missing"
        return res
    m = UDYAM_RE.match(raw)
    if not m:
        res["reason"] = "Udyam number must match UDYAM-XX-00-0000000"
        return res
    iso = m.group(1)
    if iso not in {v[1] for v in STATES.values()}:
        res["reason"] = f"Unknown state code '{iso}' in Udyam number"
        return res
    if state_code:
        expected_iso = STATES.get(str(state_code).zfill(2), ("", ""))[1]
        if expected_iso and iso != expected_iso:
            res["reason"] = f"Udyam state '{iso}' does not match supplier GST state '{expected_iso}'"
            return res
    reg = _parse_date(registered_on)
    asof = _parse_date(as_of)
    if asof is not None:
        if reg is None:
            res["reason"] = "Udyam registration date is not evidenced"
            return res
        if reg > asof:
            res["reason"] = (
                f"Udyam registration ({format_date_in(reg)}) post-dates the supply "
                f"({format_date_in(asof)}) — MSMED Act protection not available"
            )
            res["registered_on"] = reg.isoformat()
            return res
    res["valid"] = True
    res["registered_on"] = reg.isoformat() if reg else ""
    res["iso_state"] = iso
    return res


# ──────────────────────────────────────────────────────────────────────
# 3-WAY MATCH ENGINE
# ──────────────────────────────────────────────────────────────────────
def _norm_text(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def _as_model(obj: Any, cls: type):
    if obj is None:
        return None
    if isinstance(obj, cls):
        return obj
    if hasattr(obj, "model_dump"):
        return cls.model_validate(obj.model_dump())
    return cls.model_validate(obj)


def _line_tuple(li: Any) -> dict[str, Any]:
    return {
        "description": li.description,
        "hsn_code": li.hsn_code,
        "quantity": to_dec(li.quantity),
        "uom": li.uom or "NOS",
        "unit_rate": to_dec(li.unit_rate),
        "taxable_value": to_dec(li.taxable_value),
        "gst_rate": to_dec(li.gst_rate),
    }


def _match_line_sets(
    base: list[dict[str, Any]], other: list[dict[str, Any]]
) -> tuple[dict[int, int], list[int]]:
    """Match `other` lines onto `base` lines by HSN first, then normalised description.
    Returns (base_idx -> other_idx, unmatched other indices)."""
    used_base: set[int] = set()
    mapping: dict[int, int] = {}
    unmatched: list[int] = []
    # Pass 1: exact HSN
    for j, ol in enumerate(other):
        found = None
        for i, bl in enumerate(base):
            if i in used_base:
                continue
            if bl["hsn_code"] and ol["hsn_code"] and bl["hsn_code"] == ol["hsn_code"]:
                found = i
                break
        if found is not None:
            used_base.add(found)
            mapping[found] = j
            continue
        # Pass 2: exact normalised description
        for i, bl in enumerate(base):
            if i in used_base:
                continue
            if _norm_text(bl["description"]) and _norm_text(bl["description"]) == _norm_text(ol["description"]):
                found = i
                break
        if found is not None:
            used_base.add(found)
            mapping[found] = j
        else:
            unmatched.append(j)
    return mapping, unmatched


def _expected_taxes(lines: list[dict[str, Any]], structure: str) -> tuple[Decimal, Decimal, Decimal]:
    cgst = sgst = igst = Decimal("0")
    for ln in lines:
        taxable = ln["taxable_value"]
        rate = ln["gst_rate"]
        if structure == "INTER_STATE":
            igst += (taxable * rate / Decimal("100")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        elif structure == "INTRA_STATE":
            half = (taxable * rate / Decimal("200")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            cgst += half
            sgst += half
        else:  # unknown: best-effort split for diagnostics only
            igst += (taxable * rate / Decimal("100")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return cgst, sgst, igst


def run_three_way_match(
    po: Any,
    challan: Any,
    invoice: Any,
    eway_bill: Any = None,
    *,
    supplier: Any = None,
    buyer: Any = None,
) -> dict[str, Any]:
    """
    Deterministic pre-submission firewall: PO ↔ Delivery Challan/GRN ↔ Tax Invoice.

    Returns a JSON-serialisable MatchReport dict with:
      verdict ("PASS" | "FAIL"), checks[], blockers[], warnings[], line_matches[],
      computed{}, counts{}, summary, engine_version.
    """
    po_m = _as_model(po, PODoc)
    ch_m = _as_model(challan, ChallanDoc)
    inv_m = _as_model(invoice, InvoiceDoc)
    ew_m = _as_model(eway_bill, EWayBillDoc)

    sup = supplier if isinstance(supplier, dict) else (supplier.__dict__ if supplier is not None else {})
    buy = buyer if isinstance(buyer, dict) else (buyer.__dict__ if buyer is not None else {})

    checks: list[dict[str, Any]] = []

    def add(cid: str, category: str, label: str, passed: bool, expected: Any, actual: Any,
            fail_detail: str, pass_detail: str = "", severity: str = "FAIL") -> None:
        if passed:
            status = "PASS"
            detail = pass_detail or "Verified"
        else:
            status = "FAIL" if severity == "FAIL" else "WARN"
            detail = fail_detail
        checks.append({
            "id": cid, "category": category, "label": label, "status": status,
            "expected": "" if expected is None else str(expected),
            "actual": "" if actual is None else str(actual),
            "detail": detail,
        })

    # ── 0. Presence ───────────────────────────────────────────────
    add("PO_PRESENT", "Documents", "Purchase Order available", po_m is not None,
        "PO document", "Present" if po_m else "Missing",
        "Purchase Order not found — cannot verify against buyer commitment.",
        pass_detail="Purchase Order parsed and available for comparison.")
    add("CHALLAN_PRESENT", "Documents", "Delivery Challan / GRN available", ch_m is not None,
        "Delivery challan with plant acknowledgement", "Present" if ch_m else "Missing",
        "Delivery Challan / GRN not found — proof of delivery missing.",
        pass_detail="Delivery challan parsed and available for comparison.")
    add("INVOICE_PRESENT", "Documents", "Tax Invoice available", inv_m is not None,
        "Tax invoice draft", "Present" if inv_m else "Missing",
        "Tax invoice not found — nothing to validate.",
        pass_detail="Tax invoice parsed and available for comparison.")

    if inv_m is None:
        # Cannot proceed with financial checks; still return structured report.
        return _finalize_match(checks, [], {}, inv_m, po_m, ch_m)

    # ── 1. Buyer acceptance (GRN) ─────────────────────────────────
    grn_number = (ch_m.grn_number if ch_m else "") or ""
    grn_date = (ch_m.grn_date if ch_m else "") or ""
    add("GRN_PRESENT", "Buyer Acceptance", "GRN raised by buyer's plant", bool(grn_number and grn_date),
        "GRN number + GRN date", (f"{grn_number} dated {format_date_in(grn_date)}" if grn_number else "Not raised"),
        "No GRN number/date recorded on the delivery challan. Without a plant-issued GRN, "
        "buyer acceptance is unproven and corporate AP can reject or sit on the invoice. Hold submission.",
        pass_detail=f"GRN {grn_number} dated {format_date_in(grn_date)} acknowledged by buyer plant.")

    if ch_m is not None:
        signed_stamped = bool(ch_m.signed and ch_m.stamp_present)
        missing_bits = []
        if not ch_m.signed:
            missing_bits.append("receiver signature")
        if not ch_m.stamp_present:
            missing_bits.append("plant stamp")
        add("GRN_SIGNED_STAMPED", "Buyer Acceptance", "Challan signed & stamped by receiver",
            signed_stamped, "Receiver signature + plant stamp",
            "Signed & stamped" if signed_stamped else "Missing " + " / ".join(missing_bits),
            "Delivery challan is not signed/stamped by the buyer's receiving authority"
            + (f" (missing {', '.join(missing_bits)})" if missing_bits else "")
            + ". An unsigned challan is not indisputable proof of acceptance.",
            pass_detail=(f"Received by {ch_m.received_by or 'authorised plant representative'} with signature and plant stamp."))
    else:
        add("GRN_SIGNED_STAMPED", "Buyer Acceptance", "Challan signed & stamped by receiver",
            False, "Signed challan", "No challan", "No delivery challan available to prove signed acceptance.")

    # ── 2. Identity & registration ────────────────────────────────
    sup_gstins = {
        "PO": po_m.supplier.gstin if po_m else "",
        "Challan": ch_m.supplier.gstin if ch_m else "",
        "Invoice": inv_m.supplier.gstin,
        "Supplier master": str(sup.get("gstin") or ""),
    }
    sup_gstins = {k: v for k, v in sup_gstins.items() if v}
    primary_sup_gstin = (inv_m.supplier.gstin or next(iter(sup_gstins.values()), "")).upper()
    sup_val = validate_gstin(primary_sup_gstin)
    add("SUPPLIER_GSTIN_VALID", "Identity & Compliance", "Supplier GSTIN valid (checksum)",
        sup_val["valid"], "Valid 15-character GSTIN with valid check digit",
        primary_sup_gstin or "Missing",
        f"Supplier GSTIN invalid: {sup_val['reason']}.",
        pass_detail=f"{primary_sup_gstin} · {sup_val['state_name']} · PAN {sup_val['pan']}.")

    buyer_gstins = {
        "PO": po_m.buyer.gstin if po_m else "",
        "Challan": ch_m.buyer.gstin if ch_m else "",
        "Invoice": inv_m.buyer.gstin,
        "Buyer master": str(buy.get("gstin") or ""),
    }
    buyer_gstins = {k: v for k, v in buyer_gstins.items() if v}
    primary_buy_gstin = (inv_m.buyer.gstin or next(iter(buyer_gstins.values()), "")).upper()
    buy_val = validate_gstin(primary_buy_gstin)
    add("BUYER_GSTIN_VALID", "Identity & Compliance", "Buyer GSTIN valid (checksum)",
        buy_val["valid"], "Valid 15-character GSTIN with valid check digit",
        primary_buy_gstin or "Missing",
        f"Buyer GSTIN invalid: {buy_val['reason']}.",
        pass_detail=f"{primary_buy_gstin} · {buy_val['state_name']} · PAN {buy_val['pan']}.")

    uniq_sup = sorted(set(sup_gstins.values()))
    add("SUPPLIER_GSTIN_MATCH", "Identity & Compliance", "Supplier GSTIN consistent across documents",
        len(uniq_sup) == 1 and bool(uniq_sup), "One GSTIN across PO, Challan & Invoice",
        ", ".join(f"{k}: {v}" for k, v in sup_gstins.items()) or "Not found",
        "Supplier GSTIN differs across documents: " + ", ".join(f"{k}={v}" for k, v in sup_gstins.items()),
        pass_detail=f"Same supplier GSTIN {uniq_sup[0] if uniq_sup else ''} on all documents.")

    uniq_buy = sorted(set(buyer_gstins.values()))
    add("BUYER_GSTIN_MATCH", "Identity & Compliance", "Buyer GSTIN consistent across documents",
        len(uniq_buy) == 1 and bool(uniq_buy), "One GSTIN across PO, Challan & Invoice",
        ", ".join(f"{k}: {v}" for k, v in buyer_gstins.items()) or "Not found",
        "Buyer GSTIN differs across documents: " + ", ".join(f"{k}={v}" for k, v in buyer_gstins.items()),
        pass_detail=f"Same buyer GSTIN {uniq_buy[0] if uniq_buy else ''} on all documents.")

    # Udyam (MSMED protection)
    udyam_no = inv_m.supplier.udyam_number or str(sup.get("udyam_number") or "")
    udyam_reg = inv_m.supplier.udyam_registered_on or str(sup.get("udyam_registered_on") or "")
    sup_state = (inv_m.supplier.state_code or str(sup.get("state_code") or "")
                 or (primary_sup_gstin[:2] if sup_val["valid"] else ""))
    udyam_val = validate_udyam(udyam_no, udyam_reg, inv_m.invoice_date, state_code=sup_state or None)
    add("UDYAM_VALID", "MSME Compliance", "Udyam Registration evidenced & predates supply",
        udyam_val["valid"], "UDYAM-XX-00-0000000 registered on/before invoice date",
        udyam_no or "Missing",
        udyam_val["reason"] + ". Without a valid pre-existing Udyam registration, MSMED Act "
        "§15 protection and Income-tax Act §43B(h) disallowance leverage do not apply.",
        pass_detail=(f"{udyam_no} registered {format_date_in(udyam_val.get('registered_on'))} "
                     f"— valid and predates the invoice."))

    # PO reference consistency
    po_refs = {
        "PO": po_m.po_number if po_m else "",
        "Challan": ch_m.po_number if ch_m else "",
        "Invoice": inv_m.po_number,
    }
    po_refs_nonempty = {k: v for k, v in po_refs.items() if v}
    uniq_po = sorted(set(po_refs_nonempty.values()))
    add("PO_REFERENCE_MATCH", "Identity & Compliance", "PO number consistent across documents",
        len(uniq_po) == 1 and "PO" in po_refs_nonempty, "Same PO number on PO, Challan & Invoice",
        ", ".join(f"{k}: {v}" for k, v in po_refs.items()) or "Not found",
        "PO reference mismatch: " + ", ".join(f"{k}='{v or 'missing'}'" for k, v in po_refs.items()),
        pass_detail=f"All documents reference PO {uniq_po[0] if uniq_po else ''}.")

    # Date sequence
    po_d = _parse_date(po_m.po_date) if po_m else None
    ch_d = _parse_date(ch_m.challan_date) if ch_m else None
    inv_d = _parse_date(inv_m.invoice_date)
    grn_d = _parse_date(grn_date)
    date_problems: list[str] = []
    if po_d is None:
        date_problems.append("PO date missing")
    if ch_d is None:
        date_problems.append("challan date missing")
    if inv_d is None:
        date_problems.append("invoice date missing")
    if po_d and ch_d and ch_d < po_d:
        date_problems.append(f"challan {format_date_in(ch_d)} predates PO {format_date_in(po_d)}")
    if ch_d and inv_d and inv_d < ch_d:
        date_problems.append(f"invoice {format_date_in(inv_d)} predates delivery {format_date_in(ch_d)}")
    if po_d and inv_d and inv_d < po_d:
        date_problems.append(f"invoice {format_date_in(inv_d)} predates PO {format_date_in(po_d)}")
    if grn_d and ch_d and grn_d < ch_d:
        date_problems.append(f"GRN {format_date_in(grn_d)} predates challan {format_date_in(ch_d)}")
    add("DATE_SEQUENCE", "Identity & Compliance", "Document dates in valid sequence",
        not date_problems, "PO ≤ Challan ≤ Invoice (and GRN ≥ Challan when GRN exists)",
        ("PO " + format_date_in(po_d) + " · Challan " + format_date_in(ch_d)
         + " · Invoice " + format_date_in(inv_d) + (" · GRN " + format_date_in(grn_d) if grn_d else "")),
        "; ".join(date_problems) + ".",
        pass_detail="PO → delivery → invoice → GRN dates are in order.")

    # Place of supply vs supplier state → tax structure
    pos_raw = str(inv_m.place_of_supply or inv_m.buyer.state_code or (primary_buy_gstin[:2] if buy_val["valid"] else "")).strip()
    pos_match = re.search(r"(\d{2})", pos_raw)
    pos_code = pos_match.group(1) if pos_match else ""
    if sup_state and pos_code:
        structure = "INTRA_STATE" if sup_state == pos_code else "INTER_STATE"
    else:
        structure = "UNKNOWN"
    intra = structure == "INTRA_STATE"
    if structure == "INTRA_STATE":
        tax_structure_ok = inv_m.cgst > 0 and inv_m.sgst > 0 and inv_m.igst == 0 and abs(inv_m.cgst - inv_m.sgst) <= 1.0
        structure_desc = "CGST + SGST"
        actual_desc = f"CGST {format_inr(inv_m.cgst)} + SGST {format_inr(inv_m.sgst)} · IGST {format_inr(inv_m.igst)}"
    elif structure == "INTER_STATE":
        tax_structure_ok = inv_m.igst > 0 and inv_m.cgst == 0 and inv_m.sgst == 0
        structure_desc = "IGST"
        actual_desc = f"IGST {format_inr(inv_m.igst)} · CGST {format_inr(inv_m.cgst)} + SGST {format_inr(inv_m.sgst)}"
    else:
        tax_structure_ok = False
        structure_desc = "Determinable place of supply"
        actual_desc = "Unknown supplier / place of supply"
    add("TAX_STRUCTURE", "Tax & Totals", "GST tax heads match place of supply",
        tax_structure_ok,
        (f"{structure_desc} for {'intra-state' if intra else 'inter-state'} supply "
         f"({state_name(sup_state)} → {state_name(pos_code)})"),
        actual_desc,
        (f"Wrong tax heads for {'intra-state' if intra else 'inter-state'} supply "
         f"{state_name(sup_state) or sup_state} → {state_name(pos_code) or pos_code}: expected {structure_desc}, "
         f"invoice charges {actual_desc}."),
        pass_detail=(f"{'Intra-state' if intra else 'Inter-state'} supply ({state_name(sup_state)} → "
                     f"{state_name(pos_code)}) correctly charged under {structure_desc}."))

    # ── 3. Line item matching ─────────────────────────────────────
    po_lines = [_line_tuple(li) for li in (po_m.line_items if po_m else [])]
    ch_lines = [_line_tuple(li) for li in (ch_m.line_items if ch_m else [])]
    inv_lines = [_line_tuple(li) for li in inv_m.line_items]

    inv_map, inv_unmatched = _match_line_sets(po_lines, inv_lines)
    ch_map, ch_unmatched = _match_line_sets(po_lines, ch_lines)
    inv_map = {bi: j for bi, j in inv_map.items()}

    add("INVOICE_HAS_LINES", "Line Items", "Invoice contains billable line items",
        len(inv_lines) > 0, "≥ 1 line item", f"{len(inv_lines)} line(s)",
        "Invoice has no line items to verify against the PO.",
        pass_detail=f"{len(inv_lines)} invoice line(s) matched against {len(po_lines)} PO line(s).")

    if inv_unmatched:
        descs = ", ".join(
            f"{inv_lines[j]['description'] or 'item'} (HSN {inv_lines[j]['hsn_code'] or '—'})" for j in inv_unmatched
        )
        add("UNMATCHED_INVOICE_LINES", "Line Items", "Every invoice line exists on the PO",
            False, "All invoice lines traceable to PO", f"{len(inv_unmatched)} unmatched: {descs}",
            f"Invoice bills items not present on the PO: {descs}. Remove or obtain a PO amendment before submitting.")
    else:
        add("UNMATCHED_INVOICE_LINES", "Line Items", "Every invoice line exists on the PO",
            len(inv_lines) > 0, "All invoice lines traceable to PO", "All matched",
            "", pass_detail="Every invoiced item maps to a PO line (by HSN or description).")

    if ch_unmatched:
        descs = ", ".join(
            f"{ch_lines[j]['description'] or 'item'} (HSN {ch_lines[j]['hsn_code'] or '—'})" for j in ch_unmatched
        )
        add("UNMATCHED_CHALLAN_LINES", "Line Items", "Every delivered line exists on the PO",
            False, "All challan lines traceable to PO", f"{len(ch_unmatched)} unmatched: {descs}",
            f"Delivery challan includes items not on the PO: {descs}. Do not invoice unsupplied/unapproved items.")

    line_matches: list[dict[str, Any]] = []
    computed_po_taxable = sum((ln["taxable_value"] for ln in po_lines), Decimal("0"))
    computed_inv_taxable = sum((ln["taxable_value"] for ln in inv_lines), Decimal("0"))

    for i, pl in enumerate(po_lines):
        row: dict[str, Any] = {
            "line_no": i + 1,
            "hsn_code": pl["hsn_code"],
            "description": pl["description"],
            "uom": pl["uom"],
            "po_qty": _f(pl["quantity"], 3),
            "challan_qty": None,
            "invoice_qty": None,
            "po_rate": _f(pl["unit_rate"], 2),
            "challan_rate": None,
            "invoice_rate": None,
            "gst_rate": _f(pl["gst_rate"], 2),
            "invoice_gst_rate": None,
            "invoice_taxable": None,
            "status": "NOT_INVOICED",
            "issues": [],
        }
        label = f"Line {i + 1} · {pl['description'] or ('HSN ' + pl['hsn_code'])}"
        # Invoice line matched?
        j = inv_map.get(i)
        cj = ch_map.get(i)
        ch_line = ch_lines[cj] if cj is not None else None
        inv_line = inv_lines[j] if j is not None else None
        row["challan_qty"] = _f(ch_line["quantity"], 3) if ch_line else None
        if inv_line is None:
            row["status"] = "DELIVERED_NOT_BILLED" if ch_line else "NOT_INVOICED"
            if ch_line and ch_line["quantity"] > 0:
                row["issues"].append("Delivered on challan but not billed in this invoice")
            line_matches.append(row)
            continue

        row["invoice_qty"] = _f(inv_line["quantity"], 3)
        row["invoice_rate"] = _f(inv_line["unit_rate"], 2)
        row["invoice_gst_rate"] = _f(inv_line["gst_rate"], 2)
        row["invoice_taxable"] = _f(inv_line["taxable_value"], 2)
        if ch_line:
            row["challan_rate"] = _f(ch_line["unit_rate"], 2)

        issues: list[str] = []

        # (a) HSN
        hsn_ok = bool(pl["hsn_code"]) and inv_line["hsn_code"] == pl["hsn_code"] and (
            ch_line is None or ch_line["hsn_code"] == pl["hsn_code"])
        if not hsn_ok:
            issues.append("HSN mismatch")
        ch_hsn = ch_line["hsn_code"] if ch_line else "not on challan"
        add(f"LINE_{i + 1}_HSN", "Line Items", f"{label} — HSN code",
            hsn_ok, pl["hsn_code"],
            f"PO {pl['hsn_code']} · Challan {ch_hsn} · Invoice {inv_line['hsn_code'] or 'missing'}",
            f"HSN mismatch on invoice: PO & challan specify {pl['hsn_code']}, invoice bills "
            f"{inv_line['hsn_code'] or 'no HSN'}. Wrong HSN triggers GSTR-2B mismatch and ITC denial.",
            pass_detail=f"HSN {pl['hsn_code']} matches across PO, challan and invoice.")

        # (b) Quantity chain: 0 < invoice_qty ≤ challan_qty ≤ po_qty
        qty_ok = (inv_line["quantity"] > 0 and ch_line is not None
                  and inv_line["quantity"] <= ch_line["quantity"] <= pl["quantity"])
        if not qty_ok:
            if ch_line is None:
                fail = (f"No matching challan line: invoice bills {format_qty(inv_line['quantity'])} {pl['uom']} "
                        f"but receipt of goods is not evidenced on the delivery challan.")
            elif ch_line["quantity"] > pl["quantity"]:
                fail = (f"Challan quantity {format_qty(ch_line['quantity'])} {pl['uom']} exceeds PO quantity "
                        f"{format_qty(pl['quantity'])} {pl['uom']}.")
            elif inv_line["quantity"] > ch_line["quantity"]:
                fail = (f"Invoice bills {format_qty(inv_line['quantity'])} {pl['uom']} but GRN/challan records only "
                        f"{format_qty(ch_line['quantity'])} {pl['uom']} received "
                        f"({format_qty(inv_line['quantity'] - ch_line['quantity'])} {pl['uom']} short-received).")
            else:
                fail = "Invoice quantity must be greater than zero."
            issues.append("Quantity mismatch")
        else:
            fail = ""
        add(f"LINE_{i + 1}_QTY", "Line Items", f"{label} — quantity (Invoice ≤ Challan ≤ PO)",
            qty_ok, f"≤ {format_qty(pl['quantity'])} {pl['uom']} (PO)",
            (f"PO {format_qty(pl['quantity'])} · Challan {format_qty(ch_line['quantity']) if ch_line else '—'} · "
             f"Invoice {format_qty(inv_line['quantity'])} {pl['uom']}"), fail,
            pass_detail=(f"Invoice {format_qty(inv_line['quantity'])} ≤ Challan "
                         f"{format_qty(ch_line['quantity']) if ch_line else '—'} ≤ PO {format_qty(pl['quantity'])} {pl['uom']}."))

        # (c) Unit rate vs PO
        rate_ok = inv_line["unit_rate"] == pl["unit_rate"]
        if not rate_ok:
            issues.append("Rate mismatch")
        add(f"LINE_{i + 1}_RATE", "Line Items", f"{label} — unit rate vs PO",
            rate_ok, format_inr(pl["unit_rate"]) + f" / {pl['uom']}",
            format_inr(inv_line["unit_rate"]) + f" / {pl['uom']}",
            (f"Invoice rate {format_inr(inv_line['unit_rate'])} differs from PO rate {format_inr(pl['unit_rate'])} "
             f"by {format_inr(inv_line['unit_rate'] - pl['unit_rate'])} per {pl['uom']}"
             + (f" (excess billing {format_inr((inv_line['unit_rate'] - pl['unit_rate']) * inv_line['quantity'])} "
                f"on {format_qty(inv_line['quantity'])} {pl['uom']})" if inv_line["unit_rate"] > pl["unit_rate"] else "")
             + ". Bill strictly at the PO rate or get a written price revision."),
            pass_detail=f"Rate {format_inr(pl['unit_rate'])} / {pl['uom']} matches PO.")

        # (d) GST rate vs PO
        gst_rate_ok = inv_line["gst_rate"] == pl["gst_rate"]
        if not gst_rate_ok:
            issues.append("GST rate mismatch")
        add(f"LINE_{i + 1}_GST_RATE", "Line Items", f"{label} — GST rate vs PO",
            gst_rate_ok, f"{pl['gst_rate'].normalize():f}%", f"{inv_line['gst_rate'].normalize():f}%",
            f"Invoice GST rate {inv_line['gst_rate'].normalize():f}% differs from PO rate {pl['gst_rate'].normalize():f}%.",
            pass_detail=f"GST rate {pl['gst_rate'].normalize():f}% matches PO.")

        # (e) Line arithmetic: qty × rate = taxable
        expected_line_taxable = (inv_line["quantity"] * inv_line["unit_rate"]).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        line_math_ok = abs(inv_line["taxable_value"] - expected_line_taxable) <= TOL_LINE
        if not line_math_ok:
            issues.append("Line taxable arithmetic")
        add(f"LINE_{i + 1}_TAXABLE", "Line Items", f"{label} — taxable value arithmetic",
            line_math_ok, format_inr(expected_line_taxable),
            format_inr(inv_line["taxable_value"]),
            (f"Line taxable value wrong: {format_qty(inv_line['quantity'])} × {format_inr(inv_line['unit_rate'])} = "
             f"{format_inr(expected_line_taxable)}, invoice states {format_inr(inv_line['taxable_value'])}."),
            pass_detail=(f"{format_qty(inv_line['quantity'])} × {format_inr(inv_line['unit_rate'])} = "
                         f"{format_inr(inv_line['taxable_value'])} ✓"))

        row["status"] = "MISMATCH" if issues else "MATCH"
        row["issues"] = issues
        line_matches.append(row)

    # Append unmatched invoice lines as rows for visibility
    for j in inv_unmatched:
        il = inv_lines[j]
        line_matches.append({
            "line_no": None, "hsn_code": il["hsn_code"], "description": il["description"],
            "uom": il["uom"], "po_qty": None, "challan_qty": None,
            "invoice_qty": _f(il["quantity"], 3), "po_rate": None, "challan_rate": None,
            "invoice_rate": _f(il["unit_rate"], 2), "gst_rate": None,
            "invoice_gst_rate": _f(il["gst_rate"], 2), "invoice_taxable": _f(il["taxable_value"], 2),
            "status": "UNMATCHED_INVOICE", "issues": ["Not on PO"],
        })

    add("HSN_FORMAT", "Line Items", "HSN codes valid (4 / 6 / 8 digits)",
        len(inv_lines) > 0 and all(
            bool(ln["hsn_code"]) and ln["hsn_code"].isdigit() and len(ln["hsn_code"]) in (4, 6, 8)
            for ln in inv_lines),
        "Each invoice line has a valid 4/6/8-digit HSN",
        ", ".join(ln["hsn_code"] or "missing" for ln in inv_lines) or "No lines",
        "One or more invoice lines have a missing or malformed HSN code (must be 4, 6 or 8 digits).",
        pass_detail="All HSN codes are numeric and of valid length.")

    # ── 4. Totals & tax math ──────────────────────────────────────
    inv_taxable = q2(inv_m.taxable_value)
    inv_cgst, inv_sgst, inv_igst = q2(inv_m.cgst), q2(inv_m.sgst), q2(inv_m.igst)
    inv_total = q2(inv_m.total_value)

    # PO internal integrity
    if po_m is not None:
        po_doc_taxable = q2(po_m.taxable_value) if po_m.taxable_value else computed_po_taxable
        po_lines_taxable = computed_po_taxable
        po_expected_c, po_expected_s, po_expected_i = _expected_taxes(po_lines, structure)
        po_math_issues: list[str] = []
        if po_lines and abs(po_doc_taxable - po_lines_taxable) > TOL_TAX:
            po_math_issues.append(f"PO taxable {format_inr(po_doc_taxable)} ≠ Σ lines {format_inr(po_lines_taxable)}")
        if po_lines and structure != "UNKNOWN":
            if abs(q2(po_m.cgst) - po_expected_c) > TOL_TAX or abs(q2(po_m.sgst) - po_expected_s) > TOL_TAX \
                    or abs(q2(po_m.igst) - po_expected_i) > TOL_TAX:
                po_math_issues.append(
                    f"PO tax split (C {format_inr(po_m.cgst)}, S {format_inr(po_m.sgst)}, I {format_inr(po_m.igst)}) "
                    f"≠ computed (C {format_inr(po_expected_c)}, S {format_inr(po_expected_s)}, I {format_inr(po_expected_i)})")
        po_declared_total = q2(po_m.total_value)
        po_computed_total = po_doc_taxable + q2(po_m.cgst) + q2(po_m.sgst) + q2(po_m.igst)
        if po_declared_total and abs(po_declared_total - po_computed_total) > TOL_TAX:
            po_math_issues.append(f"PO total {format_inr(po_declared_total)} ≠ taxable + taxes {format_inr(po_computed_total)}")
        add("PO_TOTAL_MATH", "Tax & Totals", "PO value & taxes internally consistent",
            not po_math_issues, "PO totals = Σ line values + statutory GST",
            "Consistent" if not po_math_issues else "; ".join(po_math_issues),
            "PO extraction is internally inconsistent: " + "; ".join(po_math_issues) + ".",
            pass_detail=(f"PO value {format_inr(po_doc_taxable)} + taxes = {format_inr(po_computed_total)} "
                         f"({structure.replace('_', '-').lower()})."))

    sum_lines_ok = abs(inv_taxable - computed_inv_taxable) <= TOL_LINE
    add("INVOICE_TAXABLE_SUM", "Tax & Totals", "Invoice taxable value = Σ line taxable values",
        sum_lines_ok, format_inr(computed_inv_taxable), format_inr(inv_taxable),
        (f"Invoice taxable value {format_inr(inv_taxable)} does not equal the sum of its line items "
         f"{format_inr(computed_inv_taxable)} (difference {format_inr(inv_taxable - computed_inv_taxable)})."),
        pass_detail=f"Σ lines = taxable value = {format_inr(inv_taxable)}.")

    if structure != "UNKNOWN":
        exp_c, exp_s, exp_i = _expected_taxes(inv_lines, structure)
    else:
        exp_c, exp_s, exp_i = _expected_taxes(inv_lines, "INTRA_STATE")
    tax_math_ok = (abs(inv_cgst - exp_c) <= TOL_TAX and abs(inv_sgst - exp_s) <= TOL_TAX
                   and abs(inv_igst - exp_i) <= TOL_TAX)
    tax_rate_desc = ", ".join(
        f"{ln['gst_rate'].normalize():f}% on {format_inr(ln['taxable_value'])}" for ln in inv_lines
    ) or "no lines"
    add("TAX_MATH", "Tax & Totals", "GST tax amounts computed correctly",
        tax_math_ok,
        f"CGST {format_inr(exp_c)} · SGST {format_inr(exp_s)} · IGST {format_inr(exp_i)}",
        f"CGST {format_inr(inv_cgst)} · SGST {format_inr(inv_sgst)} · IGST {format_inr(inv_igst)}",
        (f"GST arithmetic error under {structure.replace('_', '-').lower()} rules ({tax_rate_desc}): "
         f"computed CGST {format_inr(exp_c)} + SGST {format_inr(exp_s)} + IGST {format_inr(exp_i)}, "
         f"invoice declares CGST {format_inr(inv_cgst)} + SGST {format_inr(inv_sgst)} + IGST {format_inr(inv_igst)} "
         f"(difference {format_inr((inv_cgst + inv_sgst + inv_igst) - (exp_c + exp_s + exp_i))}). "
         "Correct the tax split before submission."),
        pass_detail=(f"GST correct: CGST {format_inr(inv_cgst)} + SGST {format_inr(inv_sgst)} + "
                     f"IGST {format_inr(inv_igst)} on {tax_rate_desc}."))

    expected_total = inv_taxable + inv_cgst + inv_sgst + inv_igst
    total_math_ok = abs(inv_total - expected_total) <= TOL_LINE
    add("INVOICE_TOTAL_MATH", "Tax & Totals", "Invoice grand total arithmetic",
        total_math_ok, format_inr(expected_total), format_inr(inv_total),
        (f"Invoice grand total wrong: taxable {format_inr(inv_taxable)} + taxes "
         f"{format_inr(inv_cgst + inv_sgst + inv_igst)} = {format_inr(expected_total)}, "
         f"invoice states {format_inr(inv_total)}."),
        pass_detail=f"Taxable {format_inr(inv_taxable)} + GST {format_inr(inv_cgst + inv_sgst + inv_igst)} = {format_inr(inv_total)}.")

    po_total = q2(po_m.total_value) if po_m is not None and po_m.total_value else Decimal("0")
    if po_m is not None and po_total == 0:
        po_total = (q2(po_m.taxable_value) + q2(po_m.cgst) + q2(po_m.sgst) + q2(po_m.igst))
    within_po_ok = po_m is not None and po_total > 0 and inv_total <= po_total + TOL_LINE
    add("INVOICE_WITHIN_PO_VALUE", "Tax & Totals", "Invoice value within sanctioned PO value",
        within_po_ok, format_inr(po_total) if po_m is not None else "PO available",
        format_inr(inv_total),
        (f"Invoice total {format_inr(inv_total)} exceeds PO value {format_inr(po_total)} by "
         f"{format_inr(inv_total - po_total)}. Corporate AP will reject the excess — match the PO or seek a PO amendment."),
        pass_detail=f"Invoice total {format_inr(inv_total)} ≤ PO value {format_inr(po_total)}.")

    # ── 5. E-Way bill (statutory for consignments > ₹50,000) ──────
    eway_required = inv_total > EWAY_BILL_THRESHOLD
    eway_number = ""
    if ew_m is not None and ew_m.eway_bill_number:
        eway_number = ew_m.eway_bill_number
    invoice_eway = inv_m.eway_bill_number or (ch_m.eway_bill_number if ch_m else "")
    eway_present = bool(eway_number or invoice_eway)
    add("EWAY_BILL_PRESENT", "Documents", "E-Way Bill valid reference available",
        eway_present if eway_required else True,
        "E-Way Bill mandatory above ₹50,000" if eway_required else "Optional below ₹50,000",
        (eway_number or invoice_eway or "Not provided"),
        (f"Invoice value {format_inr(inv_total)} exceeds ₹50,000 but no E-Way Bill number is recorded. "
         "Goods movement without an E-Way Bill risks detention and weakens the evidence pack."),
        pass_detail=(f"E-Way Bill {eway_number or invoice_eway} recorded." if eway_present
                     else "Value ≤ ₹50,000 — E-Way Bill not mandatory."),
        severity="FAIL" if eway_required else "WARN")

    if ew_m is not None and (eway_number or invoice_eway):
        refs = {k: v for k, v in {"E-Way Bill": eway_number, "Invoice": inv_m.eway_bill_number,
                                   "Challan": ch_m.eway_bill_number if ch_m else ""}.items() if v}
        consistent = len(set(refs.values())) == 1
        add("EWAY_BILL_MATCH", "Documents", "E-Way Bill number consistent across documents",
            consistent, "Same E-Way Bill number on invoice & challan",
            ", ".join(f"{k}: {v}" for k, v in refs.items()),
            "E-Way Bill number differs between documents: " + ", ".join(f"{k}={v}" for k, v in refs.items())
            + ". Update the invoice to quote the exact E-Way Bill number.")
        ew_from = (ew_m.from_gstin or "").upper()
        ew_to = (ew_m.to_gstin or "").upper()
        gstin_ok = (not ew_from or ew_from == primary_sup_gstin.upper()) and (not ew_to or ew_to == primary_buy_gstin.upper())
        add("EWAY_BILL_PARTIES", "Documents", "E-Way Bill GSTINs match parties",
            gstin_ok, f"From {primary_sup_gstin} → To {primary_buy_gstin}",
            f"From {ew_from or '—'} → To {ew_to or '—'}",
            "E-Way Bill is raised for different GSTINs than the supplier/buyer on the invoice — it cannot be "
            "relied upon as movement evidence.")

    # ── Finalize ──────────────────────────────────────────────────
    computed = {
        "tax_structure": structure,
        "supplier_gstin": primary_sup_gstin,
        "supplier_state": sup_state,
        "supplier_state_name": state_name(sup_state),
        "place_of_supply": pos_code,
        "place_of_supply_name": state_name(pos_code),
        "buyer_gstin": primary_buy_gstin,
        "po_number": po_m.po_number if po_m else "",
        "invoice_number": inv_m.invoice_number,
        "invoice_date": inv_m.invoice_date,
        "grn_number": grn_number,
        "grn_date": grn_date,
        "po_value": _f(po_total),
        "po_taxable": _f(po_m.taxable_value if po_m else 0),
        "invoice_value": _f(inv_total),
        "invoice_taxable": _f(inv_taxable),
        "declared_cgst": _f(inv_cgst), "declared_sgst": _f(inv_sgst), "declared_igst": _f(inv_igst),
        "expected_cgst": _f(exp_c), "expected_sgst": _f(exp_s), "expected_igst": _f(exp_i),
        "expected_tax": _f(exp_c + exp_s + exp_i),
        "expected_total": _f(inv_taxable + exp_c + exp_s + exp_i),
        "invoice_total": _f(inv_total),
        "sum_line_taxable": _f(computed_inv_taxable),
        "exposure_amount": _f(inv_total) if any(c["status"] == "FAIL" for c in checks) else 0.0,
        "eway_required": eway_required,
        "eway_number": eway_number or invoice_eway,
        "udyam_number": udyam_no,
        "invoice_line_count": len(inv_lines),
        "po_line_count": len(po_lines),
    }
    return _finalize_match(checks, line_matches, computed, inv_m, po_m, ch_m)


def _finalize_match(checks: list[dict[str, Any]], line_matches: list[dict[str, Any]],
                    computed: dict[str, Any], inv_m: InvoiceDoc | None,
                    po_m: PODoc | None, ch_m: ChallanDoc | None) -> dict[str, Any]:
    blockers = [
        {"code": c["id"], "category": c["category"], "label": c["label"], "detail": c["detail"]}
        for c in checks if c["status"] == "FAIL"
    ]
    warnings = [
        {"code": c["id"], "category": c["category"], "label": c["label"], "detail": c["detail"]}
        for c in checks if c["status"] == "WARN"
    ]
    passed = sum(1 for c in checks if c["status"] == "PASS")
    failed = len(blockers)
    verdict = "PASS" if failed == 0 and inv_m is not None else "FAIL"
    counts = {"total": len(checks), "passed": passed, "failed": failed, "warnings": len(warnings)}

    if verdict == "PASS":
        summary = (f"3-way match PASSED — {passed}/{len(checks)} checks green. "
                   f"Invoice {inv_m.invoice_number if inv_m else ''} is cleared for submission.")
    else:
        names = "; ".join(b["label"] for b in blockers[:4])
        more = f" (+{len(blockers) - 4} more)" if len(blockers) > 4 else ""
        summary = (f"3-way match FAILED — {failed} blocker(s) out of {len(checks)} checks: {names}{more}. "
                   "Do not submit to buyer AP until resolved.")

    missing_docs = []
    if po_m is None:
        missing_docs.append("PO")
    if ch_m is None:
        missing_docs.append("CHALLAN_GRN")
    if inv_m is None:
        missing_docs.append("TAX_INVOICE")

    return {
        "verdict": verdict,
        "summary": summary,
        "checks": checks,
        "line_matches": line_matches,
        "blockers": blockers,
        "warnings": warnings,
        "counts": counts,
        "computed": computed,
        "missing_docs": missing_docs,
        "engine_version": ENGINE_VERSION,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


# ──────────────────────────────────────────────────────────────────────
# MSMED Act §15 timeline + Income-tax Act §43B(h) risk
# ──────────────────────────────────────────────────────────────────────
def calculate_msme_timeline(
    acceptance_date: Any,
    credit_days: int | None = None,
    has_written_agreement: bool = True,
    as_of: Any = None,
    paid_date: Any = None,
    *,
    cap_days: int | None = None,
    default_days: int | None = None,
) -> dict[str, Any]:
    """
    Deterministic MSMED Act, 2006 §15 clock.

    Rules encoded:
      • Written agreement: payment on/before the agreed date, capped at 45 days (§15 proviso).
      • No written agreement: 15 days from acceptance (MSMED Act §15 + Notification SO 5632(E)).
      • §43B(h) Income-tax Act: buyer's deduction only in the year of actual payment if not paid
        within the §15 time limit — so overdue MSME dues create a tax risk for the buyer.

    All dates ISO (YYYY-MM-DD) in fields; `*_in` fields are DD-MM-YYYY for display.
    """
    acc = _parse_date(acceptance_date)
    if acc is None:
        raise ValueError("acceptance_date is required (ISO or DD-MM-YYYY)")
    asof = _parse_date(as_of) or date.today()
    cap = int(cap_days if cap_days is not None else settings.msme_statutory_cap_days)
    defaultd = int(default_days if default_days is not None else settings.msme_default_days_no_agreement)

    claimed = int(credit_days) if credit_days not in (None, "") else None
    if claimed is not None and claimed < 0:
        raise ValueError("credit_days cannot be negative")

    capped = False
    if not has_written_agreement or claimed is None:
        effective = defaultd
        basis = "NO_WRITTEN_AGREEMENT_DEFAULT_15"
        basis_note = "No written agreement evidencing a credit period — MSMED Act §15 fixes payment within 15 days."
    elif claimed > cap:
        effective = cap
        capped = True
        basis = "CAPPED_AT_45_DAYS"
        basis_note = (f"Written agreement specifies {claimed} days, but §15 caps the agreed credit period at "
                      f"{cap} days — the {cap}-day cap overrides the contract.")
    else:
        effective = claimed
        basis = "WRITTEN_AGREEMENT"
        basis_note = f"Written agreement fixes a {effective}-day credit period (within the {cap}-day statutory cap)."

    due = acc + timedelta(days=effective)
    statutory_limit = acc + timedelta(days=cap)
    paid = _parse_date(paid_date)

    days_since = (asof - acc).days
    days_remaining = (due - asof).days

    if paid is not None:
        if paid <= due:
            status = "PAID_ON_TIME"
            days_overdue = 0
            interest_eligible = False
            days_late_interest = 0
        else:
            status = "PAID_LATE"
            days_overdue = (paid - due).days
            days_late_interest = days_overdue
            interest_eligible = True
    else:
        days_late_interest = max(0, (asof - due).days) if asof > due else 0
        days_overdue = max(0, (asof - due).days)
        if days_remaining > 0:
            status = "BEFORE_DUE"
            interest_eligible = False
        elif days_remaining == 0:
            status = "DUE_TODAY"
            interest_eligible = False
        else:
            status = "OVERDUE"
            interest_eligible = True

    paid_on_time = status == "PAID_ON_TIME"
    overdue_now = status in ("OVERDUE", "DUE_TODAY") or status == "PAID_LATE"

    if paid_on_time:
        risk = "CLEARED"
        risk_note = ("Paid within the MSMED §15 limit — buyer's §43B(h) deduction is protected and no "
                     "statutory interest accrues.")
    elif status == "PAID_LATE":
        risk = "HIGH"
        risk_note = (f"Paid {days_overdue} day(s) after the §15 due date. Buyer's §43B(h) deduction is deferred to "
                     "the year of actual payment, and §16 compound interest is claimable on the delayed period.")
    elif status == "OVERDUE":
        risk = "HIGH"
        risk_note = (f"Overdue by {days_overdue} day(s) beyond {format_date_in(due)}. Buyer's §43B(h) deduction for "
                     "this supply is at risk unless paid this financial year; §16 interest @ 3× RBI bank rate "
                     "compounds monthly from the due date.")
    else:
        risk = "WATCH"
        risk_note = (f"Within the MSMED §15 window. Buyer must pay by {format_date_in(due)} to protect its "
                     "Income-tax Act §43B(h) deduction for this financial year.")

    def iso(d: date) -> str:
        return d.isoformat()

    post_delivery = acc + timedelta(days=1)
    mid_cycle = acc + timedelta(days=max(1, effective // 2))
    pre_due = due - timedelta(days=min(7, max(1, effective // 3)))
    if pre_due < acc:
        pre_due = acc
    milestones = {
        "POST_DELIVERY": iso(post_delivery),
        "MID_CYCLE": iso(mid_cycle),
        "PRE_DUE_DATE": iso(pre_due),
        "STATUTORY_THRESHOLD": iso(due),
    }
    milestones_in = {k: format_date_in(v) for k, v in milestones.items()}

    if paid is not None:
        recommended = None
        urgency = "DONE"
    elif status == "OVERDUE" or days_remaining <= 0:
        recommended = "STATUTORY_THRESHOLD"
        urgency = "CRITICAL" if days_overdue >= 15 else "HIGH"
    elif days_remaining <= 7:
        recommended = "PRE_DUE_DATE"
        urgency = "HIGH"
    elif days_since >= max(1, effective // 2):
        recommended = "MID_CYCLE"
        urgency = "MEDIUM"
    else:
        recommended = "POST_DELIVERY"
        urgency = "NORMAL"

    days_to_stat_limit = (statutory_limit - asof).days

    return {
        "acceptance_date": iso(acc),
        "acceptance_date_in": format_date_in(acc),
        "as_of": iso(asof),
        "as_of_in": format_date_in(asof),
        "credit_days_claimed": claimed,
        "has_written_agreement": bool(has_written_agreement),
        "effective_credit_days": effective,
        "statutory_cap_days": cap,
        "capped": capped,
        "basis": basis,
        "basis_note": basis_note,
        "due_date": iso(due),
        "due_date_in": format_date_in(due),
        "statutory_limit_date": iso(statutory_limit),
        "statutory_limit_date_in": format_date_in(statutory_limit),
        "days_to_statutory_limit": days_to_stat_limit,
        "days_since_acceptance": days_since,
        "days_remaining": days_remaining,
        "days_overdue": days_overdue,
        "days_late_interest": days_late_interest if paid is not None else days_overdue,
        "status": status,
        "is_overdue": status == "OVERDUE",
        "interest_eligible": interest_eligible,
        "paid_date": iso(paid) if paid else "",
        "paid_date_in": format_date_in(paid) if paid else "",
        "section_43bh": {"risk_level": risk, "risk": risk in ("HIGH",), "note": risk_note},
        "section_43bh_risk": risk,
        "milestones": milestones,
        "milestones_in": milestones_in,
        "recommended_milestone": recommended,
        "urgency": urgency,
        "msmed_section": "Section 15, MSMED Act 2006 (read with §43B(h), Income-tax Act 1961)",
        "computed_by": "deterministic-python",
    }


# ──────────────────────────────────────────────────────────────────────
# MSMED Act §16 statutory compound interest
# ──────────────────────────────────────────────────────────────────────
def calculate_statutory_interest(
    principal: Any,
    overdue_days: int,
    rbi_bank_rate: Any = None,
    *,
    as_of: Any = None,
) -> dict[str, Any]:
    """
    MSMED Act §16: interest at three times the bank rate notified by RBI,
    compounded monthly, from the day immediately after the §15 due date.

    Monthly compounding: full 30-day months compound at the monthly rate;
    residual days accrue pro-rata simple interest on the compounded balance.
    """
    p = q2(principal)
    if p < 0:
        raise ValueError("principal cannot be negative")
    if overdue_days is None or int(overdue_days) < 0:
        raise ValueError("overdue_days must be >= 0")
    days = int(overdue_days)
    bank_rate = to_dec(rbi_bank_rate if rbi_bank_rate is not None else settings.rbi_bank_rate)
    annual_rate = bank_rate * Decimal("3")
    monthly_rate = annual_rate / Decimal("1200")  # annual% / 12 / 100
    full_months = days // 30
    residual = days % 30

    if days == 0 or p == 0:
        interest = Decimal("0.00")
        factor = Decimal("1")
    else:
        factor = (Decimal("1") + monthly_rate) ** full_months
        factor = factor * (Decimal("1") + monthly_rate * Decimal(residual) / Decimal("30"))
        interest = (p * factor - p).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    total = (p + interest).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    monthly_pct = (monthly_rate * Decimal("100"))
    return {
        "principal": _f(p),
        "principal_in": format_inr(p),
        "overdue_days": days,
        "rbi_bank_rate_pct": _f(bank_rate, 2),
        "statutory_annual_rate_pct": _f(annual_rate, 2),
        "monthly_rate_pct": _f(monthly_pct, 4),
        "full_months": full_months,
        "residual_days": residual,
        "compounding_factor": _f(factor, 8),
        "interest": _f(interest),
        "interest_in": format_inr(interest),
        "total_payable": _f(total),
        "total_payable_in": format_inr(total),
        "as_of": normalize_date_str(as_of) if as_of else date.today().isoformat(),
        "formula": (f"{format_inr(p)} × (1 + {_f(monthly_pct, 4)}%)^{full_months} × "
                    f"(1 + {_f(monthly_pct, 4)}% × {residual}/30) − {format_inr(p)} = {format_inr(interest)}"),
        "legal_basis": ("Section 16, MSMED Act 2006 — interest at three times the bank rate notified by the "
                        "Reserve Bank of India, compounded monthly, from the appointed day."),
        "computed_by": "deterministic-python",
    }


# ──────────────────────────────────────────────────────────────────────
# Convenience wrappers used by ADK agents as FunctionTools
# ──────────────────────────────────────────────────────────────────────
def compute_case_timeline(
    acceptance_date: str,
    credit_days: int | None = None,
    has_written_agreement: bool = True,
    as_of: str | None = None,
    paid_date: str | None = None,
) -> dict[str, Any]:
    """ADK tool: deterministic MSME §15 / §43B(h) timeline."""
    return calculate_msme_timeline(acceptance_date, credit_days, has_written_agreement, as_of, paid_date)


def compute_interest(principal: float, overdue_days: int, rbi_bank_rate: float | None = None) -> dict[str, Any]:
    """ADK tool: deterministic MSMED §16 compound interest."""
    return calculate_statutory_interest(principal, overdue_days, rbi_bank_rate)


# ── Lazy re-exports (avoid circular imports at module load) ──────────
def parse_document_multimodal(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """LLM-backed multimodal structured extraction (google-genai SDK) — see agents/parsing.py."""
    from agents.parsing import parse_document_multimodal as _impl
    return _impl(*args, **kwargs)


def build_evidence_pack(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """TReDS / MSME ODR evidence dossier builder — see agents/evidence.py."""
    from agents.evidence import build_evidence_pack as _impl
    return _impl(*args, **kwargs)


def export_evidence_pack_pdf(case_data: dict[str, Any]) -> bytes:
    """
    1-click Evidence Pack PDF (reportlab, ₹0).

    Accepts either a serialized case detail (from `case_detail`) or an already-built evidence
    pack dict; always returns A4 PDF bytes with the integrity hash block.
    """
    from agents.evidence import PACK_VERSION, build_evidence_pack as _build, render_evidence_pack_pdf

    if isinstance(case_data, dict) and (
        str(case_data.get("pack_version", "")).startswith("evidence-pack")
        or "integrity" in case_data
        or case_data.get("pack_version") == PACK_VERSION
    ):
        pack = case_data
    else:
        pack = _build(case_data or {})
    return render_evidence_pack_pdf(pack)


def extract_document_text_local(file_path: str) -> str:
    """Local zero-cost OCR/text extraction (pypdf + RapidOCR) — see agents/local_ocr.py."""
    from agents.local_ocr import extract_document_text_local as _impl
    return _impl(file_path)


def _normalize_whatsapp_phone(phone: str | None) -> str:
    raw = re.sub(r"[^\d+]", "", str(phone or "")).strip()
    digits = raw.lstrip("+")
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    if len(digits) == 10:
        digits = "91" + digits
    return digits


def generate_whatsapp_deeplink(phone: str | None, message: str | None = "") -> str:
    """
    Build a WhatsApp click-to-chat deep link (`https://wa.me/91XXXXXXXXXX?text=...`).

    Zero-cost alternative to the WhatsApp Business API: the supplier taps the link and sends the
    AI-drafted message from their own WhatsApp. Indian 10-digit numbers get the +91 country code;
    `+`, spaces and dashes are stripped and the message is URL-encoded.
    """
    from urllib.parse import quote

    digits = _normalize_whatsapp_phone(phone)
    if not digits:
        raise ValueError("A valid phone number is required to build a WhatsApp link")
    text = (message or "").strip()
    base = f"https://wa.me/{digits}"
    return f"{base}?text={quote(text, safe='')}" if text else base
