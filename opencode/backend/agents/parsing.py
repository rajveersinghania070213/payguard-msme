"""
Multimodal document extraction — `google-genai` SDK with strict Pydantic schemas.

Primary path : Gemini `GEMINI_FAST_MODEL` (default gemini-3.5-flash-lite) structured output.
Fallback path: deterministic regex/label parser used when PAYGUARD_AI_MODE=offline or the
               API is unreachable (never used to do arithmetic — only to read labelled fields).
"""
from __future__ import annotations

import json
import logging
import mimetypes
import re
import time
from pathlib import Path
from typing import Any

from config import settings
from schemas import (
    ChallanDoc,
    EWayBillDoc,
    InvoiceDoc,
    PODoc,
    normalize_date_str,
    normalize_hsn,
)

log = logging.getLogger("payguard.parsing")

CANONICAL_TYPES = {"PO", "CHALLAN", "EWAY_BILL", "TAX_INVOICE"}
_TYPE_ALIASES = {
    "PO": "PO", "PURCHASE_ORDER": "PO", "PURCHASE ORDER": "PO",
    "CHALLAN": "CHALLAN", "CHALLAN_GRN": "CHALLAN", "DELIVERY_CHALLAN": "CHALLAN", "GRN": "CHALLAN",
    "EWAY_BILL": "EWAY_BILL", "EWAY": "EWAY_BILL", "E-WAY": "EWAY_BILL", "EWAYBILL": "EWAY_BILL",
    "TAX_INVOICE": "TAX_INVOICE", "INVOICE": "TAX_INVOICE", "TAXINVOICE": "TAX_INVOICE",
}
SCHEMA_BY_TYPE: dict[str, type] = {
    "PO": PODoc, "CHALLAN": ChallanDoc, "EWAY_BILL": EWayBillDoc, "TAX_INVOICE": InvoiceDoc,
}
FILENAME_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("PO", ("po_", "po-", "purchase", "_po", "po.")),
    ("CHALLAN", ("challan", "grn", "dc_", "delivery")),
    ("EWAY_BILL", ("eway", "ewb", "e-way")),
    ("TAX_INVOICE", ("invoice", "inv_", "tax_inv", "bill")),
]

EXTRACTION_PROMPT = """Extract every field from this Indian business document into the requested JSON schema.

Strict rules:
- Copy NUMBERS VERBATIM as printed on the document. Never calculate, total, tax, round or invent values.
- Dates → ISO format YYYY-MM-DD. Amounts → plain numbers without currency symbols or commas (e.g. 737500.00).
- HSN codes → digits only (e.g. "73269099"). GSTINs → uppercase 15 characters.
- Line items: one object per printed line row with description, hsn_code, quantity, uom, unit_rate, taxable_value, gst_rate (percent).
- Party details: put supplier/seller details in `supplier`, buyer/bill-to details in `buyer`. If the document only carries GSTINs, fill what is printed and leave the rest blank.
- For a DELIVERY CHALLAN: `grn_number` and `grn_date` are filled ONLY if a Goods Receipt Note / GRN number/date is actually printed on the document. Never fabricate a GRN.
- `signed` = true ONLY if the document shows the receiver's signature / a named receiving signatory who has signed. `stamp_present` = true ONLY if a company seal/stamp of the receiver is indicated as affixed.
- If a field is not present on the document, leave its default (empty string / 0 / false). Do not guess.
- Document type is: {doc_type}.
"""


# ──────────────────────────────────────────────────────────────────────
# Public API
# ──────────────────────────────────────────────────────────────────────
def canonical_doc_type(doc_type: str | None) -> str:
    if not doc_type:
        return "AUTO"
    key = str(doc_type).strip().upper().replace(" ", "_")
    return _TYPE_ALIASES.get(key, key if key in CANONICAL_TYPES else "AUTO")


def detect_document_type(text: str | None, file_name: str | None = None) -> str:
    """Best-effort canonical doc type from filename hints / text keywords ('OTHER' if unknown)."""
    return _detect_type_from_text(text or "", file_name) or "OTHER"


def _read_file_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md", ".json", ".csv", ".eml", ".html"):
        return path.read_text(encoding="utf-8", errors="ignore")
    # PDF / image / scanned docs → local zero-cost text layer + RapidOCR fallback
    from agents.local_ocr import extract_document_local

    extracted = extract_document_local(path)
    if extracted.get("warnings"):
        for w in extracted["warnings"]:
            log.warning("local text extraction (%s): %s", path.name, w)
    return extracted.get("text") or ""


