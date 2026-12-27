# PayGuard MSME — Pre-Due-Date Invoice Verification & Payment Prevention

> **Stop payment delays before the invoice reaches corporate AP.**
> An AI-native command center for Indian MSME manufacturers supplying large corporates: it reads your PO, GRN-stamped challan, E-way bill and tax invoice, runs a deterministic 3-way match firewall, tracks buyer acceptance against the MSMED §15 clock, surfaces silent disputes from buyer emails/WhatsApp/Telegram voice notes, drafts evidence-backed follow-ups, and **never sends anything without your explicit approval**.

**100% Free & No-Subscription Edition** — zero paid APIs, zero credit cards, zero SaaS subscriptions. Runs fully on your laptop or a single small VM: Supabase Auth free tier for sign-in with **one private, lazily created, empty workspace per user** (own SQLite DB, uploads, drafts, stores, AI cache and CSV inbox), local Ollama via LiteLLM (default), optional Google AI Studio free tier, on-device OCR, SQLite WAL, in-process APScheduler, free SMTP/IMAP app passwords, Telegram Bot API, `wa.me` click-to-chat links, local Tally Prime XML and a per-workspace CSV folder watcher.

Built with **Google ADK** (`LlmAgent`, `SequentialAgent`, `Runner`/`InMemoryRunner`, `McpToolset`), **LiteLLM**, **google-genai** (optional free tier), **FastMCP** stdio servers, **FastAPI + SQLAlchemy (async) + SQLite**, **APScheduler**, **RapidOCR / pypdf**, **ReportLab**, **Next.js 16 (App Router) + TypeScript + Tailwind v4**, and pure-Python statutory math.

---

## 1. Why PayGuard exists

Large buyers routinely delay MSME payments by raising disputes *after* the invoice is submitted ("no GRN", "quality hold", "rate mismatch"), knowing most MSMEs lack the paper trail to contest it.

Indian law is on the supplier's side — **if the paperwork proves it**:

| Law | What it gives the supplier | What PayGuard does |
|---|---|---|
| **MSMED Act §15** | Payment due within the agreed credit period (max **45 days** with a written agreement; **15 days** with no agreement) from acceptance | Computes the exact due date, day-by-day progress and 45-day cap for every invoice |
| **MSMED Act §16** | **3× RBI bank rate** compound interest, compounded monthly, from the day after the §15 due date | Quantifies accrued interest and the exact claim, with formula |
| **Income-tax §43B(h)** | Buyer loses deduction protection for payments to Micro/Small enterprises made after the §15 due date | Grades exposure (Watch / At Risk / High) per invoice and flags the buyer risk |
| **TReDS / MSME Samadhaan / ODR** | Factoring and pre-litigation remedies | Generates a downloadable **Evidence Pack PDF** with documents, match log, timeline and §16 calculation |

PayGuard sits **before** submission and **before** the due date. It proves acceptance facts early, blocks submission of invoices that will bounce, and catches silent disputes while there is still time to cure them.

---

## 2. The ₹0 stack at a glance

Nothing in this product requires a paid subscription, paid API key or credit card. Every paid integration has a free/local path with a mock fallback so the app never breaks when nothing is configured.

| Capability | Free / local tool (default) | Optional free upgrade | Env vars |
|---|---|---|---|
| Workspace sign-in + isolation | Each workspace is a private local folder (`data/workspaces/<user-id>/`) created **empty** on first sign-in | **Supabase Auth free tier** (email/password, cookie sessions via `@supabase/ssr`, pre-confirmed demo user, signup API route, recovery callback) + FastAPI bearer-token verification | `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (Next.js server only), `SUPABASE_URL`, `SUPABASE_ANON_KEY` (backend), `NEXT_PUBLIC_DEMO_EMAIL`, `NEXT_PUBLIC_DEMO_PASSWORD`, `NEXT_PUBLIC_SITE_URL` |
| Document extraction (PO, challan, e-way bill, invoice) | On-device OCR: `pypdf` text layer + **RapidOCR (ONNX CPU)** for scanned PDFs/images, then structured fields via **local Ollama** (`qwen3:4b`) through **LiteLLM** (`ollama_chat/qwen3:4b`) | **Google AI Studio free tier** (`gemini-3.5-flash-lite`) — no card | `AI_MODE`, `OLLAMA_*`, `GEMINI_API_KEY` |
| Reply / dispute reasoning | Local Ollama `qwen3:8b` (`ollama_chat/qwen3:8b`) | Gemini free tier `gemini-3.1-flash-lite` | `AI_MODE`, `OLLAMA_REASONING_MODEL` |
| Local voice notes (Telegram voice messages) | Deterministic transcript hint fallback | **faster-whisper** (`tiny`, CPU, int8) — optional `pip install faster-whisper` | `PAYGUARD_WHISPER_*` |
| Prompt/response cache + rate-limit safety | **SQLite WAL SHA-256 cache** per workspace (`data/workspaces/<id>/ai_cache.sqlite3`) + exponential backoff on 429/503 | — | `PAYGUARD_AI_CACHE_ENABLED`, `PAYGUARD_AI_RATE_LIMIT_*` |
| Email send (HITL-approved) | Mock outbox (`mock-smtp`) | **SMTP** via Python stdlib `smtplib` — Gmail/Outlook app password | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL` |
| Buyer-reply inbox triage | Manual paste / API message injection | **IMAP** poll via stdlib `imaplib` every 15 min | `IMAP_HOST`, `IMAP_PORT`, `IMAP_USERNAME`, `IMAP_PASSWORD`, `IMAP_POLL_MINUTES` |
| WhatsApp follow-ups | **`wa.me` click-to-chat deep links** (`https://wa.me/91…?text=…`) — supplier taps and sends from their own number | — (no WhatsApp Business API, no per-message fee) | none |
| Remote approvals & document upload | Approval workbench (`/approvals`) / upload dropzone (`/verify`) / API | **Telegram Bot API** — 1-tap Approve/Reject buttons (with workspace routing token), `/pending`, document/photo upload, voice notes, `/start <workspace-code>` chat linking | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TELEGRAM_ALLOWED_CHAT_IDS`, `TELEGRAM_WEBHOOK_SECRET` |
| Accounting sync | Mock ledger (`TALLY-SL/…` vouchers) | **Tally Prime XML** gateway (`localhost:9000`) and/or **per-workspace CSV sales-register inbox** watched by `watchdog` | `TALLY_ENABLED`, `TALLY_XML_URL` (CSV folders: `data/workspaces/<id>/accounting_inbox/`) |
| Automation | **APScheduler** `AsyncIOScheduler` in-process (no Redis/Celery) + per-workspace `watchdog` CSV watchers | — | `PAYGUARD_SCHEDULER_ENABLED`, `PAYGUARD_FOLLOWUP_HOUR`, `PAYGUARD_FOLLOWUP_MINUTE`, `PAYGUARD_SCHEDULER_TZ` |
| Database & evidence pack | SQLite (WAL) via SQLAlchemy async; ReportLab PDF | Postgres via URL when scaling | `PAYGUARD_DATABASE_URL`, `PAYGUARD_DATA_DIR` |
| LLM math | **Zero LLM math** — all GSTIN, 3-way match, §15/§16/§43B(h) math in pure Python | — | — |

---

## 3. Architecture

```
┌──────────────────────────────── Next.js 16 Frontend (port 3000) ───────────────────────────────┐
│  /            Landing — GSAP + Lenis pinned scroll story (hero → problem → 3-way portal →      │
│               automation track → magnetic CTA); degrades to static under prefers-reduced-motion │
│  /signin      Split-screen auth — sign in · one-click demo · sign up · forgot password           │
│               Supabase Auth cookie sessions via @supabase/ssr + proxy.ts + WorkspaceGuard        │
│  /reset-password  Recovery link landing → set a new password (after /auth/callback)              │
│  /dashboard   Command Center — AppShell sidebar (AccountMenu) + 4 spotlight KPIs + pipeline     │
│               table (filters, buyer/risk selects, 45-day capsule, Export PDF, Sync Tally)       │
│  /verify      Case Workspace — invoice/challan evidence pane with AI scan sweep + bounding      │
│               boxes + hover connectors · 3-Way Match Audit cards, shortfall callout, audit trail│
│  /approvals   HITL Approval Workbench — statutory stepper ribbon · Buyers Queue · editable     │
│               follow-up draft (Approve & email / WhatsApp link · Edit · Reject) · Evidence &    │
│               TReDS verification panel · Download PDF dossier                                   │
└───────────────────────────────────────────┬─────────────────────────────────────────────────────┘
                                            │ REST / JSON + Authorization: Bearer <Supabase token>
