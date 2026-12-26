"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  Clock3,
  Download,
  ExternalLink,
  Loader2,
  Lock,
  Mail,
  MessageCircle,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  TriangleAlert,
  X,
  XCircle,
} from "lucide-react";
import { AccountMenu } from "@/components/AccountMenu";
import { NewInvoiceDialog } from "@/components/NewInvoiceDialog";
import { useAuth } from "@/components/auth/AuthProvider";
import { Logo } from "@/components/Logo";
import { ToastStack, useToasts } from "@/components/Toast";
import { api, openEvidencePack } from "@/lib/api";
import { companyLabel } from "@/lib/auth";
import type { CaseDetail, Draft, WorkspaceInfo } from "@/lib/types";
import { buildWhatsAppLink, errorMessage, formatInr, formatShortDate, milestoneLabel } from "@/lib/format";

/* ──────────────────────────  view model  ────────────────────────── */

type BuyerTone = "petrol" | "copper" | "steel" | "pine" | "ochre";

interface QueueBuyer {
  draftId: string;
  caseId: number | null;
  live: boolean;
  name: string;
  contact: string;
  email: string;
  phone: string;
  initials: string;
  tone: BuyerTone;
  channel: string;
  invoiceNo: string;
  poNo?: string;
  grnNo?: string;
  udyamNo?: string;
  grnMissing?: boolean;
  value: number;
  day: number;
  milestoneRaw: string;
  stripLabel: string;
  subject: string;
  body: string;
  supplier: string;
}

const TONE_STYLES: Record<BuyerTone, { avatar: string; pill: string }> = {
  petrol: { avatar: "bg-petrol text-champagne", pill: "bg-pine-soft text-pine" },
  copper: { avatar: "bg-copper text-white", pill: "bg-copper-soft text-copper" },
  steel: { avatar: "bg-steel text-white", pill: "bg-steel-soft text-steel" },
  pine: { avatar: "bg-pine text-white", pill: "bg-pine-soft text-pine" },
  ochre: { avatar: "bg-ochre text-white", pill: "bg-champagne-soft text-ochre" },
};

const TONE_ORDER: BuyerTone[] = ["petrol", "copper", "steel", "pine", "ochre"];

function initialsOf(name: string): string {
  const words = name
    .replace(/[^A-Za-z ]/g, " ")
    .split(/\s+/)
    .filter((w) => w && !["ltd", "limited", "pvt", "private"].includes(w.toLowerCase()));
  const a = (words[0]?.[0] ?? "B").toUpperCase();
  const b = (words[1]?.[0] ?? words[0]?.[1] ?? "A").toUpperCase();
  return `${a}${b}`;
}

function wholeInr(n: number): string {
  return `₹${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(Math.round(n))}`;
}

function draftToQueue(d: Draft, idx: number): QueueBuyer {
  const name = d.buyer_name || "Corporate Buyer";
  const tone = TONE_ORDER[idx % TONE_ORDER.length];
  return {
    draftId: d.draft_id,
    caseId: d.case_id != null ? Number(d.case_id) || null : null,
    live: true,
    name,
    contact: d.buyer_ap_email || d.buyer_ap_whatsapp || "Accounts Payable team",
    email: d.buyer_ap_email || "",
    phone: d.buyer_ap_whatsapp || "",
    initials: initialsOf(name),
    tone,
    channel: d.channel || "EMAIL",
    invoiceNo: d.invoice_number || "—",
    value: d.invoice_value || 0,
    day: 0,
    milestoneRaw: d.milestone || "",
    stripLabel: milestoneLabel(d.milestone),
    subject: d.subject || "",
    body: d.body || "",
    supplier: d.supplier_name || "Your MSME",
  };
}

const STEPS = [
  { title: "Day 7 GRN", sub: "Acceptance locked" },
  { title: "Day 25 SAP Booked", sub: "AP booking check" },
  { title: "Day 38 Payment Run", sub: "Pre-due follow-up" },
  { title: "Day 43 Sec 43B(h)", sub: "Statutory threshold" },
];

/* ──────────────────────────  page  ────────────────────────── */

