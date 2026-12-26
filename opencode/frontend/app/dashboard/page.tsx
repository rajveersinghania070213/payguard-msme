"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { animate, motion, useReducedMotion } from "motion/react";
import {
  ArrowRight,
  ArrowUpRight,
  ChevronDown,
  Copy,
  Download,
  FileWarning,
  Loader2,
  MessagesSquare,
  Plus,
  RefreshCw,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Wallet,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { NewInvoiceDialog, type NewInvoiceCreatedInfo } from "@/components/NewInvoiceDialog";
import { useAuth } from "@/components/auth/AuthProvider";
import { SpotlightCard } from "@/components/SpotlightCard";
import { Sparkline } from "@/components/Sparkline";
import { ToastStack, useToasts } from "@/components/Toast";
import { api, openEvidencePack } from "@/lib/api";
import { companyLabel } from "@/lib/auth";
import type { CaseCard, Dashboard, Health, WorkspaceInfo } from "@/lib/types";
import { aiBadge, errorMessage, formatShortDate, milestoneLabel } from "@/lib/format";

/* ──────────────────────────  view models  ────────────────────────── */

type FilterKey = "all" | "missing_grn" | "at_risk" | "disputes" | "pending" | "cleared";

interface Row {
  id: number;
  isLive: boolean;
  buyer: string;
  initials: string;
  invoiceNo: string;
  poNo: string;
  value: number;
  day: number;
  risk: string | null;
  status: string;
  pendingDrafts: number;
  grnMissing: boolean;
  disputeKind: string | null;
  milestone: string | null;
  verdict: string | null;
  sub: string;
}

const AVATAR_TONES = [
  "bg-steel-soft text-steel ring-steel/20",
  "bg-pine-soft text-pine ring-pine/20",
  "bg-copper-soft text-copper ring-copper/20",
  "bg-champagne-soft text-ochre ring-ochre/20",
  "bg-petrol text-champagne ring-petrol/20",
];

function initialsOf(name: string): string {
  const words = name
    .replace(/[^A-Za-z ]/g, " ")
    .split(/\s+/)
    .filter((w) => w && !["ltd", "limited", "pvt", "private"].includes(w.toLowerCase()));
  const a = (words[0]?.[0] ?? name[0] ?? "P").toUpperCase();
  const b = (words[1]?.[0] ?? words[0]?.[1] ?? "G").toUpperCase();
  return `${a}${b}`;
}

function rowFromCase(c: CaseCard): Row {
  const day = Math.max(0, Math.min(99, c.timeline?.days_since_acceptance ?? 0));
  return {
    id: c.id,
    isLive: true,
    buyer: c.buyer_name,
    initials: initialsOf(c.buyer_name),
    invoiceNo: c.invoice_number,
    poNo: c.po_number,
    value: c.total_value,
    day,
    risk: c.risk_43bh,
    status: c.status,
    pendingDrafts: c.pending_drafts ?? 0,
    grnMissing: c.grn_missing,
    disputeKind: c.dispute_kind,
    milestone: c.recommended_milestone,
    verdict: c.match_verdict,
    sub: `${c.case_no}${c.recommended_milestone ? ` · ${milestoneLabel(c.recommended_milestone)}` : ""}`,
  };
}

function compactInr(n: number): string {
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(2)} Lakh`;
  return `₹${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(n)}`;
}

function wholeInr(n: number): string {
  return `₹${new Intl.NumberFormat("en-IN", { maximumFractionDigits: Number.isInteger(n) ? 0 : 2 }).format(n)}`;
}

function matchesTab(row: Row, key: FilterKey): boolean {
  switch (key) {
    case "all":
      return true;
    case "missing_grn":
      return row.grnMissing;
    case "at_risk":
      return row.risk === "HIGH" || row.risk === "WATCH" || row.status === "OVERDUE" || row.day >= 38;
    case "disputes":
      return !!row.disputeKind || row.status === "DISPUTE_FLAGGED";
    case "pending":
      return row.pendingDrafts > 0;
    case "cleared":
      return row.status === "CLEARED" || row.status === "PAID" || row.risk === "CLEARED";
  }
}

function statusTag(row: Row): { label: string; cls: string } {
  const status = (row.status || "").toUpperCase();
  if (row.disputeKind || status === "DISPUTE_FLAGGED") return { label: "Dispute Hold", cls: "bg-brick-soft text-brick" };
  if (row.grnMissing) return { label: "Missing GRN", cls: "bg-champagne-soft text-ochre" };
  if (row.risk?.toUpperCase() === "HIGH" || status === "OVERDUE") return { label: "§43B(h) Risk", cls: "bg-brick-soft text-brick" };
  if (status === "BLOCKED" || row.verdict === "FAIL") return { label: "Firewall Blocked", cls: "bg-brick-soft text-brick" };
  if (status === "AP_BOOKED") return { label: "Payment Run", cls: "bg-pine-soft text-pine" };
  if (status === "GRN_VERIFIED" || status === "SUBMITTED") return { label: "GRN Verified", cls: "bg-pine-soft text-pine" };
  if (status === "CLEARED" || status === "PAID" || row.risk?.toUpperCase() === "CLEARED") return { label: "Cleared", cls: "bg-pine-soft text-pine" };
  if (status === "DRAFT") return { label: "Draft", cls: "bg-canvas text-ink-muted" };
  return { label: status ? status.replace(/_/g, " ") : "In review", cls: "bg-canvas text-ink-muted" };
}

function actionFor(row: Row): { label: string; kind: "approvals" | "verify" | "nudge" } {
  if (row.pendingDrafts > 0) return { label: "Review Draft", kind: "approvals" };
  if (row.disputeKind || row.status === "DISPUTE_FLAGGED") return { label: "Review Counter", kind: "verify" };
  if (row.risk?.toUpperCase() === "HIGH" || row.status === "OVERDUE") return { label: "Review Draft", kind: "approvals" };
  if (row.status === "BLOCKED") return { label: "Open Audit", kind: "verify" };
  if (row.grnMissing || row.status === "DRAFT") return { label: "Draft Nudge", kind: "nudge" };
  return { label: "Send Nudge", kind: "nudge" };
}

/* ──────────────────────────  motion helpers  ────────────────────────── */

function Counter({
  value,
  format,
  delay = 0,
  className = "",
}: {
  value: number;
  format: (n: number) => string;
  delay?: number;
  className?: string;
}) {
  const reduce = useReducedMotion();
  const [val, setVal] = useState(reduce ? value : 0);

  useEffect(() => {
    if (reduce) {
      setVal(value);
      return;
    }
    const controls = animate(0, value, {
      duration: 1.15,
      delay,
      ease: "easeOut",
      onUpdate: (v) => setVal(v),
    });
    return () => controls.stop();
  }, [value, delay, reduce]);

  return <span className={`font-mono tabular-nums ${className}`}>{format(val)}</span>;
}

function DayCapsule({ day, delay = 0 }: { day: number; delay?: number }) {
  const pct = Math.min(100, Math.max(5, (day / 45) * 100));
  const late = day >= 40;
  const gradient = late
    ? "bg-[linear-gradient(90deg,#B7791F_0%,#C25E32_55%,#B83B48_100%)]"
    : day >= 28
      ? "bg-[linear-gradient(90deg,#146664_0%,#B7791F_70%,#C25E32_100%)]"
      : "bg-[linear-gradient(90deg,#0C353C_0%,#146664_100%)]";
  return (
    <div className="min-w-[150px]">
      <div className="flex items-center justify-between gap-2">
        <span className={`font-mono text-[10.5px] font-semibold tabular-nums ${late ? "text-brick" : "text-petrol"}`}>
          Day {day} <span className="text-ink-subtle">/ 45</span>
        </span>
        {late && <span className="font-mono text-[9.5px] font-bold uppercase tracking-wide text-copper">near limit</span>}
      </div>
      <div className="relative mt-1.5 h-2 w-full rounded-full bg-canvas">
        <motion.div
          className={`h-full rounded-full ${gradient}`}
          initial={{ width: 0 }}
          animate={{ width: `${pct}%` }}
          transition={{ duration: 0.9, delay, ease: [0.22, 1, 0.36, 1] }}
        />
        <span className="absolute left-[33.33%] top-1/2 h-2.5 w-px -translate-y-1/2 bg-petrol/20" title="Day 15" />
        {day >= 38 && (
          <span className="absolute top-1/2 h-2.5 w-2.5 -translate-y-1/2 rounded-full border-2 border-white bg-copper shadow-sm" style={{ left: `calc(${pct}% - 5px)` }} />
        )}
      </div>
    </div>
  );
}

/* ──────────────────────────  page  ────────────────────────── */

const TABS: { key: FilterKey; label: string }[] = [
  { key: "all", label: "All Invoices" },
  { key: "missing_grn", label: "Missing GRN" },
  { key: "at_risk", label: "At Risk" },
  { key: "disputes", label: "Disputes" },
  { key: "pending", label: "Pending HITL" },
  { key: "cleared", label: "Cleared" },
];

const BADGE_TONES: Record<string, string> = {
  emerald: "border-pine/25 bg-pine-soft text-pine",
  amber: "border-ochre/25 bg-champagne-soft text-ochre",
  rose: "border-brick/25 bg-brick-soft text-brick",
  sky: "border-steel/25 bg-steel-soft text-steel",
};

export default function DashboardPage() {
  const { user } = useAuth();
  const router = useRouter();
  const { toasts, push, dismiss } = useToasts();
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [workspaceInfo, setWorkspaceInfo] = useState<WorkspaceInfo | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [live, setLive] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<FilterKey>("all");
  const [buyerFilter, setBuyerFilter] = useState("all");
  const [riskFilter, setRiskFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [newInvoiceOpen, setNewInvoiceOpen] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    const [d, h, w] = await Promise.allSettled([api.dashboard(), api.health(), api.workspace()]);
    if (d.status === "fulfilled") {
      setDashboard(d.value);
      setLive(true);
      setLoadError(null);
    } else {
      setDashboard(null);
      setLive(false);
      setLoadError(errorMessage(d.reason));
    }
    setHealth(h.status === "fulfilled" ? h.value : null);
    setWorkspaceInfo(w.status === "fulfilled" ? w.value.workspace : null);
    setLoading(false);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const rows = useMemo<Row[]>(
    () => (dashboard ? dashboard.pipeline.map(rowFromCase) : []),
    [dashboard],
  );

  const workspace = workspaceInfo ?? dashboard?.workspace;
  const workspaceName = workspace?.company || user.company || companyLabel(user);

  const buyers = useMemo(() => Array.from(new Set(rows.map((r) => r.buyer))), [rows]);

  const tabCounts = useMemo(() => {
    const counts: Record<FilterKey, number> = { all: rows.length, missing_grn: 0, at_risk: 0, disputes: 0, pending: 0, cleared: 0 };
    for (const r of rows) {
      (["missing_grn", "at_risk", "disputes", "pending", "cleared"] as FilterKey[]).forEach((k) => {
        if (matchesTab(r, k)) counts[k] += 1;
      });
    }
    return counts;
  }, [rows]);

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (!matchesTab(r, filter)) return false;
      if (buyerFilter !== "all" && r.buyer !== buyerFilter) return false;
      if (riskFilter === "high" && r.risk?.toUpperCase() !== "HIGH") return false;
      if (riskFilter === "watch" && r.risk?.toUpperCase() !== "WATCH") return false;
      if (riskFilter === "cleared" && r.risk?.toUpperCase() !== "CLEARED") return false;
      if (q) {
        const hay = `${r.buyer} ${r.invoiceNo} ${r.poNo} ${r.sub}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [rows, filter, buyerFilter, riskFilter, search]);

  const kpi = {
    atRisk: dashboard?.total_at_risk ?? 0,
    missingGrn: dashboard?.missing_grn_count ?? 0,
    openDisputes: dashboard?.open_disputes_count ?? 0,
    pending: dashboard?.pending_approvals_count ?? 0,
    cases: dashboard?.case_count ?? 0,
    buyers: buyers.length,
  };
  const isEmptyWorkspace = !!dashboard && rows.length === 0;
  const trend = (values: number[]) => (isEmptyWorkspace ? [0, 0, 0, 0, 0, 0, 0, 0, 0] : values);

  const badge = health?.ai
    ? aiBadge(health.ai)
    : { label: live ? "Connecting…" : "Offline · backend unreachable", tone: "amber", title: "Backend unreachable at http://127.0.0.1:8000" };

  const activeAi = health?.ai;
  const asOf = dashboard?.as_of || new Date().toISOString().slice(0, 10);

  async function handleSeed() {
    if (rows.length > 0) {
      push("info", "Workspace already has invoices", "Demo fixtures can only be loaded into an empty workspace.");
      return;
    }
    setBusy("seed");
    try {
      const res = await api.seed({ reset: false, ingest: true, live: false });
      let queued = 0;
      for (const [i, seeded] of (res.seeded ?? []).entries()) {
        try {
          const out = await api.draftFollowup(seeded.id, { channel: i === 1 ? "WHATSAPP" : "EMAIL" }, false);
          if (out.draft) queued += 1;
        } catch {
          /* keep the seed resilient if one draft cannot be composed */
        }
      }
      push(
        "success",
        "Demo fixtures loaded into your workspace",
        `3 sample MSMED cases added to this workspace only · ${queued} follow-up draft${queued === 1 ? "" : "s"} queued for HITL approval.`,
      );
      await load();
    } catch (err) {
      push("error", "Could not load demo fixtures", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleSyncTally() {
    const first = rows[0];
    if (!first) {
      push("info", "No invoices to sync", "Add an invoice to your workspace first.");
      return;
    }
    setBusy("tally");
    try {
      const res = await api.syncAccounting(first.id, "tally_prime");
      push("success", "Tally sync complete", `${first.invoiceNo} → ${res.result.provider} · ${res.result.voucher_no}`);
      await load();
    } catch (err) {
      push("error", "Tally sync failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleEvidencePack() {
    const target = filteredRows[0] ?? rows[0];
    if (!target) {
      push("info", "No invoices yet", "Add an invoice to generate an evidence dossier.");
      return;
    }
    setBusy("evidence");
    try {
      await openEvidencePack(target.id, "pdf", "open");
      push("success", "Evidence Pack PDF opened", `${target.invoiceNo} · documents, 3-way match, §43B(h)/§16 workings`);
    } catch (err) {
      push("error", "Could not open evidence pack", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  function handleInvoiceCreated(caseId: number, info: NewInvoiceCreatedInfo) {
    setNewInvoiceOpen(false);
    if (info.uploadError) {
      push(
        "info",
        "Invoice created — document upload needs attention",
        `${info.uploadError} Open the case to attach the PO, GRN and tax invoice.`,
      );
    } else {
      push(
        "success",
        info.uploaded ? "Invoice created & documents verified" : "Invoice created in your workspace",
        info.uploaded
          ? `${info.uploaded} document${info.uploaded === 1 ? "" : "s"} uploaded${info.ingestVerdict ? ` · 3-way verdict ${info.ingestVerdict}` : ""}.`
          : "Attach the PO, GRN and tax invoice to run the 3-way match.",
      );
    }
    void load();
    router.push(`/verify?case=${caseId}`);
  }

  async function handleNudge(row: Row) {
    setBusy(`nudge-${row.id}`);
    try {
      const res = await api.draftFollowup(
        row.id,
        { milestone: row.milestone ?? undefined, channel: "EMAIL" },
        false,
      );
      if (res.draft) {
        push("success", `Draft ${res.draft.draft_id} queued`, `${row.buyer} · PENDING_APPROVAL · nothing sends without your approval.`);
      } else {
        push("info", "Draft already pending", "An approval-queue draft already exists for this milestone.");
      }
      await load();
    } catch (err) {
      push("error", "Could not queue draft", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function copyValue(value: string, label: string) {
    try {
      await navigator.clipboard.writeText(value);
      push("success", "Copied", `${label} copied to clipboard.`);
    } catch {
      push("info", label, value);
    }
  }

  return (
    <AppShell
      activeNav="Dashboard"
      breadcrumb={`${workspaceName} / Prevention Pipeline`}
      search={search}
      onSearchChange={setSearch}
    >
      <div className="space-y-5">
        {/* Page heading */}
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.2em] text-copper">
              {workspaceName} · Private workspace
            </p>
            <h1 className="mt-1.5 font-display text-[28px] font-extrabold leading-tight tracking-[-0.03em] text-petrol sm:text-[34px]">
              Receivables, before the due date.
            </h1>
            <p className="mt-1.5 text-[13px] text-ink-muted">
              Welcome, <span className="font-semibold text-petrol">{user.name}</span> · As of{" "}
              <span className="font-mono tabular-nums">{formatShortDate(asOf)}</span> · {kpi.cases} invoice
              {kpi.cases === 1 ? "" : "s"} in your workspace · deterministic 3-way firewall + MSMED §15 clock.
              {loading && <span className="ml-2 text-ink-subtle">refreshing…</span>}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span
              title={badge.title}
              className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-[11.5px] font-bold ${BADGE_TONES[badge.tone] ?? BADGE_TONES.amber}`}
            >
              <span className="h-1.5 w-1.5 rounded-full bg-current" />
              {badge.label}
            </span>
            {isEmptyWorkspace && (
              <button
                onClick={handleSeed}
                disabled={busy === "seed"}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-white px-3 text-[12px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas disabled:opacity-60"
                title="Optional: add the 3 sample MSMED cases to this workspace to explore the workflow"
              >
                {busy === "seed" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" strokeWidth={1.75} />}
                {busy === "seed" ? "Loading fixtures…" : "Load demo fixtures"}
              </button>
            )}
            <button
              onClick={() => setNewInvoiceOpen(true)}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-pine-dark px-3.5 text-[12px] font-bold text-white shadow-[0_6px_16px_rgba(14,77,74,0.2)] transition hover:bg-petrol"
            >
              <Plus className="h-4 w-4" strokeWidth={2} />
              Add invoice
            </button>
          </div>
        </div>

        {/* KPI row */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <SpotlightCard
            className="rounded-2xl bg-[linear-gradient(135deg,#0C353C_0%,#0F4A4E_52%,#146664_100%)] p-5 text-white shadow-card"
            glow="rgba(229,194,135,0.26)"
            borderGlow="rgba(229,194,135,0.7)"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[12px] font-semibold text-white/70">At-Risk Receivables</p>
                <Counter
                  value={kpi.atRisk}
                  format={compactInr}
                  className="mt-2 block text-[31px] font-bold leading-none tracking-[-0.04em] text-white"
                />
              </div>
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/10 text-champagne">
                <Wallet className="h-[18px] w-[18px]" strokeWidth={1.75} />
              </span>
            </div>
            <div className="mt-3">
              <Sparkline id="atrisk" values={trend([18, 22, 20, 27, 24, 31, 29, 36, 42.8])} stroke="#E5C287" fillFrom="rgba(229,194,135,0.35)" height={42} />
            </div>
            <p className="mt-2 text-[11.5px] font-medium text-white/65">
              {kpi.cases} invoices across {kpi.buyers} buyers · §16 interest tracked
            </p>
          </SpotlightCard>

          <SpotlightCard className="rounded-2xl border border-border bg-surface p-5 shadow-card" glow="rgba(183,121,31,0.14)" borderGlow="rgba(183,121,31,0.45)">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[12px] font-semibold text-ink-muted">Missing GRNs</p>
                <Counter value={kpi.missingGrn} format={(n) => `${Math.round(n)}`} delay={0.08} className="mt-2 block text-[31px] font-bold leading-none tracking-[-0.04em] text-ink" />
              </div>
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-champagne-soft text-ochre">
                <FileWarning className="h-[18px] w-[18px]" strokeWidth={1.75} />
              </span>
            </div>
            <div className="mt-3">
              <Sparkline id="grn" values={trend([1, 2, 2, 3, 2, 4, 3, 4])} stroke="#B7791F" fillFrom="rgba(183,121,31,0.2)" height={42} delay={0.08} />
            </div>
            <p className="mt-2 text-[11.5px] font-medium text-ink-subtle">Awaiting warehouse confirmation</p>
          </SpotlightCard>

          <SpotlightCard className="rounded-2xl border border-border bg-surface p-5 shadow-card" glow="rgba(184,59,72,0.10)" borderGlow="rgba(184,59,72,0.4)">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[12px] font-semibold text-ink-muted">Open Disputes</p>
                <Counter value={kpi.openDisputes} format={(n) => `${Math.round(n)}`} delay={0.16} className="mt-2 block text-[31px] font-bold leading-none tracking-[-0.04em] text-ink" />
              </div>
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brick-soft text-brick">
                <MessagesSquare className="h-[18px] w-[18px]" strokeWidth={1.75} />
              </span>
            </div>
            <div className="mt-3">
              <Sparkline id="disputes" values={trend([0, 1, 1, 2, 1, 2, 2, 2])} stroke="#B83B48" fillFrom="rgba(184,59,72,0.18)" height={42} delay={0.16} />
            </div>
            <p className="mt-2 text-[11.5px] font-medium text-ink-subtle">Quantity &amp; rate mismatches</p>
          </SpotlightCard>

          <SpotlightCard className="rounded-2xl border border-border bg-surface p-5 shadow-card" glow="rgba(20,102,100,0.14)" borderGlow="rgba(20,102,100,0.45)">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[12px] font-semibold text-ink-muted">Drafts to Approve</p>
                <Counter value={kpi.pending} format={(n) => `${Math.round(n)}`} delay={0.24} className="mt-2 block text-[31px] font-bold leading-none tracking-[-0.04em] text-ink" />
              </div>
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-pine-soft text-pine">
                <Send className="h-[18px] w-[18px]" strokeWidth={1.75} />
              </span>
            </div>
            <div className="mt-3">
              <Sparkline id="drafts" values={trend([2, 3, 2, 4, 3, 5, 4, 6])} stroke="#146664" fillFrom="rgba(20,102,100,0.2)" height={42} delay={0.24} />
            </div>
            <p className="mt-2 text-[11.5px] font-medium text-ink-subtle">Pre-due-date follow-ups · strict HITL</p>
          </SpotlightCard>
        </div>

        {/* Invoice Prevention Pipeline table */}
        <section id="pipeline" className="rounded-2xl border border-border bg-surface shadow-card">
          <div className="flex flex-wrap items-start justify-between gap-3 px-5 pt-5">
            <div>
              <h2 className="font-display text-[18px] font-bold tracking-[-0.02em] text-petrol">Invoice Prevention Pipeline</h2>
              <p className="mt-0.5 text-[12px] text-ink-muted">Day 0 → 45 acceptance clock, buyer status and the next best action.</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <SlidersHorizontal className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-subtle" strokeWidth={1.75} />
                <select
                  value={buyerFilter}
                  onChange={(e) => setBuyerFilter(e.target.value)}
                  aria-label="Filter by buyer"
                  className="h-8 appearance-none rounded-lg border border-border bg-white pl-8 pr-7 text-[11.5px] font-semibold text-petrol outline-none transition hover:border-pine/40 focus:ring-2 focus:ring-pine/10"
                >
                  <option value="all">Filter: Corporate Buyers</option>
                  {buyers.map((b) => (
                    <option key={b} value={b}>{b}</option>
                  ))}
                </select>
                <ChevronDown className="pointer-events-none absolute right-2 top-1/2 h-3 w-3 -translate-y-1/2 text-ink-subtle" />
              </div>
              <div className="relative">
                <select
                  value={riskFilter}
                  onChange={(e) => setRiskFilter(e.target.value)}
                  aria-label="Filter by risk level"
                  className="h-8 appearance-none rounded-lg border border-border bg-white pl-3 pr-7 text-[11.5px] font-semibold text-petrol outline-none transition hover:border-pine/40 focus:ring-2 focus:ring-pine/10"
                >
                  <option value="all">Risk Level</option>
                  <option value="high">§43B(h) High</option>
                  <option value="watch">§43B(h) Watch</option>
                  <option value="cleared">§43B(h) Cleared</option>
                </select>
                <ChevronDown className="pointer-events-none absolute right-2 top-1/2 h-3 w-3 -translate-y-1/2 text-ink-subtle" />
              </div>
              <button
                onClick={handleEvidencePack}
                disabled={rows.length === 0 || busy === "evidence"}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-white px-2.5 text-[11.5px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas disabled:opacity-50"
              >
                {busy === "evidence" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Download className="h-3.5 w-3.5" strokeWidth={1.75} />
                )}
                Export Evidence Pack
              </button>
              <button
                onClick={handleSyncTally}
                disabled={busy === "tally" || rows.length === 0}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-petrol px-2.5 text-[11.5px] font-semibold text-white transition hover:bg-pine-dark disabled:opacity-50"
              >
                {busy === "tally" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} />}
                Sync Tally
              </button>
            </div>
          </div>

          {/* Filter pill tabs with sliding active pill */}
          <div className="mt-4 flex flex-wrap items-center gap-1.5 border-b border-border px-5 pb-4">
            {TABS.map((t) => {
              const active = filter === t.key;
              return (
                <button
                  key={t.key}
                  onClick={() => setFilter(t.key)}
                  className={`relative inline-flex h-8 items-center rounded-full px-3.5 text-[11.5px] font-semibold transition-colors ${
                    active ? "text-white" : "text-ink-muted hover:bg-canvas hover:text-petrol"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="activeFilter"
                      className="absolute inset-0 rounded-full bg-petrol"
                      transition={{ type: "spring", stiffness: 440, damping: 34 }}
                    />
                  )}
                  <span className="relative z-10">
                    {t.label} <span className={`font-mono tabular-nums ${active ? "text-champagne" : "text-ink-subtle"}`}>({tabCounts[t.key]})</span>
                  </span>
                </button>
              );
            })}
            <span className="ml-auto hidden font-mono text-[10.5px] tabular-nums text-ink-subtle md:block">
              {filteredRows.length} of {rows.length} shown
            </span>
          </div>

          {/* Table header */}
          <div className="hidden grid-cols-[minmax(210px,1.45fr)_minmax(150px,1fr)_minmax(110px,0.65fr)_minmax(160px,1.1fr)_minmax(120px,0.72fr)_minmax(112px,0.55fr)] items-center gap-4 border-b border-border bg-canvas/50 px-5 py-2.5 font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle xl:grid">
            <span>Buyer</span>
            <span>Invoice / PO</span>
            <span className="text-right">Value</span>
            <span>MSMED §15 window</span>
            <span>Status</span>
            <span className="text-right">Action</span>
          </div>

          <div className="divide-y divide-border/80">
            {loading && !dashboard ? (
              <div className="flex items-center justify-center gap-2 px-5 py-14 text-[12.5px] text-ink-muted">
                <Loader2 className="h-4 w-4 animate-spin" /> Loading your private workspace…
              </div>
            ) : !dashboard ? (
              <div className="flex flex-col items-center justify-center px-5 py-14 text-center">
                <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-champagne-soft text-ochre">
                  <RefreshCw className="h-5 w-5" strokeWidth={1.75} />
                </span>
                <p className="mt-3 text-[13.5px] font-bold text-petrol">Could not load your workspace</p>
                <p className="mt-1 max-w-[420px] text-[12px] text-ink-muted">
                  {loadError || "The PayGuard backend is unreachable. Start it on port 8000 and retry."}
                </p>
                <button
                  onClick={() => void load()}
                  disabled={loading}
                  className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-petrol px-3.5 py-2 text-[12px] font-semibold text-white hover:bg-pine-dark disabled:opacity-60"
                >
                  {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.9} />}
                  Retry
                </button>
              </div>
            ) : isEmptyWorkspace ? (
              <div data-testid="empty-workspace" className="flex flex-col items-center justify-center px-5 py-14 text-center">
                <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-pine-soft text-pine">
                  <ShieldCheck className="h-6 w-6" strokeWidth={1.75} />
                </span>
                <h3 className="mt-3 font-display text-[19px] font-bold tracking-[-0.02em] text-petrol">
                  {workspaceName} is ready — and completely private
                </h3>
                <p className="mt-1.5 max-w-[540px] text-[12.5px] leading-relaxed text-ink-muted">
                  This workspace belongs to <span className="font-semibold text-petrol">{user.email}</span> and starts with no
                  invoices, drafts, documents or activity. Add your first invoice to run the deterministic 3-way match and start
                  the MSMED §15 clock.
                </p>
                <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
                  <button
                    onClick={() => setNewInvoiceOpen(true)}
                    className="inline-flex items-center gap-2 rounded-xl bg-pine-dark px-4 py-2.5 text-[12.5px] font-bold text-white shadow-[0_8px_20px_rgba(14,77,74,0.22)] transition hover:bg-petrol"
                  >
                    <Plus className="h-4 w-4" strokeWidth={2} />
                    Add your first invoice
                  </button>
                  <button
                    onClick={handleSeed}
                    disabled={busy === "seed"}
                    className="inline-flex items-center gap-2 rounded-xl border border-border bg-white px-4 py-2.5 text-[12.5px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas disabled:opacity-60"
                  >
                    {busy === "seed" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" strokeWidth={1.9} />}
                    {busy === "seed" ? "Loading demo fixtures…" : "Load 3 demo fixtures"}
                  </button>
                </div>
                <p className="mt-3 text-[11px] text-ink-subtle">
                  Demo fixtures are optional and are written only into this workspace.
                </p>
              </div>
            ) : filteredRows.length === 0 ? (
              <div className="flex flex-col items-center justify-center px-5 py-14 text-center">
                <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-canvas text-ink-subtle">
                  <Sparkles className="h-5 w-5" strokeWidth={1.75} />
                </span>
                <p className="mt-3 text-[13.5px] font-bold text-petrol">No invoices match these filters</p>
                <p className="mt-1 text-[12px] text-ink-muted">Clear the search or reset the tab, buyer and risk filters.</p>
                <button
                  onClick={() => { setFilter("all"); setBuyerFilter("all"); setRiskFilter("all"); setSearch(""); }}
                  className="mt-4 rounded-lg bg-petrol px-3.5 py-2 text-[12px] font-semibold text-white hover:bg-pine-dark"
                >
                  Reset filters
                </button>
              </div>
            ) : (
              filteredRows.map((row, idx) => {
                const tag = statusTag(row);
                const action = actionFor(row);
                const tone = AVATAR_TONES[idx % AVATAR_TONES.length];
                const verifyHref = `/verify?case=${row.id}`;
                const nudgeBusy = busy === `nudge-${row.id}`;
                return (
                  <motion.div
                    key={`case-${row.id}`}
                    layout
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.32, delay: idx * 0.04, ease: "easeOut" }}
                    className="grid grid-cols-1 gap-3 px-5 py-4 transition-colors hover:bg-canvas/40 xl:grid-cols-[minmax(210px,1.45fr)_minmax(150px,1fr)_minmax(110px,0.65fr)_minmax(160px,1.1fr)_minmax(120px,0.72fr)_minmax(112px,0.55fr)] xl:items-center xl:gap-4"
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full font-mono text-[11px] font-bold ring-1 ${tone}`}>
                        {row.initials}
                      </span>
                      <div className="min-w-0">
                        <p className="truncate text-[13px] font-bold text-ink">{row.buyer}</p>
                        <p className="mt-0.5 truncate text-[11px] text-ink-subtle">{row.sub}</p>
                      </div>
                    </div>

                    <div className="min-w-0">
                      <p className="truncate font-mono text-[12px] font-semibold tabular-nums text-petrol">{row.invoiceNo}</p>
                      <p className="mt-0.5 truncate font-mono text-[10.5px] tabular-nums text-ink-subtle">{row.poNo}</p>
                    </div>

                    <div className="font-mono text-[12.5px] font-bold tabular-nums text-ink xl:text-right">
                      {wholeInr(row.value)}
                    </div>

                    <DayCapsule day={row.day} delay={idx * 0.05} />

                    <div>
                      <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-[10.5px] font-bold ${tag.cls}`}>
                        {tag.label}
                      </span>
                    </div>

                    <div className="flex items-center gap-2 xl:justify-end">
                      {action.kind === "nudge" ? (
                        <button
                          onClick={() => handleNudge(row)}
                          disabled={nudgeBusy}
                          className="inline-flex items-center gap-1 text-[12px] font-bold text-copper transition hover:text-[#9D4620] disabled:opacity-60"
                        >
                          {nudgeBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
                          {action.label}
                          <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={2} />
                        </button>
                      ) : (
                        <Link
                          href={action.kind === "approvals" ? "/approvals" : verifyHref}
                          className="inline-flex items-center gap-1 text-[12px] font-bold text-pine transition hover:text-pine-dark"
                        >
                          {action.label}
                          <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={2} />
                        </Link>
                      )}
                    </div>
                  </motion.div>
                );
              })
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-5 py-3.5">
            <p className="text-[11.5px] text-ink-subtle">
              {live ? "Live from your private workspace" : "Backend unreachable"} · nothing is dispatched without
              explicit human approval.
            </p>
            <div className="flex items-center gap-2">
              <Link href="/verify" className="inline-flex items-center gap-1 rounded-lg border border-border bg-white px-3 py-1.5 text-[11.5px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas">
                Open 3-Way Audit <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
              </Link>
              <Link href="/approvals" className="inline-flex items-center gap-1 rounded-lg bg-copper px-3 py-1.5 text-[11.5px] font-semibold text-white transition hover:bg-[#AB4E28]">
                Approval Workbench <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
              </Link>
            </div>
          </div>
        </section>

        {/* Workspace identity: how this private workspace receives automated inputs */}
        {workspace && (
          <section className="rounded-2xl border border-border bg-surface p-5 shadow-card" data-testid="workspace-channels">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h2 className="font-display text-[16px] font-bold tracking-[-0.02em] text-petrol">Your workspace channels</h2>
                <p className="mt-0.5 text-[12px] text-ink-muted">
                  Every input below is routed to <span className="font-semibold text-petrol">{workspaceName}</span> only.
                </p>
              </div>
              <span className="rounded-full border border-border bg-canvas/70 px-2.5 py-1 font-mono text-[9.5px] font-semibold uppercase tracking-wide text-ink-muted">
                Workspace · {workspace.id.slice(0, 8)}
              </span>
            </div>
            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
              <div className="rounded-xl border border-border bg-canvas/40 p-3.5">
                <p className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle">Telegram HITL bot</p>
                <div className="mt-1.5 flex items-center gap-2">
                  <code className="min-w-0 flex-1 truncate rounded-lg border border-border bg-white px-2.5 py-1.5 font-mono text-[11.5px] font-semibold text-petrol">
                    {workspace.telegram_start || `/start ${workspace.telegram_code}`}
                  </code>
                  <button
                    type="button"
                    onClick={() => void copyValue(workspace.telegram_start || `/start ${workspace.telegram_code}`, "Telegram start command")}
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-white text-ink-muted transition hover:border-pine/40 hover:text-pine"
                    aria-label="Copy Telegram start command"
                  >
                    <Copy className="h-3.5 w-3.5" strokeWidth={1.8} />
                  </button>
                </div>
                <p className="mt-2 text-[11px] leading-relaxed text-ink-subtle">
                  {workspace.telegram_bot_configured
                    ? "Send this to the PayGuard bot from your phone to bind it for approval buttons, document uploads and voice notes."
                    : "Bot token not configured on this deployment yet — the command is ready for when it is."}
                </p>
              </div>
              <div className="rounded-xl border border-border bg-canvas/40 p-3.5">
                <p className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle">CSV sales register inbox</p>
                <div className="mt-1.5 flex items-center gap-2">
                  <code className="min-w-0 flex-1 truncate rounded-lg border border-border bg-white px-2.5 py-1.5 font-mono text-[11px] font-semibold text-petrol" title={workspace.csv_inbox_folder}>
                    {workspace.csv_inbox_folder || "accounting_inbox"}
                  </code>
                  <button
                    type="button"
                    onClick={() => void copyValue(workspace.csv_inbox_folder || "", "CSV inbox folder")}
                    disabled={!workspace.csv_inbox_folder}
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-white text-ink-muted transition hover:border-pine/40 hover:text-pine disabled:opacity-40"
                    aria-label="Copy CSV inbox folder path"
                  >
                    <Copy className="h-3.5 w-3.5" strokeWidth={1.8} />
                  </button>
                </div>
                <p className="mt-2 text-[11px] leading-relaxed text-ink-subtle">
                  Drop Tally Prime / Busy CSV exports here. The watcher auto-imports them into this workspace only.
                </p>
              </div>
              <div className="rounded-xl border border-border bg-canvas/40 p-3.5">
                <p className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle">Isolation</p>
                <p className="mt-1.5 text-[12px] font-semibold text-petrol">No shared data between accounts</p>
                <p className="mt-1 text-[11px] leading-relaxed text-ink-subtle">
                  Invoices, documents, AI drafts, uploads, accounting stores, caches and inbox folders live under this
                  workspace&apos;s own directory. Signing in as someone else starts blank.
                </p>
              </div>
            </div>
          </section>
        )}

        {/* Context cards: AI engine, verify, approvals */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <SpotlightCard id="local-node" className="rounded-2xl border border-border bg-surface p-5 shadow-card" glow="rgba(20,102,100,0.12)">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[13.5px] font-bold text-petrol">Local AI engine</h3>
              <span className="rounded-full bg-canvas px-2 py-0.5 font-mono text-[9.5px] font-bold uppercase tracking-wide text-ink-muted">₹0 stack</span>
            </div>
            <p className="mt-2 text-[11.5px] leading-relaxed text-ink-muted">
              {activeAi
                ? `${activeAi.provider_label || activeAi.mode} · fast ${activeAi.fast_model} · reasoning ${activeAi.reasoning_model}`
                : "Start the backend to inspect the local Ollama / Gemini free-tier route."}
            </p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {["Ollama + LiteLLM", "RapidOCR", "SQLite WAL", "APScheduler", "wa.me"].map((chip) => (
                <span key={chip} className="rounded-full border border-border bg-canvas/70 px-2 py-0.5 font-mono text-[9.5px] font-semibold text-ink-muted">{chip}</span>
              ))}
            </div>
            <p className="mt-3 text-[10.5px] text-ink-subtle">
              AI_MODE: <span className="font-mono font-semibold text-pine">{activeAi?.mode ?? "—"}</span> · zero paid APIs
            </p>
          </SpotlightCard>

          <Link href="/verify" className="group relative overflow-hidden rounded-2xl border border-border bg-surface p-5 shadow-card transition hover:border-pine/35 hover:shadow-float">
            <span className="absolute inset-x-0 top-0 h-1 bg-pine" />
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-pine-soft text-pine">
              <ShieldCheck className="h-[18px] w-[18px]" strokeWidth={1.75} />
            </span>
            <h3 className="mt-3 font-display text-[16px] font-bold tracking-[-0.02em] text-petrol">Split-screen 3-Way Match Audit</h3>
            <p className="mt-1.5 text-[12px] leading-relaxed text-ink-muted">
              Watch OCR bounding boxes snap to the GST invoice, reconcile PO ↔ GRN ↔ Invoice and catch shortfalls before submission.
            </p>
            <span className="mt-3 inline-flex items-center gap-1 text-[12px] font-bold text-pine">
              Open verification <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" strokeWidth={2} />
            </span>
          </Link>

          <Link href="/approvals" className="group relative overflow-hidden rounded-2xl border border-border bg-surface p-5 shadow-card transition hover:border-copper/35 hover:shadow-float">
            <span className="absolute inset-x-0 top-0 h-1 bg-copper" />
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-copper-soft text-copper">
              <Send className="h-[18px] w-[18px]" strokeWidth={1.75} />
            </span>
            <h3 className="mt-3 font-display text-[16px] font-bold tracking-[-0.02em] text-petrol">HITL Approval Workbench</h3>
            <p className="mt-1.5 text-[12px] leading-relaxed text-ink-muted">
              Review the AI-drafted follow-up, edit the body, approve via SMTP or open a free wa.me link. Every send needs your click.
            </p>
            <span className="mt-3 inline-flex items-center gap-1 text-[12px] font-bold text-copper">
              Open workbench <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" strokeWidth={2} />
            </span>
          </Link>
        </div>

        <p id="compliance" className="px-1 text-[10.5px] leading-relaxed text-ink-subtle">
          Statutory basis: MSMED Act §15 (payment within 45 days with written agreement, else 15 days) · §16 (3× RBI bank rate
          compounded monthly) · Income-tax §43B(h) (deduction deferred for late payment to Micro &amp; Small enterprises).
          Calculations run in pure Python — zero LLM math.
        </p>
      </div>

      <NewInvoiceDialog
        open={newInvoiceOpen}
        onClose={() => setNewInvoiceOpen(false)}
        onCreated={handleInvoiceCreated}
      />
      <ToastStack toasts={toasts} onDismiss={dismiss} />
    </AppShell>
  );
}
