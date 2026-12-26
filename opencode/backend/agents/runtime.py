"""ADK runtime helpers: model resolution, live/offline detection and runner wrapper."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from config import settings

log = logging.getLogger("payguard.runtime")


def fast_model() -> str:
    from agents import model_factory

    return model_factory.model_name("fast")


def reasoning_model() -> str:
    from agents import model_factory

    return model_factory.model_name("reasoning")


def is_live() -> bool:
    """True when the selected zero-cost AI provider (local Ollama or Gemini free tier) is usable."""
    return settings.live_ai_enabled


def adk_model(role: str = "fast"):
    """
    ADK model object for the active AI_MODE, bound to a hard per-call timeout.

    • AI_MODE=local        → `LiteLlm(model="ollama_chat/<model>")` (never `ollama/`)
    • AI_MODE=gemini_free  → ADK `Gemini` on the AI Studio free tier
    Fast model for extraction/orchestration/drafting, reasoning model for dispute triage.
    """
    from agents import model_factory

    return model_factory.get_model("reasoning" if role == "reasoning" else "fast")


def _trim(value: Any, limit: int = 600) -> Any:
    try:
        s = json.dumps(value, default=str, ensure_ascii=False)
    except Exception:
        s = str(value)
    return s if len(s) <= limit else s[:limit] + "…"


_TRANSIENT_TOKENS = (
    "503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "DEADLINE", "TIMEOUT",
    "500", "502", "504", "OVERLOADED", "CONNECTION", "HIGH DEMAND", "TRY AGAIN",
)


def _is_transient(exc: BaseException) -> bool:
    text = f"{type(exc).__name__}: {exc}".upper()
    return any(tok in text for tok in _TRANSIENT_TOKENS)


async def _run_once(
    agent: Any,
    message: str,
    state: dict[str, Any] | None,
    *,
    app_name: str,
    user_id: str,
) -> dict[str, Any]:
    """One ADK run on a fresh in-memory session. No retries/timeouts here (see run_agent)."""
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    runner = InMemoryRunner(agent=agent, app_name=app_name)
    session_id = "s-" + uuid.uuid4().hex[:12]
    seed = json.loads(json.dumps(state or {}, default=str))
    try:
        await runner.session_service.create_session(
            app_name=app_name, user_id=user_id, session_id=session_id, state=seed
        )
        content = types.Content(role="user", parts=[types.Part(text=message)])
        final_texts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        event_count = 0
        async for event in runner.run_async(user_id=user_id, session_id=session_id, new_message=content):
            event_count += 1
            content_ev = getattr(event, "content", None)
            parts = getattr(content_ev, "parts", None) or []
            for part in parts:
                fc = getattr(part, "function_call", None)
                if fc is not None and getattr(fc, "name", None):
                    tool_calls.append({
                        "name": fc.name,
                        "args": _trim(dict(getattr(fc, "args", None) or {}), 400),
                    })
                txt = getattr(part, "text", None)
                if txt and getattr(event, "is_final_response", lambda: False)():
                    final_texts.append(txt)

        session = await runner.session_service.get_session(app_name=app_name, user_id=user_id, session_id=session_id)
        new_state = dict(getattr(session, "state", None) or {})
        clean_state = json.loads(json.dumps(new_state, default=str))
        return {
            "final_text": "\n".join(final_texts).strip(),
            "state": clean_state,
            "tool_calls": tool_calls,
            "events": event_count,
            "session_id": session_id,
        }
    finally:
        try:
            await runner.close()
        except Exception:  # pragma: no cover
            pass


async def run_agent(
    agent: Any,
    message: str,
    state: dict[str, Any] | None = None,
    *,
    app_name: str = "payguard",
    max_attempts: int = 3,
    retry_delay: float = 2.0,
    attempt_timeout: float | None = None,
    total_timeout: float | None = None,
) -> dict[str, Any]:
    """
    Run an ADK agent once with an isolated in-memory session seeded with `state`.

    Bounded in wall-clock time: every attempt is wrapped in `asyncio.wait_for(attempt_timeout)`
    and the whole call never exceeds `total_timeout`, so a stalled Gemini request cannot hang an
    API request — the service's deterministic fallback engages promptly.

    Transient Gemini errors (503 high-demand, 429, timeouts) are retried on a fresh session seeded
    with the same state while budget remains. Returns
    {final_text, state, tool_calls, events, latency_ms, session_id, attempts}.
    """
    t0 = time.time()
    attempt_timeout = float(attempt_timeout or settings.agent_attempt_timeout)
    total_timeout = float(total_timeout or settings.agent_total_timeout)
    deadline = time.monotonic() + max(total_timeout, 1.0)
    user_id = "payguard-supplier"
    max_attempts = max(1, int(max_attempts))
    last_exc: BaseException | None = None

    for attempt in range(1, max_attempts + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 1.5:
            break
        budget = min(attempt_timeout, remaining)
        try:
            res = await asyncio.wait_for(
                _run_once(agent, message, state, app_name=app_name, user_id=user_id),
                timeout=budget,
            )
            res["latency_ms"] = int((time.time() - t0) * 1000)
            res["attempts"] = attempt
            return res
        except (asyncio.TimeoutError, TimeoutError) as exc:
            last_exc = TimeoutError(f"ADK agent run timed out after {budget:.0f}s (attempt {attempt})")
            log.warning("ADK run timed out after %.1fs on attempt %d/%d", budget, attempt, max_attempts)
            # Only start another attempt when the remaining budget can host most of a full attempt.
            remaining = deadline - time.monotonic()
            if attempt < max_attempts and remaining >= attempt_timeout * 0.75:
                await asyncio.sleep(min(retry_delay, max(0.0, remaining - attempt_timeout * 0.75)))
                continue
            raise last_exc from exc
        except Exception as exc:  # transient API errors are retried on a fresh session
            last_exc = exc
            if attempt < max_attempts and _is_transient(exc):
                remaining = deadline - time.monotonic()
                if remaining > 3.0:
                    delay = min(retry_delay * attempt, max(0.25, remaining - 1.5))
                    log.warning(
                        "ADK run transient error on attempt %d/%d (%s); retrying in %.1fs",
                        attempt, max_attempts, type(exc).__name__, delay,
                    )
                    await asyncio.sleep(delay)
                    continue
            raise
    raise last_exc or TimeoutError(f"ADK agent run exceeded {total_timeout:.0f}s total budget")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
