"""Pydantic v2 schemas: structured document extraction models + API request bodies."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ──────────────────────────────────────────────────────────────────────
# Normalisation helpers
# ──────────────────────────────────────────────────────────────────────
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def normalize_date_str(value: Any) -> str:
    """Return an ISO date string (YYYY-MM-DD) or '' — accepts common Indian formats."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    s = str(value).strip()
    if not s:
        return ""
    # Already ISO (possibly with time)
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return _safe_iso(y, mo, d)
    # DD-MM-YYYY / DD/MM/YYYY / DD.MM.YYYY
    m = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        if 1 <= d <= 31 and 1 <= mo <= 12:
            return _safe_iso(y, mo, d)
    # DD-MMM-YYYY / DD MMM YYYY
    m = re.match(r"^(\d{1,2})[\s\-/]*([A-Za-z]{3,9})[\s\-/,]*(\d{2,4})", s)
    if m:
        d = int(m.group(1))
        mo = _MONTHS.get(m.group(2)[:3].lower())
        y = int(m.group(3))
        if y < 100:
            y += 2000
        if mo:
            return _safe_iso(y, mo, d)
    # MMM DD, YYYY
    m = re.match(r"^([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})", s)
    if m:
        mo = _MONTHS.get(m.group(1)[:3].lower())
        if mo:
            return _safe_iso(int(m.group(3)), mo, int(m.group(2)))
    return ""


def _safe_iso(y: int, mo: int, d: int) -> str:
    from datetime import date

    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return ""


