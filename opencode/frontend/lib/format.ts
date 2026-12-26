// Display helpers: status metadata, labels and date / number formatting.

import { aiProvider, type AIInfo } from "./types";

export interface BadgeMeta {
  label: string;
  badge: string;
  dot: string;
}

export const STATUS_META: Record<string, BadgeMeta> = {
  CLEARED: {
    label: "Cleared",
    badge: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    dot: "bg-emerald-500",
  },
  AP_BOOKED: {
    label: "AP Booked",
    badge: "bg-sky-50 text-sky-700 ring-sky-200",
    dot: "bg-sky-500",
  },
  GRN_VERIFIED: {
    label: "GRN Verified",
    badge: "bg-cyan-50 text-cyan-700 ring-cyan-200",
    dot: "bg-cyan-500",
  },
  SUBMITTED: {
    label: "Submitted",
    badge: "bg-indigo-50 text-indigo-700 ring-indigo-200",
    dot: "bg-indigo-500",
  },
  BLOCKED: {
    label: "Firewall Blocked",
    badge: "bg-rose-50 text-rose-700 ring-rose-200",
    dot: "bg-rose-500",
  },
  DISPUTE_FLAGGED: {
    label: "Dispute Flagged",
    badge: "bg-amber-50 text-amber-800 ring-amber-200",
    dot: "bg-amber-500",
  },
  OVERDUE: {
    label: "Overdue · §16",
    badge: "bg-red-50 text-red-700 ring-red-200",
    dot: "bg-red-500",
  },
  DRAFT: {
    label: "Draft",
    badge: "bg-slate-100 text-slate-600 ring-slate-200",
    dot: "bg-slate-400",
  },
  PAID: {
    label: "Paid",
    badge: "bg-emerald-100 text-emerald-800 ring-emerald-300",
    dot: "bg-emerald-600",
  },
  OPEN: {
    label: "Open",
    badge: "bg-amber-50 text-amber-800 ring-amber-200",
    dot: "bg-amber-500",
  },
  RESOLVED: {
    label: "Resolved",
    badge: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    dot: "bg-emerald-500",
  },
};

export function statusMeta(status: string | null | undefined): BadgeMeta {
  if (!status) return { label: "Unknown", badge: "bg-slate-100 text-slate-600 ring-slate-200", dot: "bg-slate-400" };
  return (
    STATUS_META[status] ?? {
      label: titleCase(status),
      badge: "bg-slate-100 text-slate-600 ring-slate-200",
      dot: "bg-slate-400",
    }
  );
}

export function riskMeta(risk: string | null | undefined): BadgeMeta {
  switch ((risk || "").toUpperCase()) {
    case "HIGH":
      return { label: "§43B(h) High risk", badge: "bg-red-50 text-red-700 ring-red-200", dot: "bg-red-500" };
    case "WATCH":
      return { label: "§43B(h) Watch", badge: "bg-amber-50 text-amber-800 ring-amber-200", dot: "bg-amber-500" };
    case "CLEARED":
      return { label: "§43B(h) Protected", badge: "bg-emerald-50 text-emerald-700 ring-emerald-200", dot: "bg-emerald-500" };
    default:
      return { label: "§43B(h) —", badge: "bg-slate-100 text-slate-500 ring-slate-200", dot: "bg-slate-400" };
  }
}

export function verdictMeta(verdict: string | null | undefined): BadgeMeta {
  switch (verdict) {
    case "PASS":
      return { label: "PASS", badge: "bg-emerald-50 text-emerald-700 ring-emerald-200", dot: "bg-emerald-500" };
    case "FAIL":
      return { label: "FAIL", badge: "bg-rose-50 text-rose-700 ring-rose-200", dot: "bg-rose-500" };
    default:
      return { label: "Pending", badge: "bg-slate-100 text-slate-600 ring-slate-200", dot: "bg-slate-400" };
  }
}

export function draftStatusMeta(status: string | null | undefined): BadgeMeta {
  switch (status) {
    case "PENDING_APPROVAL":
      return { label: "Pending approval", badge: "bg-amber-50 text-amber-800 ring-amber-200", dot: "bg-amber-500" };
    case "SENT":
      return { label: "Sent", badge: "bg-emerald-50 text-emerald-700 ring-emerald-200", dot: "bg-emerald-500" };
    case "REJECTED":
      return { label: "Rejected", badge: "bg-rose-50 text-rose-700 ring-rose-200", dot: "bg-rose-500" };
    default:
      return { label: titleCase(status || "unknown"), badge: "bg-slate-100 text-slate-600 ring-slate-200", dot: "bg-slate-400" };
  }
}