def _detect_type_from_text(text: str, file_name: str | None = None) -> str:
    name = (file_name or "").lower()
    for doc_type, hints in FILENAME_HINTS:
        if any(h in name for h in hints):
            return doc_type
    head = text[:4000].lower()
    if "e-way bill" in head or "eway bill" in head or "ewb no" in head or "ewb number" in head:
        return "EWAY_BILL"
    if "tax invoice" in head or "invoice no" in head or "invoice number" in head:
        return "TAX_INVOICE"
    if "delivery challan" in head or "challan no" in head or "challan number" in head or "goods receipt" in head or "grn" in head:
        return "CHALLAN"
    if "purchase order" in head or "po no" in head or "po number" in head:
        return "PO"
    return ""


def parse_document_multimodal(
    doc_type: str | None,
    raw_text: str | None = None,
    file_path: str | Path | None = None,
    mime_type: str | None = None,
    file_name: str | None = None,
    *,
    offline: bool = False,
) -> dict[str, Any]:
    """
    Parse a PO / Delivery Challan-GRN / E-Way Bill / Tax Invoice into strict JSON.

    Returns: {"doc_type": canonical, "parsed": dict, "method": "gemini:<model>"|"heuristic",
              "confidence": float, "warnings": list[str]}
    """
    path = Path(file_path) if file_path else None
    name = file_name or (path.name if path else None)
    text = raw_text or ""
    if not text and path is not None:
        text = _read_file_text(path)

    canon = canonical_doc_type(doc_type)
    if canon == "AUTO":
        canon = _detect_type_from_text(text, name) or "AUTO"
    if canon not in CANONICAL_TYPES:
        raise ValueError(f"Unsupported document type: {doc_type!r}")

    warnings: list[str] = []
    model_cls = SCHEMA_BY_TYPE[canon]
    prov = settings.ai_provider
    provider_ready = False
    if not offline and prov != "offline":
        provider_ready = settings.ollama_reachable() if prov == "local" else bool(settings.gemini_key)
    if provider_ready:
        try:
            from agents import model_factory

            prompt = EXTRACTION_PROMPT.replace("{doc_type}", canon)
            binary: tuple[bytes, str] | None = None
            if text:
                prompt += f"\n\nDOCUMENT CONTENT (text/OCR layer):\n---\n{text}\n---"
            elif path is not None:
                data_bytes = path.read_bytes()
                mt = mime_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                if mt == "application/octet-stream" and path.suffix.lower() == ".pdf":
                    mt = "application/pdf"
                if prov == "gemini_free":
                    binary = (data_bytes, mt)
                else:
                    warnings.append("Local mode: no OCR text available for binary document")
            if text or binary is not None:
                material = {"canon": canon, "text": text} if text else {"canon": canon, "file": name, "bytes": len(binary[0])}
                res = model_factory.structured_completion(
                    "fast",
                    prompt,
                    model_cls,
                    system_instruction=(
                        "You are an expert Indian GST, MSME and logistics document analyst. "
                        "You only transcribe fields faithfully into the requested schema — you never compute or alter figures."
                    ),
                    cache_kind="doc_extract",
                    cache_material=material,
                    binary=binary,
                )
                if res.get("data") is not None:
                    data = dict(res["data"])
                    data["doc_type"] = _default_doc_type(canon)
                    model = model_cls.model_validate(data)
                    return {
                        "doc_type": canon,
                        "parsed": model.model_dump(mode="json"),
                        "method": res.get("method") or f"{prov}:{model_factory.model_name('fast')}",
                        "confidence": 0.95,
                        "warnings": warnings + (["cache hit"] if res.get("cached") else []),
                    }
                # model call returned no data — fall through to deterministic parser
                warnings.append(f"{res.get('method') or prov} extraction unavailable ({res.get('error') or 'no data'}); used deterministic label parser.")
            elif not text:
                warnings.append("No text/OCR layer available for local extraction; used deterministic parser.")
        except Exception as exc:
            if (settings.ai_mode or "").strip().lower() == "live":
                raise
            log.warning("Model extraction failed (%s); falling back to deterministic parser", exc)
            warnings.append(f"Model extraction unavailable ({type(exc).__name__}); used deterministic label parser.")

    # ── Deterministic fallback ────────────────────────────────────
    if not text.strip():
        raise ValueError(
            "No machine-readable text available and model extraction is not enabled. "
            "Scanned images/PDFs require local OCR (RapidOCR) or AI_MODE=gemini_free with GEMINI_API_KEY."
        )
    payload = _heuristic_parse(canon, text)
    model = SCHEMA_BY_TYPE[canon].model_validate(payload)
    return {
        "doc_type": canon,
        "parsed": model.model_dump(mode="json"),
        "method": "heuristic-label-parser",
        "confidence": 0.8,
        "warnings": warnings,
    }