def normalize_hsn(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    digits = re.sub(r"\D", "", str(value))
    return digits


def _clean_gstin(value: Any) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", "", str(value)).upper()


def _clean_str(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"[ \t]+", " ", str(value)).strip()


# ──────────────────────────────────────────────────────────────────────
# Document models (LLM structured-output schemas + canonical storage form)
# ──────────────────────────────────────────────────────────────────────
class LineItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    description: str = ""
    hsn_code: str = ""
    quantity: float = 0.0
    uom: str = "NOS"
    unit_rate: float = 0.0
    taxable_value: float = 0.0
    gst_rate: float = 18.0

    @field_validator("hsn_code", mode="before")
    @classmethod
    def _v_hsn(cls, v: Any) -> str:
        return normalize_hsn(v)

    @field_validator("description", "uom", mode="before")
    @classmethod
    def _v_str(cls, v: Any) -> str:
        return _clean_str(v) or ("NOS" if v is None else "")

    @field_validator("quantity", "unit_rate", "taxable_value", "gst_rate", mode="before")
    @classmethod
    def _v_num(cls, v: Any, info) -> float:
        if v is None or v == "":
            return 18.0 if info.field_name == "gst_rate" else 0.0
        try:
            return float(str(v).replace(",", "").replace("₹", "").strip())
        except (ValueError, TypeError):
            return 18.0 if info.field_name == "gst_rate" else 0.0


class PartyInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = ""
    gstin: str = ""
    state_code: str = ""
    address: str = ""
    udyam_number: str = ""
    udyam_registered_on: str = ""
    email: str = ""
    phone: str = ""

    @field_validator("name", "address", "email", "phone", mode="before")
    @classmethod
    def _v_str(cls, v: Any) -> str:
        return _clean_str(v)

    @field_validator("gstin", mode="before")
    @classmethod
    def _v_gstin(cls, v: Any) -> str:
        return _clean_gstin(v)

    @field_validator("udyam_number", mode="before")
    @classmethod
    def _v_udyam(cls, v: Any) -> str:
        return _clean_str(v).upper().replace(" ", "")

    @field_validator("udyam_registered_on", mode="before")
    @classmethod
    def _v_udyam_date(cls, v: Any) -> str:
        return normalize_date_str(v)

    @field_validator("state_code", mode="before")
    @classmethod
    def _v_state(cls, v: Any) -> str:
        if v is None:
            return ""
        s = re.sub(r"\s+", "", str(v))
        if s.isdigit():
            return s.zfill(2)
        return s

    @model_validator(mode="after")
    def _derive_state(self) -> "PartyInfo":
        if not self.state_code and re.match(r"^\d{2}", self.gstin):
            self.state_code = self.gstin[:2]
        return self


def _num(v: Any) -> float:
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").replace("₹", "").strip())
    except (ValueError, TypeError):
        return 0.0


class _BaseDoc(BaseModel):
    model_config = ConfigDict(extra="ignore")

    @field_validator("*", mode="before")
    @classmethod
    def _strip_strings(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


class PODoc(_BaseDoc):
    doc_type: str = "PO"
    po_number: str = ""
    po_date: str = ""
    buyer: PartyInfo = Field(default_factory=PartyInfo)
    supplier: PartyInfo = Field(default_factory=PartyInfo)
    line_items: list[LineItem] = Field(default_factory=list)
    taxable_value: float = 0.0
    cgst: float = 0.0
    sgst: float = 0.0
    igst: float = 0.0
    total_value: float = 0.0
    credit_days: int = 0
    payment_terms: str = ""
    delivery_destination: str = ""
    has_written_agreement: bool = True

    @field_validator("po_date", mode="before")
    @classmethod
    def _v_date(cls, v: Any) -> str:
        return normalize_date_str(v)

    @field_validator("taxable_value", "cgst", "sgst", "igst", "total_value", mode="before")
    @classmethod
    def _v_money(cls, v: Any) -> float:
        return _num(v)

    @field_validator("credit_days", mode="before")
    @classmethod
    def _v_int(cls, v: Any) -> int:
        try:
            return max(0, int(float(v)))
        except (ValueError, TypeError):
            return 0


class ChallanDoc(_BaseDoc):
    doc_type: str = "CHALLAN"
    challan_number: str = ""
    challan_date: str = ""
    po_number: str = ""
    supplier: PartyInfo = Field(default_factory=PartyInfo)
    buyer: PartyInfo = Field(default_factory=PartyInfo)
    ship_to: str = ""
    line_items: list[LineItem] = Field(default_factory=list)
    total_quantity: float = 0.0
    grn_number: str = ""
    grn_date: str = ""
    received_by: str = ""
    signed: bool = False
    stamp_present: bool = False
    remarks: str = ""
    eway_bill_number: str = ""

    @field_validator("challan_date", "grn_date", mode="before")
    @classmethod
    def _v_date(cls, v: Any) -> str:
        return normalize_date_str(v)

    @field_validator("total_quantity", mode="before")
    @classmethod
    def _v_qty(cls, v: Any) -> float:
        return _num(v)

    @field_validator("signed", "stamp_present", mode="before")
    @classmethod
    def _v_bool(cls, v: Any) -> bool:
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.strip().lower() in {"true", "yes", "y", "1", "signed", "present"}
        return bool(v)


class EWayBillDoc(_BaseDoc):
    doc_type: str = "EWAY_BILL"
    eway_bill_number: str = ""
    generated_date: str = ""
    valid_until: str = ""
    po_number: str = ""
    invoice_number: str = ""
    challan_number: str = ""
    from_gstin: str = ""
    to_gstin: str = ""
    taxable_value: float = 0.0
    total_value: float = 0.0
    transporter_name: str = ""
    vehicle_number: str = ""
    distance_km: int = 0

    @field_validator("generated_date", "valid_until", mode="before")
    @classmethod
    def _v_date(cls, v: Any) -> str:
        return normalize_date_str(v)

    @field_validator("from_gstin", "to_gstin", mode="before")
    @classmethod
    def _v_gstin(cls, v: Any) -> str:
        return _clean_gstin(v)

    @field_validator("taxable_value", "total_value", mode="before")
    @classmethod
    def _v_money(cls, v: Any) -> float:
        return _num(v)

    @field_validator("distance_km", mode="before")
    @classmethod
    def _v_int(cls, v: Any) -> int:
        try:
            return int(float(v))
        except (ValueError, TypeError):
            return 0


class InvoiceDoc(_BaseDoc):
    doc_type: str = "TAX_INVOICE"
    invoice_number: str = ""
    invoice_date: str = ""
    po_number: str = ""
    challan_number: str = ""
    supplier: PartyInfo = Field(default_factory=PartyInfo)
    buyer: PartyInfo = Field(default_factory=PartyInfo)
    place_of_supply: str = ""
    line_items: list[LineItem] = Field(default_factory=list)
    taxable_value: float = 0.0
    cgst: float = 0.0
    sgst: float = 0.0
    igst: float = 0.0
    total_value: float = 0.0
    eway_bill_number: str = ""
    credit_days: int = 0
    declaration: str = ""
    bank_details: str = ""
    reverse_charge: bool = False

    @field_validator("invoice_date", mode="before")
    @classmethod
    def _v_date(cls, v: Any) -> str:
        return normalize_date_str(v)

    @field_validator("taxable_value", "cgst", "sgst", "igst", "total_value", mode="before")
    @classmethod
    def _v_money(cls, v: Any) -> float:
        return _num(v)

    @field_validator("credit_days", mode="before")
    @classmethod
    def _v_int(cls, v: Any) -> int:
        try:
            return max(0, int(float(v)))
        except (ValueError, TypeError):
            return 0

    @model_validator(mode="after")
    def _derive_pos(self) -> "InvoiceDoc":
        if not self.place_of_supply and self.buyer.state_code:
            self.place_of_supply = self.buyer.state_code
        return self


DOC_TYPE_TO_SCHEMA: dict[str, type[_BaseDoc]] = {
    "PO": PODoc,
    "CHALLAN": ChallanDoc,
    "CHALLAN_GRN": ChallanDoc,
    "EWAY_BILL": EWayBillDoc,
    "TAX_INVOICE": InvoiceDoc,
    "INVOICE": InvoiceDoc,
}


class ParsedDocs(BaseModel):
    """All structured documents attached to an invoice case."""

    model_config = ConfigDict(extra="ignore")

    po: PODoc | None = None
    challan: ChallanDoc | None = None
    eway_bill: EWayBillDoc | None = None
    invoice: InvoiceDoc | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


# ──────────────────────────────────────────────────────────────────────
# API request bodies
# ──────────────────────────────────────────────────────────────────────
class AnalyzeReplyRequest(BaseModel):
    message: str | None = None
    channel: str = "EMAIL"
    sender: str | None = None
    subject: str | None = None
    received_at: str | None = None
    draft_clarification: bool = True


class DraftFollowupRequest(BaseModel):
    milestone: str | None = None
    channel: str | None = None
    note: str | None = None


class ApproveRequest(BaseModel):
    subject: str | None = None
    body: str | None = None
    approved_by: str = "Supplier (Founder)"


class RejectRequest(BaseModel):
    reason: str | None = None


class OrchestrateRequest(BaseModel):
    case_id: int
    event: str = "Upload documents and run the firewall"
    payload: dict[str, Any] = Field(default_factory=dict)


class TimelineSimulateRequest(BaseModel):
    acceptance_date: str
    credit_days: int | None = 30
    has_written_agreement: bool = True
    as_of: str | None = None
    paid_date: str | None = None
    principal: float | None = None


class SeedRequest(BaseModel):
    reset: bool = False
    ingest: bool = True
    live: bool | None = None
    fixture_ids: list[str] | None = None


class IngestRequest(BaseModel):
    live: bool | None = None
    note: str | None = None


class AccountingSyncRequest(BaseModel):
    provider: str = "tally_prime"


class CreateCaseRequest(BaseModel):
    supplier: dict[str, Any]
    buyer: dict[str, Any]
    case_no: str | None = None
    invoice_number: str | None = None
    po_number: str | None = None
    credit_days: int | None = None
    has_written_agreement: bool = True


# ── Zero-cost edition: free channels & automation ───────────────────────
class WhatsappLinkRequest(BaseModel):
    """Build a wa.me click-to-chat link from an arbitrary number/message or an existing draft."""

    phone: str = ""
    message: str = ""
    draft_id: str | None = None


class FollowupScanRequest(BaseModel):
    """Daily MSMED cadence scan (Day 7/25/38/43 after acceptance)."""

    today: str | None = None
    milestone: str | None = None
    days: int | None = None
    live: bool | None = None
    notify_telegram: bool = True
    force: bool = False


class ImapPollRequest(BaseModel):
    """Manual trigger for the IMAP inbox triage poll."""

    limit: int | None = None
    unread_only: bool = True
    mark_seen: bool = True
    live: bool | None = None
    messages: list[dict[str, Any]] | None = None


class ImportCsvRequest(BaseModel):
    """Trigger a CSV inbox import (defaults to PAYGUARD_ACCOUNTING_CSV_DIR)."""

    directory: str | None = None


class TelegramWebhookAck(BaseModel):
    ok: bool = True
    result: dict[str, Any] | None = None
