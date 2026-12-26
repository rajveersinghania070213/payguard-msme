"""Optional local voice-note transcription (faster-whisper, ₹0, Hindi/Hinglish capable).

Buyer replies often arrive as WhatsApp/Telegram voice notes. When `faster-whisper` is installed
the audio is transcribed on CPU with the configured tiny/base model; otherwise the helper returns
a clean "unavailable" payload so callers can ask for text instead.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

from config import settings

log = logging.getLogger("payguard.voice")

_MODEL_CACHE: dict[tuple[str, str, str], Any] = {}
_LOCK = threading.Lock()


def whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def _get_model():
    from faster_whisper import WhisperModel

    key = (settings.whisper_model, settings.whisper_device, settings.whisper_compute_type)
    model = _MODEL_CACHE.get(key)
    if model is None:
        with _LOCK:
            model = _MODEL_CACHE.get(key)
            if model is None:
                model = WhisperModel(
                    settings.whisper_model,
                    device=settings.whisper_device,
                    compute_type=settings.whisper_compute_type,
                )
                _MODEL_CACHE[key] = model
    return model


def transcribe_audio(file_path: str | Path, *, language: str | None = None) -> dict[str, Any]:
    """
    Transcribe a voice note locally. Never raises — returns
    {"ok": bool, "text": str, "language": str, "duration_s": float, "model": str, "error": str|None}.
    """
    path = Path(file_path)
    base: dict[str, Any] = {
        "ok": False, "text": "", "language": language or "", "duration_s": 0.0,
        "model": f"faster-whisper:{settings.whisper_model}", "engine": "faster-whisper", "error": None,
    }
    if not path.exists():
        base["error"] = "audio file not found"
        return base
    if not whisper_available():
        base["error"] = "faster-whisper is not installed (pip install faster-whisper) — free/local optional"
        return base
    t0 = time.time()
    try:
        model = _get_model()
        segments, info = model.transcribe(
            str(path),
            language=(language or None),  # None → auto-detect (supports hi/en Hinglish audio)
            beam_size=1,
            vad_filter=True,
        )
        parts = [seg.text.strip() for seg in segments if getattr(seg, "text", "").strip()]
        text = " ".join(parts).strip()
        base.update({
            "ok": bool(text),
            "text": text,
            "language": getattr(info, "language", "") or (language or ""),
            "duration_s": round(float(getattr(info, "duration", 0.0) or 0.0), 2),
            "transcribe_seconds": round(time.time() - t0, 2),
            "error": None if text else "no speech detected",
        })
    except Exception as exc:  # pragma: no cover - model download/runtime dependent
        log.warning("voice transcription failed: %s", exc)
        base["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    return base


__all__ = ["whisper_available", "transcribe_audio"]