def parse_text_as(doc_type: str, text: str) -> dict[str, Any]:
    """Convenience: parse given text with explicit type (no file)."""
    return parse_document_multimodal(doc_type, raw_text=text)


# ──────────────────────────────────────────────────────────────────────
# Gemini SDK extraction
# ──────────────────────────────────────────────────────────────────────
def _default_doc_type(canon: str) -> str:
    return {"PO": "PO", "CHALLAN": "CHALLAN", "EWAY_BILL": "EWAY_BILL", "TAX_INVOICE": "TAX_INVOICE"}[canon]


def _get_genai_client():
    from google import genai
    from google.genai import types

    api_key = settings.gemini_key
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")
    # Hard per-request HTTP timeout so extraction falls back to the label parser promptly.
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=settings.fast_call_timeout_ms),
    )


def _strip_json_fences(text: str) -> str:
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    return s.strip()


def _extract_with_gemini(
    canon: str,
    *,
    raw_text: str | None,
    file_path: Path | None,
    mime_type: str | None,
    file_name: str | None,
) -> dict[str, Any]:
    from google.genai import types

    client = _get_genai_client()
    schema_cls = SCHEMA_BY_TYPE[canon]
    prompt = EXTRACTION_PROMPT.replace("{doc_type}", canon)
    parts: list[Any] = [prompt]
    if raw_text:
        parts.append(f"DOCUMENT CONTENT (OCR/text layer):\n---\n{raw_text}\n---")
    elif file_path is not None:
        data = file_path.read_bytes()
        mt = mime_type or mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        if mt == "application/octet-stream" and file_path.suffix.lower() == ".pdf":
            mt = "application/pdf"
        parts.append(types.Part.from_bytes(data=data, mime_type=mt))
    else:
        raise ValueError("Either raw_text or file_path is required for extraction")

    config = types.GenerateContentConfig(
        system_instruction=(
            "You are an expert Indian GST, MSME and logistics document analyst. "
            "You only transcribe fields faithfully into the requested schema — you never compute or alter figures."
        ),
        response_mime_type="application/json",
        response_schema=schema_cls,
        temperature=0.0,
        max_output_tokens=8192,
    )
    resp = client.models.generate_content(
        model=settings.gemini_fast_model,
        contents=parts,
        config=config,
    )
    parsed = getattr(resp, "parsed", None)
    if parsed is None:
        text = getattr(resp, "text", None) or ""
        if not text.strip():
            raise ValueError("Gemini returned an empty response")
        parsed = json.loads(_strip_json_fences(text))
    if hasattr(parsed, "model_dump"):
        return parsed.model_dump(mode="json")
    if isinstance(parsed, dict):
        return parsed
    raise ValueError(f"Unexpected structured output type: {type(parsed)}")


# ──────────────────────────────────────────────────────────────────────
# Deterministic label parser (offline fallback)
# ──────────────────────────────────────────────────────────────────────
_KEY_ALIASES: dict[str, str] = {}


def _alias(target: str, *names: str) -> None:
    for n in names:
        _KEY_ALIASES[re.sub(r"[^a-z0-9]", "", n.lower())] = target


