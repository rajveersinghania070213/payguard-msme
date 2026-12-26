"""Local, zero-cost document text extraction (pypdf + RapidOCR ONNX).

Used by the document parser and upload flow so scanned PDFs / invoice photos can be read
without any paid OCR API. Everything is optional at runtime: if RapidOCR or pypdfium2 is not
installed the helpers degrade gracefully to the embedded PDF text layer.
"""
from __future__ import annotations

import io
import logging
import threading
from pathlib import Path
from typing import Any

from config import settings

log = logging.getLogger("payguard.local_ocr")

TEXT_SUFFIXES = {".txt", ".md", ".json", ".csv", ".eml", ".html", ".xml"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
MIN_PDF_TEXT_CHARS = 40

_OCR_ENGINE: Any = None
_OCR_LOCK = threading.Lock()
_OCR_IMPORT_FAILED = False


def ocr_available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _get_ocr_engine():
    """Lazy singleton RapidOCR engine (model load takes a few seconds once per process)."""
    global _OCR_ENGINE, _OCR_IMPORT_FAILED
    if _OCR_ENGINE is not None:
        return _OCR_ENGINE
    if _OCR_IMPORT_FAILED:
        return None
    with _OCR_LOCK:
        if _OCR_ENGINE is not None:
            return _OCR_ENGINE
        if _OCR_IMPORT_FAILED:
            return None
        try:
            from rapidocr_onnxruntime import RapidOCR

            _OCR_ENGINE = RapidOCR()
            return _OCR_ENGINE
        except Exception as exc:  # pragma: no cover - depends on optional wheels
            _OCR_IMPORT_FAILED = True
            log.warning("RapidOCR unavailable (%s); OCR disabled", exc)
            return None


def _ocr_pil_image(image: Any) -> tuple[str, float]:
    """Run RapidOCR on a PIL image, returning (text, mean_confidence)."""
    engine = _get_ocr_engine()
    if engine is None:
        return "", 0.0
    try:
        import numpy as np

        arr = np.array(image.convert("RGB"))
        # RapidOCR/OpenCV convention is BGR channel order
        bgr = arr[:, :, ::-1]
        result, _elapsed = engine(bgr)
    except Exception as exc:
        log.warning("RapidOCR failed on image: %s", exc)
        return "", 0.0
    rows: list[str] = []
    confs: list[float] = []
    for item in result or []:
        try:
            _box, text, conf = item
        except Exception:
            continue
        text = (text or "").strip()
        if text:
            rows.append(text)
            try:
                confs.append(float(conf))
            except (TypeError, ValueError):
                pass
    min_conf = float(settings.ocr_min_confidence)
    if confs:
        confs = [c for c in confs if c >= min_conf] or confs
    mean_conf = sum(confs) / len(confs) if confs else 0.0
    return "\n".join(rows), mean_conf


def _pdf_native_text(path: Path) -> tuple[str, int]:
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        pages = len(reader.pages)
        text = "\n".join((page.extract_text() or "") for page in reader.pages[: max(1, settings.ocr_max_pdf_pages)])
        return text.strip(), pages
    except Exception as exc:
        log.warning("pypdf extraction failed for %s: %s", path.name, exc)
        return "", 0


def _ocr_pdf_pages(path: Path, *, max_pages: int | None = None) -> tuple[str, float]:
    """Rasterise PDF pages locally (pypdfium2) and OCR them with RapidOCR."""
    if _get_ocr_engine() is None:
        return "", 0.0
    try:
        import pypdfium2 as pdfium
    except Exception as exc:
        log.warning("pypdfium2 unavailable (%s); cannot OCR scanned PDF", exc)
        return "", 0.0
    limit = int(max_pages or settings.ocr_max_pdf_pages or 3)
    scale = float(settings.ocr_pdf_scale or 2.0)
    chunks: list[str] = []
    confs: list[float] = []
    try:
        pdf = pdfium.PdfDocument(str(path))
    except Exception as exc:
        log.warning("Could not open PDF for OCR (%s): %s", path.name, exc)
        return "", 0.0
    try:
        n = min(len(pdf), limit)
        for idx in range(n):
            try:
                page = pdf[idx]
                bitmap = page.render(scale=scale)
                pil_img = bitmap.to_pil()
                text, conf = _ocr_pil_image(pil_img)
                if text.strip():
                    chunks.append(text.strip())
                    if conf:
                        confs.append(conf)
            except Exception as exc:
                log.warning("OCR failed on %s page %d: %s", path.name, idx + 1, exc)
    finally:
        try:
            pdf.close()
        except Exception:
            pass
    mean_conf = sum(confs) / len(confs) if confs else 0.0
    return "\n\n".join(chunks), mean_conf


def extract_document_local(file_path: str | Path) -> dict[str, Any]:
    """
    Extract text from a local document, returning metadata alongside the text.

    Returns {"text": str, "engine": "text"|"pypdf"|"rapidocr"|"pypdf+rapidocr"|"none",
             "pages": int, "confidence": float, "warnings": list[str]}.
    """
    path = Path(file_path)
    warnings: list[str] = []
    if not path.exists():
        return {"text": "", "engine": "none", "pages": 0, "confidence": 0.0, "warnings": ["file not found"]}
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        try:
            return {
                "text": path.read_text(encoding="utf-8", errors="ignore"),
                "engine": "text", "pages": 1, "confidence": 1.0, "warnings": [],
            }
        except Exception as exc:
            return {"text": "", "engine": "none", "pages": 0, "confidence": 0.0, "warnings": [str(exc)]}
    if suffix == ".pdf":
        native, pages = _pdf_native_text(path)
        if len(native) >= MIN_PDF_TEXT_CHARS:
            return {"text": native, "engine": "pypdf", "pages": pages or 1, "confidence": 1.0, "warnings": []}
        ocr_text, conf = _ocr_pdf_pages(path)
        if ocr_text.strip():
            if native.strip():
                text = native + "\n\n" + ocr_text
                engine = "pypdf+rapidocr"
            else:
                text = ocr_text
                engine = "rapidocr"
            return {"text": text, "engine": engine, "pages": pages or 1, "confidence": round(conf, 3), "warnings": warnings}
        if native.strip():
            warnings.append("Scanned PDF: OCR unavailable, using partial embedded text")
            return {"text": native, "engine": "pypdf", "pages": pages or 1, "confidence": 0.5, "warnings": warnings}
        warnings.append("No text layer found and local OCR produced no text")
        return {"text": "", "engine": "none", "pages": pages or 0, "confidence": 0.0, "warnings": warnings}
    if suffix in IMAGE_SUFFIXES:
        try:
            from PIL import Image

            with Image.open(path) as img:
                text, conf = _ocr_pil_image(img)
            if not text.strip():
                warnings.append("Local OCR produced no text")
            return {
                "text": text, "engine": "rapidocr" if text.strip() else "none",
                "pages": 1, "confidence": round(conf, 3), "warnings": warnings,
            }
        except Exception as exc:
            return {"text": "", "engine": "none", "pages": 0, "confidence": 0.0, "warnings": [str(exc)]}
    # Unknown binary — try treating it as UTF-8 text only if it looks textual
    try:
        raw = path.read_bytes()
        if b"\x00" not in raw[:2048]:
            return {"text": raw.decode("utf-8", errors="ignore"), "engine": "text", "pages": 1, "confidence": 0.8, "warnings": []}
    except Exception as exc:
        warnings.append(str(exc))
    return {"text": "", "engine": "none", "pages": 0, "confidence": 0.0, "warnings": warnings or ["unsupported file type"]}


def extract_document_text_local(file_path: str | Path) -> str:
    """Extract document text using only local tools (pypdf text layer + RapidOCR fallback)."""
    return extract_document_local(file_path).get("text") or ""


def ocr_image_bytes(data: bytes) -> dict[str, Any]:
    """OCR raw image bytes (Telegram photo uploads, pasted screenshots)."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as img:
            text, conf = _ocr_pil_image(img)
        return {"text": text, "engine": "rapidocr" if text.strip() else "none", "confidence": round(conf, 3)}
    except Exception as exc:
        return {"text": "", "engine": "none", "confidence": 0.0, "error": str(exc)}


__all__ = [
    "TEXT_SUFFIXES", "IMAGE_SUFFIXES", "ocr_available", "extract_document_local",
    "extract_document_text_local", "ocr_image_bytes",
]
