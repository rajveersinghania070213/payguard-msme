"""Free Tally Prime integration: local XML over HTTP (localhost:9000) + CSV folder import.

Tally Prime (Educational / Silver / Gold on the local LAN) exposes an HTTP XML gateway on port 9000.
When `TALLY_ENABLED=true` we POST a Sales voucher XML envelope to `TALLY_XML_URL`; if the gateway
is unreachable we fall back to the mock ledger so demos/tests keep working offline. CSV files
dropped in `PAYGUARD_ACCOUNTING_CSV_DIR` can also be imported (sales register export / manual sheet).
"""
from __future__ import annotations

import codecs
import csv
import io
import logging
import re
from datetime import date
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import httpx

from config import settings

log = logging.getLogger("payguard.tally")

PROVIDER_ALIASES = {
    "tally": "tally_prime", "tallyprime": "tally_prime", "tally_prime": "tally_prime", "tally prime": "tally_prime",
    "zoho": "zoho_books", "zohobooks": "zoho_books", "zoho_books": "zoho_books", "zoho books": "zoho_books",
}


def normalize_provider(value: str | None, default: str = "tally_prime") -> str:
    raw = (value or "").strip().lower()
    if not raw:
        return default
    return PROVIDER_ALIASES.get(raw, PROVIDER_ALIASES.get(raw.replace("-", "_"), default))


# ──────────────────────────────────────────────────────────────────────
# Tally Prime XML
# ──────────────────────────────────────────────────────────────────────
def build_sales_voucher_xml(
    *,
    invoice_number: str,
    buyer_name: str,
    amount: float,
    company_name: str = "",
    invoice_date: date | None = None,
    voucher_no: str | None = None,
) -> str:
    """Build a Tally Prime `<ENVELOPE>` importing one Sales voucher (Import Data → Vouchers)."""
    d = invoice_date or date.today()
    tally_date = d.strftime("%Y%m%d")
    company = company_name or settings.tally_company_name or ""
    amount_str = f"{float(amount or 0):.2f}"
    party = buyer_name or "Sundry Debtor"
    ref = voucher_no or invoice_number or "INV"
    xml = f"""<ENVELOPE>
  <HEADER>
    <TALLYREQUEST>Import Data</TALLYREQUEST>
  </HEADER>
  <BODY>
    <IMPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>Vouchers</REPORTNAME>
        <STATICVARIABLES>
          <SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>
        </STATICVARIABLES>
      </REQUESTDESC>
      <REQUESTDATA>
        <TALLYMESSAGE xmlns:UDF="TallyUDF">
          <VOUCHER VCHTYPE="Sales" ACTION="Create" OBJVIEW="Invoice Voucher View">
            <DATE>{tally_date}</DATE>
            <NARRATION>PayGuard MSME verified sales invoice {escape(invoice_number)}</NARRATION>
            <VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
            <VOUCHERNUMBER>{escape(ref)}</VOUCHERNUMBER>
            <REFERENCE>{escape(invoice_number)}</REFERENCE>
            <PARTYLEDGERNAME>{escape(party)}</PARTYLEDGERNAME>
            <ISINVOICE>Yes</ISINVOICE>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>{escape(party)}</LEDGERNAME>
              <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
              <AMOUNT>-{amount_str}</AMOUNT>
            </ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>Sales Accounts</LEDGERNAME>
              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
              <AMOUNT>{amount_str}</AMOUNT>
            </ALLLEDGERENTRIES.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>"""
    return xml


def post_tally_xml(xml: str, *, url: str | None = None, timeout: float | None = None) -> dict[str, Any]:
    """POST the XML envelope to the local Tally gateway. Never raises — returns ok/error."""
    target = (url or settings.tally_xml_url or "http://localhost:9000").strip()
    try:
        r = httpx.post(
            target,
            content=xml.encode("utf-8"),
            headers={"Content-Type": "text/xml; charset=utf-8"},
            timeout=float(timeout or settings.tally_timeout_s or 3.0),
        )
        text = r.text or ""
        line_error = re.search(r"<LINEERROR>(.*?)</LINEERROR>", text, flags=re.IGNORECASE | re.DOTALL)
        ok = 200 <= r.status_code < 300 and not (line_error and line_error.group(1).strip())
        return {
            "ok": ok,
            "status_code": r.status_code,
            "url": target,
            "response_excerpt": text[:400],
            "error": None if ok else ((line_error.group(1).strip() if line_error else f"HTTP {r.status_code}")[:300]),
        }
    except Exception as exc:
        return {"ok": False, "status_code": None, "url": target, "response_excerpt": "", "error": f"{type(exc).__name__}: {str(exc)[:200]}"}