const DISPUTE_LABELS: Record<string, string> = {
  QUALITY_HOLD: "Quality hold",
  QUALITY_ISSUE: "Quality issue",
  QUANTITY_SHORTFALL: "Quantity shortfall",
  SHORT_RECEIPT: "Short receipt",
  DAMAGE_IN_TRANSIT: "Damage in transit",
  RATE_DISPUTE: "Rate dispute",
  PRICE_MISMATCH: "Price mismatch",
  TAX_DISCREPANCY: "Tax discrepancy",
  GRN_NOT_RAISED: "GRN not raised",
  GRN_DELAY: "GRN delay",
  PAYMENT_DELAY: "Payment delay",
  DEDUCTION: "Deduction claimed",
  SHORT_PAYMENT: "Short payment",
  DOCUMENT_MISSING: "Document missing",
};

export function disputeKindLabel(kind: string | null | undefined): string {
  if (!kind) return "—";
  return DISPUTE_LABELS[kind.toUpperCase()] ?? titleCase(kind);
}

export function milestoneLabel(m: string | null | undefined): string {
  switch ((m || "").toUpperCase()) {
    case "POST_DELIVERY":
      return "Post-delivery";
    case "MID_CYCLE":
      return "Mid-cycle";
    case "PRE_DUE_DATE":
      return "Pre-due date";
    case "STATUTORY_THRESHOLD":
      return "Statutory threshold";
    case "DISPUTE_CLARIFICATION":
      return "Dispute clarification";
    case "AUTO":
      return "Auto (recommended)";
    default:
      return m ? titleCase(m) : "—";
  }
}

export function milestoneDescription(m: string | null | undefined): string {
  switch ((m || "").toUpperCase()) {
    case "POST_DELIVERY":
      return "Confirm receipt, GRN and E-way bill matching after delivery.";
    case "MID_CYCLE":
      return "Check AP booking status halfway through the credit window.";
    case "PRE_DUE_DATE":
      return "Gentle reminder ahead of the MSMED §15 due date.";
    case "STATUTORY_THRESHOLD":
      return "Firm §15/§16 demand with statutory interest computation.";
    case "DISPUTE_CLARIFICATION":
      return "Evidence-backed clarification on the flagged buyer dispute.";
    default:
      return "";
  }
}

export function channelLabel(ch: string | null | undefined): string {
  switch ((ch || "").toUpperCase()) {
    case "EMAIL":
      return "Email";
    case "WHATSAPP":
      return "WhatsApp";
    default:
      return ch || "—";
  }
}

export function agentLabel(name: string | null | undefined): string {
  switch (name) {
    case "DocIngestionPipeline":
      return "Doc Ingestion Pipeline";
    case "DisputeAndAcceptanceAgent":
      return "Dispute & Acceptance Agent";
    case "FollowUpAgent":
      return "Follow-up Agent";
    case "PayGuardRootAgent":
      return "PayGuard Root Agent";
    case "HITLApproval":
      return "HITL Approval Gate";
    case "AccountingMCP":
      return "Accounting MCP";
    default:
      return name || "Agent";
  }
}

export function modeLabel(mode: string | null | undefined): string {
  if (mode === "live") return "Live AI";
  if (mode === "deterministic") return "Deterministic";
  return mode || "—";
}

export function modelLabel(model: string | null | undefined): string {
  if (!model) return "—";
  if (model === "deterministic-python") return "Deterministic Python";
  if (model.startsWith("gemini:")) return `Gemini · ${model.slice("gemini:".length)}`;
  if (model.startsWith("ollama:")) return `Ollama · ${model.slice("ollama:".length)}`;
  if (model.startsWith("ollama_chat/")) return `Ollama · ${model.slice("ollama_chat/".length)}`;
  if (model.startsWith("heuristic+")) return `Heuristic · ${model.slice("heuristic+".length)}`;
  return model;
}

// ── Free-stack helpers ───────────────────────────────────────────────
export interface AiBadgeInfo {
  label: string;
  tone: "emerald" | "amber" | "rose" | "sky";
  title: string;
}

/** Human-readable badge for the zero-cost AI engine (Local Ollama / Gemini free tier / Offline). */
export function aiBadge(ai: AIInfo | null | undefined): AiBadgeInfo {
  if (!ai) return { label: "Connecting…", tone: "amber", title: "Waiting for /api/health" };
  const provider = aiProvider(ai);
  const models = `fast=${ai.fast_model || "—"} · reasoning=${ai.reasoning_model || "—"}`;
  if (provider === "offline" || ai.mode === "offline") {
    return {
      label: "Offline · deterministic",
      tone: "amber",
      title: `PAYGUARD_AI_MODE=${ai.mode} — deterministic Python engine only. Set AI_MODE=local (Ollama) or AI_MODE=gemini_free.`,
    };
  }
  if (provider === "local") {
    const down = ai.ollama_reachable === false || !ai.live_ai_enabled;
    return {
      label: down ? "Local · Ollama (offline fallback)" : "Local · Ollama",
      tone: down ? "amber" : "emerald",
      title: `AI_MODE=${ai.mode} · LiteLLM ollama_chat route · ${models}${down ? ` · Ollama not reachable at ${ai.ollama_api_base || "http://localhost:11434"}` : ""}`,
    };
  }
  const configured = ai.live_ai_enabled;
  return {
    label: configured ? "Gemini free tier" : "Gemini free · key missing",
    tone: configured ? "emerald" : "amber",
    title: `AI_MODE=${ai.mode} · Google AI Studio free tier · ${models}${configured ? "" : " · GEMINI_API_KEY not configured"}`,
  };
}

