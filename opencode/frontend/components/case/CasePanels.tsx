"use client";

import { useState, type ReactNode } from "react";
import {
  ArrowRight,
  Bot,
  CalendarClock,
  CheckCircle2,
  Clock,
  FileText,
  Inbox,
  Info,
  Mail,
  MessageCircle,
  MessageSquareText,
  Scale,
  Send,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import type { CaseDetail, Draft, Interest, ThreadMessage, Timeline } from "@/lib/types";
import {
  agentLabel,
  channelLabel,
  disputeKindLabel,
  draftStatusMeta,
  formatDateTime,
  formatDuration,
  formatInr,
  milestoneDescription,
  milestoneLabel,
  modeLabel,
  modelLabel,
  riskMeta,
  timeAgo,
} from "@/lib/format";
import { Badge, DayProgress, DraftStatusPill, EmptyBlock, KeyValue, RiskPill, StatusPill, cn } from "../ui";

type TabKey = "timeline" | "threads" | "drafts" | "runs";

const MILESTONE_ORDER: { key: string; label: string; hint: string }[] = [
  { key: "POST_DELIVERY", label: "Post-delivery", hint: "Day 1 · confirm receipt & GRN" },
  { key: "MID_CYCLE", label: "Mid-cycle", hint: "Halfway through credit window" },
  { key: "PRE_DUE_DATE", label: "Pre-due date", hint: "Gentle reminder before §15 due" },
  { key: "STATUTORY_THRESHOLD", label: "Statutory threshold", hint: "Due date · §16 interest trigger" },
];

const BASIS_LABELS: Record<string, string> = {
  WRITTEN_AGREEMENT: "Written agreement",
  CAPPED_AT_45_DAYS: "Written agreement — capped at 45 days",
  NO_WRITTEN_AGREEMENT_DEFAULT_15: "No written agreement — 15-day default",
};

const TIMELINE_STATUS_LABELS: Record<string, string> = {
  BEFORE_DUE: "Before due date",
  DUE_TODAY: "Due today",
  OVERDUE: "Overdue",
  PAID_ON_TIME: "Paid on time",
  PAID_LATE: "Paid late",
};

export function CaseTabs({
  detail,
  onOpenApprovals,
  onOpenReplyComposer,
  onOpenFollowupComposer,
}: {
  detail: CaseDetail;
  onOpenApprovals: (draftId?: string) => void;
  onOpenReplyComposer: () => void;
  onOpenFollowupComposer: () => void;
}) {
  const [tab, setTab] = useState<TabKey>("timeline");
  const pendingDrafts = detail.pending_approvals.length;
  const openDispute = detail.open_dispute;

  const tabs: { key: TabKey; label: string; icon: ReactNode; badge?: ReactNode }[] = [
    {
      key: "timeline",
      label: "Timeline & §43B(h)",
      icon: <CalendarClock className="h-3.5 w-3.5" />,
      badge: detail.timeline ? <RiskPill risk={detail.timeline.section_43bh_risk} /> : undefined,
    },
    {
      key: "threads",
      label: "Buyer Threads & Disputes",
      icon: <MessageSquareText className="h-3.5 w-3.5" />,
      badge: (
        <span
          className={cn(
            "rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular ring-1 ring-inset",
            openDispute
              ? "bg-amber-50 text-amber-800 ring-amber-200"
              : "bg-slate-100 text-slate-600 ring-slate-200",
          )}
        >
          {detail.threads.length}
          {openDispute ? " · dispute" : ""}
        </span>
      ),
    },
    {
      key: "drafts",
      label: "Drafts",
      icon: <Inbox className="h-3.5 w-3.5" />,
      badge: (
        <span
          className={cn(
            "rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular ring-1 ring-inset",
            pendingDrafts > 0
              ? "bg-amber-100 text-amber-800 ring-amber-200"
              : "bg-slate-100 text-slate-600 ring-slate-200",
          )}
        >
          {detail.drafts.length}
          {pendingDrafts > 0 ? ` · ${pendingDrafts} pending` : ""}
        </span>
      ),
    },
    {
      key: "runs",
      label: "Agent Runs",
      icon: <Bot className="h-3.5 w-3.5" />,
      badge: (
        <span className="rounded-full bg-slate-100 px-1.5 py-0.5 text-[10px] font-bold tabular text-slate-600 ring-1 ring-inset ring-slate-200">
          {detail.agent_runs.length}
        </span>
      ),
    },
  ];

  return (
    <section className="card overflow-hidden rounded-2xl">
      <div className="flex gap-1 overflow-x-auto border-b border-slate-200/80 bg-slate-50/70 px-3 pt-3">
        {tabs.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            className={cn(
              "inline-flex shrink-0 items-center gap-1.5 rounded-t-xl border border-b-0 px-3.5 py-2.5 text-[12px] font-semibold transition",
              tab === t.key
                ? "border-slate-200 bg-white text-slate-900 shadow-[0_1px_0_white]"
                : "border-transparent text-slate-500 hover:bg-white/60 hover:text-slate-800",
            )}
          >
            {t.icon}
            {t.label}
            {t.badge ? <span className="ml-0.5">{t.badge}</span> : null}
          </button>
        ))}
      </div>
      <div className="p-4 sm:p-5">
        {tab === "timeline" ? <TimelinePanel timeline={detail.timeline} interest={detail.interest} status={detail.status} /> : null}
        {tab === "threads" ? (
          <ThreadsPanel detail={detail} onOpenReplyComposer={onOpenReplyComposer} />
        ) : null}
        {tab === "drafts" ? (
          <DraftsPanel
            drafts={detail.drafts}
            onOpenApprovals={onOpenApprovals}
            onOpenFollowupComposer={onOpenFollowupComposer}
          />
        ) : null}
        {tab === "runs" ? <RunsPanel detail={detail} /> : null}
      </div>
    </section>
  );
}

