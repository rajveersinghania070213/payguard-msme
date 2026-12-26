"""Application configuration (pydantic-settings, .env driven) — 100% free / zero-subscription stack.

AI_MODEs (env: AI_MODE / PAYGUARD_AI_MODE):
  local        → 100% local Ollama via LiteLLM (`ollama_chat/...`), local OCR, SQLite prompt cache
  gemini_free  → Google AI Studio free tier (gemini-3.5-flash-lite / gemini-3.1-flash-lite) with backoff + cache
  offline      → deterministic engine only (no model calls; used by tests/CI)
  auto         → gemini_free when GEMINI_API_KEY is present, otherwise local
  live         → alias of gemini_free (legacy)
"""
from __future__ import annotations

import os
import time
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent

# Tiny TTL cache for the local Ollama /api/tags probe (avoids blocking request paths on every check)
_OLLAMA_PROBE: dict[str, tuple[float, bool]] = {}


def _probe_ollama(base_url: str, timeout: float) -> bool:
    try:
        import httpx

        r = httpx.get(base_url.rstrip("/") + "/api/tags", timeout=timeout)
        return r.status_code == 200
    except Exception:
        return False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(BACKEND_DIR.parent / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # ── AI mode / provider selection (default: 100% local Ollama) ───
    ai_mode: str = Field(
        default="local", validation_alias=AliasChoices("AI_MODE", "PAYGUARD_AI_MODE", "ai_mode")
    )

    # ── Google AI Studio free tier (optional) ───────────────────────
    gemini_api_key: str | None = Field(
        default=None, validation_alias=AliasChoices("GEMINI_API_KEY", "gemini_api_key"), repr=False
    )
    gemini_fast_model: str = Field(
        default="gemini-3.5-flash-lite",
        validation_alias=AliasChoices("GEMINI_FAST_MODEL", "gemini_fast_model"),
    )
    gemini_reasoning_model: str = Field(
        default="gemini-3.1-flash-lite",
        validation_alias=AliasChoices("GEMINI_REASONING_MODEL", "gemini_reasoning_model"),
    )

    # ── Local Ollama via LiteLLM (100% free, private) ───────────────
    ollama_api_base: str = Field(
        default="http://localhost:11434",
        validation_alias=AliasChoices("OLLAMA_API_BASE", "OLLAMA_HOST", "ollama_api_base"),
    )
    ollama_fast_model: str = Field(
        default="qwen3:4b", validation_alias=AliasChoices("OLLAMA_FAST_MODEL", "ollama_fast_model")
    )
    ollama_reasoning_model: str = Field(
        default="qwen3:8b",
        validation_alias=AliasChoices("OLLAMA_REASONING_MODEL", "ollama_reasoning_model"),
    )
    ollama_probe_timeout: float = Field(
        default=0.5, validation_alias=AliasChoices("PAYGUARD_OLLAMA_PROBE_TIMEOUT", "ollama_probe_timeout")
    )
    ollama_probe_ttl: float = Field(
        default=5.0, validation_alias=AliasChoices("PAYGUARD_OLLAMA_PROBE_TTL", "ollama_probe_ttl")
    )

    # ── Local SQLite prompt/response cache (SHA-256 keyed) ──────────
    ai_cache_enabled: bool = Field(
        default=True, validation_alias=AliasChoices("PAYGUARD_AI_CACHE_ENABLED", "ai_cache_enabled")
    )

    # ── Live-AI timeouts (bounded so a slow/rate-limited model fails fast) ──
    fast_call_timeout_ms: int = Field(
        default=15000, validation_alias=AliasChoices("PAYGUARD_FAST_TIMEOUT_MS", "fast_call_timeout_ms")
    )
    reasoning_call_timeout_ms: int = Field(
        default=20000,
        validation_alias=AliasChoices("PAYGUARD_REASONING_TIMEOUT_MS", "reasoning_call_timeout_ms"),
    )
    agent_attempt_timeout: float = Field(
        default=50.0, validation_alias=AliasChoices("PAYGUARD_AGENT_ATTEMPT_TIMEOUT", "agent_attempt_timeout")
    )
    agent_total_timeout: float = Field(
        default=80.0, validation_alias=AliasChoices("PAYGUARD_AGENT_TOTAL_TIMEOUT", "agent_total_timeout")
    )
    # Free-tier 429/503 backoff for direct google-genai calls (exponential)
    ai_rate_limit_retries: int = Field(
        default=3, validation_alias=AliasChoices("PAYGUARD_AI_RATE_LIMIT_RETRIES", "ai_rate_limit_retries")
    )
    ai_rate_limit_base_delay: float = Field(
        default=2.0,
        validation_alias=AliasChoices("PAYGUARD_AI_RATE_LIMIT_BASE_DELAY", "ai_rate_limit_base_delay"),
    )

    # ── Local OCR (₹0) ──────────────────────────────────────────────
    ocr_engine: str = Field(
        default="rapidocr", validation_alias=AliasChoices("PAYGUARD_OCR_ENGINE", "ocr_engine")
    )
    ocr_min_confidence: float = Field(
        default=0.5, validation_alias=AliasChoices("PAYGUARD_OCR_MIN_CONFIDENCE", "ocr_min_confidence")
    )
    ocr_max_pdf_pages: int = Field(
        default=3, validation_alias=AliasChoices("PAYGUARD_OCR_MAX_PDF_PAGES", "ocr_max_pdf_pages")
    )
    ocr_pdf_scale: float = Field(
        default=2.0, validation_alias=AliasChoices("PAYGUARD_OCR_PDF_SCALE", "ocr_pdf_scale")
    )

    # ── Local voice notes (optional faster-whisper, ₹0) ─────────────
    whisper_model: str = Field(
        default="tiny", validation_alias=AliasChoices("PAYGUARD_WHISPER_MODEL", "WHISPER_MODEL", "whisper_model")
    )
    whisper_device: str = Field(
        default="cpu", validation_alias=AliasChoices("PAYGUARD_WHISPER_DEVICE", "whisper_device")
    )
    whisper_compute_type: str = Field(
        default="int8",
        validation_alias=AliasChoices("PAYGUARD_WHISPER_COMPUTE_TYPE", "whisper_compute_type"),
    )

    # ── Free e-mail: SMTP send + IMAP poll (Gmail/Outlook app password) ──
    smtp_host: str = Field(default="", validation_alias=AliasChoices("SMTP_HOST", "smtp_host"))
    smtp_port: int = Field(default=587, validation_alias=AliasChoices("SMTP_PORT", "smtp_port"))
    smtp_username: str = Field(default="", validation_alias=AliasChoices("SMTP_USERNAME", "SMTP_USER", "smtp_username"))
    smtp_password: str | None = Field(
        default=None, validation_alias=AliasChoices("SMTP_PASSWORD", "SMTP_PASS", "smtp_password"), repr=False
    )
    smtp_from_email: str = Field(default="", validation_alias=AliasChoices("SMTP_FROM_EMAIL", "SMTP_FROM", "smtp_from_email"))
    smtp_from_name: str = Field(default="", validation_alias=AliasChoices("SMTP_FROM_NAME", "smtp_from_name"))
    smtp_use_tls: bool = Field(default=True, validation_alias=AliasChoices("SMTP_USE_TLS", "smtp_use_tls"))
    smtp_use_ssl: bool = Field(default=False, validation_alias=AliasChoices("SMTP_USE_SSL", "smtp_use_ssl"))

    imap_host: str = Field(default="", validation_alias=AliasChoices("IMAP_HOST", "imap_host"))
    imap_port: int = Field(default=993, validation_alias=AliasChoices("IMAP_PORT", "imap_port"))
    imap_username: str = Field(default="", validation_alias=AliasChoices("IMAP_USERNAME", "IMAP_USER", "imap_username"))
    imap_password: str | None = Field(
        default=None, validation_alias=AliasChoices("IMAP_PASSWORD", "IMAP_PASS", "imap_password"), repr=False
    )
    imap_folder: str = Field(default="INBOX", validation_alias=AliasChoices("IMAP_FOLDER", "imap_folder"))
    imap_use_ssl: bool = Field(default=True, validation_alias=AliasChoices("IMAP_USE_SSL", "imap_use_ssl"))
    imap_poll_minutes: int = Field(default=15, validation_alias=AliasChoices("IMAP_POLL_MINUTES", "imap_poll_minutes"))
    imap_auto_triage: bool = Field(
        default=True, validation_alias=AliasChoices("IMAP_AUTO_TRIAGE", "imap_auto_triage")
    )
    imap_max_messages: int = Field(default=20, validation_alias=AliasChoices("IMAP_MAX_MESSAGES", "imap_max_messages"))

    # ── Telegram Bot API (free): document uploads + 1-click HITL buttons ──
    telegram_bot_token: str | None = Field(
        default=None, validation_alias=AliasChoices("TELEGRAM_BOT_TOKEN", "telegram_bot_token"), repr=False
    )
    telegram_chat_id: str = Field(default="", validation_alias=AliasChoices("TELEGRAM_CHAT_ID", "telegram_chat_id"))
    telegram_allowed_chat_ids: str = Field(
        default="", validation_alias=AliasChoices("TELEGRAM_ALLOWED_CHAT_IDS", "telegram_allowed_chat_ids")
    )
    telegram_webhook_secret: str | None = Field(
        default=None, validation_alias=AliasChoices("TELEGRAM_WEBHOOK_SECRET", "telegram_webhook_secret"), repr=False
    )
    telegram_api_base: str = Field(
        default="https://api.telegram.org", validation_alias=AliasChoices("TELEGRAM_API_BASE", "telegram_api_base")
    )
    dashboard_url: str = Field(
        default="http://localhost:3000", validation_alias=AliasChoices("PAYGUARD_DASHBOARD_URL", "DASHBOARD_URL", "dashboard_url")
    )

    # ── Free Tally Prime XML (localhost:9000) + CSV folder ──────────
    tally_enabled: bool = Field(default=False, validation_alias=AliasChoices("TALLY_ENABLED", "tally_enabled"))
    tally_xml_url: str = Field(
        default="http://localhost:9000", validation_alias=AliasChoices("TALLY_XML_URL", "TALLY_URL", "tally_xml_url")
    )
    tally_company_name: str = Field(
        default="", validation_alias=AliasChoices("TALLY_COMPANY_NAME", "tally_company_name")
    )
    tally_timeout_s: float = Field(default=3.0, validation_alias=AliasChoices("TALLY_TIMEOUT_S", "tally_timeout_s"))
    accounting_csv_dir: str = Field(
        default="./data/accounting_inbox",
        validation_alias=AliasChoices("PAYGUARD_ACCOUNTING_CSV_DIR", "ACCOUNTING_CSV_DIR", "accounting_csv_dir"),
    )

    # ── Scheduler (APScheduler — no Redis/Celery) ───────────────────
    scheduler_enabled: bool = Field(
        default=True, validation_alias=AliasChoices("PAYGUARD_SCHEDULER_ENABLED", "SCHEDULER_ENABLED", "scheduler_enabled")
    )
    csv_watcher_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("PAYGUARD_CSV_WATCHER_ENABLED", "CSV_WATCHER_ENABLED", "csv_watcher_enabled"),
    )
    scheduler_followup_hour: int = Field(
        default=9, validation_alias=AliasChoices("PAYGUARD_FOLLOWUP_HOUR", "FOLLOWUP_HOUR", "scheduler_followup_hour")
    )
    scheduler_followup_minute: int = Field(
        default=0, validation_alias=AliasChoices("PAYGUARD_FOLLOWUP_MINUTE", "FOLLOWUP_MINUTE", "scheduler_followup_minute")
    )
    scheduler_timezone: str = Field(
        default="Asia/Kolkata", validation_alias=AliasChoices("PAYGUARD_SCHEDULER_TZ", "SCHEDULER_TZ", "scheduler_timezone")
    )

    # ── Storage ─────────────────────────────────────────────────────
    database_url: str = Field(
        default="sqlite+aiosqlite:///./data/payguard.db",
        validation_alias=AliasChoices("PAYGUARD_DATABASE_URL", "DATABASE_URL", "database_url"),
    )
    data_dir: str = Field(
        default="./data", validation_alias=AliasChoices("PAYGUARD_DATA_DIR", "DATA_DIR", "data_dir")
    )

    # -- Workspace authentication (Supabase Auth token verification) -------------
    # The backend verifies each user's Supabase access token via `GET /auth/v1/user`.
    # Only the public anon/publishable key is needed here - never the service-role key.
    supabase_url: str = Field(
        default="",
        validation_alias=AliasChoices("SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_URL", "supabase_url"),
    )
    supabase_anon_key: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices(
            "SUPABASE_ANON_KEY",
            "SUPABASE_PUBLISHABLE_KEY",
            "NEXT_PUBLIC_SUPABASE_ANON_KEY",
            "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY",
            "supabase_anon_key",
        ),
    )
    supabase_auth_timeout_s: float = Field(
        default=10.0, validation_alias=AliasChoices("PAYGUARD_AUTH_TIMEOUT_S", "supabase_auth_timeout_s")
    )
    auth_cache_ttl_s: float = Field(
        default=30.0, validation_alias=AliasChoices("PAYGUARD_AUTH_CACHE_TTL_S", "auth_cache_ttl_s")
    )

    # ── Statutory defaults ──────────────────────────────────────────
    rbi_bank_rate: Decimal = Field(
        default=Decimal("5.50"), validation_alias=AliasChoices("RBI_BANK_RATE", "rbi_bank_rate")
    )
    msme_statutory_cap_days: int = 45
    msme_default_days_no_agreement: int = 15

    cors_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        validation_alias=AliasChoices("PAYGUARD_CORS_ORIGINS", "CORS_ORIGINS", "cors_origins"),
    )

    # ── Derived paths / properties ──────────────────────────────────
    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        if not p.is_absolute():
            p = (BACKEND_DIR / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def uploads_path(self) -> Path:
        p = self.data_path / "uploads"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def ai_cache_path(self) -> Path:
        return self.data_path / "ai_cache.sqlite3"

    @property
    def accounting_csv_path(self) -> Path:
        p = Path(self.accounting_csv_dir)
        if not p.is_absolute():
            p = (BACKEND_DIR / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def resolved_database_url(self) -> str:
        """Make relative sqlite paths absolute so cwd never matters."""
        url = self.database_url
        prefix = "sqlite+aiosqlite:///"
        if url.startswith(prefix):
            raw = url[len(prefix):]
            if raw and raw != ":memory:" and not raw.startswith("file:"):
                p = Path(raw)
                if not p.is_absolute():
                    p = (BACKEND_DIR / p).resolve()
                p.parent.mkdir(parents=True, exist_ok=True)
                return prefix + p.as_posix()
        return url

    @property
    def gemini_key(self) -> str | None:
        return self.gemini_api_key or os.getenv("GEMINI_API_KEY")

    @property
    def ai_provider(self) -> str:
        """Normalised provider: 'local' | 'gemini_free' | 'offline'."""
        raw = (self.ai_mode or "auto").strip().lower().replace("-", "_")
        if raw in ("offline", "none", "deterministic", "disabled", "off"):
            return "offline"
        if raw in ("local", "ollama", "ollama_chat", "on_prem"):
            return "local"
        if raw in ("gemini_free", "gemini", "free", "live", "cloud", "gemini_free_tier"):
            return "gemini_free"
        # auto (default): use the free Gemini tier when a key exists, else local Ollama
        if raw == "auto":
            return "gemini_free" if self.gemini_key else "local"
        return "offline"

    def ollama_reachable(self, *, force: bool = False) -> bool:
        """Cached probe of the local Ollama daemon (`GET /api/tags`)."""
        base = (self.ollama_api_base or "http://localhost:11434").rstrip("/")
        now = time.monotonic()
        cached = _OLLAMA_PROBE.get(base)
        if not force and cached and (now - cached[0]) < max(0.0, float(self.ollama_probe_ttl)):
            return cached[1]
        ok = _probe_ollama(base, max(0.05, float(self.ollama_probe_timeout)))
        _OLLAMA_PROBE[base] = (now, ok)
        return ok

    @property
    def live_ai_enabled(self) -> bool:
        """True when the selected AI provider is usable right now."""
        provider = self.ai_provider
        if provider == "offline":
            return False
        if provider == "local":
            return self.ollama_reachable()
        return bool(self.gemini_key)

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_username and self.smtp_password and (self.smtp_from_email or self.smtp_username))

    @property
    def imap_configured(self) -> bool:
        return bool(self.imap_host and self.imap_username and self.imap_password)

    @property
    def telegram_configured(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @property
    def telegram_allowed_ids(self) -> list[str]:
        raw = self.telegram_allowed_chat_ids or self.telegram_chat_id or ""
        return [x.strip() for x in raw.split(",") if x.strip()]

    # ── Per-user workspaces ──────────────────────────────────────────────────────
    @property
    def workspaces_root(self) -> Path:
        """Root folder holding one isolated workspace directory per user."""
        p = self.data_path / "workspaces"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def supabase_auth_configured(self) -> bool:
        return bool((self.supabase_url or "").strip() and (self.supabase_anon_key or "").strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
