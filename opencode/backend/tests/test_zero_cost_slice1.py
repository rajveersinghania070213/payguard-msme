"""Slice 1 tests — zero-cost foundations: local OCR, deterministic wrappers, WhatsApp deep links,
Evidence Pack PDF, dual-mode model factory and SQLite SHA-256 prompt cache."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from pydantic import BaseModel

from agents import ai_cache, model_factory
from agents.local_ocr import extract_document_local, extract_document_text_local, ocr_available
from agents.tools import (
    calculate_msme_timeline,
    calculate_statutory_interest,
    export_evidence_pack_pdf,
    generate_whatsapp_deeplink,
)
from config import settings


# ──────────────────────────────────────────────────────────────────────
# Configuration / dual mode
# ──────────────────────────────────────────────────────────────────────
def test_ai_mode_aliases_and_provider_resolution(monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "offline")
    assert settings.ai_provider == "offline" and settings.live_ai_enabled is False

    monkeypatch.setattr(settings, "ai_mode", "local")
    monkeypatch.setattr(type(settings), "ollama_reachable", lambda self, **kw: True)
    assert settings.ai_provider == "local" and settings.live_ai_enabled is True

    monkeypatch.setattr(settings, "ai_mode", "gemini_free")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    assert settings.ai_provider == "gemini_free" and settings.live_ai_enabled is True

    monkeypatch.setattr(settings, "ai_mode", "live")  # legacy alias
    assert settings.ai_provider == "gemini_free"

    monkeypatch.setattr(settings, "ai_mode", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert settings.ai_provider == "local"
    monkeypatch.setenv("GEMINI_API_KEY", "free-key")
    assert settings.ai_provider == "gemini_free"

    monkeypatch.setattr(settings, "ai_mode", "offline")


def test_model_factory_local_uses_ollama_chat_prefix(monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "local")
    monkeypatch.setattr(settings, "ollama_api_base", "http://localhost:11434")
    import os

    fast = model_factory.get_model("fast")
    reasoning = model_factory.get_model("reasoning")
    assert fast.model == f"ollama_chat/{settings.ollama_fast_model}"
    assert reasoning.model == f"ollama_chat/{settings.ollama_reasoning_model}"
    assert not str(fast.model).startswith("ollama/")
    assert os.environ["OLLAMA_API_BASE"] == "http://localhost:11434"
    assert model_factory.model_label("fast", live=True) == f"ollama:{settings.ollama_fast_model}"
    monkeypatch.setattr(settings, "ai_mode", "offline")


def test_model_factory_gemini_free_returns_bounded_gemini(monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "gemini_free")
    monkeypatch.setattr(settings, "gemini_api_key", "free-key")
    fast = model_factory.get_model("fast")
    reasoning = model_factory.get_model("reasoning")
    assert str(fast.model).endswith(settings.gemini_fast_model)
    assert str(reasoning.model).endswith(settings.gemini_reasoning_model)
    info = model_factory.ai_info()
    assert info["provider"] == "gemini_free"
    assert info["fast_model"] == settings.gemini_fast_model
    assert info["reasoning_model"] == settings.gemini_reasoning_model
    assert info["gemini_key_configured"] is True
    assert info["rate_limit"]["retries"] >= 1
    assert info["local_model_route"].startswith("litellm ollama_chat/")
    assert any("RapidOCR" in x for x in info["free_stack"])
    monkeypatch.setattr(settings, "ai_mode", "offline")


class _DemoFacts(BaseModel):
    grn_number: str = ""
    sap_booking_id: str = ""


def test_structured_completion_caches_sha256_response(monkeypatch, temp_data_dir):
    monkeypatch.setattr(settings, "ai_mode", "local")
    monkeypatch.setattr(settings, "ai_cache_enabled", True)
    monkeypatch.setattr(type(settings), "ollama_reachable", lambda self, **kw: True)
    calls = {"n": 0}

    def fake_local(tier, prompt, schema_cls, system_instruction, timeout_s):
        calls["n"] += 1
        return {"grn_number": "GRN/2026/001", "sap_booking_id": "5100123456"}, 1

    monkeypatch.setattr(model_factory, "_local_generate", fake_local)
    prompt = "unique-prompt-for-cache-test-" + str(id(object()))
    first = model_factory.structured_completion("fast", prompt, _DemoFacts, cache_kind="unit_test")
    second = model_factory.structured_completion("fast", prompt, _DemoFacts, cache_kind="unit_test")
    assert first["data"] == {"grn_number": "GRN/2026/001", "sap_booking_id": "5100123456"}
    assert first["cached"] is False and first["method"] == f"ollama:{settings.ollama_fast_model}"
    assert second["cached"] is True and second["data"] == first["data"]
    assert calls["n"] == 1
    st = ai_cache.stats()
    assert st["entries"] >= 1 and st["hits"] >= 1
    removed = ai_cache.clear("unit_test")
    assert removed >= 1
    monkeypatch.setattr(settings, "ai_mode", "offline")


def test_structured_completion_offline_and_failure_fall_back(monkeypatch, temp_data_dir):
    monkeypatch.setattr(settings, "ai_mode", "offline")
    res = model_factory.structured_completion("fast", "x", _DemoFacts)
    assert res["data"] is None and res["error"] == "AI_MODE=offline"

    monkeypatch.setattr(settings, "ai_mode", "local")
    monkeypatch.setattr(settings, "ai_cache_enabled", False)
    monkeypatch.setattr(type(settings), "ollama_reachable", lambda self, **kw: False)
    res2 = model_factory.structured_completion("fast", "x", _DemoFacts)
    assert res2["data"] is None and "not reachable" in (res2["error"] or "")
    monkeypatch.setattr(settings, "ai_mode", "offline")


def test_gemini_transient_backoff(monkeypatch):
    import sys
    import types

    class Boom(Exception):
        pass

    slept: list[float] = []
    monkeypatch.setattr(model_factory.time, "sleep", lambda sec: slept.append(sec))
    monkeypatch.setattr(settings, "gemini_api_key", "free-key")
    monkeypatch.setattr(settings, "ai_rate_limit_retries", 3)
    monkeypatch.setattr(settings, "ai_rate_limit_base_delay", 1.0)

    calls = {"n": 0}

    class _FakeResp:
        parsed = {"grn_number": "GRN-9", "sap_booking_id": ""}

    class _FakeModels:
        def generate_content(self, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise Boom("429 RESOURCE_EXHAUSTED: rate limited")
            if calls["n"] == 2:
                raise Boom("503 UNAVAILABLE: high demand")
            return _FakeResp()

    class _FakeClient:
        def __init__(self, **kwargs):
            self.models = _FakeModels()

    import google.genai as genai_mod

    monkeypatch.setattr(genai_mod, "Client", _FakeClient)
    data, attempts = model_factory._gemini_generate("fast", "prompt", _DemoFacts, "", None)
    assert data == {"grn_number": "GRN-9", "sap_booking_id": ""}
    assert attempts == 3 and calls["n"] == 3
    assert slept == [1.0, 2.0]  # exponential backoff

    # Non-transient errors are not retried
    slept.clear()
    calls["n"] = 0

    class _BadModels:
        def generate_content(self, **kwargs):
            calls["n"] += 1
            raise Boom("400 INVALID_ARGUMENT")

    class _BadClient:
        def __init__(self, **kwargs):
            self.models = _BadModels()

    monkeypatch.setattr(genai_mod, "Client", _BadClient)
    with pytest.raises(Boom):
        model_factory._gemini_generate("fast", "prompt", _DemoFacts, "", None)
    assert calls["n"] == 1 and slept == []
    assert model_factory._is_transient(Boom("429 RESOURCE_EXHAUSTED")) is True
    assert model_factory._is_transient(Boom("400 INVALID_ARGUMENT")) is False


# ──────────────────────────────────────────────────────────────────────
# Local OCR / extraction
# ──────────────────────────────────────────────────────────────────────
def test_extract_document_text_local_txt_and_metadata(tmp_path: Path):
    p = tmp_path / "invoice.txt"
    p.write_text("TAX INVOICE\nInvoice No: SG/INV/1\nTotal: 100.00", encoding="utf-8")
    assert "TAX INVOICE" in extract_document_text_local(str(p))
    meta = extract_document_local(p)
    assert meta["engine"] == "text" and meta["text"].startswith("TAX INVOICE")


def test_extract_document_text_local_pdf_text_layer(tmp_path: Path):
    from reportlab.pdfgen import canvas

    pdf_path = tmp_path / "po.pdf"
    c = canvas.Canvas(str(pdf_path))
    c.drawString(72, 760, "PURCHASE ORDER PO/2026/0042")
    c.drawString(72, 735, "Supplier GSTIN 27AAGCS4821K1Z4 Total 737500.00")
    c.save()
    text = extract_document_text_local(str(pdf_path))
    assert "PURCHASE ORDER" in text and "737500" in text
    meta = extract_document_local(pdf_path)
    assert meta["engine"] in ("pypdf", "pypdf+rapidocr")


@pytest.mark.skipif(not ocr_available(), reason="rapidocr-onnxruntime not installed")
def test_extract_document_text_local_ocr_image_and_scanned_pdf(tmp_path: Path):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1100, 260), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 40)
    except Exception:
        font = ImageFont.load_default()
    draw.text((30, 40), "TAX INVOICE No SG/INV/2026-27/0187", fill="black", font=font)
    draw.text((30, 130), "GSTIN 27AAGCS4821K1Z4 Total 737500.00", fill="black", font=font)

    png = tmp_path / "scan.png"
    img.save(png)
    meta = extract_document_local(png)
    assert meta["engine"] == "rapidocr"
    upper = meta["text"].upper().replace(" ", "")
    assert "737500" in upper and "GSTIN" in upper
    assert meta["confidence"] > 0.5

    # Image-only (scanned) PDF → pypdf text layer empty → pypdfium2 raster + RapidOCR fallback
    from pypdf import PdfReader

    pdf = tmp_path / "scanned_invoice.pdf"
    img.convert("RGB").save(pdf, "PDF", resolution=150.0)
    assert not (PdfReader(str(pdf)).pages[0].extract_text() or "").strip()
    scanned = extract_document_local(pdf)
    assert scanned["engine"] == "rapidocr"
    assert "737500" in scanned["text"].replace(" ", "")


# ──────────────────────────────────────────────────────────────────────
# Deterministic engines (guardrail: zero LLM math)
# ──────────────────────────────────────────────────────────────────────
def test_msme_timeline_and_statutory_interest_deterministic():
    acc = (date.today() - timedelta(days=50)).isoformat()
    tl = calculate_msme_timeline(acc, credit_days=30, has_written_agreement=True)
    assert tl["due_date"] == (date.fromisoformat(acc) + timedelta(days=30)).isoformat()
    assert tl["days_overdue"] == 20
    assert tl["is_overdue"] is True and tl["interest_eligible"] is True
    assert tl["computed_by"] == "deterministic-python"

    interest = calculate_statutory_interest(100000, 45, 5.5)
    # annual 16.5% -> monthly 1.375%; 1 full month + 15 residual days
    assert interest["statutory_annual_rate_pct"] == 16.5
    assert interest["monthly_rate_pct"] == 1.375
    assert interest["interest"] == 2071.95
    assert interest["total_payable"] == 102071.95
    assert "1.375%" in interest["formula"]


def test_whatsapp_deeplink_normalization_and_encoding():
    link = generate_whatsapp_deeplink("98765 43210", "Hello & namaste!")
    assert link == "https://wa.me/919876543210?text=Hello%20%26%20namaste%21"
    assert generate_whatsapp_deeplink("+91-98765-43210", "Hi") == "https://wa.me/919876543210?text=Hi"
    assert generate_whatsapp_deeplink("09876543210", "") == "https://wa.me/919876543210"
    assert generate_whatsapp_deeplink("919876543210", "ok") == "https://wa.me/919876543210?text=ok"
    with pytest.raises(ValueError):
        generate_whatsapp_deeplink("", "hi")


def test_export_evidence_pack_pdf_from_case_data():
    from pypdf import PdfReader
    import io

    case_data = {
        "id": 1,
        "case_no": "PG-2026-001",
        "status": "AP_BOOKED",
        "match_verdict": "PASS",
        "invoice_number": "SG/INV/2026-27/0187",
        "timeline": {
            "acceptance_date": "2026-12-01", "acceptance_date_in": "01-12-2026",
            "due_date": "2026-12-31", "due_date_in": "31-12-2026",
            "days_since_acceptance": 10, "days_remaining": 20, "status": "WITHIN_WINDOW",
            "computed_by": "deterministic-python",
        },
        "interest": None,
        "match_report": {"verdict": "PASS", "summary": "All checks cleared", "counts": {"total": 1, "passed": 1}},
        "documents": [{"id": 1, "doc_type": "TAX_INVOICE", "file_name": "invoice.txt", "sha256": "abc"}],
        "threads": [{"channel": "EMAIL", "direction": "INBOUND", "sender": "ap@buyer.example", "body": "GRN posted"}],
        "invoice": {"number": "SG/INV/2026-27/0187", "total_value_in": "Rs. 7,37,500.00"},
        "identifiers": {"invoice_number": "SG/INV/2026-27/0187"},
        "supplier": {"name": "Shree Ganesh Polyfab Pvt Ltd", "gstin": "27AAGCS4821K1Z4"},
        "buyer": {"name": "Bharat Retail Ltd", "gstin": "27AABCB1234C1Z9"},
        "disputes": [], "drafts": [],
    }
    pdf_bytes = export_evidence_pack_pdf(case_data)
    assert pdf_bytes[:4] == b"%PDF"
    reader = PdfReader(io.BytesIO(pdf_bytes))
    text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
    assert "PG-2026-001" in text and "Evidence" in text

    # Already-built pack is rendered directly too
    from agents.evidence import build_evidence_pack

    pack = build_evidence_pack(case_data)
    pdf2 = export_evidence_pack_pdf(pack)
    assert pdf2[:4] == b"%PDF" and len(pdf2) > 1000
    assert json.dumps(pack["integrity"])  # integrity hash present
