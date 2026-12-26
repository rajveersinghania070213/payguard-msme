"""Dual-mode, zero-cost AI factory for Google ADK.

AI_MODE=local        → Ollama via LiteLLM using the **ollama_chat/** provider prefix (never `ollama/`,
                       which causes tool-calling loops with ADK). OLLAMA_API_BASE is exported for LiteLLM.
AI_MODE=gemini_free  → Google AI Studio free tier (google-genai SDK / ADK Gemini model) with bounded
                       timeouts and exponential backoff on 429/503 rate limits.
AI_MODE=offline      → deterministic engine only (no model calls).

Every direct structured model call is SHA-256 keyed in the local SQLite cache first, so re-runs burn
zero local compute and zero free-tier quota.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

from config import settings
from agents import ai_cache

log = logging.getLogger("payguard.model_factory")

_TRANSIENT_TOKENS = (
    "429", "503", "500", "502", "504", "RESOURCE_EXHAUSTED", "UNAVAILABLE", "OVERLOADED",
    "RATE LIMIT", "RATE_LIMIT", "TOO MANY REQUESTS", "DEADLINE", "TIMEOUT", "HIGH DEMAND", "TRY AGAIN",
)
PROVIDER_LABELS = {
    "local": "Local · Ollama (free, private)",
    "gemini_free": "Gemini free tier (AI Studio, no card)",
    "offline": "Offline · deterministic Python",
}


def provider() -> str:
    return settings.ai_provider


def provider_label() -> str:
    return PROVIDER_LABELS.get(provider(), provider())


def ollama_model(tier: str = "fast") -> str:
    return settings.ollama_reasoning_model if tier == "reasoning" else settings.ollama_fast_model


def gemini_model(tier: str = "fast") -> str:
    return settings.gemini_reasoning_model if tier == "reasoning" else settings.gemini_fast_model


def model_name(tier: str = "fast") -> str:
    """Active model id without provider prefix (for display / cache keys)."""
    return ollama_model(tier) if provider() == "local" else gemini_model(tier)


def model_label(tier: str = "fast", *, live: bool = True) -> str:
    """Run-log label, e.g. 'ollama:qwen3:4b' or 'gemini:gemini-3.5-flash-lite'."""
    if not live:
        return "deterministic-python"
    return f"ollama:{ollama_model(tier)}" if provider() == "local" else f"gemini:{gemini_model(tier)}"


def export_ollama_env() -> str:
    """LiteLLM reads OLLAMA_API_BASE directly for ollama_chat/* routing."""
    base = (settings.ollama_api_base or "http://localhost:11434").rstrip("/")
    os.environ["OLLAMA_API_BASE"] = base
    return base


def get_model(tier: str = "fast"):
    """
    Return the ADK model object for the active provider.

    • local       → ``LiteLlm(model="ollama_chat/<model>")`` with OLLAMA_API_BASE exported
    • gemini_free → bounded ADK ``Gemini`` model (hard per-HTTP-call timeout)
    • offline     → bounded Gemini placeholder (never invoked; ADK agents are imported at module load)
    """
    if provider() == "local":
        from google.adk.models.lite_llm import LiteLlm

        export_ollama_env()
        return LiteLlm(model=f"ollama_chat/{ollama_model(tier)}")

    from google.adk.models import Gemini
    from google.genai import types

    timeout_ms = settings.reasoning_call_timeout_ms if tier == "reasoning" else settings.fast_call_timeout_ms
    return Gemini(
        model=gemini_model(tier),
        client_kwargs={"http_options": types.HttpOptions(timeout=timeout_ms)},
    )


def _is_transient(exc: BaseException) -> bool:
    text = f"{type(exc).__name__}: {exc}".upper()
    return any(tok in text for tok in _TRANSIENT_TOKENS)


def _strip_json(text: str) -> str:
    s = (text or "").strip()
    s = re.sub(r"<think>.*?</think>", "", s, flags=re.DOTALL | re.IGNORECASE).strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    if s.startswith("{") or s.startswith("["):
        return s.strip()
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end > start:
        return s[start : end + 1]
    return s


def _validate(schema_cls: type, data: Any) -> dict[str, Any]:
    if hasattr(data, "model_dump"):
        return data.model_dump(mode="json")
    if hasattr(schema_cls, "model_validate"):
        return schema_cls.model_validate(data).model_dump(mode="json")
    return dict(data) if isinstance(data, dict) else {"value": data}


def _local_generate(
    tier: str,
    prompt: str,
    schema_cls: type,
    system_instruction: str,
    timeout_s: float,
) -> tuple[dict[str, Any], int]:
    import litellm

    name = ollama_model(tier)
    export_ollama_env()
    schema_json = json.dumps(schema_cls.model_json_schema(), ensure_ascii=False)
    messages = [
        {
            "role": "system",
            "content": (
                (system_instruction + "\n" if system_instruction else "")
                + "You are a careful, deterministic data-extraction function. Never calculate, guess or invent values. "
                + "Reply with ONLY a valid JSON object matching this JSON schema:\n" + schema_json
            ),
        },
        {"role": "user", "content": prompt},
    ]
    kwargs: dict[str, Any] = {
        "model": f"ollama_chat/{name}",
        "messages": messages,
        "temperature": 0,
        "timeout": timeout_s,
        "api_base": (settings.ollama_api_base or "http://localhost:11434").rstrip("/"),
    }
    try:
        resp = litellm.completion(**kwargs, response_format={"type": "json_object"})
    except TypeError:
        # Older LiteLLM / proxies that do not accept response_format
        resp = litellm.completion(**kwargs)
    content = ""
    try:
        content = resp.choices[0].message.content or ""
    except Exception:
        content = getattr(resp, "text", "") or str(resp)
    data = json.loads(_strip_json(content))
    return _validate(schema_cls, data), 1


def _gemini_generate(
    tier: str,
    prompt: str,
    schema_cls: type,
    system_instruction: str,
    binary: tuple[bytes, str] | None,
) -> tuple[dict[str, Any], int]:
    from google import genai
    from google.genai import types as gtypes

    api_key = settings.gemini_key
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")
    timeout_ms = settings.reasoning_call_timeout_ms if tier == "reasoning" else settings.fast_call_timeout_ms
    client = genai.Client(api_key=api_key, http_options=gtypes.HttpOptions(timeout=timeout_ms))
    parts: list[Any] = [prompt]
    if binary is not None:
        data_bytes, mime = binary
        parts.append(gtypes.Part.from_bytes(data=data_bytes, mime_type=mime or "application/octet-stream"))
    config = gtypes.GenerateContentConfig(
        system_instruction=(
            (system_instruction + "\n" if system_instruction else "")
            + "You only transcribe/extract faithfully into the requested schema — you never compute or alter figures."
        ),
        response_mime_type="application/json",
        response_schema=schema_cls,
        temperature=0.0,
        max_output_tokens=8192,
    )
    attempts = 0
    last_exc: Exception | None = None
    retries = max(0, int(settings.ai_rate_limit_retries))
    for attempt in range(retries + 1):
        attempts += 1
        try:
            resp = client.models.generate_content(model=gemini_model(tier), contents=parts, config=config)
            parsed = getattr(resp, "parsed", None)
            if parsed is None:
                txt = getattr(resp, "text", None) or ""
                if not txt.strip():
                    raise ValueError("Gemini returned an empty response")
                parsed = json.loads(_strip_json(txt))
            return _validate(schema_cls, parsed), attempts
        except Exception as exc:
            last_exc = exc
            if attempt < retries and _is_transient(exc):
                delay = max(0.0, float(settings.ai_rate_limit_base_delay)) * (2 ** attempt)
                # Free tier is ~5-15 RPM: exponential backoff before retrying a 429/503
                if delay > 0:
                    time.sleep(min(delay, 30.0))
                log.warning(
                    "Gemini %s call transient error (%s); backoff retry %d/%d in %.1fs",
                    tier, type(exc).__name__, attempt + 1, retries, delay,
                )
                continue
            raise
    raise last_exc or RuntimeError("Gemini call failed")


def structured_completion(
    tier: str,
    prompt: str,
    schema_cls: type,
    *,
    system_instruction: str = "",
    cache_kind: str = "",
    cache_material: Any = None,
    binary: tuple[bytes, str] | None = None,
) -> dict[str, Any]:
    """
    Provider-agnostic structured JSON extraction with SQLite SHA-256 caching.

    Returns {"data": dict|None, "method": "ollama:<m>"|"gemini:<m>"|None, "cached": bool,
             "error": str|None, "attempts": int}.
    Never raises on provider failure (callers fall back to the deterministic label parser).
    """
    prov = provider()
    out: dict[str, Any] = {"data": None, "method": None, "cached": False, "error": None, "attempts": 0}
    if prov == "offline":
        out["error"] = "AI_MODE=offline"
        return out

    name = ollama_model(tier) if prov == "local" else gemini_model(tier)
    method = f"ollama:{name}" if prov == "local" else f"gemini:{name}"
    kind = cache_kind or getattr(schema_cls, "__name__", "structured")
    material = {
        "provider": prov,
        "model": name,
        "prompt": prompt,
        "system": system_instruction,
        "schema": getattr(schema_cls, "__name__", str(schema_cls)),
        "extra": cache_material,
    }
    key = ai_cache.make_key(kind, method, material)
    cached = ai_cache.get(key)
    if cached and isinstance(cached, dict) and cached.get("data") is not None:
        out.update({"data": cached["data"], "method": cached.get("method") or method, "cached": True, "attempts": 0})
        return out

    if prov == "local" and not settings.ollama_reachable():
        out["error"] = f"Ollama is not reachable at {settings.ollama_api_base}"
        return out

    try:
        if prov == "local":
            data, attempts = _local_generate(tier, prompt, schema_cls, system_instruction, float(settings.agent_attempt_timeout))
        else:
            data, attempts = _gemini_generate(tier, prompt, schema_cls, system_instruction, binary)
        out.update({"data": data, "method": method, "attempts": attempts})
        ai_cache.put(key, kind=kind, model=name, provider=prov, data=data, method=method)
        return out
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        log.warning("%s structured completion failed (%s); deterministic fallback will be used", method, out["error"])
        return out


def ai_info() -> dict[str, Any]:
    """Unified AI runtime info for /api/health, dashboard and integrations."""
    prov = provider()
    return {
        "mode": settings.ai_mode,  # raw PAYGUARD_AI_MODE / AI_MODE value (back-compat)
        "provider": prov,
        "provider_label": provider_label(),
        "live_ai_enabled": settings.live_ai_enabled,
        "fast_model": model_name("fast"),
        "reasoning_model": model_name("reasoning"),
        "gemini_fast_model": settings.gemini_fast_model,
        "gemini_reasoning_model": settings.gemini_reasoning_model,
        "ollama_fast_model": settings.ollama_fast_model,
        "ollama_reasoning_model": settings.ollama_reasoning_model,
        "ollama_api_base": settings.ollama_api_base,
        "ollama_reachable": settings.ollama_reachable() if prov == "local" else None,
        "gemini_key_configured": bool(settings.gemini_key),
        "framework": "Google ADK (LlmAgent / SequentialAgent / Runner / McpToolset)",
        "local_model_route": "litellm ollama_chat/<model>",
        "cloud_free_route": "google-genai + ADK Gemini (AI Studio free tier, exponential backoff)",
        "extraction_sdk": "local OCR (pypdf + RapidOCR) + structured output (Ollama / Gemini free)",
        "cache": ai_cache.stats(),
        "rate_limit": {
            "retries": settings.ai_rate_limit_retries,
            "base_delay_s": settings.ai_rate_limit_base_delay,
            "fast_timeout_ms": settings.fast_call_timeout_ms,
            "reasoning_timeout_ms": settings.reasoning_call_timeout_ms,
        },
        "free_stack": [
            "Ollama + LiteLLM (ollama_chat/*)",
            "Google AI Studio free tier (optional)",
            "RapidOCR / pypdf local OCR",
            "faster-whisper local voice notes (optional)",
            "SMTP/IMAP + Telegram Bot API + wa.me deep links",
            "Tally Prime XML localhost:9000 + CSV folder",
            "SQLite WAL + APScheduler",
        ],
    }


__all__ = [
    "provider", "provider_label", "ollama_model", "gemini_model", "model_name", "model_label",
    "export_ollama_env", "get_model", "structured_completion", "ai_info", "PROVIDER_LABELS",
]