/** Mirror of the backend `generate_whatsapp_deeplink` for live previews of edited WhatsApp drafts. */
export function buildWhatsAppLink(phone: string | null | undefined, message: string | null | undefined): string | null {
  let digits = String(phone || "").replace(/\D/g, "");
  if (digits.startsWith("00")) digits = digits.slice(2);
  if (digits.startsWith("0") && digits.length === 11) digits = digits.slice(1);
  if (!digits) return null;
  if (digits.length === 10) digits = `91${digits}`;
  const text = String(message || "").trim();
  const base = `https://wa.me/${digits}`;
  return text ? `${base}?text=${encodeURIComponent(text)}` : base;
}

export function actionLabel(action: string | null | undefined): string {
  if (!action) return "Run";
  return action
    .split("_")
    .map((x) => x.charAt(0).toUpperCase() + x.slice(1))
    .join(" ");
}

export function docTypeLabel(docType: string | null | undefined): string {
  switch ((docType || "").toUpperCase()) {
    case "PO":
      return "Purchase Order";
    case "CHALLAN_GRN":
      return "Delivery Challan / GRN";
    case "CHALLAN":
      return "Delivery Challan";
    case "EWAY_BILL":
      return "E-Way Bill";
    case "TAX_INVOICE":
      return "Tax Invoice";
    case "OTHER":
      return "Other Document";
    default:
      return titleCase(docType || "Document");
  }
}

export function titleCase(value: string): string {
  return value
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

// ── Numbers & dates ──────────────────────────────────────────────────
export function formatNumberIN(value: number | null | undefined, maxFraction = 2): string {
  if (value == null || Number.isNaN(Number(value))) return "—";
  return new Intl.NumberFormat("en-IN", {
    maximumFractionDigits: maxFraction,
    minimumFractionDigits: 0,
  }).format(Number(value));
}

export function formatInr(value: number | null | undefined): string {
  if (value == null || Number.isNaN(Number(value))) return "—";
  return `₹${new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(value))}`;
}

export function formatQty(value: number | null | undefined): string {
  if (value == null) return "—";
  const n = Number(value);
  return Number.isInteger(n) ? n.toLocaleString("en-IN") : n.toLocaleString("en-IN", { maximumFractionDigits: 3 });
}

function parseIso(value: string | null | undefined): Date | null {
  if (!value) return null;
  // Date-only strings are treated as local dates to avoid timezone drift.
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (dateOnly) {
    return new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]));
  }
  // Backend `_in` fields use DD-MM-YYYY (India display format).
  const dmy = /^(\d{2})-(\d{2})-(\d{4})$/.exec(value);
  if (dmy) {
    return new Date(Number(dmy[3]), Number(dmy[2]) - 1, Number(dmy[1]));
  }
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatDateTime(value: string | null | undefined): string {
  const d = parseIso(value);
  if (!d) return "—";
  const date = new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" }).format(d);
  const time = new Intl.DateTimeFormat("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false }).format(d);
  return `${date} · ${time}`;
}

export function formatShortDate(value: string | null | undefined): string {
  const d = parseIso(value);
  if (!d) return "—";
  return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" }).format(d);
}

export function timeAgo(value: string | null | undefined): string {
  const d = parseIso(value);
  if (!d) return "—";
  const diffMs = Date.now() - d.getTime();
  const sec = Math.round(diffMs / 1000);
  if (sec < 10) return "just now";
  if (sec < 60) return `${sec}s ago`;
  const min = Math.round(sec / 60);
  if (min < 60) return `${min}m ago`;
  const hr = Math.round(min / 60);
  if (hr < 24) return `${hr}h ago`;
  const days = Math.round(hr / 24);
  if (days < 30) return `${days}d ago`;
  return formatShortDate(value);
}

export function shortHash(hash: string | null | undefined, len = 10): string {
  if (!hash) return "—";
  return hash.length > len ? `${hash.slice(0, len)}…` : hash;
}

export function daysLabel(days: number | null | undefined): string {
  if (days == null) return "—";
  if (days === 0) return "today";
  return `${Math.abs(days)}d`;
}

export function clamp(n: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, n));
}

export function errorMessage(err: unknown): string {
  if (err instanceof Error) return err.message;
  return String(err);
}

export function formatDuration(ms: number | null | undefined): string {
  if (!ms || ms <= 0) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

export function todayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}