// ── Timeline panel ───────────────────────────────────────────────────
function TimelinePanel({
  timeline,
  interest,
  status,
}: {
  timeline: Timeline | null;
  interest: Interest | null;
  status: string;
}) {
  if (!timeline) {
    return (
      <EmptyBlock
        icon={<CalendarClock className="h-7 w-7" />}
        title="No acceptance anchor yet"
        hint="The MSMED §15 clock starts once a delivery challan / GRN / invoice date is available from parsed documents."
      />
    );
  }
  const risk = riskMeta(timeline.section_43bh_risk);
  const recommended = timeline.recommended_milestone;
  const overdue = timeline.is_overdue || timeline.status === "OVERDUE" || timeline.status === "PAID_LATE";
  const paid = timeline.status === "PAID_ON_TIME" || timeline.status === "PAID_LATE";

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.18fr)_minmax(0,1fr)]">
      {/* Left: §15 clock */}
      <div className="rounded-2xl border border-slate-200/80 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="inline-flex items-center gap-1.5 font-display text-[14px] font-bold text-slate-900">
            <Clock className="h-4 w-4 text-emerald-600" /> MSMED Act §15 payment clock
          </h3>
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge
              className={cn(
                "ring-1 ring-inset",
                paid
                  ? timeline.status === "PAID_ON_TIME"
                    ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                    : "bg-rose-50 text-rose-700 ring-rose-200"
                  : overdue
                    ? "bg-rose-50 text-rose-700 ring-rose-200"
                    : "bg-sky-50 text-sky-700 ring-sky-200",
              )}
            >
              {TIMELINE_STATUS_LABELS[timeline.status] || timeline.status}
            </Badge>
            <Badge className="bg-slate-100 text-slate-600 ring-slate-200">as of {timeline.as_of_in}</Badge>
          </div>
        </div>

        <div className="mt-4">
          <DayProgress timeline={timeline} status={status} />
        </div>

        <div className="mt-1.5 flex items-center justify-between text-[9.5px] font-medium text-slate-400">
          <span>Day 0 · acceptance {timeline.acceptance_date_in}</span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-2 w-[2px] rounded bg-slate-800" /> §15 due {timeline.due_date_in}
            <span className="ml-2 text-slate-300">|</span> Day {timeline.statutory_cap_days} statutory cap
          </span>
        </div>

        <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3.5 sm:grid-cols-3">
          <KeyValue label="Acceptance anchor" value={timeline.acceptance_date_in} />
          <KeyValue label="Effective credit days" value={`${timeline.effective_credit_days} days`} />
          <KeyValue label="Credit claimed" value={timeline.credit_days_claimed != null ? `${timeline.credit_days_claimed} days` : "—"} />
          <KeyValue
            label="§15 due date"
            value={
              <span className={cn("font-bold", overdue ? "text-rose-700" : "text-emerald-700")}>{timeline.due_date_in}</span>
            }
          />
          <KeyValue
            label="Statutory 45-day limit"
            value={`${timeline.statutory_limit_date_in}`}
            mono
          />
          <KeyValue
            label={overdue ? "Overdue by" : "Days remaining"}
            value={
              overdue ? (
                <span className="font-bold text-rose-700">{timeline.days_overdue} days</span>
              ) : (
                <span className="font-bold text-slate-900">{Math.max(0, timeline.days_remaining)} days</span>
              )
            }
          />
        </dl>

        <div className="mt-4 rounded-xl bg-slate-50 px-3.5 py-3 text-[11.5px] leading-5 text-slate-600 ring-1 ring-inset ring-slate-200/70">
          <div className="mb-1 flex flex-wrap items-center gap-1.5">
            <span className="rounded-md bg-white px-1.5 py-0.5 text-[10px] font-bold text-slate-700 ring-1 ring-inset ring-slate-200">
              {BASIS_LABELS[timeline.basis] || timeline.basis}
            </span>
            <span className="text-[10.5px] text-slate-400">
              {timeline.has_written_agreement ? "Written credit agreement on record" : "No written agreement"}
              {timeline.capped ? " · capped at 45 days" : ""} · {timeline.days_since_acceptance} day(s) since acceptance
            </span>
          </div>
          {timeline.basis_note}
        </div>

        {/* Milestones */}
        <div className="mt-4">
          <div className="mb-2 flex items-center justify-between">
            <h4 className="text-[10.5px] font-bold uppercase tracking-[0.08em] text-slate-500">
              Follow-up milestones
            </h4>
            {recommended ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-200">
                <Sparkles className="h-2.5 w-2.5" /> Recommended: {milestoneLabel(recommended)}
              </span>
            ) : (
              <span className="text-[10px] text-slate-400">No milestone pending</span>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {MILESTONE_ORDER.map((m) => {
              const active = recommended === m.key;
              return (
                <div
                  key={m.key}
                  className={cn(
                    "rounded-xl border px-2.5 py-2",
                    active ? "border-emerald-300 bg-emerald-50/70 ring-1 ring-emerald-200" : "border-slate-200/80 bg-white",
                  )}
                >
                  <div className={cn("text-[10.5px] font-bold", active ? "text-emerald-800" : "text-slate-700")}>
                    {m.label}
                  </div>
                  <div className={cn("mt-0.5 text-[11.5px] font-semibold tabular", active ? "text-emerald-900" : "text-slate-800")}>
                    {timeline.milestones_in?.[m.key] || "—"}
                  </div>
                  <div className="mt-0.5 text-[9.5px] leading-3.5 text-slate-400">{m.hint}</div>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Right: risk & interest */}
      <div className="space-y-4">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="inline-flex items-center gap-1.5 font-display text-[14px] font-bold text-slate-900">
              <Scale className="h-4 w-4 text-amber-600" /> Income-tax §43B(h) exposure
            </h3>
            <RiskPill risk={timeline.section_43bh_risk} />
          </div>
          <p className="mt-2.5 text-[12px] leading-5 text-slate-600">{timeline.section_43bh?.note}</p>
          <div className="mt-3 flex flex-wrap gap-1.5 text-[10px] font-semibold">
            <span className="rounded-lg bg-slate-100 px-2 py-1 text-slate-600">{timeline.msmed_section}</span>
            <span className="rounded-lg bg-slate-100 px-2 py-1 text-slate-600">urgency: {timeline.urgency}</span>
            <span className="rounded-lg bg-emerald-50 px-2 py-1 text-emerald-700 ring-1 ring-inset ring-emerald-200">
              computed · deterministic-python
            </span>
          </div>
        </div>

        <div
          className={cn(
            "rounded-2xl border p-4",
            interest
              ? "border-rose-200 bg-gradient-to-br from-rose-50/80 to-orange-50/60"
              : "border-slate-200/80 bg-white",
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <h3 className="inline-flex items-center gap-1.5 font-display text-[14px] font-bold text-slate-900">
              <CalendarClock className="h-4 w-4 text-rose-500" /> MSMED §16 statutory interest
            </h3>
            {interest ? (
              <Badge className="bg-rose-100 text-rose-700 ring-rose-200">Accruing</Badge>
            ) : (
              <Badge className="bg-slate-100 text-slate-600 ring-slate-200">Not accrued</Badge>
            )}
          </div>

          {interest ? (
            <>
              <div className="mt-3 grid grid-cols-2 gap-3">
                <KeyValue label="Principal" value={interest.principal_in} />
                <KeyValue
                  label="Interest accrued"
                  value={<span className="font-bold text-rose-700">{interest.interest_in}</span>}
                />
                <KeyValue label="Total payable" value={interest.total_payable_in} />
                <KeyValue label="Overdue days" value={`${interest.overdue_days} days`} />
                <KeyValue label="Rate (3× RBI bank rate)" value={`${interest.statutory_annual_rate_pct}% p.a.`} />
                <KeyValue
                  label="Compounding"
                  value={`${interest.full_months} month(s) + ${interest.residual_days} residual day(s)`}
                />
              </div>
              <div className="mt-3 rounded-xl bg-white/80 px-3 py-2.5 font-mono text-[10.5px] leading-5 text-slate-700 ring-1 ring-inset ring-rose-200/70">
                {interest.formula}
              </div>
              <p className="mt-2 text-[10.5px] leading-4 text-slate-500">{interest.legal_basis}</p>
            </>
          ) : (
            <div className="mt-2.5 space-y-2">
              <p className="text-[12px] leading-5 text-slate-600">
                {timeline.status === "PAID_ON_TIME" ? (
                  <>
                    Paid on {timeline.paid_date_in} — within the §15 due date. No §16 interest accrues and the
                    buyer&apos;s §43B(h) deduction is protected.
                  </>
                ) : (
                  <>
                    No interest accrued yet. If the buyer misses the §15 due date ({timeline.due_date_in}), §16
                    interest compounds monthly at 3× the RBI bank rate (16.5% p.a. on the 5.50% default) on the
                    unpaid invoice value until payment.
                  </>
                )}
              </p>
              <div className="flex items-start gap-2 rounded-xl bg-slate-50 px-3 py-2.5 text-[11px] leading-4.5 text-slate-600 ring-1 ring-inset ring-slate-200/70">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                The statutory clock starts the day after the §15 appointed day — no notice or reminder is required
                before interest begins to accrue.
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Threads panel ────────────────────────────────────────────────────
function extractedChips(msg: ThreadMessage): { label: string; value: string }[] {
  const ex = msg.extracted || {};
  const out: { label: string; value: string }[] = [];
  if (ex.grn_number) out.push({ label: "GRN", value: String(ex.grn_number) });
  if (ex.grn_date) out.push({ label: "GRN date", value: String(ex.grn_date) });
  if (ex.sap_booking_id) out.push({ label: "SAP booking", value: String(ex.sap_booking_id) });
  if (ex.expected_payment_date) out.push({ label: "Expected payment", value: String(ex.expected_payment_date) });
  if (ex.dispute_kind) out.push({ label: "Dispute", value: disputeKindLabel(String(ex.dispute_kind)) });
  if (ex.draft_id) out.push({ label: "Draft", value: String(ex.draft_id) });
  if (ex.milestone) out.push({ label: "Milestone", value: milestoneLabel(String(ex.milestone)) });
  if (ex.approved_by) out.push({ label: "Approved by", value: String(ex.approved_by) });
  if (ex.edited_by_human === true) out.push({ label: "Human-edited", value: "Yes" });
  if (ex.draft_id && ex.approved_by) out.push({ label: "HITL", value: "Approved & dispatched" });
  return out;
}

function ThreadsPanel({
  detail,
  onOpenReplyComposer,
}: {
  detail: CaseDetail;
  onOpenReplyComposer: () => void;
}) {
  const threads = detail.threads || [];
  const disputes = detail.disputes || [];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-display text-[14px] font-bold text-slate-900">Buyer replies &amp; acceptance trail</h3>
          <p className="mt-0.5 text-[11.5px] text-slate-500">
            Inbound AP emails and plant WhatsApp messages are triaged by DisputeAndAcceptanceAgent; every outbound
            message appears here only after your approval.
          </p>
        </div>
        <button type="button" onClick={onOpenReplyComposer} className="btn btn-ghost">
          <MessageSquareText className="h-3.5 w-3.5" /> Add / analyse buyer reply
        </button>
      </div>

      {disputes.length > 0 ? (
        <div className="space-y-2">
          {disputes.map((dsp) => (
            <div
              key={dsp.id}
              className="rounded-2xl border border-amber-200 bg-gradient-to-br from-amber-50/90 to-orange-50/50 p-3.5"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500/15 px-2 py-1 text-[11px] font-bold text-amber-900 ring-1 ring-inset ring-amber-300">
                  <TriangleAlert className="h-3.5 w-3.5" /> {disputeKindLabel(dsp.kind)}
                </span>
                <StatusPill status={dsp.status} />
                <Badge className="bg-white/80 text-slate-600 ring-slate-200">{channelLabel(dsp.source || "")}</Badge>
                <span className="text-[10.5px] text-slate-500">
                  detected by {dsp.detected_by || "DisputeAndAcceptanceAgent"} · {dsp.created_at ? timeAgo(dsp.created_at) : "—"}
                </span>
              </div>
              {dsp.reason_text ? (
                <p className="mt-2 text-[12px] leading-5 text-amber-950">{dsp.reason_text}</p>
              ) : null}
              {dsp.evidence_refs?.length ? (
                <ul className="mt-2 space-y-1">
                  {dsp.evidence_refs.map((ref, i) => (
                    <li
                      key={i}
                      className="rounded-lg bg-white/75 px-2.5 py-1.5 text-[11px] leading-4.5 text-amber-900 ring-1 ring-inset ring-amber-200/70"
                    >
                      &ldquo;{ref}&rdquo;
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}

      {threads.length === 0 ? (
        <EmptyBlock
          icon={<MessageSquareText className="h-7 w-7" />}
          title="No buyer messages yet"
          hint="Paste a buyer AP email or plant WhatsApp message in “Analyze Buyer Reply” — the agent extracts GRN / SAP booking / payment ETA facts and flags silent disputes such as quality holds."
          action={
            <button type="button" onClick={onOpenReplyComposer} className="btn btn-dark">
              <MessageSquareText className="h-3.5 w-3.5" /> Analyze a buyer reply
            </button>
          }
        />
      ) : (
        <div className="space-y-2.5">
          {threads.map((t) => {
            const inbound = t.direction === "INBOUND";
            const chips = extractedChips(t);
            const signals = Array.isArray(t.extracted?.signals) ? (t.extracted?.signals as unknown[]) : [];
            const positives = Array.isArray(t.extracted?.positives) ? (t.extracted?.positives as unknown[]) : [];
            const ChannelIcon = t.channel === "WHATSAPP" ? MessageCircle : Mail;
            return (
              <article
                key={t.id}
                className={cn(
                  "rounded-2xl border p-3.5",
                  inbound ? "border-slate-200 bg-white" : "border-emerald-200 bg-emerald-50/40",
                )}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex min-w-0 items-start gap-2.5">
                    <span
                      className={cn(
                        "mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg",
                        t.channel === "WHATSAPP"
                          ? "bg-green-100 text-green-700"
                          : "bg-slate-100 text-slate-600",
                      )}
                    >
                      <ChannelIcon className="h-4 w-4" />
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge
                          className={cn(
                            "ring-1 ring-inset",
                            inbound
                              ? "bg-slate-100 text-slate-600 ring-slate-200"
                              : "bg-emerald-600 text-white ring-emerald-600",
                          )}
                        >
                          {inbound ? "INBOUND" : "OUTBOUND"}
                        </Badge>
                        <Badge className="bg-white text-slate-600 ring-slate-200">{channelLabel(t.channel)}</Badge>
                        {t.processed ? (
                          <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-emerald-700">
                            <CheckCircle2 className="h-3 w-3" /> Triaged
                          </span>
                        ) : (
                          <span className="text-[10px] font-medium text-amber-600">Not triaged yet</span>
                        )}
                      </div>
                      <p className="mt-1 text-[12.5px] font-semibold text-slate-900">
                        {t.sender}
                        <span className="mx-1.5 text-slate-300">→</span>
                        <span className="font-normal text-slate-500">{t.recipient}</span>
                      </p>
                      {t.subject ? <p className="text-[11.5px] text-slate-500">{t.subject}</p> : null}
                    </div>
                  </div>
                  <span className="text-[10.5px] text-slate-400" title={formatDateTime(t.received_at)}>
                    {formatDateTime(t.received_at)}
                  </span>
                </div>

                <p className="mt-3 whitespace-pre-wrap rounded-xl bg-slate-50/90 px-3.5 py-3 text-[12px] leading-5 text-slate-700 ring-1 ring-inset ring-slate-200/70">
                  {t.body}
                </p>

                {chips.length > 0 || signals.length > 0 || positives.length > 0 ? (
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                    {chips.map((c) => (
                      <span
                        key={c.label}
                        className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2 py-0.5 text-[10px] font-semibold text-white"
                      >
                        <span className="text-slate-400">{c.label}:</span> {c.value}
                      </span>
                    ))}
                    {signals.map((s, i) => (
                      <span
                        key={`sig-${i}`}
                        className="rounded-lg bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800 ring-1 ring-inset ring-amber-200"
                      >
                        signal: {String(s).replace(/_/g, " ")}
                      </span>
                    ))}
                    {positives.map((p, i) => (
                      <span
                        key={`pos-${i}`}
                        className="rounded-lg bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-200"
                      >
                        ✓ {String(p).replace(/_/g, " ")}
                      </span>
                    ))}
                  </div>
                ) : null}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ── Drafts panel ─────────────────────────────────────────────────────
function DraftBody({ draft, onOpenApprovals }: { draft: Draft; onOpenApprovals: (draftId?: string) => void }) {
  const [open, setOpen] = useState(draft.status === "PENDING_APPROVAL");
  const pending = draft.status === "PENDING_APPROVAL";
  return (
    <article className={cn("rounded-2xl border p-3.5", pending ? "border-amber-200 bg-amber-50/30" : "border-slate-200 bg-white")}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[11px] font-bold text-slate-700">{draft.draft_id}</span>
            <DraftStatusPill status={draft.status} />
            <Badge className="bg-slate-100 text-slate-600 ring-slate-200">{milestoneLabel(draft.milestone)}</Badge>
            <Badge className="bg-white text-slate-600 ring-slate-200">
              {channelLabel(draft.channel)} → {draft.recipient}
            </Badge>
            {draft.linked_dispute_kind ? (
              <Badge className="bg-amber-50 text-amber-800 ring-amber-200">
                {disputeKindLabel(draft.linked_dispute_kind)}
              </Badge>
            ) : null}
            {draft.edited_by_human ? (
              <Badge className="bg-sky-50 text-sky-700 ring-sky-200">Human-edited</Badge>
            ) : null}
          </div>
          <p className="mt-1.5 text-[12.5px] font-semibold text-slate-900">{draft.subject || "(no subject)"}</p>
          <p className="mt-0.5 text-[10.5px] text-slate-500">
            Queued {formatDateTime(draft.created_at)} · {modelLabel(draft.model_used)}
            {draft.approved_at ? ` · approved ${formatDateTime(draft.approved_at)}` : ""}
            {draft.sent_at ? ` · sent ${formatDateTime(draft.sent_at)}` : ""}
            {draft.approved_by ? ` by ${draft.approved_by}` : ""}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <button type="button" onClick={() => setOpen((v) => !v)} className="btn btn-ghost px-2.5 py-1.5 text-[11px]">
            {open ? "Hide" : "Show message"}
          </button>
          {pending ? (
            <button type="button" onClick={() => onOpenApprovals(draft.draft_id)} className="btn btn-primary px-2.5 py-1.5 text-[11px]">
              Review &amp; approve <ArrowRight className="h-3 w-3" />
            </button>
          ) : null}
        </div>
      </div>

      {open ? (
        <div className="mt-3 space-y-2.5">
          <div className="whitespace-pre-wrap rounded-xl bg-white px-3.5 py-3 text-[12px] leading-5 text-slate-700 ring-1 ring-inset ring-slate-200/80">
            {draft.body}
          </div>
          {draft.ai_rationale ? (
            <div className="rounded-xl bg-sky-50/70 px-3 py-2 text-[11px] leading-4.5 text-sky-900 ring-1 ring-inset ring-sky-200/70">
              <span className="font-semibold">Why this draft:</span> {draft.ai_rationale}
            </div>
          ) : null}
          {draft.evidence_refs?.length ? (
            <div>
              <div className="text-[10px] font-bold uppercase tracking-[0.08em] text-slate-400">Evidence cited</div>
              <ul className="mt-1 space-y-1">
                {draft.evidence_refs.map((ref, i) => (
                  <li key={i} className="rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] leading-4.5 text-slate-600 ring-1 ring-inset ring-slate-200/70">
                    {ref}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {draft.rejection_reason ? (
            <p className="text-[11px] text-rose-600">
              <span className="font-semibold">Rejected:</span> {draft.rejection_reason}
            </p>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

function DraftsPanel({
  drafts,
  onOpenApprovals,
  onOpenFollowupComposer,
}: {
  drafts: Draft[];
  onOpenApprovals: (draftId?: string) => void;
  onOpenFollowupComposer: () => void;
}) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-display text-[14px] font-bold text-slate-900">HITL draft history</h3>
          <p className="mt-0.5 text-[11.5px] text-slate-500">
            Every email / WhatsApp draft is created as <span className="font-semibold text-slate-700">PENDING_APPROVAL</span>.
            Agents cannot send — only your approval dispatches via the comms MCP server.
          </p>
        </div>
        <button type="button" onClick={onOpenFollowupComposer} className="btn btn-ghost">
          <Send className="h-3.5 w-3.5" /> Draft a follow-up
        </button>
      </div>
      {drafts.length === 0 ? (
        <EmptyBlock
          icon={<Inbox className="h-7 w-7" />}
          title="No drafts yet"
          hint="Use “Draft Follow-up” for a milestone-aware reminder, or analyse a buyer reply that raises a dispute to get an evidence-backed clarification draft."
          action={
            <button type="button" onClick={onOpenFollowupComposer} className="btn btn-dark">
              <Send className="h-3.5 w-3.5" /> Draft a follow-up
            </button>
          }
        />
      ) : (
        <div className="space-y-2.5">
          {drafts.map((d) => (
            <DraftBody key={d.draft_id} draft={d} onOpenApprovals={onOpenApprovals} />
          ))}
        </div>
      )}
    </div>
  );
}

// ── Runs panel ───────────────────────────────────────────────────────
function RunsPanel({ detail }: { detail: CaseDetail }) {
  const runs = detail.agent_runs || [];
  if (!runs.length) {
    return (
      <EmptyBlock
        icon={<Bot className="h-7 w-7" />}
        title="No agent runs recorded yet"
        hint="Run ingestion, buyer reply analysis or follow-up drafting to populate the ADK activity trail."
      />
    );
  }
  return (
    <div className="space-y-2.5">
      {runs.map((r) => {
        const toolCalls = Array.isArray(r.details?.tool_calls) ? (r.details.tool_calls as unknown[]) : [];
        const mode = r.details?.mode as string | undefined;
        const error = r.details?.error as string | null | undefined;
        const finalText = (r.details?.final_text as string | undefined) || "";
        return (
          <article key={r.id} className="rounded-2xl border border-slate-200 bg-white p-3.5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="flex min-w-0 items-start gap-2.5">
                <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-emerald-300">
                  <Bot className="h-4 w-4" />
                </span>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[12.5px] font-bold text-slate-900">{agentLabel(r.agent_name)}</span>
                    <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
                      {r.action.replace(/_/g, " ")}
                    </span>
                    <Badge
                      className={cn(
                        "ring-1 ring-inset",
                        r.status === "OK"
                          ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                          : "bg-amber-50 text-amber-800 ring-amber-200",
                      )}
                    >
                      {r.status}
                    </Badge>
                    <Badge
                      className={cn(
                        "ring-1 ring-inset",
                        mode === "live"
                          ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                          : "bg-slate-100 text-slate-600 ring-slate-200",
                      )}
                    >
                      {modeLabel(mode)}
                    </Badge>
                  </div>
                  <p className="mt-1 text-[12px] leading-5 text-slate-600">{r.summary || "—"}</p>
                  <p className="mt-1 text-[10.5px] text-slate-400">
                    {modelLabel(r.model)} · {formatDuration(r.latency_ms)} · {formatDateTime(r.created_at)}
                  </p>
                </div>
              </div>
              <span className="text-[10px] text-slate-400">{timeAgo(r.created_at)}</span>
            </div>

            {error ? (
              <div className="mt-2.5 rounded-xl border border-amber-200 bg-amber-50/70 px-3 py-2 text-[11px] leading-4.5 text-amber-900">
                <span className="font-semibold">Live run fallback:</span> {error} — the deterministic engine guaranteed
                the persisted result.
              </div>
            ) : null}

            {toolCalls.length > 0 || finalText ? (
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                {toolCalls.map((t, i) => (
                  <span
                    key={i}
                    className="rounded-md bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] font-medium text-emerald-300"
                  >
                    {typeof t === "string" ? t : JSON.stringify(t)}
                  </span>
                ))}
                {finalText ? (
                  <span className="line-clamp-1 max-w-full text-[11px] italic text-slate-500">&ldquo;{finalText}&rdquo;</span>
                ) : null}
              </div>
            ) : null}

            <details className="mt-2.5 rounded-xl bg-slate-50 px-3 py-2 ring-1 ring-inset ring-slate-200/70">
              <summary className="cursor-pointer text-[10.5px] font-semibold text-slate-500 hover:text-slate-700">
                Run details (JSON)
              </summary>
              <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words font-mono text-[10px] leading-4.5 text-slate-600">
                {JSON.stringify(r.details, null, 2)}
              </pre>
            </details>
          </article>
        );
      })}
    </div>
  );
}