# ──────────────────────────────────────────────────────────────────────
# CSV folder import
# ──────────────────────────────────────────────────────────────────────
_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "invoice_number": ("invoice_number", "invoice_no", "invoiceno", "invoice", "bill_no", "bill_number", "inv_no", "voucher_ref", "reference"),
    "buyer_name": ("buyer_name", "party_name", "party", "buyer", "customer", "customer_name", "ledger", "party_ledger"),
    "amount": ("amount", "invoice_value", "invoice_amount", "total_value", "value", "total", "taxable_value"),
    "case_no": ("case_no", "caseno", "payguard_case"),
    "provider": ("provider", "accounting_provider", "software", "ledger_type"),
    "invoice_date": ("invoice_date", "date", "bill_date", "voucher_date"),
    "status": ("status", "accounting_status", "voucher_status"),
}


def _norm_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (h or "").strip().lower()).strip("_")


def _map_header(header: str) -> str | None:
    norm = _norm_header(header)
    for canonical, aliases in _HEADER_ALIASES.items():
        if norm in aliases:
            return canonical
    return None


def _read_csv_text(path: Path) -> str:
    """Decode Tally/Excel exports (UTF-8, UTF-16 LE/BE with or without BOM, cp1252)."""
    raw = path.read_bytes()
    if raw.startswith(codecs.BOM_UTF16_LE) or raw.startswith(codecs.BOM_UTF16_BE):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig", errors="replace")
    sample = raw[:400]
    if sample and sample.count(b"\x00") >= max(4, len(sample) // 4):
        # UTF-16 without BOM (NUL bytes between ASCII chars)
        encoding = "utf-16-le" if sample[1:2] == b"\x00" else "utf-16-be"
        return raw.decode(encoding, errors="replace")
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_accounting_csv(path: str | Path) -> list[dict[str, Any]]:
    """Parse one CSV (comma/semicolon/tab/pipe) into canonical rows. Tolerant of extra columns."""
    p = Path(path)
    rows: list[dict[str, Any]] = []
    text = _read_csv_text(p)
    if not text.strip():
        return rows
    header_line = text.splitlines()[0]
    delimiter = ","
    best = 0
    for cand in (",", ";", "\t", "|"):
        count = header_line.count(cand)
        if count > best:
            best, delimiter = count, cand
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return rows
    mapping = {key: mapped for key in reader.fieldnames if (mapped := _map_header(key))}
    if not any(v == "invoice_number" for v in mapping.values()):
        return rows
    for raw in reader:
        row: dict[str, Any] = {"source_file": p.name}
        for original, canonical in mapping.items():
            val = (raw.get(original) or "").strip()
            if canonical == "amount":
                try:
                    row[canonical] = round(float(re.sub(r"[^0-9.\-]", "", val) or 0), 2)
                except ValueError:
                    row[canonical] = 0.0
            elif canonical == "provider":
                row[canonical] = normalize_provider(val, default="")
            else:
                row[canonical] = val
        if not row.get("invoice_number"):
            continue
        row.setdefault("buyer_name", "")
        row.setdefault("amount", 0.0)
        row.setdefault("case_no", "")
        row.setdefault("provider", "")
        row.setdefault("invoice_date", "")
        row.setdefault("status", "")
        rows.append(row)
    return rows


def list_csv_files(directory: str | Path | None = None) -> list[Path]:
    """Top-level *.csv / *.CSV files in the accounting inbox, ignoring Office lock/temp files."""
    from workspaces import active_accounting_csv_dir

    base = Path(directory) if directory else active_accounting_csv_dir()
    if not base.exists():
        return []
    try:
        return sorted(
            p for p in base.iterdir()
            if p.is_file() and p.suffix.lower() == ".csv" and not p.name.startswith(("~$", "."))
        )
    except OSError:
        return []


def scan_accounting_csv_dir(directory: str | Path | None = None) -> list[dict[str, Any]]:
    """Read every CSV in the accounting inbox folder (non-recursive, sorted by name)."""
    from workspaces import active_accounting_csv_dir

    base = Path(directory) if directory else active_accounting_csv_dir()
    base.mkdir(parents=True, exist_ok=True)
    out: list[dict[str, Any]] = []
    for f in list_csv_files(base):
        try:
            for row in parse_accounting_csv(f):
                row["source_path"] = str(f)
                out.append(row)
        except Exception as exc:
            log.warning("CSV parse failed for %s: %s", f, exc)
    return out


__all__ = [
    "normalize_provider", "build_sales_voucher_xml", "post_tally_xml",
    "parse_accounting_csv", "list_csv_files", "scan_accounting_csv_dir",
]