_alias("po_number", "po number", "po no", "po no.", "purchase order number", "purchase order no", "po ref", "po reference")
_alias("po_date", "po date", "purchase order date", "date of po")
_alias("invoice_number", "invoice number", "invoice no", "invoice no.", "tax invoice number", "tax invoice no", "bill number", "bill no")
_alias("invoice_date", "invoice date", "tax invoice date", "bill date", "date of invoice")
_alias("challan_number", "challan number", "challan no", "challan no.", "delivery challan number", "delivery challan no", "dc number", "dc no", "challan ref")
_alias("challan_date", "challan date", "delivery challan date", "dc date", "delivery date", "date of delivery")
_alias("eway_bill_number", "eway bill number", "eway bill no", "eway bill no.", "e-way bill number", "e-way bill no", "ewb number", "ewb no", "ewb no.")
_alias("generated_date", "generated date", "eway bill date", "e-way bill date", "generation date", "ewb date", "date of generation")
_alias("valid_until", "valid until", "validity", "valid upto", "valid up to", "eway bill valid until")
_alias("buyer_name", "buyer", "buyer name", "billed to", "bill to", "buyer legal name", "customer", "customer name", "consignee", "recipient")
_alias("buyer_gstin", "buyer gstin", "buyer gstin/uin", "billed to gstin", "customer gstin", "recipient gstin", "consignee gstin")
_alias("buyer_address", "buyer address", "billed to address", "consignee address", "ship to address")
_alias("supplier_name", "supplier", "supplier name", "seller", "seller name", "sold by", "vendor", "vendor name", "consignor", "consignor name", "from", "billed from")
_alias("supplier_gstin", "supplier gstin", "seller gstin", "vendor gstin", "consignor gstin", "supplier gstin/uin", "from gstin")
_alias("supplier_address", "supplier address", "seller address", "vendor address", "consignor address")
_alias("from_gstin", "from gstin", "consignor gstin", "source gstin")
_alias("to_gstin", "to gstin", "consignee gstin", "destination gstin")
_alias("ship_to", "ship to", "ship-to", "delivery destination", "delivery address", "place of delivery", "destination")
_alias("place_of_supply", "place of supply", "pos", "place of supply (state)")
_alias("udyam_number", "udyam number", "udyam no", "udyam registration number", "udyam reg no", "udyam registration no", "udyam regn no", "supplier udyam number")
_alias("udyam_registered_on", "udyam registered on", "udyam registration date", "udyam reg date", "date of udyam registration", "udyam registered date")
_alias("grn_number", "grn number", "grn no", "grn no.", "goods receipt note number", "goods receipt note no", "grn", "grn ref")
_alias("grn_date", "grn date", "grn issued date", "goods receipt date", "date of grn")
_alias("received_by", "received by", "grn received by", "receiving officer", "received at")
_alias("receiver_signature", "receiver signature", "receivers signature", "receiver sign", "signature of receiver", "signed by", "receiver's signature")
_alias("receiver_stamp", "receiver stamp", "receivers stamp", "plant stamp", "company stamp", "receiver's stamp", "seal")
_alias("taxable_value", "taxable value", "taxable amount", "total taxable value", "sub total", "subtotal", "taxable")
_alias("cgst", "cgst", "cgst amount", "central gst")
_alias("sgst", "sgst", "sgst amount", "state gst")
_alias("igst", "igst", "igst amount", "integrated gst")
_alias("total_value", "total", "grand total", "total invoice value", "total invoice amount", "invoice total", "total amount", "total value")
_alias("total_quantity", "total quantity", "total qty", "quantity total")
_alias("credit_days", "credit days", "credit period days", "credit period")
_alias("payment_terms", "payment terms", "terms of payment")
_alias("delivery_destination", "delivery destination", "ship to", "delivery address")
_alias("remarks", "remarks", "remark", "notes", "note", "reason")
_alias("declaration", "declaration", "seller declaration")
_alias("bank_details", "bank details", "bank account", "remittance details")
_alias("transporter_name", "transporter name", "transporter", "transported by", "carrier")
_alias("vehicle_number", "vehicle number", "vehicle no", "truck number", "lorry number", "vehicle")
_alias("distance_km", "distance km", "distance (km)", "approx distance km", "distance")
_alias("receiver_signature", "receiver signature / stamp")
_alias("receiver_stamp", "receiver signature / stamp present")


