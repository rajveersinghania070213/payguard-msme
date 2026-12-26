"use client";

import {
  ArrowRight,
  ArrowUpRight,
  Bot,
  CalendarClock,
  ChevronRight,
  ClipboardList,
  Database,
  FileText,
  Inbox,
  IndianRupee,
  MessageSquareText,
  RefreshCw,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import type { ReactNode } from "react";
import type { AgentRun, CaseCard, Dashboard } from "@/lib/types";
import {
  agentLabel,
  aiBadge,
  daysLabel,
  disputeKindLabel,
  formatDuration,
  modeLabel,
  riskMeta,
  statusMeta,
  timeAgo,
} from "@/lib/format";
import { aiProvider } from "@/lib/types";
import {
  DayProgress,
  EmptyBlock,
  RiskPill,
  SectionCard,
  Spinner,
  StatusPill,
  VerdictPill,
  cn,
} from "./ui";

interface DashboardViewProps {
  dashboard: Dashboard | null;
  activity: AgentRun[];
  seeding: boolean;
  refreshing: boolean;
  loading: boolean;
  onOpenCase: (id: number) => void;
  onOpenApprovals: () => void;
  onSeed: () => void;
  onOpenActivity: () => void;
  onOpenIntegrations: () => void;
}

export function DashboardView({
  dashboard,
  activity,
  seeding,
  refreshing,
  loading,
  onOpenCase,
  onOpenApprovals,
  onSeed,
  onOpenActivity,
  onOpenIntegrations,
}: DashboardViewProps) {
  if (!dashboard) {
    return <DashboardSkeleton />;
  }

  const d = dashboard;
  const blockedCount = d.status_counts["BLOCKED"] ?? 0;
  const acceptedCount =
    (d.status_counts["CLEARED"] ?? 0) +
    (d.status_counts["SUBMITTED"] ?? 0) +
    (d.status_counts["GRN_VERIFIED"] ?? 0) +
    (d.status_counts["AP_BOOKED"] ?? 0);
  const disputedCount = d.status_counts["DISPUTE_FLAGGED"] ?? 0;
  const annualRate = d.statutory.statutory_annual_rate_pct ?? round2(d.statutory.rbi_bank_rate_pct * d.statutory.interest_multiple);
  const capDays = d.statutory.cap_days ?? d.statutory.msme_cap_days ?? 45;
  const noAgreementDays = d.statutory.no_agreement_days ?? d.statutory.msme_no_agreement_days ?? 15;

  return (
    <div className="space-y-5">
      {/* ── Hero ─────────────────────────────────────────────── */}
      <section className="hero-bg relative overflow-hidden rounded-3xl p-6 text-white shadow-xl shadow-slate-900/15 sm:p-8">
        <div className="pointer-events-none absolute -right-24 -top-28 h-72 w-72 rounded-full border border-white/10" />
        <div className="pointer-events-none absolute -right-10 -top-10 h-48 w-48 rounded-full border border-white/10" />
        <div className="pointer-events-none absolute -bottom-24 left-1/3 h-56 w-56 rounded-full bg-emerald-400/10 blur-2xl" />
        <div className="relative grid gap-7 lg:grid-cols-[minmax(0,1fr)_300px] lg:items-center">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/[0.06] px-3 py-1 text-[10.5px] font-bold uppercase tracking-[0.14em] text-emerald-200">
              <span className="relative flex h-1.5 w-1.5">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-300 opacity-70" />
                <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-300" />
              </span>
              Payment Prevention Command Center
            </div>
            <h2 className="mt-4 max-w-2xl font-display text-[26px] font-extrabold leading-[1.15] tracking-[-0.025em] sm:text-[32px]">
              Stop payment delays <span className="text-emerald-300">before</span> the invoice reaches corporate AP.
            </h2>
            <p className="mt-3 max-w-2xl text-[13.5px] leading-6 text-slate-300">
              PayGuard&apos;s ADK agents read your PO, GRN-stamped challan, E-way bill and tax invoice, run a
              deterministic 3-way match firewall, and track buyer acceptance against the MSMED Act §15 clock —
              while every outbound message waits for your one-click approval.
            </p>
            <div className="mt-5 flex flex-wrap gap-2">
              {[
                {
                  icon: <Sparkles className="h-3 w-3" />,
                  label:
                    aiProvider(d.ai) === "local"
                      ? "Local Ollama + LiteLLM extraction"
                      : aiProvider(d.ai) === "gemini_free"
                        ? "Gemini free-tier extraction"
                        : "Deterministic extraction (AI off)",
                },
                { icon: <ShieldCheck className="h-3 w-3" />, label: "Zero LLM math · Python firewall" },
                { icon: <Inbox className="h-3 w-3" />, label: "Strict HITL dispatch" },
                { icon: <Scale className="h-3 w-3" />, label: "§15 / §16 / §43B(h) grounded" },
                { icon: <Sparkles className="h-3 w-3" />, label: "₹0 stack · no subscriptions" },
              ].map((chip) => (
                <span
                  key={chip.label}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.06] px-2.5 py-1.5 text-[11px] font-medium text-slate-200"
                >
                  <span className="text-emerald-300">{chip.icon}</span>
                  {chip.label}
                </span>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-white/10 bg-white/[0.07] p-4 backdrop-blur-sm">
            <div className="flex items-center justify-between text-[11px] text-slate-300">
              <span className="inline-flex items-center gap-1.5">
                <CalendarClock className="h-3.5 w-3.5 text-emerald-300" /> As of {d.as_of_in}
              </span>
              <span
                className="max-w-[62%] truncate rounded-md bg-white/10 px-1.5 py-0.5 font-mono text-[10px]"
                title={aiBadge(d.ai).title}
              >
                {aiBadge(d.ai).label}
              </span>
            </div>
            <div className="mt-3 font-display text-[27px] font-extrabold leading-none tracking-[-0.02em] text-white tabular">
              {d.total_at_risk_in}
            </div>
            <p className="mt-1.5 text-[11.5px] text-slate-300">
              At-risk receivables across {d.unpaid_count} unpaid invoice{d.unpaid_count === 1 ? "" : "s"} ({d.total_at_risk_short_in})
            </p>
            <div className="mt-4 flex flex-col gap-2">
              <button
                type="button"
                onClick={onSeed}
                disabled={seeding}
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-white px-3 py-2.5 text-[12.5px] font-bold text-slate-900 transition hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {seeding ? <Spinner className="h-3.5 w-3.5" /> : <Database className="h-3.5 w-3.5" />}
                {seeding ? "Running ingestion pipeline…" : d.case_count > 0 ? "Reload 3 demo fixtures" : "Load 3 demo fixtures"}
              </button>
              <button
                type="button"
                onClick={onOpenApprovals}
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/[0.06] px-3 py-2 text-[12.5px] font-semibold text-white transition hover:bg-white/[0.12]"
              >
                <Inbox className="h-3.5 w-3.5" />
                Review approval queue
                {d.pending_approvals_count > 0 ? (
                  <span className="rounded-full bg-amber-400 px-1.5 py-0.5 text-[10px] font-extrabold text-slate-900">
                    {d.pending_approvals_count}
                  </span>
                ) : null}
              </button>
            </div>
          </div>
        </div>
      </section>

      {seeding ? (
        <div className="flex items-start gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/80 px-4 py-3 text-emerald-900">
          <Spinner className="mt-0.5 h-4 w-4" />
          <div className="text-[12.5px] leading-5">
            <span className="font-semibold">Seeding the golden fixtures…</span> DocIngestionPipeline is parsing 12
            documents (4 per case) and running the 3-way match firewall. Live AI extraction (local Ollama, or Gemini
            free tier when configured) falls back to the deterministic engine automatically if the model is
            unavailable.
          </div>
        </div>
      ) : null}

      {/* ── KPI cards ────────────────────────────────────────── */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          variant="dark"
          label="Total At-Risk Receivables"
          value={d.total_at_risk_in}
          sub={`${d.total_at_risk_short_in} unpaid · ${d.unpaid_count} of ${d.case_count} cases`}
          icon={<IndianRupee className="h-4 w-4" />}
          footer={
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-emerald-200">
              <ShieldAlert className="h-3 w-3" /> {d.high_43bh_risk_count} §43B(h) high-risk · interest {d.interest_accrued_in}
            </span>
          }
        />
        <KpiCard
          label="Missing GRNs"
          value={String(d.missing_grn_count)}
          sub="Invoices without a plant-issued GRN or signed & stamped challan"
          icon={<ClipboardList className="h-4 w-4" />}
          tone="amber"
          footer={
            <span className="text-[11px] font-medium text-amber-700">
              {d.missing_grn_count > 0 ? "Buyer acceptance is unproven — hold submission" : "Every case has signed acceptance evidence"}
            </span>
          }
        />
        <KpiCard
          label="Open Disputes"
          value={String(d.open_disputes_count)}
          sub={`${formatMoney(d.disputed_value, d.disputed_value_in)} flagged from buyer reply triage`}
          icon={<MessageSquareText className="h-4 w-4" />}
          tone="rose"
          footer={
            <span className="text-[11px] font-medium text-rose-700">
              {d.open_disputes_count > 0 ? `${disputedCount} case${disputedCount === 1 ? "" : "s"} flagged · silent holds surfaced` : "No silent buyer disputes detected"}
            </span>
          }
        />
        <KpiCard
          label="Pending Approvals"
          value={String(d.pending_approvals_count)}
          sub="AI-drafted emails & WhatsApp notes awaiting your sign-off"
          icon={<Inbox className="h-4 w-4" />}
          tone="sky"
          onClick={d.pending_approvals_count > 0 ? onOpenApprovals : undefined}
          footer={
            d.pending_approvals_count > 0 ? (
              <span className="inline-flex items-center gap-1 text-[11px] font-bold text-sky-700">
                Open approval queue <ArrowRight className="h-3 w-3" />
              </span>
            ) : (
              <span className="text-[11px] font-medium text-slate-500">Queue clear · nothing sent without approval</span>
            )
          }
        />
      </div>

      {/* ── Secondary stat strip ─────────────────────────────── */}
      <div className="card grid grid-cols-2 overflow-hidden rounded-2xl xl:grid-cols-4">
        <MiniStat
          label="Blocked by firewall"
          value={d.blocked_value_in}
          hint={`${blockedCount} case${blockedCount === 1 ? "" : "s"} held pre-submission`}
          tone="rose"
        />
        <MiniStat
          label="Cleared & accepted"
          value={d.cleared_value_in}
          hint={`${acceptedCount} case${acceptedCount === 1 ? "" : "s"} past 3-way match`}
          tone="emerald"
        />
        <MiniStat
          label="Overdue exposure · §16"
          value={d.overdue_value_in}
          hint={`${d.overdue_count} overdue · interest accrued ${d.interest_accrued_in}`}
          tone={d.overdue_count > 0 ? "rose" : "slate"}
        />
        <MiniStat
          label="Verdict split"
          value={`${d.verdict_counts.PASS} PASS · ${d.verdict_counts.FAIL} FAIL`}
          hint={`${d.verdict_counts.PENDING} pending · ${d.high_43bh_risk_count} high §43B(h) risk`}
          tone="slate"
        />
      </div>

      {/* ── Main grid ────────────────────────────────────────── */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-5">
          <SectionCard
            title="Invoice Prevention Pipeline"
            subtitle="Every case on the MSMED §15 clock (Day 0 → 45) with §43B(h) risk. Click a row for the split-screen review."
            icon={<FileText className="h-4 w-4" />}
            bodyClassName="p-0"
            actions={
              <div className="hidden items-center gap-2 sm:flex">
                <LegendDot className="bg-emerald-500" label="On track" />
                <LegendDot className="bg-amber-500" label="Dispute / blocked" />
                <LegendDot className="bg-rose-500" label="Overdue" />
              </div>
            }
          >
            {d.pipeline.length === 0 ? (
              <div className="p-5">
                <EmptyBlock
                  icon={<Database className="h-7 w-7" />}
                  title="No invoice cases yet"
                  hint="Load the three golden fixtures — a clean 3-way match, a rate/HSN/quantity mismatch blocked by the firewall, and a missing-GRN quality dispute — to see PayGuard in action."
                  action={
                    <button type="button" onClick={onSeed} disabled={seeding} className="btn btn-primary">
                      {seeding ? <Spinner className="h-3.5 w-3.5" /> : <Database className="h-3.5 w-3.5" />}
                      {seeding ? "Seeding…" : "Load 3 demo fixtures"}
                    </button>
                  }
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1120px] border-collapse text-left">
                  <thead>
                    <tr className="text-[10px] font-bold uppercase tracking-[0.09em] text-slate-400">
                      <th className="px-5 py-3 font-bold">Case / Invoice</th>
                      <th className="px-3 py-3 font-bold">Supplier → Buyer</th>
                      <th className="px-3 py-3 text-right font-bold">Value</th>
                      <th className="px-3 py-3 font-bold">MSMED §15 window</th>
                      <th className="px-3 py-3 font-bold">Firewall</th>
                      <th className="px-3 py-3 font-bold">§43B(h) risk</th>
                      <th className="px-3 py-3 font-bold">Status</th>
                      <th className="px-3 py-3 font-bold">Due date</th>
                      <th className="w-9 px-3 py-3" />
                    </tr>
                  </thead>
                  <tbody>
                    {d.pipeline.map((c) => (
                      <PipelineRow key={c.id} c={c} onOpen={() => onOpenCase(c.id)} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <SectionCard
              title="Live agent activity"
              subtitle="Google ADK runs with model + deterministic fallback"
              icon={<Bot className="h-4 w-4" />}
              bodyClassName="p-0"
              actions={
                <button type="button" onClick={onOpenActivity} className="text-[11.5px] font-semibold text-emerald-700 hover:text-emerald-800">
                  View all →
                </button>
              }
            >
              {activity.length === 0 ? (
                <div className="px-5 py-6 text-center text-xs text-slate-500">
                  No agent runs yet. Seed the demo fixtures to watch DocIngestionPipeline, DisputeAndAcceptanceAgent and FollowUpAgent work.
                </div>
              ) : (
                <ul className="divide-y divide-slate-100">
                  {activity.slice(0, 5).map((run) => (
                    <li key={run.id} className="flex items-start gap-3 px-5 py-3">
                      <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-emerald-300">
                        <Bot className="h-3.5 w-3.5" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[12.5px] font-semibold text-slate-900">{agentLabel(run.agent_name)}</span>
                          <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
                            {run.action.replace(/_/g, " ")}
                          </span>
                          {run.case_no ? (
                            <span className="font-mono text-[10px] font-semibold text-emerald-700">{run.case_no}</span>
                          ) : null}
                        </div>
                        <p className="mt-0.5 line-clamp-2 text-[11.5px] leading-4.5 text-slate-600">{run.summary || "—"}</p>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[10.5px] text-slate-400">
                          <ModeChip mode={run.details?.mode} />
                          <span>{formatDuration(run.latency_ms)}</span>
                          <span>· {timeAgo(run.created_at)}</span>
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </SectionCard>

            <SectionCard
              title="Statutory guardrails"
              subtitle="Pure deterministic Python — zero LLM math"
              icon={<Scale className="h-4 w-4" />}
              bodyClassName="space-y-3 p-5"
            >
              <GuardrailRow
                tag="§15"
                title={`${capDays}-day cap · ${noAgreementDays}-day default`}
                text={`Written credit agreement capped at ${capDays} days. No written agreement ⇒ payment due in ${noAgreementDays} days from acceptance.`}
                tone="emerald"
              />
              <GuardrailRow
                tag="§16"
                title={`${annualRate}% p.a. compound interest`}
                text={`3× RBI bank rate (${d.statutory.rbi_bank_rate_pct}%) compounded monthly from the day after the §15 due date.`}
                tone="sky"
              />
              <GuardrailRow
                tag="§43B(h)"
                title="Buyer deduction leverage"
                text="If an MSME supplier is paid beyond the §15 limit, the buyer's Income-tax deduction is deferred to the year of actual payment."
                tone="amber"
              />
              <button
                type="button"
                onClick={onOpenIntegrations}
                className="inline-flex items-center gap-1 text-[11.5px] font-semibold text-emerald-700 hover:text-emerald-800"
              >
                Inspect MCP integrations &amp; ledgers <ArrowUpRight className="h-3 w-3" />
              </button>
            </SectionCard>
          </div>
        </div>

        {/* Right rail */}
        <div className="space-y-5">
          <SectionCard
            title="Needs attention"
            subtitle="Overdue → disputes → firewall blocks → pending drafts"
            icon={<TriangleAlert className="h-4 w-4" />}
            bodyClassName="p-2.5"
          >
            {d.attention.length === 0 ? (
              <div className="px-3 py-5 text-center text-xs text-slate-500">
                Nothing needs attention right now.
              </div>
            ) : (
              <ul className="space-y-1.5">
                {d.attention.map((a) => {
                  const sm = statusMeta(a.status);
                  return (
                    <li key={a.id}>
                      <button
                        type="button"
                        onClick={() => onOpenCase(a.id)}
                        className="group flex w-full items-start gap-2.5 rounded-xl border border-transparent px-2.5 py-2.5 text-left transition hover:border-slate-200 hover:bg-slate-50"
                      >
                        <span className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full", sm.dot)} />
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center justify-between gap-2">
                            <span className="font-mono text-[10.5px] font-bold text-slate-500">{a.case_no}</span>
                            <span className="text-[11.5px] font-bold tabular text-slate-900">{a.invoice_value_in}</span>
                          </span>
                          <span className="mt-1 block text-[12px] font-semibold leading-4.5 text-slate-800">{a.reason}</span>
                          <span className="mt-1 block truncate text-[11px] text-slate-500">
                            {a.invoice_number} · {a.buyer_name}
                          </span>
                          <span className="mt-1.5 flex flex-wrap items-center gap-1.5">
                            <StatusPill status={a.status} />
                            {a.pending_drafts > 0 ? (
                              <span className="rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800">
                                {a.pending_drafts} draft{a.pending_drafts === 1 ? "" : "s"} pending
                              </span>
                            ) : null}
                            {a.days_overdue && a.days_overdue > 0 ? (
                              <span className="text-[10.5px] font-semibold text-rose-600">{daysLabel(a.days_overdue)} overdue</span>
                            ) : a.days_remaining != null ? (
                              <span className="text-[10.5px] text-slate-500">due in {daysLabel(a.days_remaining)}</span>
                            ) : null}
                          </span>
                        </span>
                        <ChevronRight className="mt-1 h-3.5 w-3.5 shrink-0 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-slate-500" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </SectionCard>

          <SectionCard
            title="AI engine"
            subtitle="Free & no-subscription edition · configured in backend/.env"
            icon={<Sparkles className="h-4 w-4" />}
            bodyClassName="space-y-2.5 p-5 text-[11.5px]"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">Runtime mode</span>
              <span className="rounded-md bg-slate-900 px-2 py-0.5 font-mono text-[10.5px] font-semibold text-emerald-300">
                AI_MODE={d.ai.mode}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">Provider</span>
              <span className={cn("font-semibold", d.ai.live_ai_enabled ? "text-emerald-700" : "text-amber-700")}>
                {d.ai.provider_label || (d.ai.live_ai_enabled ? "Live AI" : "Offline deterministic")}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">
                {aiProvider(d.ai) === "local" ? "Ollama reachable" : aiProvider(d.ai) === "gemini_free" ? "Gemini key" : "Live AI"}
              </span>
              <span className={cn("font-semibold", d.ai.live_ai_enabled ? "text-emerald-700" : "text-amber-700")}>
                {aiProvider(d.ai) === "local"
                  ? d.ai.ollama_reachable === false
                    ? "No — deterministic fallback"
                    : d.ai.live_ai_enabled
                      ? `Yes · ${d.ai.ollama_api_base || "localhost:11434"}`
                      : "Disabled"
                  : d.ai.live_ai_enabled
                    ? "Enabled"
                    : "Disabled (deterministic)"}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">Fast model</span>
              <span className="font-mono text-[10.5px] text-slate-700">{d.ai.fast_model}</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">Reasoning model</span>
              <span className="font-mono text-[10.5px] text-slate-700">{d.ai.reasoning_model}</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">Response cache</span>
              <span className="font-mono text-[10.5px] text-slate-700">
                {d.ai.cache
                  ? `${d.ai.cache.entries ?? 0} entries · ${d.ai.cache.hits ?? 0} hits`
                  : "SQLite SHA-256"}
              </span>
            </div>
            <div className="rounded-xl bg-slate-50 p-3 text-[11px] leading-4.5 text-slate-600 ring-1 ring-inset ring-slate-200/70">
              <span className="font-semibold text-slate-800">Zero-cost reliability:</span> local Ollama via LiteLLM
              (<span className="font-mono text-[10px]">ollama_chat/*</span>) is the default; Gemini free tier is optional
              with exponential backoff. OCR (RapidOCR/pypdf) runs on-device, and a deterministic baseline guarantees
              every verdict and number even when no model is reachable.
            </div>
          </SectionCard>
        </div>
      </div>

      {refreshing ? (
        <div className="fixed bottom-5 left-1/2 z-40 -translate-x-1/2 rounded-full border border-slate-200 bg-white/95 px-3.5 py-1.5 text-[11px] font-medium text-slate-600 shadow-lg backdrop-blur">
          <span className="inline-flex items-center gap-1.5">
            <RefreshCw className="h-3 w-3 animate-spin" /> Refreshing…
          </span>
        </div>
      ) : null}
    </div>
  );
}

// ── Sub components ───────────────────────────────────────────────────

function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

function formatMoney(_value: number, preformatted: string | undefined): string {
  return preformatted || "₹0.00";
}

function KpiCard({
  label,
  value,
  sub,
  icon,
  footer,
  tone = "slate",
  variant = "light",
  onClick,
}: {
  label: string;
  value: string;
  sub: string;
  icon: ReactNode;
  footer?: ReactNode;
  tone?: "emerald" | "amber" | "rose" | "sky" | "slate";
  variant?: "light" | "dark";
  onClick?: () => void;
}) {
  const toneMap: Record<string, { icon: string; bar: string }> = {
    emerald: { icon: "bg-emerald-50 text-emerald-700 ring-emerald-200", bar: "bg-emerald-500" },
    amber: { icon: "bg-amber-50 text-amber-700 ring-amber-200", bar: "bg-amber-500" },
    rose: { icon: "bg-rose-50 text-rose-700 ring-rose-200", bar: "bg-rose-500" },
    sky: { icon: "bg-sky-50 text-sky-700 ring-sky-200", bar: "bg-sky-500" },
    slate: { icon: "bg-slate-100 text-slate-700 ring-slate-200", bar: "bg-slate-400" },
  };

  if (variant === "dark") {
    return (
      <div className="card-hover relative overflow-hidden rounded-2xl border border-slate-800 bg-gradient-to-br from-slate-900 via-slate-900 to-emerald-950 p-5 text-white shadow-lg shadow-slate-900/15">
        <div className="pointer-events-none absolute -right-10 -top-12 h-36 w-36 rounded-full bg-emerald-400/15 blur-2xl" />
        <div className="relative flex items-start justify-between gap-3">
          <div>
            <p className="text-[10.5px] font-bold uppercase tracking-[0.1em] text-emerald-200/80">{label}</p>
            <p className="mt-2 font-display text-[27px] font-extrabold leading-none tracking-[-0.02em] tabular">{value}</p>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white/10 text-emerald-200 ring-1 ring-inset ring-white/15">
            {icon}
          </span>
        </div>
        <p className="relative mt-2.5 text-[11.5px] leading-4.5 text-slate-300">{sub}</p>
        {footer ? <div className="relative mt-3 border-t border-white/10 pt-2.5">{footer}</div> : null}
      </div>
    );
  }

  const t = toneMap[tone] ?? toneMap.slate;
  const Comp = onClick ? "button" : "div";
  return (
    <Comp
      type={onClick ? "button" : undefined}
      onClick={onClick}
      className={cn(
        "card card-hover relative overflow-hidden rounded-2xl p-5 text-left",
        onClick && "cursor-pointer",
      )}
    >
      <span className={cn("absolute left-0 top-5 h-8 w-[3px] rounded-r-full", t.bar)} />
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[10.5px] font-bold uppercase tracking-[0.1em] text-slate-500">{label}</p>
          <p className="mt-2 font-display text-[30px] font-extrabold leading-none tracking-[-0.02em] text-slate-900 tabular">
            {value}
          </p>
        </div>
        <span className={cn("flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ring-1 ring-inset", t.icon)}>
          {icon}
        </span>
      </div>
      <p className="mt-2.5 text-[11.5px] leading-4.5 text-slate-500">{sub}</p>
      {footer ? <div className="mt-3 border-t border-slate-100 pt-2.5">{footer}</div> : null}
    </Comp>
  );
}

function MiniStat({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: string;
  hint: string;
  tone: "emerald" | "rose" | "amber" | "sky" | "slate";
}) {
  const dot = {
    emerald: "bg-emerald-500",
    rose: "bg-rose-500",
    amber: "bg-amber-500",
    sky: "bg-sky-500",
    slate: "bg-slate-400",
  }[tone];
  return (
    <div className="flex flex-col gap-1 px-5 py-4">
      <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-[0.09em] text-slate-500">
        <span className={cn("h-1.5 w-1.5 rounded-full", dot)} />
        {label}
      </span>
      <span className="font-display text-[17px] font-extrabold tracking-[-0.01em] text-slate-900 tabular">{value}</span>
      <span className="text-[11px] text-slate-500">{hint}</span>
    </div>
  );
}

function LegendDot({ className, label }: { className: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[10.5px] font-medium text-slate-500">
      <span className={cn("h-1.5 w-1.5 rounded-full", className)} />
      {label}
    </span>
  );
}

function PipelineRow({ c, onOpen }: { c: CaseCard; onOpen: () => void }) {
  const risk = riskMeta(c.risk_43bh);
  return (
    <tr
      onClick={onOpen}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onOpen();
        }
      }}
      className="group cursor-pointer border-t border-slate-100 align-middle transition hover:bg-slate-50/80 focus:bg-slate-50 focus:outline-none"
    >
      <td className="px-5 py-3.5">
        <div className="font-mono text-[10.5px] font-bold tracking-wide text-emerald-700">{c.case_no}</div>
        <div className="mt-0.5 text-[13px] font-semibold text-slate-900">{c.invoice_number || "No invoice parsed"}</div>
        <div className="mt-0.5 text-[11px] text-slate-500">
          {c.invoice_date_in || "—"} · PO {c.po_number || "—"}
        </div>
      </td>
      <td className="max-w-[200px] px-3 py-3.5">
        <div className="truncate text-[12.5px] font-semibold text-slate-800" title={c.supplier_name}>
          {c.supplier_name}
        </div>
        <div className="mt-0.5 flex items-center gap-1 truncate text-[11px] text-slate-500" title={c.buyer_name}>
          <ArrowRight className="h-3 w-3 shrink-0 text-slate-400" />
          <span className="truncate">{c.buyer_name}</span>
        </div>
      </td>
      <td className="px-3 py-3.5 text-right">
        <div className="text-[13px] font-bold text-slate-900 tabular">{c.total_value_in}</div>
        <div className="mt-0.5 text-[10.5px] text-slate-500">
          taxable {c.taxable_value > 0 ? `₹${c.taxable_value.toLocaleString("en-IN")}` : "—"}
        </div>
      </td>
      <td className="min-w-[210px] px-3 py-3.5">
        <DayProgress timeline={c.timeline} status={c.status} />
        <div className="mt-1.5 text-[10px] text-slate-400">
          {c.recommended_milestone ? (
            <span>
              Next nudge: <span className="font-semibold text-slate-500">{(c.recommended_milestone || "").replace(/_/g, " ").toLowerCase()}</span>
            </span>
          ) : (
            "No milestone pending"
          )}
        </div>
      </td>
      <td className="px-3 py-3.5">
        <VerdictPill verdict={c.match_verdict} />
        <div className="mt-1 text-[10.5px]">
          {c.match_verdict === "FAIL" ? (
            <span className="font-semibold text-rose-600" title={c.top_blockers.map((b) => b.label).join("\n")}>
              {c.blocker_count} blocker{c.blocker_count === 1 ? "" : "s"}
            </span>
          ) : c.match_verdict === "PASS" ? (
            <span className="text-emerald-700">All checks green</span>
          ) : (
            <span className="text-slate-400">Awaiting ingest</span>
          )}
        </div>
        {c.warning_count > 0 ? (
          <div className="mt-0.5 text-[10px] text-amber-600">{c.warning_count} warning{c.warning_count === 1 ? "" : "s"}</div>
        ) : null}
      </td>
      <td className="px-3 py-3.5">
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset",
            risk.badge,
          )}
        >
          <span className={cn("h-1.5 w-1.5 rounded-full", risk.dot)} />
          {c.risk_43bh === "HIGH" ? "High risk" : c.risk_43bh === "WATCH" ? "Watch" : c.risk_43bh === "CLEARED" ? "Protected" : "—"}
        </span>
        <div className="mt-1 text-[10px] text-slate-400">§43B(h) deduction</div>
      </td>
      <td className="px-3 py-3.5">
        <StatusPill status={c.status} />
        <div className="mt-1.5 flex flex-wrap items-center gap-1">
          {c.pending_drafts > 0 ? (
            <span className="inline-flex items-center gap-1 rounded-md bg-amber-50 px-1.5 py-0.5 text-[10px] font-bold text-amber-800 ring-1 ring-inset ring-amber-200">
              <Inbox className="h-2.5 w-2.5" /> {c.pending_drafts} pending
            </span>
          ) : null}
          {c.dispute_kind ? (
            <span className="rounded-md bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 ring-1 ring-inset ring-amber-200">
              {disputeKindLabel(c.dispute_kind)}
            </span>
          ) : null}
          {c.grn_missing ? (
            <span className="rounded-md bg-rose-50 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700 ring-1 ring-inset ring-rose-200">
              GRN missing
            </span>
          ) : null}
          {c.sap_booking_id ? (
            <span className="rounded-md bg-sky-50 px-1.5 py-0.5 text-[10px] font-semibold text-sky-700 ring-1 ring-inset ring-sky-200">
              SAP booked
            </span>
          ) : null}
        </div>
      </td>
      <td className="px-3 py-3.5">
        <div className="text-[12.5px] font-semibold text-slate-800 tabular">{c.due_date_in || "—"}</div>
        <div className="mt-0.5 text-[10.5px]">
          {c.timeline?.is_overdue || c.status === "OVERDUE" ? (
            <span className="font-bold text-rose-600">Overdue {daysLabel(c.timeline?.days_overdue)}</span>
          ) : c.timeline ? (
            <span className="text-slate-500">
              {c.timeline.days_remaining === 0 ? "Due today" : `${c.timeline.days_remaining}d remaining`}
            </span>
          ) : (
            <span className="text-slate-400">No anchor</span>
          )}
        </div>
        {c.expected_payment_date_in ? (
          <div className="mt-0.5 text-[10px] text-slate-400">Buyer ETA {c.expected_payment_date_in}</div>
        ) : null}
      </td>
      <td className="px-3 py-3.5 text-right">
        <ChevronRight className="ml-auto h-4 w-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-emerald-600" />
      </td>
    </tr>
  );
}

function ModeChip({ mode }: { mode?: string }) {
  const live = mode === "live";
  return (
    <span
      className={cn(
        "rounded px-1.5 py-0.5 text-[10px] font-semibold ring-1 ring-inset",
        live ? "bg-emerald-50 text-emerald-700 ring-emerald-200" : "bg-slate-100 text-slate-600 ring-slate-200",
      )}
    >
      {modeLabel(mode)}
    </span>
  );
}

function GuardrailRow({
  tag,
  title,
  text,
  tone,
}: {
  tag: string;
  title: string;
  text: string;
  tone: "emerald" | "sky" | "amber";
}) {
  const toneCls = {
    emerald: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    sky: "bg-sky-50 text-sky-700 ring-sky-200",
    amber: "bg-amber-50 text-amber-800 ring-amber-200",
  }[tone];
  return (
    <div className="flex items-start gap-3">
      <span className={cn("mt-0.5 inline-flex shrink-0 items-center rounded-lg px-2 py-1 font-mono text-[10.5px] font-bold ring-1 ring-inset", toneCls)}>
        {tag}
      </span>
      <div className="min-w-0">
        <p className="text-[12.5px] font-semibold text-slate-900">{title}</p>
        <p className="mt-0.5 text-[11.5px] leading-4.5 text-slate-600">{text}</p>
      </div>
    </div>
  );
}

function DashboardSkeleton() {
  return (
    <div className="space-y-5">
      <div className="shimmer h-[228px] rounded-3xl" />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="shimmer h-[150px] rounded-2xl" />
        ))}
      </div>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="shimmer h-[360px] rounded-2xl" />
        <div className="shimmer h-[360px] rounded-2xl" />
      </div>
    </div>
  );
}