┌───────────────────────────────────────────▼─────────────────────────────────────────────────────┐
│                              FastAPI Backend  (opencode/backend/main.py, port 8000)             │
│  auth.py      verify bearer token via Supabase GET /auth/v1/user (anon key, 30s TTL cache)       │
│  workspaces.py  lazily open data/workspaces/<user-id>/ (empty DB + stores) in a ContextVar       │
│                                                                                                 │
│  Services layer (deterministic + orchestration — always scoped to the caller's workspace)        │
│   cases · ingestion · replies · followup · approvals · accounting · dashboard · orchestrate     │
│   inbox (IMAP match + triage) · automation (cadence scan) · telegram_bot · csv_watcher          │
│                                                                                                 │
│  Guardrail 1: Zero LLM Math                     Guardrail 2: Strict HITL                        │
│   agents/tools.py — GSTIN checksum, 3-way        queue_draft() always creates PENDING_APPROVAL  │
│   match, GST split, MSMED §15/§16/§43B(h),       Only POST /api/approvals/{id}/approve (or the   │
│   Evidence Pack PDF, wa.me deep links            Telegram approve button which calls the same    │
│   Pure Python, unit-tested, no model involved    service) can dispatch via comms MCP             │
│                                                                                                 │
│  Dual-mode AI (agents/model_factory.py)                                                         │
│   AI_MODE=local        → LiteLLM ollama_chat/qwen3:4b (fast) · ollama_chat/qwen3:8b (reasoning) │
│   AI_MODE=gemini_free  → Google AI Studio free (gemini-3.5-flash-lite / gemini-3.1-flash-lite)  │
│                          with exponential backoff on 429/503 + per-workspace SQLite cache       │
│   AI_MODE=offline      → deterministic Python only (tests / air-gapped)                         │
│   Any live error/timeout falls back to deterministic code and records mode + error in AgentRun  │
│                                                                                                 │
│  Google ADK runtime (agents/runtime.py)                                                         │
│   DocIngestionPipeline · DisputeAndAcceptanceAgent · FollowUpAgent · PayGuardRootAgent          │
│                                                                                                 │
│  Automation (scheduler.py — APScheduler AsyncIOScheduler, Asia/Kolkata)                         │
│   daily_followup_scan  ·  per workspace: Day 7/25/38/43 → drafts PENDING_APPROVAL + Telegram    │
│   imap_inbox_poll      ·  every IMAP_POLL_MINUTES when configured; mail routed to one workspace │
│   CsvInboxWatcher      ·  one watchdog per workspace on its accounting_inbox/ → archive         │
└───────────────┬──────────────────────────────────────────┬──────────────────────────────────────┘
                │ McpToolset (stdio, tool_filter)          │ in-process FastMCP Client (HITL only)
      ┌─────────▼──────────────────────┐          ┌────────▼─────────────────────────────────────┐
      │ payguard-comms (FastMCP)       │          │ payguard-accounting (FastMCP)                │
      │ fetch_buyer_replies            │          │ sync_sales_invoices → Tally XML (if enabled) │
      │ queue_outbound_message         │          │   or mock ledger; CSV preview                 │
      │ fetch_outbox                   │          │ fetch_ledger_summary                          │
      │ build_whatsapp_link (tool)     │          │ preview_csv_invoices                          │
      │ ── NOT exposed to agents ──    │          └────────┬─────────────────────────────────────┘
      │ approve_and_dispatch           │                   │
      │ reject_queued_message          │          per-workspace file-backed accounting_store.json
      └─────────┬──────────────────────┘                   │
                │ per-workspace file-backed comms_store.json
                ▼
        Free transports: stdlib smtplib (SMTP or mock-smtp) · wa.me deep links ·
        Telegram Bot API (httpx) · IMAP (stdlib imaplib) · Tally XML (httpx)

        SQLite (aiosqlite) via SQLAlchemy 2.x async — cases, docs, match reports, disputes,
        drafts, thread messages, agent runs, integration syncs + JSON stores + ai_cache.sqlite3
        inside each workspace folder backend/data/workspaces/<user-id>/
```

### Repository layout (`opencode/`)

```
opencode/
├── README.md
├── .venv/                         Python 3.12 virtualenv (google-adk, litellm, rapidocr, apscheduler, fastmcp…)
├── backend/
│   ├── main.py                    FastAPI app + protected routes (v1.1.0) + CORS + lifespan (scheduler + CSV watchers)
│   ├── auth.py                    Supabase bearer verification (GET /auth/v1/user, anon key, TTL cache) + require_workspace
│   ├── workspaces.py              Per-user workspace registry + ContextVar routing, lazy schema init/reset detection, remove_workspace
│   ├── config.py                  pydantic-settings: AI mode/provider resolution, Supabase auth, SMTP/IMAP/Telegram/Tally, scheduler, stat constants
│   ├── scheduler.py               APScheduler AsyncIOScheduler jobs + scheduler_status()
│   ├── database.py                async engine/session (SQLite WAL, busy timeout, PG-ready)
│   ├── models.py                  Supplier, Buyer, InvoiceCase, Document, MatchReport, Dispute,
│   │                              FollowUpDraft, ThreadMessage, AgentRun, IntegrationSync
│   ├── schemas.py                 Pydantic request/response models
│   ├── agents/
│   │   ├── model_factory.py       provider() / get_model(tier) / structured_completion() / ai_info() / backoff + cache
│   │   ├── ai_cache.py            SQLite WAL SHA-256 prompt-response cache (per-workspace file via active_ai_cache_path())
│   │   ├── runtime.py             ADK model factory + bounded run_agent() retries + reconciliation
│   │   ├── tools.py               Deterministic engine + Evidence Pack PDF + local OCR helper + wa.me deep link
│   │   ├── local_ocr.py           pypdf text-layer extraction + RapidOCR ONNX fallback (₹0, on-device)
│   │   ├── voice.py               transcribe_audio(): optional faster-whisper, deterministic fallback
│   │   ├── parsing.py             Provider-agnostic extraction (ollama_chat / gemini free) + deterministic heuristic fallback
│   │   ├── mcp_wiring.py          McpToolset over stdio with strict allow-lists
│   │   ├── draft_templates.py     Evidence-backed draft composition (dispute + milestone follow-ups)
│   │   ├── evidence.py            ReportLab PDF dossier builder
│   │   ├── ingestion_pipeline.py  DocIngestionPipeline (SequentialAgent)
│   │   ├── dispute_agent.py       DisputeAndAcceptanceAgent + deterministic triage fallback
│   │   ├── followup_agent.py      FollowUpAgent
│   │   ├── root_agent.py          PayGuardRootAgent (orchestrate routing)
│   │   ├── context.py             Compact case context for agent state
│   │   └── reply_analysis.py      Heuristic + LLM buyer-reply triage (cached, provider-agnostic)
│   ├── mcp_servers/
│   │   ├── store.py               File-backed stores (atomic JSON writes, RLock, draft counters, dispatch metadata)
│   │   ├── mail.py                stdlib smtplib send + imaplib fetch/parse (free app passwords)
│   │   ├── telegram.py            Telegram Bot API (httpx): send, answerCallbackQuery, getUpdates, downloadFile, keyboards
│   │   ├── tally.py               Tally Prime Sales voucher XML + CSV sales-register parser (header aliases)
│   │   ├── comms_mcp.py           FastMCP comms server: approve_and_dispatch (SMTP / mock-smtp / wa.me), reject
│   │   ├── accounting_mcp.py      FastMCP accounting server: Tally XML → mock fallback, CSV preview
│   │   └── bridge.py              In-process FastMCP client used by the API services
│   ├── services/
│   │   ├── cases.py               CRUD, seed_fixture()/seed_all(), uploads (all workspace-scoped)
│   │   ├── ingestion.py           DocIngestionPipeline orchestration + deterministic reconciliation
│   │   ├── replies.py             analyze_reply()
│   │   ├── followup.py            draft_followup()
│   │   ├── approvals.py           HITL approve/reject (the ONLY dispatch path) + dispatch metadata propagation
│   │   ├── accounting.py          Accounting sync + CSV folder import + archive processed/
│   │   ├── inbox.py               INBOX match → case → reply triage; poll_imap_all_workspaces() routes each mail to one workspace
│   │   ├── automation.py          Day 7/25/38/43 follow-up scan (per workspace) + Telegram notification + scheduled jobs
│   │   ├── telegram_bot.py        Telegram update handler: token-routed approve/reject/open callbacks, uploads, voice notes, /pending, /start <code>
│   │   ├── csv_watcher.py         per-workspace watchdog observers on accounting_inbox/ (debounce, retry, failed/ quarantine)
│   │   ├── orchestrate.py         Natural-language event → sub-agent (root agent)
│   │   ├── dashboard.py           KPI aggregation, pipeline, activity feed, integrations overview
│   │   ├── reconcile.py           Sync MCP store → DB, AgentRun log
│   │   ├── serializers.py         Rich JSON serializers (draft.whatsapp_url + dispatch metadata, case detail, runs)
│   │   ├── repo.py                Eager-loading helpers
│   │   ├── context.py             Case → agent state context
│   │   └── errors.py              Domain errors → 404/409/400
│   ├── fixtures/                  clean_flow · mismatch_case · missing_grn_dispute (+ loader.py)
│   ├── tests/
│   │   ├── test_deterministic.py        27 tests — GSTIN, GST math, 3-way match, MSMED §15/§16/§43B(h)
│   │   ├── test_api.py                  18 tests — legacy API flows (seed, triage, HITL, accounting, PDF)
│   │   ├── test_zero_cost_slice1.py     12 tests — dual-mode AI, cache, local OCR, voice, Evidence Pack, wa.me, backoff
│   │   ├── test_zero_cost_slice2.py     10 tests — SMTP/mock-smtp dispatch, wa.me approval, Tally XML/CSV, Telegram helpers
│   │   ├── test_zero_cost_slice3.py     12 tests — inbox triage, follow-up scan, scheduler, Telegram webhook, CSV import/archive
│   │   ├── test_automation_hardening.py 9 tests — CSV watcher debounce/quarantine, UTF-16 CSV, IMAP batch \Seen + rollback, Telegram offset, startup catch-up, store retry
│   │   └── test_workspaces.py           15 tests — bearer gate, token verify/cache, single-flight parallel verify + timeout retry, empty personalized workspaces, cross-tenant isolation, per-workspace AI cache & CSV inbox, Telegram/scan/IMAP routing, deleted-DB re-init, single-flight first-request schema init
│   ├── data/workspaces/<user-id>/ Per-user workspace (created empty on first sign-in): workspace.json · payguard.db · uploads/ ·
│   │                              comms_store.json · accounting_store.json · ai_cache.sqlite3 · accounting_inbox/ · voice_notes/
│   ├── pytest.ini                 asyncio_mode=auto, pythonpath=.
│   ├── requirements.txt
│   └── .env.example
└── frontend/                      Next.js 16.5.3 App Router · React 19 · Tailwind v4 · TypeScript
    ├── app/
    │   ├── layout.tsx             next/font Plus Jakarta Sans (display/UI) + JetBrains Mono (numerals/IDs) + AuthProvider
    │   ├── globals.css            Deep Petrol Teal / Sea-Pine / Burnished Copper / Champagne tokens, spotlight,
    │   │                          grain, connector + reduced-motion fallbacks
    │   ├── page.tsx               Landing route → <LandingShowcase />
    │   ├── signin/page.tsx        Split-screen sign-in / sign-up / demo / forgot-password (→ components/auth/SignInView)
    │   ├── reset-password/page.tsx  Recovery link landing → new password
    │   ├── auth/callback/route.ts   PKCE `code` + `token_hash` OTP exchange → cookie session → safe `next` path
    │   ├── api/auth/signup/route.ts Server-only signup (Supabase Admin API pre-confirmed user when service key set;
    │   │                          same-origin check; falls back to anon signup without the service key)
    │   ├── dashboard/page.tsx     Command Center (live-only; empty-workspace onboarding, NewInvoiceDialog, Load 3 demo fixtures, pipeline)
    │   ├── verify/page.tsx        3-Way Match Audit workspace (live-only, ?case=N; explicit empty state when the workspace has no cases)
    │   ├── approvals/page.tsx     HITL Approval Workbench (live-only; explicit empty-queue state, approve / reject / edit / WhatsApp / dossier)
    │   └── icon.svg               Favicon
    ├── proxy.ts                   Next.js 16 proxy (session refresh cookies via @supabase/ssr)
    ├── components/
    │   ├── auth/                  AuthProvider (session context), WorkspaceGuard, AuthLayout, SignInView, ResetPasswordView, AuthUi
    │   ├── AccountMenu.tsx        Topbar account menu (name, email, company, role, sign out)
    │   ├── NewInvoiceDialog.tsx  Private invoice creation dialog (supplier/buyer/invoice/PO/credit terms + optional file upload → 3-way match)
    │   ├── landing/LandingShowcase.tsx  GSAP ScrollTrigger + Lenis 5-scene landing (useGSAP scope, matchMedia)
    │   ├── AppShell.tsx           Petrol sidebar (motion layoutId nav pill) + white topbar, ⌘K search, mobile drawer
    │   ├── Logo.tsx / SpotlightCard.tsx / Sparkline.tsx / Toast.tsx   Shared brand, KPI, chart, toast primitives
    │   └── …                      Pre-redesign workspace components (Sidebar, CaseWorkspace, ApprovalsDrawer,
    │                              ActivityView, IntegrationsView, StatutorySimulator…) retained on disk; the
    │                              current navigation is the four routes above
    ├── lib/
    │   ├── supabase/              config.ts (isomorphic env), client.ts (browser), server.ts (server), proxy.ts (cookie refresh)
    │   ├── auth.ts                safeNextPath(), session helpers
    │   ├── api.ts                 Typed fetch client + ApiError; auto-attaches the Supabase Bearer token and emits
    │   │                          `payguard:unauthorized` on 401 (upload, ingest, draftFollowup, approve, reject,
    │   │                          evidence pack, followupScan, syncAccounting, seed, workspace…)
    │   ├── types.ts               API response types
    │   └── format.ts              ₹ Indian grouping, DD-MM-YYYY dates, aiBadge(), buildWhatsAppLink(), dates
    ├── .env.local                 API base + Supabase URL/anon key (public), server-only service-role key,
    │                              NEXT_PUBLIC_SITE_URL, NEXT_PUBLIC_DEMO_EMAIL / NEXT_PUBLIC_DEMO_PASSWORD (quote the password)
    └── package.json               Next 16.5.3, React 19, Tailwind v4, gsap, @gsap/react, lenis, motion, lucide-react, @supabase/supabase-js, @supabase/ssr
```

### Per-user workspaces (strict tenant isolation)

Every Supabase user gets a private workspace keyed by their Supabase user id (`data/workspaces/<user-id>/`) the first time they sign in — **including the demo user**. Nothing is pre-seeded, shared or inherited between accounts: a new workspace has **0 cases, 0 drafts, 0 uploads, 0 activity, empty comms/accounting stores, its own AI prompt cache and its own CSV inbox**.

```
backend/data/workspaces/<supabase-user-id>/
├── workspace.json        identity (email, name, company, role) + 10-hex Telegram routing code
├── payguard.db           SQLite WAL: cases, documents, match reports, disputes, drafts, threads, agent runs, integration syncs
├── uploads/              uploaded PO / GRN-stamped challan / e-way bill / tax invoice files
├── comms_store.json      HITL drafts, outbox, buyer threads, dispatch metadata
├── accounting_store.json mock Tally / Zoho ledger records
├── ai_cache.sqlite3      per-workspace SHA-256 prompt/response cache (no cross-tenant cache hits)
├── accounting_inbox/     private CSV sales-register inbox (+ processed/ and failed/)
└── voice_notes/          Telegram voice notes downloaded for this workspace
```

- **Lazy + empty:** `require_workspace` resolves the bearer token to the Supabase user id and opens `data/workspaces/<user-id>/` on demand. The first sign-in only creates the workspace folder and empty schema. `GET /api/workspace` returns `{id, email, name, company, role, telegram_code, telegram_start, case_count, is_empty, csv_inbox_folder}` so the dashboard can show a personalized onboarding state.
- **ContextVar routing:** every DB session, store path, upload dir, AI cache, CSV inbox and voice-note dir resolves through `workspaces.active_*()` for the active request/workspace. Cases, drafts, approvals, seeds/resets, uploads and activity are invisible across workspaces; cross-workspace IDs return 404/409 exactly as if they did not exist.
- **Per-workspace background work:** the daily 09:00 Asia/Kolkata cadence scan iterates all workspaces inside `workspace_scope`; each workspace gets its own `watchdog` observer on its `accounting_inbox/`; real IMAP mail is fetched once and routed to exactly one workspace (most-specific match wins: invoice number > case no > buyer AP e-mail; ties are skipped, never leaked; mail arriving before any workspace exists is left untouched); Telegram updates resolve their workspace from the callback token / `/start <code>` / caption code / chat binding.
- **Live AI scope:** `DocIngestionPipeline`, `DisputeAndAcceptanceAgent`, `FollowUpAgent` and `PayGuardRootAgent` all run inside the caller's workspace, so prompt-cache entries and AgentRun records never cross accounts.
- **Out-of-band reset safety:** the schema-ready cache keys on the DB file stamp (`st_dev`, `st_ino`) of `payguard.db`. If the file is deleted or truncated while the API is running, the next request recreates all tables instead of returning 500. Schema creation itself is single-flighted per workspace (`_schema_lock` keyed by event loop + DB URL), so a new user's parallel first dashboard calls (`/api/workspace`, `/api/dashboard`, `/api/cases`, `/api/approvals`…) never race `CREATE TABLE` into a 500; a brief retry still covers cross-process first boot. `workspaces.remove_workspace(id)` stops that workspace's watcher, clears its Telegram chat bindings and deletes the folder (used by cleanup/test scripts).

---

## 4. The two non-negotiable guardrails

### Guardrail 1 — Zero LLM Math

Every number that matters is computed by pure deterministic Python in `backend/agents/tools.py`, never by a language model:

- **GSTIN validation** — state code, PAN structure, real mod-36 check digit.
- **GST / tax math** — inter-state IGST vs intra-state CGST+SGST from supplier vs place-of-supply state codes; taxable value × rate; total verification.
- **3-way match firewall (29 checks)** — PO ↔ GRN/challan ↔ E-way bill ↔ Tax Invoice: supplier/buyer GSTIN, PO number, HSN codes, quantities, unit rates, line taxable values, tax split, invoice total vs PO value, GRN presence, GRN number consistency across challan & invoice, challan signed/stamped, E-way bill number + GSTINs + value + validity, duplicate/rounding checks, etc. Emits `verdict` (`PASS`/`FAIL`), `blockers[]`, `warnings[]`, `checks[]` and `exposure_amount`.
- **MSMED §15 timeline** — acceptance anchor = `acceptance_date → delivery_date → grn_date → invoice_date`; effective credit days = agreed days capped at 45 when a written agreement exists, else 15; due date; `days_remaining` / `days_overdue` / capped flag; `section_43bh_risk` = `WATCH` (inside the §15 window) → `HIGH` (overdue or paid late) → `CLEARED` (paid on time); `recommended_milestone` (`POST_DELIVERY` → `MID_CYCLE` → `PRE_DUE_DATE` → `STATUTORY_THRESHOLD`, or `null` once paid; disputes use `DISPUTE_CLARIFICATION`).
- **MSMED §16 interest** — `principal × [(1 + r/12)^full_months × (1 + r/365 × residual_days) − 1]` where `r = 3 × RBI bank rate` (default 5.50% → 16.50% p.a.), compounded monthly, with the exact formula string shown in UI and PDF.
- **Draft template math** — interest/principal figures quoted in drafted emails come from the same functions.
- **Evidence Pack PDF** — rendered by ReportLab from stored deterministic outputs, one click from the case workspace (`GET /api/cases/{id}/evidence-pack?format=pdf`).

The LLM (local Ollama or free-tier Gemini) **only** extracts fields from unstructured documents/replies and chooses which template/tool to call. Even if the model skips a tool or hallucinates, deterministic reconciliation after the run (and the deterministic fallback) guarantees the verdict, timeline and pending drafts are correct. If no model is reachable, the entire product still works deterministically.

### Guardrail 2 — Strict Human-in-the-Loop

- The comms MCP server exposes two **dispatch** tools: `approve_and_dispatch` and `reject_queued_message`.
- `agents/mcp_wiring.py` gives agents `McpToolset` with `tool_filter=["fetch_buyer_replies", "queue_outbound_message", "fetch_outbox"]` — **dispatch tools are not in any agent's tool list**, so no LLM can send. New helper tools (`build_whatsapp_link`, `fetch_inbox_messages`, `preview_csv_invoices`) are likewise not exposed to agents.
- `queue_draft()` in `mcp_servers/store.py` has no `status` parameter; every draft is created `PENDING_APPROVAL`. The daily follow-up scan, IMAP triage, Telegram uploads and reply analysis only ever queue drafts.
- The only code paths that move a draft to `SENT` are:
  - `POST /api/approvals/{draft_id}/approve` (dashboard drawer or API), and
  - the Telegram **Approve** inline button, which calls the same service (`services/approvals.py::approve_draft` → comms MCP in-process via `mcp_servers/bridge.py`).
- On approval: SMTP send when configured (`provider: "smtp"`, `message_id`) or mock outbox (`provider: "mock-smtp"`); if SMTP raises, the draft stays `PENDING_APPROVAL`. WhatsApp drafts build a free `wa.me` link (`transport: "wa.me"`, `delivery_mode: "click_to_chat"`) while keeping the legacy provider label `mock-whatsapp-business-api` for compatibility. The outbound record, thread message, `HITLApproval` agent run and draft `dispatch` metadata are all written together.
- Approving/rejecting an already-processed draft returns **409 Conflict**. Rejecting keeps an audit trail and can never be dispatched.
- The UI makes this explicit: pending drafts badge in the sidebar and "Drafts to Approve" KPI, the `/approvals` workbench with editable follow-up draft and **[Approve & send email]** / **[Approve & generate WhatsApp link]** + **[Open in WhatsApp]** / **[Reject]**, plus "Strict HITL: every draft stays PENDING_APPROVAL until you approve it" copy throughout.

---

## 5. Golden demo fixtures

Fixtures are **never pre-loaded** — a new account always starts with an empty workspace. In an empty workspace, the dashboard’s **Load 3 demo fixtures** button calls `POST /api/seed` for that workspace only (then `POST /api/cases/{id}/draft-followup` for each case), adding three deterministic, date-shifted cases (dates are generated relative to today so the §15 clocks always look live). `POST /api/seed` with `{reset: true}` wipes only the caller’s workspace DB/JSON stores/uploads before re-seeding; other accounts are untouched.

| Case | Scenario | Expected 3-way verdict | Blockers / outcome |
|---|---|---|---|
| **PG-2026-001** `clean_flow` — Shree Ganesh Precision Components → Suryodaya Heavy Industries | ₹7,37,500 (taxable ₹6,25,000 + 18% IGST ₹1,12,500, inter-state 27→24), all 4 documents consistent | **PASS** (29/29) | No blockers → `CLEARED`. Buyer thread: AP confirms GRN/booking; reply triage records `AP_BOOKED`. Timeline Day 16/45, due +14d. |
| **PG-2026-002** `mismatch_case` — Lakshmi CNC Works → Kaveri Auto Components | Invoice lines disagree with PO/challan (HSN, qty, rate) and tax math is wrong | **FAIL** | Blockers `LINE_1_HSN`, `LINE_1_QTY`, `LINE_1_RATE`, `TAX_MATH`, `INVOICE_WITHIN_PO_VALUE` → `BLOCKED` (do not submit). |
| **PG-2026-003** `missing_grn_dispute` — Vindhya Polymers & Packaging → Narmada Cement & Infra | ₹1,08,560 (₹92,000 + 18% IGST), challan **not signed/stamped**, no GRN number; buyer emails + WhatsApp mention quality hold / torn bags / no GRN | **FAIL** | Blockers `GRN_PRESENT`, `GRN_SIGNED_STAMPED` → `BLOCKED`; triaging buyer replies detects **`QUALITY_HOLD`** (also `MISSING_GRN` signal) → status `DISPUTE_FLAGGED`, OPEN dispute, clarification draft **FU-… PENDING_APPROVAL**. |

Seeding uses the deterministic fast path (`live: false`) so the golden outcomes are instant and reproducible. `POST /api/seed` alone queues 0 drafts (and 0 open disputes until replies are triaged); the dashboard’s **Load 3 demo fixtures** button additionally requests follow-up drafts (`EMAIL` / `WHATSAPP` / `EMAIL`), so **3 pending approvals** are ready for HITL review. After seeding: **Total At-Risk ₹9,53,180.00**, Missing GRNs **1**, open disputes **0** (1 after triaging Narmada’s reply), case count **3**, verdict split **1 PASS · 2 FAIL**.

---

## 6. Quick start

### Prerequisites

- Python 3.11/3.12 and Node.js 20+ (the included `opencode/.venv` already has the backend deps installed).
- Optional: **Ollama** for local AI (`AI_MODE=local`, the default) — install from <https://ollama.com>, then `ollama pull qwen3:4b` and `ollama pull qwen3:8b`.
- No Ollama? Either run `AI_MODE=gemini_free` with a free Google AI Studio key (no credit card) or do nothing — PayGuard falls back to the deterministic engine automatically.

### Backend (port 8000)

```powershell
cd opencode\backend
$env:PYTHONUTF8 = "1"
..\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

- Swagger docs: <http://127.0.0.1:8000/docs>
- Health: <http://127.0.0.1:8000/api/health> (also `/health`) — returns the active provider, models, Ollama reachability, cache stats, free stack.
- Database, MCP JSON stores and `ai_cache.sqlite3` are **per-user** and created lazily under `backend/data/workspaces/<supabase-user-id>/` on first sign-in. No tenant workspace is created at boot (`backend/data/workspaces/` stays empty until someone signs in).

**AI configuration:** copy `backend/.env.example` → `backend/.env` (optional; environment variables work too).

```ini
AI_MODE=local                     # default: 100% local Ollama via LiteLLM, private, no API key
# AI_MODE=gemini_free             # optional: Google AI Studio free tier (needs GEMINI_API_KEY, no card)
# AI_MODE=offline                 # deterministic Python engine only (tests / CI)
OLLAMA_API_BASE=http://localhost:11434
OLLAMA_FAST_MODEL=qwen3:4b
OLLAMA_REASONING_MODEL=qwen3:8b
```

The backend log line confirms what is active, e.g. `PayGuard MSME API ready — AI_MODE=local provider=local live=True fast=qwen3:4b reasoning=qwen3:8b scheduler=True watcher=True`.

> **This workspace's `backend/.env`** is pre-set to `AI_MODE=gemini_free` with `GEMINI_API_KEY`, `GEMINI_FAST_MODEL=gemini-3.5-flash-lite`, `GEMINI_REASONING_MODEL=gemini-3.1-flash-lite`, `PAYGUARD_AGENT_ATTEMPT_TIMEOUT=50`, `PAYGUARD_AGENT_TOTAL_TIMEOUT=80`, plus `SUPABASE_URL` / `SUPABASE_ANON_KEY` for workspace token verification. The reasoning default is the lite model because free-tier `flash` models can return transient `503`/`504` under peak demand, while `lite` stayed responsive in probes. Calls retry with exponential backoff and then fall back deterministically while recording the error in the `AgentRun`, so no workflow breaks. To run without any cloud call, set `AI_MODE=local` (with Ollama) or `AI_MODE=offline`.

### Frontend (port 3000)

```powershell
cd opencode\frontend
npm install        # already done
npm run dev        # http://localhost:3000
```

`.env.local` already points at `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000`. Production build: `npm run build && npm start`.

### Workspace auth — Supabase Auth (free tier)

The workspace routes (`/dashboard`, `/verify`, `/approvals`) are protected by Supabase Auth cookie sessions; the FastAPI backend independently verifies the Supabase access token on every workspace API call and isolates data per user (see "Per-user workspaces" in §3). The landing page (`/`) and `/signin` remain public.

- **Project:** `payguard-msme` — ref `ydajkavvfskekpjeehye`, URL `https://ydajkavvfskekpjeehye.supabase.co` (free tier).
- **Migration `payguard_profiles_and_auth_trigger`** (applied via Supabase MCP): creates `public.payguard_profiles` (`id` → `auth.users`, `email`, `full_name`, `company_name`, `role`, `created_at`, `updated_at`) with **RLS enabled** and own-row `SELECT`/`INSERT`/`UPDATE` policies (`auth.uid() = id`); trigger `on_auth_user_created_payguard` on `auth.users` inserts a profile on signup using `raw_user_meta_data` (`full_name`, `company_name`, `role`); trigger `payguard_profiles_touch_updated_at` maintains `updated_at`. Additive only — no existing tables touched.
- **`.env.local` keys** (frontend):

  | Key | Purpose |
  |---|---|
  | `NEXT_PUBLIC_SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Public client config (`lib/supabase/config.ts`) |
  | `SUPABASE_SERVICE_ROLE_KEY` | **Server-only** — used exclusively by `POST /api/auth/signup` (Next.js route) to pre-confirm new users via the Supabase Admin API. Never prefix with `NEXT_PUBLIC_`; never import it into client components. |
  | `NEXT_PUBLIC_SITE_URL` | `http://localhost:3000` — origin used for signup same-origin check and auth redirects |
  | `NEXT_PUBLIC_DEMO_EMAIL` / `NEXT_PUBLIC_DEMO_PASSWORD` | Enables the one-click **Open demo** button. **Quote the password** (it contains `#`, which unquoted dotenv treats as a comment). |
  | `NEXT_PUBLIC_API_BASE_URL` | `http://127.0.0.1:8000` |

- **Backend `.env` keys for auth:** `SUPABASE_URL` + `SUPABASE_ANON_KEY` (public anon/publishable key only — **never** the service-role key; `NEXT_PUBLIC_SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_ANON_KEY` are accepted aliases). `PAYGUARD_AUTH_TIMEOUT_S` (default 10; one quick retry on transport errors) and `PAYGUARD_AUTH_CACHE_TTL_S` (default 30, in-memory token cache). Concurrent requests with the same uncached token are single-flighted per token, so a dashboard's parallel first loads share one Supabase `/auth/v1/user` call instead of stampeding it. If unset, every workspace API call returns **503** "Backend authentication is not configured".
- **How API auth works:** `lib/api.ts` reads the current Supabase session's `access_token` and sends `Authorization: Bearer <token>` on every request (JSON and authenticated file downloads such as the Evidence Pack PDF). FastAPI's `require_workspace` calls `GET {SUPABASE_URL}/auth/v1/user` with `apikey: <anon key>` and the bearer token, maps the user to `AuthUser(id, email, name, company, role)` from `user_metadata`, then lazily opens that user's workspace. Missing/invalid/expired tokens get **401** with `WWW-Authenticate: Bearer`; the frontend emits `payguard:unauthorized` on 401. `GET /api/health` (and `/docs`) stay public.
- **Demo account:** `demo@payguard.in` / `PayGuard#Demo2026` — pre-confirmed Supabase user (`Rajveer Singhania`, `Raj Engineering Works`, role `owner`). Its workspace is **also empty on first sign-in** — click **Open demo** on `/signin`, then use **Add your first invoice** or **Load 3 demo fixtures**.
- **Flows:** `/signin` (split-screen; Sign in · Create account · Open demo · Forgot password) → `AuthProvider` holds the session; `proxy.ts` refreshes cookies on every request; `WorkspaceGuard` redirects unauthenticated visits to `/signin?next=…`; `AccountMenu` shows profile info and signs out. Signup posts to the server route `POST /api/auth/signup` (validates input, enforces same-origin, creates the user + profile trigger). `/auth/callback` exchanges PKCE `code` **or** `token_hash` (`verifyOtp`) for a cookie session and only redirects to a sanitized same-origin `next` path. `/reset-password` handles the recovery link.
- **Personalized start:** every new account (and a freshly cleaned demo account) lands on an empty `/dashboard` showing "`<company> is ready — and completely private`" with **Add your first invoice** (`NewInvoiceDialog`: supplier/buyer/invoice/PO/credit terms + optional document upload → case created, files uploaded, 3-way match run) and **Load 3 demo fixtures**. `/verify` and `/approvals` show explicit empty states until the workspace has data; no demo data is bundled in the UI.
- **Caveats:** (1) `/api/auth/signup` with `SUPABASE_SERVICE_ROLE_KEY` is for local demo/pilot — for a public production deployment, remove the service key (standard email-confirmation signup) or put invite codes / rate limiting / CAPTCHA in front of it. (2) Supabase's built-in email sender is heavily rate-limited (HTTP 429) — password-reset / magic-link emails need custom SMTP configured in Supabase Auth settings. (3) The backend listens on localhost by default; set `PAYGUARD_CORS_ORIGINS` and put it behind TLS when exposing it beyond your machine (see §12).

### Optional free integrations (all off by default → mock/no-op fallbacks)

Uncomment the relevant block in `backend/.env` — see `.env.example` for the full list.

1. **Email via Gmail / Outlook app password (SMTP + IMAP)**
   ```ini
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USERNAME=you@gmail.com
   SMTP_PASSWORD=your-16-char-app-password
   SMTP_FROM_EMAIL=you@gmail.com
   IMAP_HOST=imap.gmail.com
   IMAP_PORT=993
   IMAP_USERNAME=you@gmail.com
   IMAP_PASSWORD=your-16-char-app-password
   IMAP_POLL_MINUTES=15
   ```
2. **Telegram bot (free via @BotFather)** — 1-tap approvals, `/pending`, document uploads, voice notes, and `/start <workspace-code>` chat linking (`GET /api/workspace` returns `telegram_start`).
   ```ini
   TELEGRAM_BOT_TOKEN=123456:ABC...
   TELEGRAM_CHAT_ID=your-chat-id
   TELEGRAM_ALLOWED_CHAT_IDS=your-chat-id
   TELEGRAM_WEBHOOK_SECRET=pick-a-random-string
   ```
   Public deployments point Telegram's `setWebhook` at `POST /api/telegram/webhook` (secret sent as `X-Telegram-Bot-Api-Secret-Token`). For local dev use `POST /api/telegram/poll` (or the Integrations panel). With several workspaces on one deployment, an unlinked chat is asked to send `/start <code>` (the 10-hex code shown in the dashboard **Your workspace channels** card and returned by `/api/workspace`); once linked, that chat's approvals, uploads and voice notes route to that workspace only. Callback buttons embed the routing token, so 1-tap Approve/Reject works without a prior chat binding.
3. **Tally Prime XML gateway** (Tally running on the same PC with its HTTP gateway on port 9000)
   ```ini
   TALLY_ENABLED=true
   TALLY_XML_URL=http://localhost:9000
   TALLY_COMPANY_NAME=Your Company Pvt Ltd
   ```
4. **CSV sales-register inbox** — already enabled, one private inbox per workspace: drop `.csv` / `.CSV` files (UTF-8 or UTF-16, `, ; tab |` delimited) into `backend/data/workspaces/<your-user-id>/accounting_inbox/` (path shown in the dashboard **Your workspace channels** card) and that workspace's `watchdog` observer imports them automatically after a short debounce; no env var needed. You can also click **Import CSV inbox now** (`POST /api/integrations/accounting/import-csv`). Processed files are archived under `processed/`; unparseable files are retried and then quarantined under `failed/`. The import endpoint only accepts directories inside the caller's own inbox.
5. **faster-whisper voice notes (optional, ₹0 CPU)** — `..\.venv\Scripts\pip install faster-whisper`; without it Telegram voice notes fall back to a deterministic hint.

### Opening the app

1. Open <http://localhost:3000> (landing), then go to `/signin` to **Sign in**, **Create account**, or click **Open demo**. Every account (demo included) starts in its own **empty** workspace: `/dashboard` greets you by company/name and invites you to **Add your first invoice** (supplier, buyer, invoice/PO, credit terms, optional PO/GRN-stamped challan/e-way bill/tax invoice uploads → case created, files uploaded, deterministic 3-way match run) or to **Load 3 demo fixtures** — which adds the 3 golden MSMED cases and queues 3 evidence-backed follow-up drafts (`PENDING_APPROVAL`) in this workspace only.
2. Explore the four routes:
   - **`/` — Landing** — five GSAP + Lenis scroll scenes: pinned hero with a live `Day 38 of 45` dial and floating PO / GRN / invoice cards, the vanishing problem → solution cards, the 3-way match portal zoom, a horizontal automation day-track, and the magnetic CTA + footer. Fully degrades to static layouts under `prefers-reduced-motion`; Lenis is mounted only on this route and torn down on unmount.
   - **`/dashboard` — Prevention Pipeline** — four spotlight KPI cards with animated counters/sparklines (At-Risk Receivables, Missing GRNs, Open Disputes, Drafts to Approve), the pipeline table (status pills, risk/buyer selects, search, animated Day 0→45 capsule with Day 15 tick and overdue pulse, ₹ formatting), **Load demo fixtures** (only while the workspace is empty), **Add invoice** (`NewInvoiceDialog`), **Export Evidence Pack** (ReportLab PDF), **Sync Tally**, and the **Your workspace channels** card (Telegram `/start <code>` command, private CSV inbox path, isolation note). The dashboard is **live-only**: it renders only what the backend returns for the signed-in workspace — an empty workspace shows the personalized onboarding panel (`Add your first invoice` / `Load 3 demo fixtures`), and if the API at `NEXT_PUBLIC_API_BASE_URL` is unreachable it shows an explicit error with **Retry** instead of fake rows.
   - **`/verify?case=N` — 3-Way Match Audit** — left evidence pane with the invoice + GRN-stamped challan, an animated scan sweep, colour-coded bounding boxes (`GSTIN Matched`, `HSN …`, `RECEIVED … units`, `GRN MISSING`) and hover connectors tracing each field to its paired audit card; drag-and-drop / click upload posts to `POST /api/cases/{id}/upload`; **Re-run AI Scan** calls `POST /api/cases/{id}/ingest`; **Hold & alert supplier** queues an approval draft; **View audit trail** expands the checks; right pane shows the 3 comparison cards, received-vs-shortfall bar, callout, check list and a link to the approval workbench. With no cases in the workspace it shows the **No invoice to audit yet** empty state instead of sample data.
   - **`/approvals` — HITL Approval Workbench** — petrol top bar, statutory milestone stepper (`Day 7 GRN` → `Day 25 SAP Booked` → `Day 38 Payment Run` → `Day 43 Sec 43B(h)`), deadline pill, Buyers Queue with search, editable follow-up draft (blur-reveal on queue switch, Edit/Cancel, **Approve & send email** / **Approve & generate WhatsApp link**, **Open in WhatsApp** `wa.me` link, **Reject**) and the Evidence & TReDS panel (4-item verification checklist, `Day X of N · days remaining` clock, **Download PDF dossier**, **Prepare for TReDS**). **Scan cadence** triggers the Day 7/25/38/43 follow-up scan for your workspace. An empty queue shows `<company> is ready for its first invoice` (empty workspace) or **Approval queue is clear** instead of fake drafts.
3. Legacy workspace components (Agent Activity, Integrations, Statutory Simulator) remain in `components/` and their backend APIs are unchanged; the redesigned navigation uses the four routes above.

### 5-minute demo script (redesigned UI)

1. **`/`** — scroll the landing story: hero cards converge on the `Day 38 of 45` dial, product cards dissolve into the 3-way audit portal, then the automation track and CTA banner.
2. **`/signin` → `/dashboard`** — click **Open demo** (or create an account). The workspace starts empty and personalized ("`<company> is ready — and completely private`"). Click **Load 3 demo fixtures** — the backend adds the 3 golden cases to this workspace and queues 3 follow-up drafts. KPIs settle at **₹9.53 Lakh** at risk, **1** missing GRN, **0** open disputes, **3** drafts to approve; the badge shows the active free AI provider (Gemini free tier when `GEMINI_API_KEY` is set, otherwise Local · Ollama or Offline).
3. Filter the pipeline with the pills / Buyer / Risk selects, click **Sync Tally** (toast `Tally sync complete · TALLY-SL/…`), and click **Export Evidence Pack** to open the ReportLab PDF dossier.
4. Open **`/verify?case=3`** (missing GRN) or **`/verify?case=2`** (50-unit shortfall): hover the coloured bounding boxes to trace connectors to the audit cards, open **View audit trail**, click **Re-run AI Scan**, or drop a PDF/image/`.txt` on the upload zone to attach evidence and re-run the 3-way firewall. **Hold & alert supplier** queues a follow-up draft.
5. Open **`/approvals`** — three live drafts await: Narmada Cement (Email), Kaveri Auto (WhatsApp), Suryodaya Heavy (Email). Select each to see the blur-reveal; click **Edit**, adjust the body, **Save changes** → **Open in WhatsApp** now carries the edited text as a `wa.me` link.
6. Approve the Email draft → **Approve & send email** → toast `Email approved — recorded in local outbox` (provider `mock-smtp` without SMTP), the draft flies out of the queue and the stepper advances. Approve the WhatsApp draft → **Approve & generate WhatsApp link** → toast with the `wa.me` link; **Open in WhatsApp** opens it pre-filled from your own number.
7. **Reject** a draft → toast `Draft rejected · audit trail preserved, nothing was dispatched`.
8. In the Evidence & TReDS panel, click **Download PDF dossier** (or **Prepare for TReDS**) to open the evidence pack PDF; click **Scan cadence** to run the Day 7/25/38/43 follow-up scan.
9. Return to **`/dashboard`** — the pending-approvals KPI and rows update from the live backend; any remaining drafts link straight back to **Review Draft**. Use **Account → Sign out** to end the session; signing in as another account shows a separate, empty workspace.

---

## 7. Dual-mode AI, models & reliability

`AI_MODE` (legacy alias `PAYGUARD_AI_MODE`) accepts:

| `AI_MODE` | `provider` | Behaviour |
|---|---|---|
| `local` **(default)** | `local` | Local **Ollama via LiteLLM** — `LiteLlm(model="ollama_chat/qwen3:4b")` for fast extraction/drafting and `ollama_chat/qwen3:8b` for reasoning, served from `OLLAMA_API_BASE=http://localhost:11434`. Private, no API key, no internet. `ollama/` prefix is never used (LiteLLM requires `ollama_chat/`). If Ollama is unreachable, `live_ai_enabled=false` and every action falls back to deterministic code. |
| `gemini_free` | `gemini_free` | **Google AI Studio free tier** (no credit card): `gemini-3.5-flash-lite` (fast) and `gemini-3.1-flash-lite` (reasoning) via `google-genai` / ADK. The lite reasoning model is the default because free-tier `flash` models can return transient `503`/`504` under peak demand. Calls retry with exponential backoff (`PAYGUARD_AI_RATE_LIMIT_RETRIES=3`, `PAYGUARD_AI_RATE_LIMIT_BASE_DELAY=2.0`) and fall back deterministically on timeout. Requires `GEMINI_API_KEY`. |
| `offline` | `offline` | Never calls any model. Heuristic parser, keyword triage, template drafters. Used by tests and air-gapped demos. Aliases: `none`, `deterministic`, `disabled`, `off`. |
| `auto` | `gemini_free` if `GEMINI_API_KEY` else `local` | Legacy compatibility mode. |
| `live` | `gemini_free` | Legacy alias. |

Other accepted aliases: `gemini`/`free`/`cloud` → `gemini_free`; `ollama`/`ollama_chat`/`on_prem` → `local`.

**Models & labels**

- `agents/model_factory.py` exposes `provider()`, `provider_label()`, `get_model(tier)` (returns an ADK `LiteLlm` in local mode or a Gemini ADK model in cloud mode), `structured_completion(method, tier, prompt, schema)` (provider-agnostic extraction/reasoning used by `parsing.py` and `reply_analysis.py`), `model_name(tier)`, `model_label(tier)` and `ai_info()`.
- `model_label()` is recorded in `AgentRun.model`: `ollama:qwen3:4b` / `ollama:qwen3:8b` in local mode, `gemini:<model>` in Gemini mode, `deterministic-python` for the fallback.
- **SQLite SHA-256 cache** (`agents/ai_cache.py`, WAL mode at `data/workspaces/<user-id>/ai_cache.sqlite3`, resolved through `active_ai_cache_path()`): keys are SHA-256 over scope + model + prompt; cached responses avoid repeat model calls (important for the Gemini free tier's RPM limits and for Ollama latency) and are strictly per workspace — one account can never receive another account's cached answer. Stats appear in `/api/health`, `/api/integrations` and the dashboard AI engine card.

**Bounded live calls** (`config.py`):

| Setting | Env var | Default | Purpose |
|---|---|---|---|
| `fast_call_timeout_ms` | `PAYGUARD_FAST_TIMEOUT_MS` | 15000 | Timeout for fast-tier extraction/drafting completions |
| `reasoning_call_timeout_ms` | `PAYGUARD_REASONING_TIMEOUT_MS` | 20000 | Timeout for reasoning-tier completion |
| `agent_attempt_timeout` | `PAYGUARD_AGENT_ATTEMPT_TIMEOUT` | 50 s | One ADK `Runner` attempt |
| `agent_total_timeout` | `PAYGUARD_AGENT_TOTAL_TIMEOUT` | 80 s | Whole retried ADK run budget |
| `ai_rate_limit_retries` | `PAYGUARD_AI_RATE_LIMIT_RETRIES` | 3 | Exponential-backoff retries on 429/503 (Gemini free tier) |
| `ai_rate_limit_base_delay` | `PAYGUARD_AI_RATE_LIMIT_BASE_DELAY` | 2.0 s | Base delay for the backoff (×2 per retry) |
| `ai_cache_enabled` | `PAYGUARD_AI_CACHE_ENABLED` | true | SQLite SHA-256 response cache |

**Local OCR (`agents/local_ocr.py`)**: PDFs with a text layer are read with `pypdf`; scanned PDFs (first `PAYGUARD_OCR_MAX_PDF_PAGES=3` pages, rendered via `pypdfium2` at 2.0×) and images go through **RapidOCR ONNX** (CPU, no API key, confidence filter `PAYGUARD_OCR_MIN_CONFIDENCE=0.5`). Extracted text is then structured by the configured AI provider and always cross-checked against the deterministic label parser.

**Voice notes (`agents/voice.py`)**: Telegram voice/audio files are transcribed with optional `faster-whisper` (`PAYGUARD_WHISPER_MODEL=tiny`, CPU, `int8`); if the package is not installed or transcription fails, a deterministic fallback hint is returned and the reply is triaged with the extracted facts.

Per-request override: `?live=true|false` on case action endpoints, or `"live": true|false` in request bodies. Frontend seeding passes `live: false` for instant, reproducible results; per-case actions follow the configured mode.

**Evidence & sample data integrity:** parsed fields are stored per document; the 3-way match is re-run deterministically on every ingest; expected values are never trusted from the LLM.

---

## 8. Free integrations, automation & scheduler

### 8.1 E-mail (SMTP send + IMAP inbox)

- **SMTP** (`mcp_servers/mail.py`, stdlib `smtplib`): when `smtp_configured` (host + username + password + from address), approving an EMAIL draft sends via STARTTLS/SSL (`SMTP_USE_TLS=true`, `SMTP_USE_SSL=false` by default), stores `provider="smtp"`, `transport="smtp"` and the SMTP `message_id`. Without SMTP config the legacy mock (`provider="mock-smtp"`, message `Dispatched …`) is used. An SMTP error raises before any status change, so the draft stays `PENDING_APPROVAL` (already approved drafts cannot be re-sent — 409).
- **IMAP** (`POST /api/automation/imap/poll` or the scheduled `imap_inbox_poll` job every `IMAP_POLL_MINUTES=15` when configured): fetches up to `IMAP_MAX_MESSAGES` (20) unread messages in a worker thread (`asyncio.to_thread`, so the API event loop never blocks), matches invoice number / case no / buyer AP e-mail to a case (`services/inbox.py`), stages the message in the comms store with its stable Message-ID (generated `imap-<sha1>` when the header is missing), runs reply triage (dispute/acceptance) and queues clarification drafts as `PENDING_APPROVAL` only. For testing, the endpoint accepts injected `messages[]` without touching a real mailbox.
  - **Multi-workspace routing:** a real IMAP poll fetches the unread batch once and checks every workspace. Each message goes to the single workspace with the most specific match (invoice number > case no > buyer AP e-mail). If no workspace matches, the mail is skipped and marked `\Seen`; if several workspaces tie for the best match it is **never shown to any tenant** (skipped as ambiguous, marked `\Seen`); mail arriving before any workspace exists is left untouched. Injected `messages[]` are processed strictly inside the caller's workspace.
  - **No starvation:** unmatched mail and already-processed replies are marked `\Seen` as well, so newsletters cannot fill the unread window and hide newer buyer replies.
  - **Retry without loss:** each message is triaged inside its own DB savepoint. If triage raises, that savepoint is rolled back, the staged store message is deleted, the mail is left **unseen** (never added to the mark-seen batch) and the next poll retries it; the rest of the batch still succeeds. On success the batch is flushed first and then all handled sequence numbers are flagged `\Seen` in a single IMAP session (`mark_imap_seen_many`), with a per-message fallback if the batch call fails.
  - **Duplicate text:** ThreadMessage de-duplication keys on Message-ID (not body text), so two distinct replies with identical wording are each stamped `processed` instead of overwriting one row.

### 8.2 WhatsApp via `wa.me` (no Business API)

- `agents/tools.py::generate_whatsapp_deeplink(phone, message)` normalises Indian 10-digit numbers to `91…` and returns `https://wa.me/91XXXXXXXXXX?text=<urlencoded>`.
- `POST /api/whatsapp/link` builds a link from `{phone, message}` or `{draft_id}`.
- Draft serialization (`draft_dict`) includes `whatsapp_url` for every WhatsApp draft; approving a WHATSAPP draft returns `provider="mock-whatsapp-business-api"` (legacy contract), `transport="wa.me"`, `delivery_mode="click_to_chat"` and the `whatsapp_url`.
- The approval workbench (`/approvals`) shows **[Open in WhatsApp]** (live link recomputed from your edited body) and the legacy Integrations panel retains a **wa.me link builder**.

### 8.3 Telegram bot (free, optional)

- `mcp_servers/telegram.py` wraps the Bot API (`sendMessage`, `answerCallbackQuery`, `getUpdates`, `getFile` download) with inline keyboards.
- `services/telegram_bot.py::process_telegram_update` handles:
  - Callbacks `approve:<token>:<draft_id>`, `reject:<token>:<draft_id>`, `open:<token>:<draft_id>` — routed by the 10-hex workspace token; legacy `approve:<draft_id>` is still accepted when chat binding or unique draft ownership resolves the workspace. Approve goes through the same HITL service and reports the dispatch provider (SMTP / mock / wa.me link).
  - Text `/pending` — pushes this workspace's pending draft cards with Approve/Reject/Open buttons; `approve FU-…` shortcut.
  - `/start <code>` (or `/bind <code>`) — links a private chat to the workspace whose routing code matches (the code is shown in the dashboard **Your workspace channels** card and returned by `GET /api/workspace`).
  - Document/photo uploads — downloaded, ingested into the resolved workspace's matching case (by invoice number / case no in the caption), firewall re-run.
  - Voice notes — downloaded under the workspace's `voice_notes/`, transcribed via `agents/voice.py`, then triaged as a buyer reply.
- **Workspace routing:** updates resolve their workspace in this order: explicit token in callback data / `/start <code>` / caption → chat binding → draft ownership search (callbacks) → the only workspace on the deployment. When several workspaces exist, an unlinked chat is asked to send `/start <code>` instead of guessing; chat bindings are stored per workspace and cleared by `workspaces.remove_workspace`.
- **Non-blocking:** `services/telegram_bot.py` sends replies / callback answers, downloads files, ingests documents and transcribes voice notes via `asyncio.to_thread`, so a slow Telegram call never stalls FastAPI or the scheduler. `/pending` sends the cards to the requesting `chat_id`.
- **Poll endpoint:** `POST /api/telegram/poll` tracks the confirmed Telegram `offset` (`get_poll_offset` / `set_poll_offset`), calls `getUpdates` in a worker thread and advances the offset to `max(update_id)+1` **only after** the whole batch has been processed (a crash retries instead of losing updates; a second poll with no new updates returns `count: 0`). An explicit `{"offset": <int>}` overrides for manual replay; a non-integer offset returns 400. Per-update exceptions are caught and reported (`{ok: false, error}`) while the remaining updates still run. Unconfigured → `{ok: false, configured: false, count: 0}`.
- Security: `POST /api/telegram/webhook` requires `X-Telegram-Bot-Api-Secret-Token` when `TELEGRAM_WEBHOOK_SECRET` is set (401 otherwise) and restricts chats to `TELEGRAM_ALLOWED_CHAT_IDS` / `TELEGRAM_CHAT_ID`. Local development can use `POST /api/telegram/poll` instead of a public webhook.

### 8.4 Tally Prime XML + CSV sales-register inbox

- `POST /api/integrations/sync/{case_id}` with `provider=tally_prime` posts a Tally Prime **Sales voucher XML** to `TALLY_XML_URL` (default `http://localhost:9000`) when `TALLY_ENABLED=true`; on any failure (or when disabled) it falls back to the mock ledger and records a `tally_error` note. Zoho Books continues on the mock ledger.
- **CSV inbox (one private inbox per workspace):** each workspace owns `data/workspaces/<user-id>/accounting_inbox/` (shown in the dashboard **Your workspace channels** card). The `CsvInboxWatcher` (`watchdog`, `PAYGUARD_CSV_WATCHER_ENABLED=true`) starts one observer per workspace lazily and imports new `.csv` files inside that workspace's scope only; `POST /api/integrations/accounting/import-csv` does it on demand for the caller's inbox (a `directory` outside that inbox returns 400). `PAYGUARD_ACCOUNTING_CSV_DIR` remains only a fallback for legacy/non-workspace helpers and tests. The parser (`mcp_servers/tally.py`) decodes UTF-8 (with/without BOM), UTF-16 LE/BE (with/without BOM) and falls back to cp1252, auto-detects `, ; \t |` delimiters and common header aliases (invoice no, invoice number, inv no…; case no; date; amount/value/total; party/buyer…). Rows match that workspace's cases by `case_no` or `invoice_number` and sync idempotently; processed files move to `<inbox>/processed/` (name collision → `-<uuid8>` suffix). `preview_csv_invoices` MCP tool previews without syncing. Files are listed case-insensitively (`.csv` / `.CSV`), top-level only; `~$*` Office lock files, dot-files and the `processed/` + `failed/` subfolders are ignored.
  - **Reliability (watchdog rewrite):** (1) *startup sweep* — CSVs already sitting in a workspace inbox when the API boots are imported; (2) *debounce* — `created`/`modified`/`moved` events start/restart a 0.8 s quiet window, so a file that is still being written is never read half-way; (3) *no missed drops* — a file arriving while an import is in flight triggers another pass when it finishes; (4) *retries + quarantine* — a file left over after a clean import pass (empty, header-only, unparseable) is retried every 1.5 s up to 4 attempts, then moved to `<inbox>/failed/` (collision-safe) and recorded in `last_error`; an importer exception (e.g. DB busy) never quarantines, it simply retries.
  - **Visibility:** `GET /api/automation/status` includes the caller's `csv_watcher` `{enabled, running, directory, pending_files, last_run_at, last_error, workspace_id}` plus `csv_inbox` and `telegram {routing_code, start_command, bot_configured}`; `GET /api/integrations` reports `pending_files` for the caller's inbox using the same case-insensitive listing.

### 8.5 Automation (APScheduler — no Redis, no Celery)

`backend/scheduler.py` starts an in-process `AsyncIOScheduler` in the FastAPI lifespan (and shuts it down cleanly):

| Job | Trigger | What it does |
|---|---|---|
| `daily_followup_scan` | cron at `PAYGUARD_FOLLOWUP_HOUR:PAYGUARD_FOLLOWUP_MINUTE` (default 09:00), timezone `PAYGUARD_SCHEDULER_TZ=Asia/Kolkata` | Runs **once per workspace** (each in its own `workspace_scope`): scans unpaid cases by **days since acceptance**. Day **7** → `POST_DELIVERY`, Day **25** → `MID_CYCLE`, Day **38** → `PRE_DUE_DATE`, Day **43** → `STATUTORY_THRESHOLD`. Queues milestone drafts as `PENDING_APPROVAL` in that workspace only (skips if a draft for that milestone already exists there) and pushes Telegram approval cards when configured. One workspace's failure never starves the others. |
| `daily_followup_scan_startup` | one-shot `DateTrigger`, ~2 s after the scheduler starts (removed after it fires) | **Catch-up scan** across every workspace existing at boot, if the PC/API was offline at 09:00. Safe on every boot because the scan is idempotent (a milestone that already has a draft is skipped). |
| `imap_inbox_poll` | interval every `IMAP_POLL_MINUTES` (default 15), registered only when IMAP is configured | Fetches unread buyer replies once → routes each message to exactly one workspace's case → reply triage → drafts stay pending in that workspace. |

- **Timezone-aware cadence:** the scan's default "today" comes from `services.automation._scheduler_now()` in `PAYGUARD_SCHEDULER_TZ` (Asia/Kolkata), never the host clock; Telegram card pushes inside the scan are offloaded to a worker thread (`asyncio.to_thread`).
- Manual triggers: `POST /api/automation/followups/scan` (alias `/api/automation/followup-scan`) runs for the **caller's workspace** with optional `{today, milestone, days, live, notify_telegram, force}`; `POST /api/automation/imap/poll` (alias `/api/automation/imap-poll`) either injects `messages[]` into the caller's workspace or performs one real IMAP fetch and routes mail across workspaces. Passing `days=7|25|38|43` targets that milestone; `force=true` re-drafts even if a milestone draft exists. Invalid `days` (not 7/25/38/43) returns 400.
- Status: `GET /api/automation/status` returns running state, jobs + next run times, planned cadence, configured integrations, the caller's `workspace`, `csv_inbox`, `csv_watcher` block and `telegram` routing code (`routing_code`, `start_command`); it is also embedded in `GET /api/integrations` → `automation`.
- Disable for tests/CI: `PAYGUARD_SCHEDULER_ENABLED=false`, `PAYGUARD_CSV_WATCHER_ENABLED=false`.
- **What is live out of the box vs. needs credentials:** with no optional credentials, the scheduler (per workspace) + per-workspace CSV watchers + mock SMTP/WhatsApp/accounting run live; SMTP, IMAP, Telegram and Tally XML activate as soon as their env vars are set (unconfigured endpoints answer gracefully with `configured: false` instead of erroring). This workspace has no SMTP/IMAP/Telegram/Tally credentials configured — those paths were verified with fake servers/monkeypatched transports, injected messages, per-workspace routing tests and unconfigured-path checks.
- **File-store safety on Windows:** `mcp_servers/store.py` writes JSON stores atomically using a **per-writer unique temp file** and retries `os.replace` / reads on transient `PermissionError` (OneDrive/antivirus/other process briefly holding the file), instead of failing a request or silently returning an empty store.

---

## 9. API overview (FastAPI, `/docs` for full schemas — API v1.1.0)

**Auth:** every `/api/*` route requires `Authorization: Bearer <supabase_access_token>` and operates only on the caller's workspace (`401` without/with an invalid token, `503` if `SUPABASE_URL`/`SUPABASE_ANON_KEY` are not configured), **except** `GET /api/health` (public meta; `/docs` also public) and `POST /api/telegram/webhook` (Telegram-originated; authenticated by `X-Telegram-Bot-Api-Secret-Token` + chat allowlist). `POST /api/auth/signup` is a Next.js route in the frontend, not FastAPI.

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` (`/health`) | **Public.** Status, AI mode/provider/models/reachability/cache, free stack, statutory constants |
| GET | `/api/workspace` | Caller's isolated workspace metadata: `id, email, name, company, role, telegram_code, telegram_start, telegram_bot_configured, case_count, is_empty, csv_inbox_folder` |
| GET | `/api/fixtures` | Golden fixture catalog metadata and today-relative dates |
| POST | `/api/seed` | Seed the 3 golden cases into **this workspace** (`{reset, ingest, live, fixture_ids}`); `reset: true` wipes only this workspace's cases, drafts, uploads and stores |
| GET | `/api/dashboard` | This workspace's KPIs, pipeline table rows, verdict/§43B(h) counts, as-of date, AI info, workspace info |
| GET | `/api/activity?limit=` | This workspace's agent run feed (newest first) with details |
| GET | `/api/cases` / `POST /api/cases` | List / create cases in this workspace |
| GET | `/api/cases/{id}` | Full case detail (docs, match, timeline, threads, disputes, drafts, runs) — 404 if not in this workspace |
| POST | `/api/cases/{id}/upload` | Multipart document upload into this workspace's `uploads/` (PO, CHALLAN_GRN, EWAY_BILL, TAX_INVOICE, …) — local OCR + AI extraction, optional ingest |
| POST | `/api/cases/{id}/ingest?live=` | Run `DocIngestionPipeline` (live or fallback) + deterministic 3-way firewall |
| POST | `/api/cases/{id}/analyze-reply?live=` | Optional new message + `DisputeAndAcceptanceAgent`; updates facts, dispute, status; queues clarification draft |
| POST | `/api/cases/{id}/draft-followup?live=` | `FollowUpAgent` milestone-aware draft → `PENDING_APPROVAL` (reuses existing pending draft) |
| GET | `/api/cases/{id}/evidence-pack` | Evidence Pack JSON (`?format=pdf` for the one-click ReportLab PDF) |
| GET | `/api/approvals?status=` | This workspace's drafts enriched with case/invoice/buyer info + `whatsapp_url` + `dispatch` metadata |
| POST | `/api/approvals/{draft_id}/approve` | **The only dashboard/API dispatch path.** Body `{subject?, body?, approved_by?}` → SMTP (`smtp`) or mock (`mock-smtp`) for EMAIL; `wa.me` link for WHATSAPP; 409 if already processed |
| POST | `/api/approvals/{draft_id}/reject` | Body `{reason?}` → REJECTED; 409 if already processed |
| POST | `/api/orchestrate` | `PayGuardRootAgent` — natural-language event routed to ingest / reply / follow-up / accounting within this workspace |
| POST | `/api/timeline/simulate` | Deterministic MSMED §15 / §16 / §43B(h) calculator (used by the simulator) |
| GET | `/api/integrations` | This workspace's comms & accounting MCP fabric status, transports, automation, ledgers, sync log, AI info |
| POST | `/api/integrations/sync/{case_id}` | Sync case invoice to `tally_prime` (Tally XML or mock) / `zoho_books` mock ledger (idempotent, scoped to this workspace) |
| POST | `/api/integrations/accounting/import-csv` | Import CSV sales-register files from this workspace's `accounting_inbox/` (`{directory?}` must stay inside it; 400 otherwise) |
| POST | `/api/whatsapp/link` | Build a free `wa.me` deep link from `{phone?, message?, draft_id?}` |
| POST | `/api/telegram/webhook` | Telegram Bot API webhook (not bearer-protected: `X-Telegram-Bot-Api-Secret-Token` checked, 401 on mismatch, chat allowlist enforced). Update's workspace resolved from callback token / `/start <code>` / caption / chat binding |
| POST | `/api/telegram/poll` | Local-dev helper: `getUpdates` (thread-offloaded) → process updates; persisted offset advanced only after the batch; `{offset?}` override; returns `{count, processed, offset}` |
| GET | `/api/automation/status` | APScheduler state, jobs/next runs, cadence, integration configuration, caller's `workspace`, `csv_inbox` + `csv_watcher` status, `telegram` routing code |
| POST | `/api/automation/followups/scan` (alias `/api/automation/followup-scan`) | Run the Day 7/25/38/43 scan for this workspace now (`{today?, milestone?, days?, live?, notify_telegram?, force?}`) |
| POST | `/api/automation/imap/poll` (alias `/api/automation/imap-poll`) | Injected `messages[]` → triage in the caller's workspace; real poll → fetch once and route each mail to the one matching workspace (`{messages?, limit?, unread_only?, mark_seen?, live?}`) |

**Agent runs recorded** (`/api/activity`): `DocIngestionPipeline` (ingest), `DisputeAndAcceptanceAgent` (analyze_reply / inbox triage), `FollowUpAgent` (draft_followup / cadence scan), `PayGuardRootAgent` (orchestrate), `HITLApproval` (approve_dispatch / reject_draft), `AccountingMCP` (accounting_sync). `model` is `ollama:<model>`, `gemini:<model>`, `deterministic-python`, `human-in-the-loop` or `mcp:payguard-*`.

---

## 10. Statutory logic reference

- **Acceptance anchor:** first available of `acceptance_date`, `delivery_date`, `grn_date`, `invoice_date`.
- **Effective credit days:** if `has_written_agreement`: `min(credit_days, 45)` (cap flag when capped); else `15`.
- **Due date:** acceptance anchor + effective credit days.
- **Status:** `BEFORE_DUE`, `DUE_TODAY`, `OVERDUE` (`days_overdue = as_of − due_date`), `PAID_ON_TIME`, `PAID_LATE`. A case whose active status is `CLEARED`/`SUBMITTED`/`GRN_VERIFIED`/`AP_BOOKED` flips to `OVERDUE` once the §15 due date passes (unless `PAID`).
- **§43B(h) exposure:** `WATCH` while inside the MSMED §15 window (buyer must pay by the due date to keep its §43B(h) deduction for the year); `HIGH` once overdue or paid late (deduction deferred / at risk, §16 interest accruing); `CLEARED` when paid on time.
- **§16 interest:** only eligible once the §15 due date has passed (and unpaid or paid late). `r = 3 × RBI bank rate` (default 16.5% p.a.), monthly rate `r/12`, full months `m = overdue_days // 30`, residual days `d = overdue_days % 30`:
  `interest = principal × ((1 + r/12)^m × (1 + r/365 × d) − 1)`, rounded to paise.
- **Milestones** (used by `FollowUpAgent`/templates): `POST_DELIVERY` (acceptance + 1 day), `MID_CYCLE` (half-way through the credit window), `PRE_DUE_DATE` (a few days before due), `STATUTORY_THRESHOLD` (the §15 due date / 45-day limit), plus `DISPUTE_CLARIFICATION` for evidence-backed dispute replies. The automated cadence scan maps acceptance + **7 / 25 / 38 / 43 days** to these four milestones.
- **Number & date formatting:** INR with Indian digit grouping (`₹9,53,180.00` — lakhs/crores), dates displayed `DD-MM-YYYY`.

All of the above live in `agents/tools.py` and are covered by `tests/test_deterministic.py`.

---

## 11. Tests & verification

```powershell
# Backend — 103 tests (legacy 45 + zero-cost slices 34 + automation hardening 9 + per-user workspaces 15), offline AI, no network
cd opencode\backend
$env:PYTHONUTF8 = "1"
$env:AI_MODE = "offline"
..\.venv\Scripts\python.exe -m pytest -q

# Frontend
cd ..\frontend
npm run typecheck
npm run build
```

| Suite | Tests | Coverage |
|---|---|---|
| `test_deterministic.py` | 27 | GSTIN checksums, GST math, 3-way match firewall, MSMED §15/§16/§43B(h) |
| `test_api.py` | 18 | Legacy API flows offline: seed, ingest, triage, HITL approve/reject, mock dispatch providers, accounting sync, Evidence Pack, timeline |
| `test_zero_cost_slice1.py` | 12 | AI_MODE aliases & provider resolution, offline guard, LiteLLM `ollama_chat/` route, Gemini backoff, SQLite SHA-256 cache, local OCR, voice fallback, Evidence Pack PDF, `wa.me` deep link |
| `test_zero_cost_slice2.py` | 10 | SMTP send vs mock fallback, SMTP failure keeps draft pending, WhatsApp `wa.me` dispatch, Tally XML posting + fallback, CSV parser/preview, draft serialization, accounting/inbox helpers |
| `test_zero_cost_slice3.py` | 12 | IMAP message matching + triage, follow-up cadence scan (Day 7/25/38/43), scheduler jobs/status, Telegram webhook secret + callbacks + uploads, CSV import/archive |
| `test_automation_hardening.py` | 9 | CSV watcher real-watchdog debounce (slow header→row write = one import), in-flight drop not missed, invalid file → `failed/` quarantine, UTF-16 `.CSV` + `~$` lock ignore; fake-IMAP poll batch `\Seen` in one session + draining unmatched, triage failure stays unseen and retries with no duplicate/partial rows, identical-body replies get distinct processed rows; Telegram `/poll` offset no-replay + override + 400; APScheduler startup catch-up one-shot; store `PermissionError` retry + unique tmp + read retry |
| `test_workspaces.py` | 15 | Bearer gate (401/503) + Supabase `GET /auth/v1/user` mapping/cache; single-flight verification for parallel first loads + transport retry → 503 without caching; every new workspace starts empty + personalized; cases/drafts/uploads/seeds isolated per workspace; per-workspace AI cache + comms/accounting stores; workspace-local CSV inbox; Telegram callback/command routing + multi-workspace `/start <code>` requirement; per-workspace daily scan job; IMAP mail routed to exactly one workspace / ties never leaked / untouched when no workspace exists; deleted or truncated workspace DB re-initialised without restart; concurrent first requests for a brand-new workspace initialise the schema once (single-flight lock, no `table already exists` 500) |

Verified (per-user workspaces + live AI pass):
- **103/103 pytest green** with `AI_MODE=offline` (no network), including 15/15 `test_workspaces.py` (adds concurrent single-flight token verification + transport-retry/503-no-cache coverage and single-flight schema init for a brand-new workspace's parallel first requests).
- **Frontend checks:** `npm run typecheck` (`tsc --noEmit`) exit 0; `npm run build` (Next.js 16.5.3 Turbopack) exit 0 — static `/`, `/icon.svg`, `/_not-found`; dynamic `/api/auth/signup`, `/auth/callback`, `/signin`, `/reset-password`, `/dashboard`, `/verify`, `/approvals` + Proxy.
- **Live workspace/auth browser check (headless Chrome at 1440×900 + 720×526, `%TEMP%\opencode\auth-visual-report.json`, `/signin` HTTP 200, 0 console errors, no horizontal overflow):** one-click **Open demo** → personalized empty `/dashboard` (0 invoices, no foreign data, **Your workspace channels** card with Telegram `/start <code>` + CSV inbox path) → `/verify` and `/approvals` empty states (no demo/showcase data, zero pending) → **Load 3 demo fixtures** seeds Suryodaya / Kaveri / Narmada + 3 pending drafts and hides the seed button → `/verify?case=…` live audit and `/approvals` 3-draft workbench render → AccountMenu open/Escape (focus returns) → Sign out clears cookies and redirects to `/signin`; protected `/dashboard` redirects to `/signin?next=%2Fdashboard`. At 720×526 the **Add invoice** dialog opens (prefilled supplier, privacy copy), creates a case, navigates to `/verify?case=1`, and `/dashboard` then shows 1 invoice. Demo workspace removed before/between/after runs (`cleanup.finalRemoved: true`). **First-load race hardening verified in the final run:** Supabase token verification is single-flighted per token (plus one transport retry) and workspace schema init is single-flighted per workspace, so parallel first requests on a brand-new workspace produce 0 console errors, 0 Supabase verification warnings and 0 backend 5xx responses at both viewports.
- **Live automation smoke (real uvicorn :8000, disposable Supabase users A/B with real bearer tokens, 69/69 checks, `%TEMP%\opencode\live-automation-report.json`):** `/api/auth/signup` + password grant; every new workspace starts empty & personalized; seed → 3 `PENDING_APPROVAL` drafts in A only; workspace B stays at 0 cases/0 drafts/0 syncs; approve EMAIL → `mock-smtp`, approve WHATSAPP → `wa.me` link, duplicate approve 409, reject; Tally sync + idempotent repeat + invalid provider 400; per-workspace CSV inbox drop → auto-import → archive, unparseable CSV → `failed/` quarantine; injected IMAP reply triage (SAP `5100892341`, no dispute) + replay skipped; unconfigured IMAP/Telegram poll graceful; webhook allowlist/secret; APScheduler Asia/Kolkata running; `today=2026-12-26` scan queues 0, Day-7 scan queues `POST_DELIVERY` draft for `PG-2026-002` as `PENDING_APPROVAL`, repeat scan skips, invalid `days=99` → 400; workspace B still untouched by A's scans; final reset → 3 pending drafts · 0 syncs · 0 dispatched · 0 pending CSV; test workspaces + Supabase users cleaned up.
- **Live AI smoke (`%TEMP%\opencode\live-ai-smoke.py`, disposable workspace, 18/18 checks, exit 0, cleaned up):** `/api/health` reports live Gemini free tier (fast `gemini-3.5-flash-lite`, reasoning `gemini-3.1-flash-lite`); `/api/auth/signup` → password grant → empty personalized workspace; `DocIngestionPipeline` live on all 4 documents via `gemini:gemini-3.5-flash-lite` (17.9 s, verdict `PASS`, deterministic 3-way reconciliation, per-workspace `ai_cache.sqlite3` created); `DisputeAndAcceptanceAgent` (`analyze-reply`) live via `gemini:gemini-3.1-flash-lite` (52.2 s, retried safely, SAP booking `5100892341` extracted, no dispute); `FollowUpAgent` live draft `FU-2026-0001` as `PENDING_APPROVAL`; `PayGuardRootAgent` (`/api/orchestrate`) live routed to `followup`; approval queue 1 pending; case detail carries 5 agent runs across `DocIngestionPipeline`, `DisputeAndAcceptanceAgent`, `FollowUpAgent`, `PayGuardRootAgent`. (`gemini-3.5-flash` as reasoning was probed and rejected for this workspace: free-tier `504`/`503` under peak demand; lite reasoning stayed responsive.)
- **Free-tier model note:** `gemini-3.5-flash-lite` (fast extraction/drafting) and `gemini-3.1-flash-lite` (reasoning) are the defaults in `backend/.env`, `backend/.env.example` and `config.py`; extraction/reasoning still retry with exponential backoff and reconcile deterministically if a model fails.
- **UI stack free:** only open-source packages — `gsap` + `@gsap/react`, `lenis`, `motion` (`motion/react`), `lucide-react`, Tailwind v4, `next/font/google` (Plus Jakarta Sans + JetBrains Mono). No paid UI libraries, APIs or subscriptions.
- **Local stack probes:** `LiteLlm(model="ollama_chat/qwen3:4b")` completion through LiteLLM, RapidOCR CPU text extraction, SQLite cache hit/miss.
- **Earlier end-to-end UI pass (pre-isolation redesign, flows still valid):** landing scenes + footer, reduced-motion fallbacks; dashboard KPIs/filters/`Sync Tally`/evidence-pack PDF (HTTP 200 `application/pdf`); `/verify?case=2` scan boxes, hover connectors, audit-trail expansion, `Hold & alert supplier`, `Re-run AI Scan`; `/approvals` blur-reveal switching, Edit/Save updating the `wa.me` link, `Approve & send email` (mock-smtp), `Approve & generate WhatsApp link`, `Reject`, `Scan cadence`, PDF dossier download — 0 application console errors.
- **Blocked by missing credentials:** no SMTP/IMAP/Telegram/Tally credentials exist in this environment, so those live transports are validated via fake servers/monkeypatched transports, injected messages, real-watchdog temp folders and unconfigured-path responses; Supabase built-in email is rate-limited (429), so recovery/magic-link mail needs custom SMTP in Supabase Auth (signup with service-role pre-confirm avoids it).

---

## 12. Production notes (what to swap when moving beyond the demo)

- **Database:** each user's workspace defaults to its own SQLite file at `backend/data/workspaces/<user-id>/payguard.db` (plus per-workspace JSON stores, uploads and AI cache) — fine for a single-node pilot. Set `PAYGUARD_DATABASE_URL=postgresql+asyncpg://…` to use Postgres (models use portable SQLAlchemy 2.x types); note that workspace JSON stores, uploads, CSV inboxes and `ai_cache.sqlite3` still live on the local disk, so for horizontal scaling move them to shared storage (e.g. Supabase Storage / Postgres) as well. For multiple workers, run APScheduler and the per-workspace CSV watchers in a single dedicated worker/leader or use a shared job store, and point IMAP polling at that one leader so mail is routed once.
- **Auth & isolation:** Supabase Auth gates the Next.js workspace routes, and the FastAPI backend independently verifies the Supabase access token (`Authorization: Bearer …` via `GET /auth/v1/user`, anon key only) on every workspace route through `require_workspace` → `data/workspaces/<user-id>/` (§3 "Per-user workspaces"). The backend never trusts a client-supplied workspace or user id. For production, prefer `supabase.auth.getUser()`-style online checks or asymmetric JWT verification with short cache TTL (`PAYGUARD_AUTH_CACHE_TTL_S`, default 30 s); `approved_by` can be stamped from the verified token server-side instead of the request body. Keep the Telegram webhook secret + allowlist strict. For a public deployment remove `SUPABASE_SERVICE_ROLE_KEY` from the demo signup route (or gate it with invites/CAPTCHA/rate limiting) and configure custom SMTP in Supabase Auth so recovery/magic-link mail isn't rate-limited.
- **Secrets:** move `SMTP_PASSWORD`, `IMAP_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `GEMINI_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY` into OS keychain / secret manager; `.env` / `.env.local` are git-ignored by convention. Never prefix the service-role key with `NEXT_PUBLIC_`.
- **Telegram webhook:** expose the backend over HTTPS (reverse proxy / tunnel) and register `setWebhook` with `secret_token=TELEGRAM_WEBHOOK_SECRET`; otherwise use the poll endpoint.
- **Tally / Zoho:** the Tally XML gateway targets a local Tally Prime instance (port 9000); for Zoho Books replace the mock ledger generator in `mcp_servers/accounting_mcp.py` with Zoho REST calls while keeping the same tool contract.
- **WhatsApp:** `wa.me` is click-to-chat by design (zero cost, no template approval). If you later adopt the official WhatsApp Business Cloud API, keep `approve_and_dispatch` as the single dispatch gate.
- **RBI bank rate:** update `RBI_BANK_RATE` when notified (currently 5.50%).
- **Observability:** every agent/HITL/MCP decision already emits an `AgentRun`; forward to your log/audit store.
- **Uploads:** PDFs/images are processed locally (pypdf + RapidOCR) and optionally sent to the configured model provider; keep `python-multipart` and request-size limits in mind for large files. For scanned invoices in Indian languages, RapidOCR handles English + Devanagari text.