def _compact_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _kv_pairs(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or "|" in line:
            continue
        # strip bullet chars
        line = re.sub(r"^[\-\*\u2022•]+\s*", "", line)
        m = re.match(r"^([A-Za-z][A-Za-z0-9 /()'.@#_%+-]{1,60}?)\s*[:=]\s*(.+)$", line)
        if not m:
            continue
        key = _compact_key(m.group(1))
        val = m.group(2).strip()
        target = _KEY_ALIASES.get(key)
        if target is None:
            # fuzzy starts for tax labels like "CGST @ 9%" / "IGST @ 18%"
            for prefix in ("cgst", "sgst", "igst", "cgstamount", "sgstamount", "igstamount"):
                if key.startswith(prefix) and prefix[:4] in ("cgst", "sgst", "igst"):
                    target = prefix[:4]
                    break
        if target is None:
            continue
        if target not in out or (not out[target] and val):
            out[target] = val
    return out


def _num(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value)
    m = re.search(r"[-+]?\d[\d,]*(?:\.\d+)?", s.replace("₹", "").replace("INR", "").replace("Rs.", ""))
    if not m:
        return 0.0
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return 0.0


def _parse_qty_uom(cell: str) -> tuple[float, str]:
    cell = cell.strip()
    m = re.match(r"^\s*([\d,]+(?:\.\d+)?)\s*([A-Za-z.]*)\s*$", cell)
    if m:
        qty = float(m.group(1).replace(",", ""))
        uom = (m.group(2) or "NOS").replace(".", "").upper() or "NOS"
        return qty, uom
    return _num(cell), "NOS"


def _gst_rate(cell: str) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)\s*%?", cell)
    return float(m.group(1)) if m else 18.0


