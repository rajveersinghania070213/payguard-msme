"""Slice 1 — deterministic engines & golden fixtures (offline, zero LLM)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from agents.parsing import parse_document_multimodal
from agents.tools import (
    calculate_msme_timeline,
    calculate_statutory_interest,
    format_date_in,
    format_inr,
    format_inr_short,
    run_three_way_match,
    validate_gstin,
    validate_udyam,
)
from fixtures.loader import load_all_fixtures, load_fixture

TODAY = date(2026, 12, 22)
CANON = {"PO": "PO", "CHALLAN_GRN": "CHALLAN", "EWAY_BILL": "EWAY_BILL", "TAX_INVOICE": "TAX_INVOICE"}
FIXTURE_BY_ID = {f["fixture_id"]: f for f in load_all_fixtures(TODAY)}


def parse_fixture_docs(offline_ai) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for fixture in FIXTURE_BY_ID.values():
        parsed: dict[str, dict] = {}
        for doc in fixture["documents"]:
            canon = CANON[doc["doc_type"]]
            res = parse_document_multimodal(canon, raw_text=doc["text"], file_name=doc["file_name"])
            assert res["method"] == "heuristic-label-parser"
            parsed[canon] = res["parsed"]
        out[fixture["fixture_id"]] = {"fixture": fixture, "parsed": parsed}
    return out


# ──────────────────────────────────────────────────────────────────────
# Formatting & identity validation
# ──────────────────────────────────────────────────────────────────────
def test_indian_currency_formatting():
    assert format_inr(737500) == "₹7,37,500.00"
    assert format_inr(12345678.5) == "₹1,23,45,678.50"
    assert format_inr(999) == "₹999.00"
    assert format_inr(-1500) == "-₹1,500.00"
    assert format_inr_short(737500) == "₹7.38 Lakh"
    assert format_inr_short(12500000) == "₹1.25 Crore"
    assert format_inr_short(99120) == "₹99,120"
    assert format_date_in("2026-12-22") == "22-12-2026"


def test_gstin_validation_checksum():
    ok = validate_gstin("27AAGCS4821K1Z4")
    assert ok["valid"] and ok["state_code"] == "27" and ok["state_name"] == "Maharashtra"
    assert ok["iso_state"] == "MH"
    # Flip check digit → invalid
    bad = validate_gstin("27AAGCS4821K1Z5")
    assert not bad["valid"] and "check digit" in bad["reason"]
    assert not validate_gstin("")["valid"]
    assert not validate_gstin("99AAGCS4821K1Z4")["valid"]  # unknown state code
    assert not validate_gstin("SHORT")["valid"]
    # Known reference GSTIN with valid checksum
    assert validate_gstin("27AAPFU0939F1ZV")["valid"]


def test_udyam_validation_and_predating_rule():
    v = validate_udyam("UDYAM-MH-19-0012345", "2021-06-14", "2026-12-06", state_code="27")
    assert v["valid"] and v["iso_state"] == "MH"
    # Registration after invoice date → invalid
    late = validate_udyam("UDYAM-MH-19-0012345", "2026-12-20", "2026-12-06", state_code="27")
    assert not late["valid"] and "post-dates" in late["reason"]
    # State mismatch
    wrong_state = validate_udyam("UDYAM-MH-19-0012345", "2021-06-14", "2026-12-06", state_code="33")
    assert not wrong_state["valid"] and "state" in wrong_state["reason"]
    assert not validate_udyam("", "2021-06-14", "2026-12-06")["valid"]
    assert not validate_udyam("UDYAM-XX-19-0012345", "2021-06-14", "2026-12-06")["valid"]


# ──────────────────────────────────────────────────────────────────────
# Heuristic document parser (offline golden fixtures)
# ──────────────────────────────────────────────────────────────────────
def test_heuristic_parser_reads_all_fixture_documents(offline_ai):
    parsed = parse_fixture_docs(offline_ai)
    clean = parsed["clean_flow"]["parsed"]
    assert clean["PO"]["po_number"] == "PO/BHI/2026/0451"
    assert clean["PO"]["total_value"] == 737500.0
    assert clean["PO"]["supplier"]["gstin"] == "27AAGCS4821K1Z4"
    assert clean["TAX_INVOICE"]["invoice_number"] == "SG/INV/2026-27/0187"
    assert clean["TAX_INVOICE"]["igst"] == 112500.0
    assert clean["TAX_INVOICE"]["place_of_supply"] == "24"
    assert clean["TAX_INVOICE"]["supplier"]["udyam_number"] == "UDYAM-MH-19-0012345"
    assert clean["TAX_INVOICE"]["supplier"]["udyam_registered_on"] == "2021-06-14"
    assert clean["TAX_INVOICE"]["line_items"][0]["hsn_code"] == "73269099"
    assert clean["TAX_INVOICE"]["line_items"][0]["quantity"] == 500.0
    assert clean["CHALLAN"]["grn_number"] == "GRN/2026/88412"
    assert clean["CHALLAN"]["grn_date"] == "2026-12-07"
    assert clean["CHALLAN"]["signed"] is True and clean["CHALLAN"]["stamp_present"] is True
    assert clean["CHALLAN"]["eway_bill_number"] == "391827465012"
    assert clean["EWAY_BILL"]["eway_bill_number"] == "391827465012"
    assert clean["EWAY_BILL"]["from_gstin"] == "27AAGCS4821K1Z4"

    dispute = parsed["missing_grn_dispute"]["parsed"]
    assert dispute["CHALLAN"]["grn_number"] == ""
    assert dispute["CHALLAN"]["signed"] is False and dispute["CHALLAN"]["stamp_present"] is False
    assert dispute["TAX_INVOICE"]["igst"] == 16560.0
    assert dispute["PO"]["buyer"]["gstin"] == "24AAACN9045P1Z1"


# ──────────────────────────────────────────────────────────────────────
# Three-way match — golden fixtures
# ──────────────────────────────────────────────────────────────────────
def _match(fixture: dict, parsed: dict) -> dict:
    return run_three_way_match(
        parsed["PO"], parsed["CHALLAN"], parsed["TAX_INVOICE"], parsed.get("EWAY_BILL"),
        supplier=fixture["supplier"], buyer=fixture["buyer"],
    )


def test_fixture_clean_flow_passes(offline_ai):
    data = parse_fixture_docs(offline_ai)["clean_flow"]
    report = _match(data["fixture"], data["parsed"])
    assert report["verdict"] == "PASS", [b["code"] for b in report["blockers"]]
    assert report["blockers"] == []
    assert report["counts"]["failed"] == 0
    assert report["counts"]["warnings"] == 0
    comp = report["computed"]
    assert comp["tax_structure"] == "INTER_STATE"
    assert comp["expected_igst"] == 112500.0 and comp["expected_cgst"] == 0.0
    assert comp["expected_total"] == 737500.0
    assert comp["exposure_amount"] == 0.0
    assert comp["grn_number"] == "GRN/2026/88412"
    assert len(report["line_matches"]) == 1 and report["line_matches"][0]["status"] == "MATCH"
    assert report["line_matches"][0]["po_qty"] == 500.0
    assert report["line_matches"][0]["challan_qty"] == 500.0
    assert report["line_matches"][0]["invoice_qty"] == 500.0


def test_fixture_mismatch_blocks_exact_defects(offline_ai):
    data = parse_fixture_docs(offline_ai)["mismatch_case"]
    report = _match(data["fixture"], data["parsed"])
    assert report["verdict"] == "FAIL"
    codes = [b["code"] for b in report["blockers"]]
    assert codes == ["LINE_1_HSN", "LINE_1_QTY", "LINE_1_RATE", "TAX_MATH", "INVOICE_WITHIN_PO_VALUE"]
    comp = report["computed"]
    assert comp["tax_structure"] == "INTRA_STATE"
    assert comp["expected_cgst"] == 8280.0 and comp["expected_sgst"] == 8280.0
    assert comp["declared_cgst"] == 7560.0 and comp["declared_sgst"] == 7560.0
    assert comp["po_value"] == 99120.0 and comp["invoice_total"] == 107120.0
    assert comp["exposure_amount"] == 107120.0
    row = report["line_matches"][0]
    assert row["status"] == "MISMATCH"
    assert row["challan_qty"] == 950.0 and row["invoice_qty"] == 1000.0
    assert "HSN mismatch" in row["issues"] and "Rate mismatch" in row["issues"]
    qty_check = next(c for c in report["checks"] if c["id"] == "LINE_1_QTY")
    assert "950" in qty_check["detail"] and "1,000" in qty_check["detail"]
    rate_check = next(c for c in report["checks"] if c["id"] == "LINE_1_RATE")
    assert "₹84.00" in rate_check["expected"] and "₹92.00" in rate_check["actual"]
    tax_check = next(c for c in report["checks"] if c["id"] == "TAX_MATH")
    assert "₹8,280.00" in tax_check["expected"] and "₹7,560.00" in tax_check["actual"]


def test_fixture_missing_grn_and_unsigned_challan_block(offline_ai):
    data = parse_fixture_docs(offline_ai)["missing_grn_dispute"]
    report = _match(data["fixture"], data["parsed"])
    assert report["verdict"] == "FAIL"
    assert [b["code"] for b in report["blockers"]] == ["GRN_PRESENT", "GRN_SIGNED_STAMPED"]
    comp = report["computed"]
    assert comp["tax_structure"] == "INTER_STATE"
    assert comp["expected_igst"] == 16560.0 and comp["invoice_total"] == 108560.0
    assert comp["eway_number"] == "441028793115"
    # Everything except acceptance checks is clean
    passed = next(c for c in report["checks"] if c["id"] == "TAX_MATH")
    assert passed["status"] == "PASS"


# ──────────────────────────────────────────────────────────────────────
# Deterministic mutation tests (prove zero-LLM math)
# ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "mutate, expected_code",
    [
        (lambda inv: inv.update(taxable_value=630000.0), "INVOICE_TAXABLE_SUM"),
        (lambda inv: inv.update(total_value=740000.0), "INVOICE_TOTAL_MATH"),
        (lambda inv: inv["line_items"][0].update(taxable_value=630000.0), "LINE_1_TAXABLE"),
        (lambda inv: inv["line_items"][0].update(gst_rate=12.0), "LINE_1_GST_RATE"),
        (lambda inv: inv.update(igst=0.0), "TAX_STRUCTURE"),
        (lambda inv: inv.update(cgst=56250.0, sgst=56250.0, igst=0.0), "TAX_STRUCTURE"),
        (lambda inv: inv["supplier"].update(gstin="27AAGCS4821K1Z5"), "SUPPLIER_GSTIN_VALID"),
        (lambda inv: inv.update(place_of_supply="27"), "TAX_STRUCTURE"),
    ],
)
def test_mutations_are_caught_deterministically(offline_ai, mutate, expected_code):
    data = parse_fixture_docs(offline_ai)["clean_flow"]
    inv = data["parsed"]["TAX_INVOICE"]
    mutate(inv)
    report = _match(data["fixture"], data["parsed"])
    assert report["verdict"] == "FAIL"
    assert expected_code in [b["code"] for b in report["blockers"]]


def test_missing_eway_bill_above_threshold_fails_and_po_ref_mismatch(offline_ai):
    data = parse_fixture_docs(offline_ai)["clean_flow"]
    parsed = data["parsed"]
    parsed["EWAY_BILL"] = None
    parsed["TAX_INVOICE"]["eway_bill_number"] = ""
    parsed["CHALLAN"]["eway_bill_number"] = ""
    parsed["TAX_INVOICE"]["po_number"] = "PO/BHI/2026/9999"
    report = _match(data["fixture"], parsed)
    codes = [b["code"] for b in report["blockers"]]
    assert "EWAY_BILL_PRESENT" in codes and "PO_REFERENCE_MATCH" in codes


def test_unmatched_invoice_line_is_blocked(offline_ai):
    data = parse_fixture_docs(offline_ai)["clean_flow"]
    inv = data["parsed"]["TAX_INVOICE"]
    inv["line_items"].append({
        "hsn_code": "73181500", "description": "Extra Fastener Kit", "quantity": 10, "uom": "NOS",
        "unit_rate": 100.0, "taxable_value": 1000.0, "gst_rate": 18.0,
    })
    report = _match(data["fixture"], data["parsed"])
    codes = [b["code"] for b in report["blockers"]]
    assert "UNMATCHED_INVOICE_LINES" in codes
    unmatched = [r for r in report["line_matches"] if r["status"] == "UNMATCHED_INVOICE"]
    assert len(unmatched) == 1 and unmatched[0]["description"] == "Extra Fastener Kit"


# ──────────────────────────────────────────────────────────────────────
# MSMED Act §15 timeline + §43B(h)
# ──────────────────────────────────────────────────────────────────────
def test_timeline_written_agreement_30_days_mid_cycle():
    tl = calculate_msme_timeline("2026-12-06", 30, True, as_of="2026-12-22")
    assert tl["effective_credit_days"] == 30 and tl["basis"] == "WRITTEN_AGREEMENT" and not tl["capped"]
    assert tl["due_date"] == "2027-01-05" and tl["due_date_in"] == "05-01-2027"
    assert tl["days_since_acceptance"] == 16
    assert tl["days_remaining"] == 14
    assert tl["status"] == "BEFORE_DUE"
    assert tl["section_43bh_risk"] == "WATCH"
    assert tl["recommended_milestone"] == "MID_CYCLE"
    assert tl["milestones"]["PRE_DUE_DATE"] == "2026-12-29"


def test_timeline_caps_written_agreement_at_45_days():
    tl = calculate_msme_timeline("2026-11-20", 60, True, as_of="2026-12-22")
    assert tl["effective_credit_days"] == 45 and tl["capped"] is True
    assert tl["basis"] == "CAPPED_AT_45_DAYS"
    assert tl["due_date"] == "2027-01-04"
    assert tl["statutory_limit_date"] == "2027-01-04"


def test_timeline_no_written_agreement_defaults_to_15_days():
    tl = calculate_msme_timeline("2026-12-10", 45, has_written_agreement=False, as_of="2026-12-22")
    assert tl["effective_credit_days"] == 15 and tl["basis"] == "NO_WRITTEN_AGREEMENT_DEFAULT_15"
    assert tl["due_date"] == "2026-12-25"
    assert tl["status"] == "BEFORE_DUE"
    # No credit period supplied at all → also 15 days
    tl2 = calculate_msme_timeline("2026-12-10", None, True, as_of="2026-12-22")
    assert tl2["effective_credit_days"] == 15


def test_timeline_overdue_and_due_today_and_43bh_high():
    due_today = calculate_msme_timeline("2026-12-07", 15, True, as_of="2026-12-22")
    assert due_today["status"] == "DUE_TODAY" and due_today["days_remaining"] == 0
    assert due_today["section_43bh_risk"] == "WATCH"
    late = calculate_msme_timeline("2026-12-01", 15, True, as_of="2026-12-22")
    assert late["status"] == "OVERDUE" and late["days_overdue"] == 6
    assert late["interest_eligible"] is True
    assert late["section_43bh_risk"] == "HIGH" and late["section_43bh"]["risk"] is True
    assert late["recommended_milestone"] == "STATUTORY_THRESHOLD"


def test_timeline_paid_on_time_and_paid_late():
    on_time = calculate_msme_timeline("2026-11-01", 30, True, as_of="2026-12-22", paid_date="2026-11-28")
    assert on_time["status"] == "PAID_ON_TIME" and on_time["section_43bh_risk"] == "CLEARED"
    assert on_time["interest_eligible"] is False and on_time["recommended_milestone"] is None
    late = calculate_msme_timeline("2026-11-01", 30, True, as_of="2026-12-22", paid_date="2026-12-10")
    assert late["status"] == "PAID_LATE" and late["days_overdue"] == 9
    assert late["interest_eligible"] is True and late["section_43bh_risk"] == "HIGH"


def test_timeline_rejects_bad_input():
    with pytest.raises(ValueError):
        calculate_msme_timeline(None or "")
    with pytest.raises(ValueError):
        calculate_msme_timeline("2026-12-01", -5)


# ──────────────────────────────────────────────────────────────────────
# MSMED Act §16 statutory interest
# ──────────────────────────────────────────────────────────────────────
def test_statutory_interest_exact_monthly_compounding():
    r = calculate_statutory_interest(100000, 45, 5.50)
    assert r["rbi_bank_rate_pct"] == 5.5
    assert r["statutory_annual_rate_pct"] == 16.5
    assert r["full_months"] == 1 and r["residual_days"] == 15
    assert r["interest"] == 2071.95  # 1 month compound @1.375% + 15 days pro-rata
    assert r["total_payable"] == 102071.95
    # Independent Decimal recomputation
    mr = Decimal("16.5") / Decimal("1200")
    expected = (Decimal("100000") * (1 + mr) * (1 + mr * Decimal("15") / Decimal("30")) - 100000).quantize(Decimal("0.01"))
    assert Decimal(str(r["interest"])) == expected


def test_statutory_interest_compounds_monthly_over_simple():
    r = calculate_statutory_interest(250000, 90, 5.5)
    assert r["full_months"] == 3 and r["residual_days"] == 0
    mr = Decimal("0.165") / 12
    expected = (Decimal("250000") * ((1 + mr) ** 3 - 1)).quantize(Decimal("0.01"))
    assert Decimal(str(r["interest"])) == expected
    simple = Decimal("250000") * Decimal("0.165") * Decimal("90") / Decimal("365")
    assert Decimal(str(r["interest"])) > simple


def test_statutory_interest_zero_days_and_validation():
    r = calculate_statutory_interest(50000, 0)
    assert r["interest"] == 0.0 and r["total_payable"] == 50000.0
    with pytest.raises(ValueError):
        calculate_statutory_interest(50000, -1)
    with pytest.raises(ValueError):
        calculate_statutory_interest(-1, 10)


def test_fixture_dates_render_relative_to_today():
    clean = FIXTURE_BY_ID["clean_flow"]
    assert clean["rendered_dates"]["invoice_date"] == (TODAY - timedelta(days=16)).isoformat()
    assert clean["rendered_dates"]["grn_date"] == (TODAY - timedelta(days=15)).isoformat()
    assert "27-11-2026" in clean["documents"][0]["text"]
    assert "07-12-2026" in clean["documents"][1]["text"]
    tl = calculate_msme_timeline(clean["rendered_dates"]["acceptance_date"], 30, True, as_of=TODAY)
    assert tl["due_date"] == (TODAY + timedelta(days=14)).isoformat()
    assert tl["recommended_milestone"] == "MID_CYCLE"