export default function ApprovalsPage() {
  const { user } = useAuth();
  const router = useRouter();
  const { toasts, push, dismiss } = useToasts();
  const [queue, setQueue] = useState<QueueBuyer[]>([]);
  const [source, setSource] = useState<"loading" | "live" | "error">("loading");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [workspace, setWorkspace] = useState<WorkspaceInfo | null>(null);
  const [newInvoiceOpen, setNewInvoiceOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [buyerSearch, setBuyerSearch] = useState("");
  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [stepOverride, setStepOverride] = useState<number | null>(null);
  const [scanning, setScanning] = useState(false);

  const active = useMemo(
    () => queue.find((q) => q.draftId === selectedId) ?? queue[0] ?? null,
    [queue, selectedId],
  );

  /* Load pending approvals from this user's workspace — never fall back to sample data */
  const loadApprovals = useCallback(async (silent = false) => {
    if (!silent) setSource("loading");
    try {
      const res = await api.approvals("PENDING_APPROVAL");
      const mapped = (res.approvals ?? []).map(draftToQueue);
      setQueue(mapped);
      setSource("live");
      setLoadError(null);
      if (!silent) {
        if (mapped.length) push("success", `${mapped.length} draft${mapped.length === 1 ? "" : "s"} pending approval`, "Strict HITL — review, edit and approve each dispatch.");
      }
    } catch (err) {
      setSource("error");
      setLoadError(errorMessage(err));
    }
  }, [push]);

  useEffect(() => {
    void loadApprovals(true);
    api
      .workspace()
      .then((res) => setWorkspace(res.workspace))
      .catch(() => setWorkspace(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function handleInvoiceCreated(caseId: number) {
    setNewInvoiceOpen(false);
    router.push(`/verify?case=${caseId}`);
  }

  /* Keep a valid selection after approvals leave the queue */
  useEffect(() => {
    if (!queue.length) {
      setSelectedId(null);
      return;
    }
    if (!selectedId || !queue.some((q) => q.draftId === selectedId)) {
      setSelectedId(queue[0].draftId);
      setEditing(false);
    }
  }, [queue, selectedId]);

  /* Sync editable fields whenever the selected draft changes */
  useEffect(() => {
    if (!active) return;
    setSubject(active.subject);
    setBody(active.body);
    setEditing(false);
    setStepOverride(null);
  }, [active?.draftId]); // eslint-disable-line react-hooks/exhaustive-deps

  /* Fetch the live case detail for the evidence / TReDS column */
  useEffect(() => {
    if (active?.caseId == null) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    api
      .caseDetail(active.caseId)
      .then((d) => {
        if (!cancelled) setDetail(d);
      })
      .catch(() => {
        if (!cancelled) setDetail(null);
      });
    return () => {
      cancelled = true;
    };
  }, [active?.draftId, active?.caseId]);

  const activeDay = detail?.timeline?.days_since_acceptance ?? 0;
  const baseStep = activeDay >= 43 ? 3 : activeDay >= 38 ? 2 : activeDay >= 25 ? 1 : 0;
  const currentStep = stepOverride ?? baseStep;

  const windowDays = detail?.timeline?.effective_credit_days ?? 45;
  const remaining = detail?.timeline?.days_remaining ?? Math.max(0, windowDays - activeDay);
  const overdue = detail?.timeline?.days_overdue ?? 0;
  const deadlineCallout =
    overdue > 0
      ? `${overdue} days overdue · MSMED Act §16 interest accruing`
      : `${remaining} Days to Day 45 Deadline · MSMED Act Sec 15`;

  const invoiceValue = detail?.total_value ?? active?.value ?? 0;
  const evidenceItems = detail
    ? [
        { label: "Udyam Certificate", ok: Boolean(detail.supplier?.udyam_number), note: detail.supplier?.udyam_number || "Not on file" },
        { label: "Purchase Order", ok: Boolean(detail.po_number), note: detail.po_number || "Not on file" },
        { label: "Signed GRN", ok: !detail.grn_missing && Boolean(detail.grn_number), note: detail.grn_number || "Awaiting GRN" },
        { label: "Tax Invoice", ok: Boolean(detail.invoice_number), note: detail.invoice_number || "Not on file" },
      ]
    : [];
  const verifiedCount = evidenceItems.filter((e) => e.ok).length;
  const tredsReady = verifiedCount === 4;

  const waUrl = useMemo(() => {
    const text = `${subject}\n\n${body}`;
    if (active?.phone) return buildWhatsAppLink(active.phone, text) || `https://wa.me/?text=${encodeURIComponent(text)}`;
    return `https://wa.me/?text=${encodeURIComponent(text)}`;
  }, [active?.phone, subject, body]);

  const filteredQueue = useMemo(() => {
    const q = buyerSearch.trim().toLowerCase();
    if (!q) return queue;
    return queue.filter((item) => `${item.name} ${item.invoiceNo} ${item.contact}`.toLowerCase().includes(q));
  }, [queue, buyerSearch]);

  const stripLabel = active
    ? `Needs approval${detail?.timeline ? ` · Day ${detail.timeline.days_since_acceptance} ${milestoneLabel(active.milestoneRaw)}` : ` · ${milestoneLabel(active.milestoneRaw)}`}`
    : "";

  const primaryLabel = active?.channel === "WHATSAPP" ? "Approve & generate WhatsApp link" : "Approve & send email";

  function selectBuyer(id: string) {
    setSelectedId(id);
    setStepOverride(null);
    setEditing(false);
  }

  async function handleApprove() {
    if (!active || busy) return;
    setBusy("approve");
    const snapshot = active;
    try {
      const res = await api.approve(snapshot.draftId, {
        subject,
        body,
        approved_by: user.name,
      });
      const dispatch = res.dispatch;
      const provider = dispatch?.provider || "mock-smtp";
      const title =
        snapshot.channel === "WHATSAPP"
          ? "WhatsApp dispatch link generated"
          : provider === "smtp"
            ? "Email approved & sent via SMTP"
            : "Email approved — recorded in local outbox";
      push("success", title, `${dispatch?.message || "Dispatched"} · provider ${provider}`);
      setStepOverride(Math.min(3, currentStep + 1));
      setEditing(false);
      setQueue((prev) => prev.filter((item) => item.draftId !== snapshot.draftId));
    } catch (err) {
      push("error", "Approval failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleReject() {
    if (!active || busy) return;
    setBusy("reject");
    const snapshot = active;
    try {
      await api.reject(snapshot.draftId, { reason: "Rejected in HITL workbench" });
      push("info", "Draft rejected", `${snapshot.name} · audit trail preserved, nothing was dispatched.`);
      setQueue((prev) => prev.filter((item) => item.draftId !== snapshot.draftId));
    } catch (err) {
      push("error", "Reject failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleScanQueue() {
    setScanning(true);
    try {
      const res = await api.followupScan({ live: false, notify_telegram: false });
      if (res.queued_count === 0) {
        push(
          "info",
          "No cadence milestone due today",
          `Checked Day 7 / 25 / 38 / 43 across ${res.case_count} case${res.case_count === 1 ? "" : "s"} — no new drafts queued.`,
        );
      } else {
        push(
          "success",
          `Follow-up scan queued ${res.queued_count} draft${res.queued_count === 1 ? "" : "s"}`,
          "Day 7 / 25 / 38 / 43 cadence · all remain PENDING_APPROVAL",
        );
      }
      await loadApprovals(true);
    } catch (err) {
      push("error", "Scan failed", errorMessage(err));
    } finally {
      setScanning(false);
    }
  }

  async function handleDossier() {
    if (active?.caseId == null) {
      push("info", "No draft selected", "Select a pending draft to open its evidence dossier.");
      return;
    }
    setBusy("dossier");
    try {
      await openEvidencePack(active.caseId, "pdf", "open");
      push("success", "Evidence Pack PDF opened", `${active.invoiceNo} · documents, 3-way match, §43B(h)/§16 workings`);
    } catch (err) {
      push("error", "Could not open dossier", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="min-h-screen bg-canvas">
      {/* ── Petrol top bar ─────────────────────────────────────────── */}
      <header className="bg-petrol text-white">
        <div className="mx-auto flex h-16 max-w-[1440px] items-center gap-4 px-4 sm:px-6">
          <Logo light />
          <nav className="ml-2 hidden items-center gap-1 md:flex" aria-label="Workbench tabs">
            <Link
              href="/dashboard"
              className="rounded-full px-3 py-1.5 text-[12px] font-semibold text-white/65 transition hover:bg-white/10 hover:text-white"
            >
              Prevention Queue
            </Link>
            <span className="rounded-full bg-white px-3.5 py-1.5 text-[12px] font-bold text-petrol">
              AI Drafts ({queue.length})
            </span>
            <Link
              href="/verify"
              className="rounded-full px-3 py-1.5 text-[12px] font-semibold text-white/65 transition hover:bg-white/10 hover:text-white"
            >
              Evidence Packs
            </Link>
            <Link
              href="/dashboard#pipeline"
              className="rounded-full px-3 py-1.5 text-[12px] font-semibold text-white/65 transition hover:bg-white/10 hover:text-white"
            >
              Analytics
            </Link>
            <Link
              href="/dashboard#local-node"
              className="rounded-full px-3 py-1.5 text-[12px] font-semibold text-white/65 transition hover:bg-white/10 hover:text-white"
            >
              Settings
            </Link>
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <span className="hidden items-center gap-1.5 font-mono text-[10.5px] font-semibold text-[#B9D6D0] sm:inline-flex">
              <span className="relative flex h-1.5 w-1.5 text-[#7FD1B9]">
                <span className="pg-pulse-dot absolute inset-0 rounded-full bg-[#7FD1B9]" />
              </span>
              {companyLabel(user)} · Private workspace
            </span>
            <span className="hidden h-6 w-px bg-white/15 sm:block" />
            <AccountMenu tone="dark" showLabel />
          </div>
        </div>
      </header>

      {/* ── Statutory milestone stepper ribbon ─────────────────────── */}
      <section className="border-b border-border bg-white shadow-[0_2px_10px_rgba(12,53,60,0.04)]">
        <div className="mx-auto flex max-w-[1440px] flex-col gap-3 px-4 py-4 sm:px-6 xl:flex-row xl:items-center xl:gap-8">
          <div className="min-w-0 flex-1 overflow-x-auto pb-1">
            <div className="relative flex min-w-[560px] items-start justify-between gap-4">
              <div className="absolute left-[12.5%] right-[12.5%] top-[19px] h-[3px] rounded-full bg-pine/15">
                <motion.div
                  className="h-full rounded-full bg-pine"
                  initial={false}
                  animate={{ width: `${(currentStep / (STEPS.length - 1)) * 100}%` }}
                  transition={{ type: "spring", stiffness: 150, damping: 24 }}
                />
              </div>
              {STEPS.map((step, i) => {
                const done = i < currentStep;
                const isActive = i === currentStep;
                return (
                  <div key={step.title} className="relative z-10 flex flex-1 flex-col items-center text-center">
                    <motion.div
                      animate={isActive ? { scale: [1, 1.07, 1] } : { scale: 1 }}
                      transition={isActive ? { duration: 2.2, repeat: Infinity, ease: "easeInOut" } : { duration: 0.2 }}
                      className={`grid h-10 w-10 place-items-center rounded-full ${
                        done
                          ? "bg-pine text-white shadow-[0_4px_10px_rgba(20,102,100,0.25)]"
                          : isActive
                            ? "border-2 border-copper bg-white text-copper ring-4 ring-copper/20"
                            : "border border-steel/25 bg-steel-soft text-steel"
                      }`}
                    >
                      {done ? (
                        <Check className="h-4 w-4" strokeWidth={2.5} />
                      ) : isActive ? (
                        <span className="font-mono text-[12px] font-bold tabular-nums">{activeDay}</span>
                      ) : (
                        <Clock3 className="h-4 w-4" strokeWidth={1.9} />
                      )}
                    </motion.div>
                    <p className={`mt-1.5 text-[11px] font-bold leading-tight ${isActive ? "text-copper" : done ? "text-pine" : "text-ink-muted"}`}>
                      {step.title}
                    </p>
                    <p className="mt-0.5 text-[9.5px] text-ink-subtle">{step.sub}</p>
                  </div>
                );
              })}
            </div>
          </div>
          <div className="shrink-0 rounded-xl border border-champagne/60 bg-champagne-soft px-3.5 py-2 text-center font-mono text-[10.5px] font-bold tabular-nums text-ochre xl:text-right">
            {deadlineCallout}
          </div>
        </div>
      </section>

      {/* ── 3-column sunlit workbench ──────────────────────────────── */}
      <main className="mx-auto grid max-w-[1440px] grid-cols-1 gap-5 px-4 py-6 sm:px-6 lg:grid-cols-[248px_minmax(0,1fr)] xl:grid-cols-[264px_minmax(0,1fr)_320px]">
        {/* Left: Buyers Queue */}
        <aside>
          <div className="mb-2.5 flex items-center justify-between gap-2 px-0.5">
            <h2 className="text-[13px] font-bold text-petrol">Buyers Queue</h2>
            <span className="rounded-full bg-white px-2 py-0.5 font-mono text-[10px] font-bold tabular-nums text-ink-muted ring-1 ring-border">
              {queue.length} pending
            </span>
          </div>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-subtle" strokeWidth={1.75} />
            <input
              value={buyerSearch}
              onChange={(e) => setBuyerSearch(e.target.value)}
              placeholder="Search buyer or invoice…"
              aria-label="Search buyers queue"
              className="h-9 w-full rounded-xl border border-border bg-white pl-8 pr-3 text-[12px] text-ink outline-none transition placeholder:text-ink-subtle focus:border-pine/40 focus:ring-2 focus:ring-pine/10"
            />
          </div>

          <div className="mt-3 space-y-2">
            {filteredQueue.length === 0 ? (
              <div className="rounded-xl border border-dashed border-border bg-white/60 px-3 py-6 text-center">
                {source === "error" ? (
                  <>
                    <p className="text-[12px] font-semibold text-brick">Could not load approvals</p>
                    <p className="mt-1 break-words text-[10.5px] leading-relaxed text-ink-subtle">{loadError}</p>
                    <button
                      onClick={() => void loadApprovals(false)}
                      className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-petrol px-3 py-2 text-[11.5px] font-semibold text-white transition hover:bg-pine-dark disabled:opacity-60"
                    >
                      <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.9} />
                      Retry
                    </button>
                  </>
                ) : (
                  <>
                    <p className="text-[12px] font-semibold text-ink-muted">
                      {source === "loading"
                        ? "Loading your approval queue…"
                        : queue.length === 0
                          ? "No pending drafts right now."
                          : "No buyers match your search."}
                    </p>
                    {queue.length === 0 && source === "live" && (
                      <button
                        onClick={handleScanQueue}
                        disabled={scanning}
                        className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-petrol px-3 py-2 text-[11.5px] font-semibold text-white transition hover:bg-pine-dark disabled:opacity-60"
                      >
                        {scanning ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.9} />}
                        Run follow-up scan
                      </button>
                    )}
                    {queue.length === 0 && source === "live" && workspace?.case_count === 0 && (
                      <p className="mt-2.5 text-[10.5px] leading-relaxed text-ink-subtle">
                        Your workspace has no invoices yet. Add one from the pipeline first.
                      </p>
                    )}
                  </>
                )}
              </div>
            ) : (
              filteredQueue.map((item, idx) => {
                const isActive = active?.draftId === item.draftId;
                const tone = TONE_STYLES[item.tone];
                return (
                  <motion.button
                    key={item.draftId}
                    layout
                    onClick={() => selectBuyer(item.draftId)}
                    transition={{ type: "spring", stiffness: 380, damping: 34, delay: idx * 0.015 }}
                    className={`relative w-full rounded-xl border p-3 text-left transition-colors ${
                      isActive
                        ? "border-transparent"
                        : "border-border/80 bg-white/80 hover:border-pine/30 hover:bg-white"
                    }`}
                  >
                    {isActive && (
                      <motion.span
                        layoutId="activeBuyer"
                        className="absolute inset-0 rounded-xl border border-pine/70 bg-white shadow-card"
                        transition={{ type: "spring", stiffness: 400, damping: 32 }}
                      />
                    )}
                    <span className="relative z-10 flex items-start gap-2.5">
                      <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full font-mono text-[11.5px] font-bold ${tone.avatar}`}>
                        {item.initials}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-[12px] font-bold leading-snug text-ink">{item.name}</span>
                        <span className="mt-0.5 block truncate font-mono text-[10px] tabular-nums text-ink-subtle">
                          {item.invoiceNo} · {item.value > 0 ? wholeInr(item.value) : "value on file"}
                        </span>
                        <span className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[9.5px] font-bold ${tone.pill}`}>
                            Needs Approval
                          </span>
                          <span className="inline-flex items-center gap-1 font-mono text-[9.5px] font-semibold uppercase tracking-wide text-ink-subtle">
                            {item.channel === "WHATSAPP" ? (
                              <MessageCircle className="h-3 w-3" strokeWidth={1.9} />
                            ) : (
                              <Mail className="h-3 w-3" strokeWidth={1.9} />
                            )}
                            {item.channel === "WHATSAPP" ? "WhatsApp" : "Email"}
                          </span>
                        </span>
                      </span>
                    </span>
                  </motion.button>
                );
              })
            )}
          </div>

          <div className="mt-4 flex items-start gap-2 rounded-xl border border-border bg-white/70 p-3">
            <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-pine" strokeWidth={1.9} />
            <p className="text-[10.5px] leading-relaxed text-ink-muted">
              Strict HITL: every draft stays <span className="font-mono font-semibold text-petrol">PENDING_APPROVAL</span> until
              you approve it here or via the Telegram bot.
            </p>
          </div>
        </aside>

        {/* Center: Follow-up Draft — strict HITL */}
        <section className="min-w-0">
          <div className="mb-2.5 flex items-center justify-between gap-2 px-0.5">
            <h2 className="text-[13px] font-bold text-petrol">Follow-Up Draft · Strict HITL</h2>
            <div className="flex items-center gap-2">
              {source === "error" && (
                <span className="rounded-full bg-brick-soft px-2 py-0.5 text-[9.5px] font-bold text-brick">Backend unreachable</span>
              )}
              {source === "loading" && (
                <span className="inline-flex items-center gap-1 text-[10px] text-ink-subtle">
                  <Loader2 className="h-3 w-3 animate-spin" /> syncing
                </span>
              )}
              <button
                onClick={handleScanQueue}
                disabled={scanning}
                title="Run Day 7/25/38/43 follow-up scan"
                className="inline-flex h-7 items-center gap-1 rounded-lg border border-border bg-white px-2 text-[10.5px] font-semibold text-petrol transition hover:border-pine/40 disabled:opacity-60"
              >
                {scanning ? <Loader2 className="h-3 w-3 animate-spin" /> : <RefreshCw className="h-3 w-3" strokeWidth={1.9} />}
                Scan cadence
              </button>
            </div>
          </div>

          <AnimatePresence mode="wait" initial={false}>
            {active ? (
              <motion.article
                key={active.draftId}
                initial={{ opacity: 0, y: 12, filter: "blur(6px)" }}
                animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                exit={{ x: 260, y: -26, opacity: 0, rotate: 2.5, scale: 0.95, filter: "blur(4px)" }}
                transition={{ duration: 0.32, ease: [0.22, 1, 0.36, 1] }}
                className="overflow-hidden rounded-2xl border border-border bg-white shadow-card"
              >
                {/* Champagne-amber approval strip */}
                <div className="flex items-center justify-between gap-3 border-b border-champagne/60 bg-[linear-gradient(90deg,#FDF6E8_0%,#F7E7C5_100%)] px-5 py-2.5">
                  <span className="flex items-center gap-2 text-[11px] font-bold text-ochre">
                    <span className="relative flex h-1.5 w-1.5 rounded-full bg-copper" />
                    {stripLabel}
                  </span>
                  <span className="inline-flex items-center gap-1 font-mono text-[9.5px] font-bold uppercase tracking-[0.12em] text-ochre/80">
                    <Lock className="h-3 w-3" strokeWidth={2} /> Pending approval
                  </span>
                </div>

                <div className="p-5 sm:p-6">
                  {/* Metadata */}
                  <div className="grid grid-cols-1 gap-3 border-b border-border pb-4 sm:grid-cols-3">
                    <div className="min-w-0">
                      <p className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle">From</p>
                      <p className="mt-1 truncate text-[12px] font-semibold text-ink">{active.supplier}</p>
                      <p className="truncate text-[10.5px] text-ink-subtle">Verified supplier node · you</p>
                    </div>
                    <div className="min-w-0">
                      <p className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle">To</p>
                      <p className="mt-1 truncate text-[12px] font-semibold text-ink">{active.name}</p>
                      <p className="truncate text-[10.5px] text-ink-subtle">{active.email || active.contact}</p>
                    </div>
                    <div className="min-w-0">
                      <p className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle">Invoice</p>
                      <p className="mt-1 truncate font-mono text-[12px] font-bold tabular-nums text-petrol">{active.invoiceNo}</p>
                      <p className="truncate font-mono text-[10.5px] tabular-nums text-ink-subtle">
                        {invoiceValue > 0 ? wholeInr(invoiceValue) : "Value on file"}
                      </p>
                    </div>
                  </div>

                  {/* Subject + body */}
                  {editing ? (
                    <div className="mt-4 space-y-3">
                      <div>
                        <label className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle" htmlFor="draft-subject">
                          Subject
                        </label>
                        <input
                          id="draft-subject"
                          value={subject}
                          onChange={(e) => setSubject(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-pine/30 bg-white px-3 py-2 text-[13.5px] font-bold text-petrol outline-none focus:ring-2 focus:ring-pine/15"
                        />
                      </div>
                      <div>
                        <label className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle" htmlFor="draft-body">
                          Body
                        </label>
                        <textarea
                          id="draft-body"
                          value={body}
                          onChange={(e) => setBody(e.target.value)}
                          rows={14}
                          className="mt-1 w-full resize-y rounded-lg border border-pine/30 bg-white px-3 py-2.5 text-[12.5px] leading-relaxed text-[#33474B] outline-none focus:ring-2 focus:ring-pine/15"
                        />
                      </div>
                      <div className="flex justify-end">
                        <button
                          onClick={() => setEditing(false)}
                          className="rounded-lg bg-pine px-3 py-1.5 text-[11.5px] font-semibold text-white transition hover:bg-pine-dark"
                        >
                          Save changes
                        </button>
                      </div>
                    </div>
                  ) : (
                    <motion.div
                      key={`view-${active.draftId}`}
                      initial={{ opacity: 0, filter: "blur(5px)" }}
                      animate={{ opacity: 1, filter: "blur(0px)" }}
                      transition={{ duration: 0.28, ease: "easeOut" }}
                      className="mt-4"
                    >
                      <p className="font-display text-[16.5px] font-bold leading-snug tracking-[-0.015em] text-petrol sm:text-[18px]">
                        {subject}
                      </p>
                      <p className="mt-3 whitespace-pre-wrap text-[12.5px] leading-relaxed text-[#33474B] sm:text-[13px]">
                        {body}
                      </p>
                    </motion.div>
                  )}

                  {/* Quiet fact-check bar */}
                  <div className="mt-5 flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-lg bg-canvas/80 px-3 py-2 text-[10.5px] font-medium text-ink-muted">
                    {detail ? (
                      <>
                        {detail.match_verdict === "FAIL" ? (
                          <span className="inline-flex items-center gap-1.5 text-brick">
                            <TriangleAlert className="h-3.5 w-3.5" strokeWidth={1.9} /> {detail.blocker_count} firewall blocker{detail.blocker_count === 1 ? "" : "s"} flagged
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 text-pine">
                            <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.9} /> 3-way verdict {detail.match_verdict || "PASS"}
                          </span>
                        )}
                        <span className="hidden h-3 w-px bg-border sm:block" />
                        <span>{detail.po_number ? "PO on file" : "PO missing"}</span>
                        <span className="hidden h-3 w-px bg-border sm:block" />
                        <span>{detail.grn_missing ? "GRN missing" : "GRN & e-way bill cited"}</span>
                        <span className="hidden h-3 w-px bg-border sm:block" />
                        <span>{detail.supplier?.udyam_number ? "Udyam linked" : "Udyam missing"}</span>
                      </>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 text-ink-subtle">
                        <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.9} /> loading 3-way verdict…
                      </span>
                    )}
                    <span className="ml-auto font-mono text-[9.5px] font-semibold uppercase tracking-wide text-ink-subtle">
                      No LLM math · evidence cited
                    </span>
                  </div>

                  {/* Actions */}
                  <div className="mt-5 flex flex-wrap items-center gap-2.5">
                    <button
                      onClick={handleApprove}
                      disabled={!!busy || editing}
                      className="inline-flex min-h-[42px] items-center justify-center gap-2 rounded-xl bg-pine-dark px-5 py-3 text-[13px] font-bold text-white shadow-[0_8px_20px_rgba(14,77,74,0.22)] transition hover:bg-petrol active:scale-[0.985] disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {busy === "approve" ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : active.channel === "WHATSAPP" ? (
                        <MessageCircle className="h-4 w-4" strokeWidth={1.9} />
                      ) : (
                        <Send className="h-4 w-4" strokeWidth={1.9} />
                      )}
                      {primaryLabel}
                    </button>
                    <a
                      href={waUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex min-h-[42px] items-center justify-center gap-2 rounded-xl border border-pine/40 bg-white px-4 py-3 text-[12.5px] font-bold text-pine transition hover:border-pine hover:bg-pine-soft"
                    >
                      <MessageCircle className="h-4 w-4" strokeWidth={1.9} />
                      Open in WhatsApp
                      <ExternalLink className="h-3 w-3 opacity-70" strokeWidth={2} />
                    </a>
                    <button
                      onClick={() => setEditing((v) => !v)}
                      className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-[12px] font-semibold text-ink-muted transition hover:bg-canvas hover:text-petrol"
                    >
                      {editing ? <X className="h-3.5 w-3.5" strokeWidth={2} /> : <Pencil className="h-3.5 w-3.5" strokeWidth={1.9} />}
                      {editing ? "Cancel edit" : "Edit"}
                    </button>
                    <button
                      onClick={handleReject}
                      disabled={!!busy || editing}
                      className="ml-auto inline-flex items-center gap-1.5 rounded-lg px-2 py-2 text-[11.5px] font-semibold text-ink-subtle transition hover:bg-brick-soft hover:text-brick disabled:opacity-50"
                    >
                      {busy === "reject" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <XCircle className="h-3.5 w-3.5" strokeWidth={1.9} />}
                      Reject
                    </button>
                  </div>
                  <p className="mt-3 text-[10.5px] leading-relaxed text-ink-subtle">
                    Dispatch happens only after this click — SMTP when configured, otherwise the local mock outbox.
                    WhatsApp opens a free <span className="font-mono">wa.me</span> link from your own number; nothing auto-sends.
                  </p>
                </div>
              </motion.article>
            ) : source === "loading" ? (
              <motion.div
                key="loading-queue"
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                className="flex items-center justify-center gap-2 rounded-2xl border border-border bg-white p-10 text-[12.5px] text-ink-muted shadow-card"
              >
                <Loader2 className="h-4 w-4 animate-spin" /> Loading your approval queue…
              </motion.div>
            ) : source === "error" ? (
              <motion.div
                key="error-queue"
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                className="rounded-2xl border border-border bg-white p-8 text-center shadow-card"
              >
                <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-brick-soft text-brick">
                  <TriangleAlert className="h-6 w-6" strokeWidth={1.8} />
                </span>
                <h3 className="mt-4 font-display text-[19px] font-bold tracking-[-0.02em] text-petrol">Could not load your approval queue</h3>
                <p className="mx-auto mt-1.5 max-w-[420px] text-[12.5px] leading-relaxed text-ink-muted">
                  {loadError || "The PayGuard backend is unreachable."} Nothing is shown from any other account while the
                  connection is down.
                </p>
                <button
                  onClick={() => void loadApprovals(false)}
                  className="mt-5 inline-flex items-center gap-2 rounded-xl bg-pine-dark px-4 py-2.5 text-[12.5px] font-bold text-white transition hover:bg-petrol"
                >
                  <RefreshCw className="h-4 w-4" strokeWidth={1.9} />
                  Retry
                </button>
              </motion.div>
            ) : (
              <motion.div
                key="empty-queue"
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                className="rounded-2xl border border-border bg-white p-8 text-center shadow-card"
                data-testid="empty-approvals"
              >
                <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-pine-soft text-pine">
                  {workspace?.case_count === 0 ? (
                    <ShieldCheck className="h-6 w-6" strokeWidth={1.8} />
                  ) : (
                    <CheckCircle2 className="h-6 w-6" strokeWidth={1.8} />
                  )}
                </span>
                <h3 className="mt-4 font-display text-[19px] font-bold tracking-[-0.02em] text-petrol">
                  {workspace?.case_count === 0 ? `${companyLabel(user)} is ready for its first invoice` : "Approval queue is clear"}
                </h3>
                <p className="mx-auto mt-1.5 max-w-[440px] text-[12.5px] leading-relaxed text-ink-muted">
                  {workspace?.case_count === 0
                    ? "This private workspace has no invoices, drafts or dispatch history yet. Add your first invoice and PayGuard will queue follow-ups here for your approval as the MSMED §15 clock progresses."
                    : "No drafts are waiting for approval. Run the Day 7 / 25 / 38 / 43 cadence scan to queue pre-due-date follow-ups as PENDING_APPROVAL, or inspect an invoice in the 3-way audit."}
                </p>
                <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
                  {workspace?.case_count === 0 ? (
                    <button
                      onClick={() => setNewInvoiceOpen(true)}
                      className="inline-flex items-center gap-2 rounded-xl bg-pine-dark px-4 py-2.5 text-[12.5px] font-bold text-white transition hover:bg-petrol"
                    >
                      <Plus className="h-4 w-4" strokeWidth={2} />
                      Add your first invoice
                    </button>
                  ) : (
                    <button
                      onClick={handleScanQueue}
                      disabled={scanning}
                      className="inline-flex items-center gap-2 rounded-xl bg-pine-dark px-4 py-2.5 text-[12.5px] font-bold text-white transition hover:bg-petrol disabled:opacity-60"
                    >
                      {scanning ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" strokeWidth={1.9} />}
                      Run follow-up scan now
                    </button>
                  )}
                  <Link
                    href="/dashboard"
                    className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-white px-4 py-2.5 text-[12.5px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas"
                  >
                    Back to pipeline <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.9} />
                  </Link>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </section>

        {/* Right: Evidence & TReDS Verification */}
        <aside className="space-y-3.5">
          <div className="mb-2.5 px-0.5">
            <h2 className="text-[13px] font-bold text-petrol">Evidence &amp; TReDS Verification</h2>
          </div>

          {/* Gradient summary banner */}
          <div className="grain relative overflow-hidden rounded-2xl bg-[linear-gradient(135deg,#0C353C_0%,#0E4D4A_48%,#146664_100%)] p-4 text-white shadow-card">
            <div className="pointer-events-none absolute -right-8 -top-10 h-28 w-28 rounded-full bg-champagne/25 blur-2xl" />
            <div className="relative z-10">
              <p className="flex items-center gap-2 font-mono text-[11.5px] font-bold tabular-nums text-champagne">
                <ShieldCheck className="h-4 w-4" strokeWidth={1.9} />
                {verifiedCount}/4 Verified · {tredsReady ? "TReDS Ready" : "Draft only"}
              </p>
              <p className="mt-1.5 font-mono text-[10.5px] tabular-nums text-white/65">
                {active?.invoiceNo ?? "—"} · {invoiceValue > 0 ? wholeInr(invoiceValue) : "value on file"}
              </p>
            </div>
          </div>

          {/* Evidence checklist */}
          <div className="rounded-2xl border border-border bg-white p-4 shadow-card">
            <div className="space-y-0.5">
              {evidenceItems.length === 0 ? (
                <p className="px-1 py-3 text-center text-[11.5px] leading-relaxed text-ink-subtle">
                  {active ? "Loading the evidence trail for this draft…" : "Select a pending draft to inspect its evidence trail."}
                </p>
              ) : (
                evidenceItems.map((item) => (
                  <div key={item.label} className="flex items-center gap-2.5 border-b border-border/70 py-2.5 last:border-b-0">
                    {item.ok ? (
                      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-pine-soft text-pine">
                        <Check className="h-3.5 w-3.5" strokeWidth={2.5} />
                      </span>
                    ) : (
                      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brick-soft text-brick">
                        <X className="h-3.5 w-3.5" strokeWidth={2.5} />
                      </span>
                    )}
                    <div className="min-w-0 flex-1">
                      <p className="text-[12px] font-semibold text-ink">{item.label}</p>
                      <p className="truncate font-mono text-[9.5px] tabular-nums text-ink-subtle">{item.note}</p>
                    </div>
                    <span className={`text-[9.5px] font-bold ${item.ok ? "text-pine" : "text-brick"}`}>
                      {item.ok ? "Verified" : "Missing"}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Statutory clock */}
          <div className="rounded-xl border border-champagne/60 bg-champagne-soft px-3.5 py-3">
            <p className="flex items-center gap-1.5 font-mono text-[10.5px] font-bold tabular-nums text-ochre">
              <Clock3 className="h-3.5 w-3.5" strokeWidth={1.9} />
              {overdue > 0
                ? `Day ${activeDay} of ${windowDays} · ${overdue} days overdue`
                : `Day ${activeDay} of ${windowDays} · ${remaining} days remaining`}
            </p>
            <p className="mt-1 text-[10px] leading-relaxed text-[#8A6416]">
              MSMED Act §15 clock runs from acceptance. §16 interest begins the day after the due date.
            </p>
          </div>

          {/* Dossier actions */}
          <div className="space-y-2">
            <button
              onClick={handleDossier}
              disabled={active?.caseId == null || busy === "dossier"}
              className="flex h-10 w-full items-center justify-center gap-2 rounded-xl border border-border bg-white text-[12px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy === "dossier" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" strokeWidth={1.9} />}
              Download PDF dossier
            </button>
            <button
              onClick={handleDossier}
              disabled={active?.caseId == null || busy === "dossier"}
              className="flex h-10 w-full items-center justify-center gap-2 rounded-xl bg-copper text-[12px] font-bold text-white shadow-copper transition hover:bg-[#AB4E28] active:scale-[0.985] disabled:cursor-not-allowed disabled:opacity-50"
            >
              Prepare for TReDS
              <ArrowRight className="h-3.5 w-3.5" strokeWidth={2} />
            </button>
          </div>

          {/* Guardrail note */}
          <div className="flex items-start gap-2 rounded-xl border border-border bg-white/70 p-3">
            <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-pine" strokeWidth={1.9} />
            <p className="text-[10.5px] leading-relaxed text-ink-muted">
              Agents can only queue drafts. <span className="font-mono font-semibold text-petrol">approve_and_dispatch</span> is
              never exposed to them — approval happens only through this click or the Telegram inline button.
            </p>
          </div>
        </aside>
      </main>

      <NewInvoiceDialog
        open={newInvoiceOpen}
        onClose={() => setNewInvoiceOpen(false)}
        onCreated={handleInvoiceCreated}
      />
      <ToastStack toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