def _parse_line_items(text: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if "|" not in line:
            continue
        cols = [c.strip() for c in line.strip("|").split("|")]
        if len(cols) < 5:
            continue
        low = " ".join(cols).lower()
        if ("hsn" in low and ("description" in low or "item" in low or "particulars" in low)) or \
                all(set(c) <= set("-: ") for c in cols if c):
            continue  # header / separator
        # Optional leading serial number column
        if len(cols) >= 7 and re.fullmatch(r"\d{1,2}\.?", cols[0]) and not re.fullmatch(r"\d{4}|\d{6}|\d{8}", cols[0]):
            cols = cols[1:]
        if len(cols) == 7 and not re.search(r"\d", cols[3]):
            hsn, desc, qty_cell, uom_cell, rate_cell, taxable_cell, gst_cell = cols
            qty = _num(qty_cell)
            uom = uom_cell.strip(". ").upper() or "NOS"
        elif len(cols) >= 6:
            hsn, desc, qty_cell, rate_cell, taxable_cell, gst_cell = cols[:6]
            qty, uom = _parse_qty_uom(qty_cell)
        else:
            continue
        hsn_digits = normalize_hsn(hsn)
        if not hsn_digits and not desc:
            continue
        if not re.search(r"\d", qty_cell + rate_cell + taxable_cell):
            continue
        items.append({
            "hsn_code": hsn_digits,
            "description": desc,
            "quantity": qty,
            "uom": uom,
            "unit_rate": _num(rate_cell),
            "taxable_value": _num(taxable_cell),
            "gst_rate": _gst_rate(gst_cell),
        })
    return items


def _normalise_pos(value: str | None) -> str:
    if not value:
        return ""
    s = str(value)
    m = re.search(r"\b(\d{2})\b", s)
    if m:
        return m.group(1)
    from agents.tools import STATES

    low = s.lower()
    for code, (name, _iso) in STATES.items():
        if name.lower() in low or low in name.lower():
            return code
    return s.strip()


_NEGATIVE_WORDS = ("not ", "no ", "absent", "missing", "unsigned", "pending", "awaiting", "nil", "none", "without", "—", "-")


def _yes_no_evidence(value: str | None) -> bool:
    if not value:
        return False
    v = value.strip().lower()
    if not v or v in {"no", "none", "nil", "na", "n/a", "-", "—"}:
        return False
    if any(v.startswith(w) or f" {w.strip()} " in f" {v} " for w in ("not ", "no ", "absent", "missing", "unsigned", "pending", "awaiting", "nil", "none", "without")):
        return False
    if any(w in v for w in ("not signed", "unsigned", "absent", "missing", "not present", "not affixed", "pending", "no stamp", "no signature", "awaiting", "nil")):
        return False
    return True


def _heuristic_parse(canon: str, text: str) -> dict[str, Any]:
    kv = _kv_pairs(text)
    items = _parse_line_items(text)
    lower = text.lower()

    supplier: dict[str, Any] = {
        "name": kv.get("supplier_name", ""),
        "gstin": kv.get("supplier_gstin", ""),
        "address": kv.get("supplier_address", ""),
    }
    buyer: dict[str, Any] = {
        "name": kv.get("buyer_name", ""),
        "gstin": kv.get("buyer_gstin", ""),
        "address": kv.get("buyer_address", ""),
    }
    if kv.get("udyam_number"):
        supplier["udyam_number"] = kv["udyam_number"]
        supplier["udyam_registered_on"] = normalize_date_str(kv.get("udyam_registered_on", ""))

    base: dict[str, Any] = {
        "line_items": items,
        "taxable_value": _num(kv.get("taxable_value")),
        "cgst": _num(kv.get("cgst")),
        "sgst": _num(kv.get("sgst")),
        "igst": _num(kv.get("igst")),
        "total_value": _num(kv.get("total_value")),
        "credit_days": int(_num(kv.get("credit_days"))),
    }

    if canon == "PO":
        return {
            "doc_type": "PO",
            "po_number": kv.get("po_number", ""),
            "po_date": normalize_date_str(kv.get("po_date", "")),
            "buyer": buyer, "supplier": supplier, "line_items": items,
            "taxable_value": base["taxable_value"], "cgst": base["cgst"], "sgst": base["sgst"],
            "igst": base["igst"], "total_value": base["total_value"],
            "credit_days": base["credit_days"],
            "payment_terms": kv.get("payment_terms", ""),
            "delivery_destination": kv.get("delivery_destination") or kv.get("ship_to", ""),
            "has_written_agreement": "no written agreement" not in lower,
        }

    if canon == "CHALLAN":
        signed = _yes_no_evidence(kv.get("receiver_signature"))
        stamp = _yes_no_evidence(kv.get("receiver_stamp"))
        return {
            "doc_type": "CHALLAN",
            "challan_number": kv.get("challan_number", ""),
            "challan_date": normalize_date_str(kv.get("challan_date", "")),
            "po_number": kv.get("po_number", ""),
            "supplier": supplier, "buyer": buyer,
            "ship_to": kv.get("ship_to", ""),
            "line_items": items,
            "total_quantity": _num(kv.get("total_quantity")) or sum(i["quantity"] for i in items),
            "grn_number": kv.get("grn_number", ""),
            "grn_date": normalize_date_str(kv.get("grn_date", "")),
            "received_by": kv.get("received_by", ""),
            "signed": signed,
            "stamp_present": stamp,
            "remarks": kv.get("remarks", ""),
            "eway_bill_number": kv.get("eway_bill_number", ""),
        }

    if canon == "EWAY_BILL":
        return {
            "doc_type": "EWAY_BILL",
            "eway_bill_number": kv.get("eway_bill_number", ""),
            "generated_date": normalize_date_str(kv.get("generated_date", "")),
            "valid_until": normalize_date_str(kv.get("valid_until", "")),
            "po_number": kv.get("po_number", ""),
            "invoice_number": kv.get("invoice_number", ""),
            "challan_number": kv.get("challan_number", ""),
            "from_gstin": kv.get("from_gstin") or kv.get("supplier_gstin", ""),
            "to_gstin": kv.get("to_gstin") or kv.get("buyer_gstin", ""),
            "taxable_value": base["taxable_value"],
            "total_value": base["total_value"],
            "transporter_name": kv.get("transporter_name", ""),
            "vehicle_number": kv.get("vehicle_number", ""),
            "distance_km": int(_num(kv.get("distance_km"))),
        }

    # TAX_INVOICE
    return {
        "doc_type": "TAX_INVOICE",
        "invoice_number": kv.get("invoice_number", ""),
        "invoice_date": normalize_date_str(kv.get("invoice_date", "")),
        "po_number": kv.get("po_number", ""),
        "challan_number": kv.get("challan_number", ""),
        "supplier": supplier, "buyer": buyer,
        "place_of_supply": _normalise_pos(kv.get("place_of_supply", "")),
        "line_items": items,
        "taxable_value": base["taxable_value"],
        "cgst": base["cgst"], "sgst": base["sgst"], "igst": base["igst"],
        "total_value": base["total_value"],
        "eway_bill_number": kv.get("eway_bill_number", ""),
        "credit_days": base["credit_days"],
        "declaration": kv.get("declaration", ""),
        "bank_details": kv.get("bank_details", ""),
        "reverse_charge": "reverse charge: yes" in lower or "reverse charge applicable" in lower,
    }
