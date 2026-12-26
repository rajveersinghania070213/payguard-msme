"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Clock,
  Calculator,
  IndianRupee,
  Landmark,
  Percent,
  Play,
  RotateCcw,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Timer,
  TrendingUp,
} from "lucide-react";
import type { Health, SimulateResponse, Timeline } from "@/lib/types";
import { api } from "@/lib/api";
import {
  errorMessage,
  formatDateTime,
  formatInr,
  formatShortDate,
  milestoneDescription,
  milestoneLabel,
  riskMeta,
  statusMeta,
  todayIso,
} from "@/lib/format";
import { Badge, DayProgress, EmptyBlock, KeyValue, RiskPill, SectionCard, Spinner, cn } from "./ui";

function shiftIso(iso: string, days: number): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  const base = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date();
  base.setDate(base.getDate() + days);
  const y = base.getFullYear();
  const mo = String(base.getMonth() + 1).padStart(2, "0");
  const d = String(base.getDate()).padStart(2, "0");
  return `${y}-${mo}-${d}`;
}

interface FormState {
  acceptance_date: string;
  credit_days: string;
  has_written_agreement: boolean;
  as_of: string;
  paid_date: string;
  principal: string;
}

function defaultForm(): FormState {
  const today = todayIso();
  return {
    acceptance_date: shiftIso(today, -20),
    credit_days: "30",
    has_written_agreement: true,
    as_of: today,
    paid_date: "",
    principal: "250000",
  };
}

interface Preset {
  key: string;
  label: string;
  hint: string;
  build: (today: string) => FormState;
}

const PRESETS: Preset[] = [
  {
    key: "within",
    label: "Within window",
    hint: "Day 20 of 30 · 10 days to §15 due",
    build: (today) => ({
      acceptance_date: shiftIso(today, -20),
      credit_days: "30",
      has_written_agreement: true,
      as_of: today,
      paid_date: "",
      principal: "250000",
    }),
  },
  {
    key: "no-agreement",
    label: "No agreement · overdue",
    hint: "No written agreement → 15-day §15 default breached",
    build: (today) => ({
      acceptance_date: shiftIso(today, -30),
      credit_days: "30",
      has_written_agreement: false,
      as_of: today,
      paid_date: "",
      principal: "250000",
    }),
  },
  {
    key: "cap",
    label: "45-day cap",
    hint: "60 days claimed → capped at 45 days by §15",
    build: (today) => ({
      acceptance_date: shiftIso(today, -40),
      credit_days: "60",
      has_written_agreement: true,
      as_of: today,
      paid_date: "",
      principal: "500000",
    }),
  },
  {
    key: "late-paid",
    label: "Paid late",
    hint: "Paid 15 days after the §15 due date → §16 interest",
    build: (today) => ({
      acceptance_date: shiftIso(today, -50),
      credit_days: "30",
      has_written_agreement: true,
      as_of: today,
      paid_date: shiftIso(today, -5),
      principal: "250000",
    }),
  },
];

function timelineTone(tl: Timeline): { ring: string; badge: string; label: string; blurb: string } {
  if (tl.status === "PAID_ON_TIME") {
    return {
      ring: "border-emerald-200 bg-emerald-50/70",
      badge: "bg-emerald-600 text-white",
      label: "Paid on time",
      blurb: "Payment received within the MSMED §15 window → no interest; §43B(h) deduction protected for the buyer.",
    };
  }
  if (tl.status === "PAID_LATE") {
    return {
      ring: "border-rose-200 bg-rose-50/70",
      badge: "bg-rose-600 text-white",
      label: `Paid ${tl.days_overdue}d late`,
      blurb: "Payment was received after the §15 due date — the supplier is entitled to §16 compound interest at 3× the RBI bank rate.",
    };
  }
  if (tl.status === "OVERDUE" || tl.is_overdue) {
    return {
      ring: "border-rose-200 bg-rose-50/70",
      badge: "bg-rose-600 text-white",
      label: `Overdue by ${tl.days_overdue}d`,
      blurb: "The §15 due date has passed. Serve a statutory notice; §16 interest compounds monthly and the buyer loses §43B(h) deduction protection.",
    };
  }
  if (tl.status === "DUE_TODAY") {
    return {
      ring: "border-amber-200 bg-amber-50/70",
      badge: "bg-amber-500 text-white",
      label: "Due today",
      blurb: "The §15 due date is today. Follow up today; interest begins tomorrow if unpaid.",
    };
  }
  return {
    ring: "border-sky-200 bg-sky-50/60",
    badge: "bg-slate-900 text-emerald-300",
    label: `Day ${tl.days_since_acceptance} of ${tl.statutory_cap_days}`,
    blurb: "Inside the statutory credit window. Escalate at the recommended milestone before the §15 due date.",
  };
}

interface StatutorySimulatorProps {
  health: Health | null;
}

export function StatutorySimulator({ health }: StatutorySimulatorProps) {
  const [form, setForm] = useState<FormState>(() => defaultForm());
  const [result, setResult] = useState<SimulateResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activePreset, setActivePreset] = useState<string | null>("within");

  const run = useCallback(async (f: FormState) => {
    setLoading(true);
    setError(null);
    try {
      const creditRaw = f.credit_days.trim();
      const credit = creditRaw === "" ? null : Number(creditRaw);
      if (credit !== null && (!Number.isFinite(credit) || credit < 0 || credit > 365)) {
        throw new Error("Credit days must be a number between 0 and 365.");
      }
      const principalRaw = f.principal.trim();
      const principal = principalRaw === "" ? null : Number(principalRaw);
      if (principal !== null && (!Number.isFinite(principal) || principal < 0)) {
        throw new Error("Principal must be a non-negative number.");
      }
      const res = await api.simulateTimeline({
        acceptance_date: f.acceptance_date,
        credit_days: credit,
        has_written_agreement: f.has_written_agreement,
        as_of: f.as_of || null,
        paid_date: f.paid_date || null,
        principal,
      });
      setResult(res);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  // Initial run with the default "within window" scenario
  useEffect(() => {
    void run(defaultForm());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function applyPreset(p: Preset) {
    const f = p.build(todayIso());
    setActivePreset(p.key);
    setForm(f);
    void run(f);
  }

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setActivePreset(null);
    void run(form);
  }

  function setField<K extends keyof FormState>(key: K, value: FormState[K]) {
    setActivePreset(null);
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  const rbiRate = result?.statutory_rate.rbi_bank_rate_pct ?? health?.statutory.rbi_bank_rate_pct ?? 5.5;
  const multiple = result?.statutory_rate.multiple ?? 3;
  const annualRate = result?.statutory_rate.annual_rate_pct ?? Math.round(rbiRate * multiple * 100) / 100;

  const tl = result?.timeline || null;
  const tone = useMemo(() => (tl ? timelineTone(tl) : null), [tl]);
  const interest = result?.interest || null;

  return (
    <div className="space-y-5">
      {/* Hero */}
      <section className="card relative overflow-hidden rounded-3xl p-5 sm:p-6">
        <div className="pointer-events-none absolute -right-16 -top-24 h-60 w-60 rounded-full bg-violet-400/10 blur-2xl" />
        <div className="relative flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.12em] text-emerald-300">
              <Scale className="h-3 w-3" /> MSMED Act · §15 · §16 · §43B(h)
            </div>
            <h2 className="mt-3 font-display text-[22px] font-extrabold tracking-[-0.02em] text-slate-900 sm:text-[25px]">
              Statutory timeline &amp; interest simulator
            </h2>
            <p className="mt-1.5 text-[12.5px] leading-5 text-slate-600">
              Pure deterministic Python computes the §15 due date (max 45 days with a written agreement, 15 days
              without), the §43B(h) risk grade, and §16 compound interest at{" "}
              <span className="font-semibold text-slate-800">
                {multiple}× RBI bank rate ({annualRate.toFixed(2)}% p.a.)
              </span>{" "}
              compounded monthly. No LLM touches these numbers.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {[
              { label: "45-day cap", value: `${health?.statutory.cap_days ?? health?.statutory.msme_cap_days ?? 45}d` },
              { label: "No agreement", value: `${health?.statutory.no_agreement_days ?? health?.statutory.msme_no_agreement_days ?? 15}d` },
              { label: "RBI bank rate", value: `${rbiRate}%` },
              { label: "§16 interest", value: `${multiple}× = ${annualRate}%` },
            ].map((x) => (
              <div key={x.label} className="rounded-xl border border-slate-200/80 bg-white/80 px-3 py-2">
                <div className="text-[9.5px] font-bold uppercase tracking-[0.08em] text-slate-400">{x.label}</div>
                <div className="mt-0.5 font-mono text-[12.5px] font-bold text-slate-900">{x.value}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[390px_minmax(0,1fr)]">
        {/* Form */}
        <SectionCard
          title="Scenario inputs"
          subtitle="Calendar-day maths in pure Python — edit any field and simulate"
          icon={<Calculator className="h-4 w-4" />}
          bodyClassName="space-y-4 p-5"
          actions={
            <button
              type="button"
              onClick={() => {
                const f = defaultForm();
                setForm(f);
                setActivePreset("within");
                void run(f);
              }}
              disabled={loading}
              className="btn btn-ghost px-2.5 py-1.5 text-[11.5px]"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset
            </button>
          }
        >
          {/* Presets */}
          <div>
            <div className="label">Quick scenarios</div>
            <div className="grid grid-cols-2 gap-2">
              {PRESETS.map((p) => {
                const active = activePreset === p.key;
                return (
                  <button
                    key={p.key}
                    type="button"
                    onClick={() => applyPreset(p)}
                    disabled={loading}
                    title={p.hint}
                    className={cn(
                      "rounded-xl border px-3 py-2 text-left text-[11.5px] font-semibold transition",
                      active
                        ? "border-emerald-500 bg-emerald-50 text-emerald-900 shadow-sm ring-1 ring-inset ring-emerald-500/40"
                        : "border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50",
                    )}
                  >
                    {p.label}
                  </button>
                );
              })}
            </div>
            <p className="mt-1.5 text-[10.5px] leading-4 text-slate-400">
              {PRESETS.find((p) => p.key === activePreset)?.hint ||
                "Custom scenario — accepts ISO (YYYY-MM-DD) or Indian (DD-MM-YYYY) dates."}
            </p>
          </div>

          <form onSubmit={onSubmit} className="space-y-3.5">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="sim-acc" className="label">
                  Acceptance / delivery date
                </label>
                <input
                  id="sim-acc"
                  type="date"
                  className="input"
                  value={form.acceptance_date}
                  onChange={(e) => setField("acceptance_date", e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="sim-asof" className="label">
                  As of date
                </label>
                <input
                  id="sim-asof"
                  type="date"
                  className="input"
                  value={form.as_of}
                  onChange={(e) => setField("as_of", e.target.value)}
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="sim-credit" className="label">
                  Credit period agreed (days)
                </label>
                <input
                  id="sim-credit"
                  type="number"
                  min={0}
                  max={365}
                  step={1}
                  className="input tabular"
                  value={form.credit_days}
                  onChange={(e) => setField("credit_days", e.target.value)}
                  placeholder="e.g. 30"
                />
              </div>
              <div>
                <label htmlFor="sim-principal" className="label">
                  Invoice principal (₹)
                </label>
                <input
                  id="sim-principal"
                  type="number"
                  min={0}
                  step={1000}
                  className="input tabular"
                  value={form.principal}
                  onChange={(e) => setField("principal", e.target.value)}
                  placeholder="250000"
                />
              </div>
            </div>

            <div>
              <label htmlFor="sim-paid" className="label">
                Payment received date <span className="font-normal normal-case tracking-normal text-slate-400">(optional)</span>
              </label>
              <input
                id="sim-paid"
                type="date"
                className="input"
                value={form.paid_date}
                onChange={(e) => setField("paid_date", e.target.value)}
              />
              <p className="mt-1 text-[10.5px] leading-4 text-slate-400">
                Leave blank to simulate an unpaid invoice as of the date above.
              </p>
            </div>

            <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2.5">
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 accent-emerald-600"
                checked={form.has_written_agreement}
                onChange={(e) => setField("has_written_agreement", e.target.checked)}
              />
              <span>
                <span className="block text-[12px] font-semibold text-slate-800">Written agreement on credit period</span>
                <span className="mt-0.5 block text-[10.5px] leading-4 text-slate-500">
                  If unchecked, MSMED §15 defaults to 15 days regardless of the credit period claimed.
                </span>
              </span>
            </label>

            {error ? (
              <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-[11.5px] leading-4.5 text-rose-800">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{error}</span>
              </div>
            ) : null}

            <button type="submit" disabled={loading} className="btn btn-primary w-full justify-center py-2.5 text-[13px]">
              {loading ? <Spinner className="h-4 w-4" /> : <Play className="h-4 w-4" />}
              {loading ? "Computing…" : "Simulate statutory timeline"}
            </button>
            <p className="flex items-center justify-center gap-1.5 text-center text-[10.5px] text-slate-400">
              <Sparkles className="h-3 w-3 text-emerald-500" /> Deterministic engine · no LLM call · instant
            </p>
          </form>
        </SectionCard>

        {/* Results */}
        <div className="min-w-0 space-y-5">
          {!result || !tl || !tone ? (
            loading ? (
              <div className="card flex flex-col items-center justify-center gap-2 rounded-3xl py-20 text-slate-400">
                <Spinner className="h-6 w-6" />
                <span className="text-xs">Simulating MSMED §15 timeline…</span>
              </div>
            ) : (
              <div className="card rounded-3xl p-6">
                <EmptyBlock
                  icon={<Scale className="h-7 w-7" />}
                  title="Run a scenario to see the §15 timeline"
                  hint="Pick a quick scenario or fill the acceptance date and credit period, then simulate."
                />
              </div>
            )
          ) : (
            <>
              {/* Verdict banner */}
              <section className={cn("rounded-3xl border p-5 shadow-sm sm:p-6", tone.ring)}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={cn(
                          "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-bold",
                          tone.badge,
                        )}
                      >
                        {tl.status === "PAID_ON_TIME" ? (
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        ) : tl.is_overdue || tl.status === "PAID_LATE" ? (
                          <ShieldAlert className="h-3.5 w-3.5" />
                        ) : (
                          <Clock className="h-3.5 w-3.5" />
                        )}
                        {tone.label}
                      </span>
                      <RiskPill risk={tl.section_43bh_risk} />
                      {tl.capped ? (
                        <Badge className="bg-indigo-50 text-indigo-800 ring-indigo-200">
                          <Scale className="h-3 w-3" /> Capped at {tl.statutory_cap_days} days
                        </Badge>
                      ) : null}
                      {tl.interest_eligible ? (
                        <Badge className="bg-rose-50 text-rose-700 ring-rose-200">
                          <Percent className="h-3 w-3" /> §16 interest eligible
                        </Badge>
                      ) : (
                        <Badge className="bg-white/70 text-slate-600 ring-slate-200">§16 not triggered</Badge>
                      )}
                    </div>
                    <p className="mt-2.5 text-[13px] leading-5.5 text-slate-700">{tone.blurb}</p>
                  </div>
                  <div className="text-right">
                    <div className="text-[10px] font-bold uppercase tracking-[0.09em] text-slate-400">As of</div>
                    <div className="mt-0.5 font-display text-[15px] font-bold text-slate-900">{tl.as_of_in}</div>
                    <div className="text-[10.5px] text-slate-500">Computed {result ? formatDateTime(new Date().toISOString()) : "—"}</div>
                  </div>
                </div>

                <div className="mt-5">
                  <DayProgress timeline={tl} status={tl.status} />
                </div>

                <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <MiniStat
                    icon={<CalendarClock className="h-3.5 w-3.5" />}
                    label="Acceptance"
                    value={tl.acceptance_date_in}
                    hint={`Day ${Math.max(0, tl.days_since_acceptance)} elapsed`}
                  />
                  <MiniStat
                    icon={<Timer className="h-3.5 w-3.5" />}
                    label="§15 due date"
                    value={tl.due_date_in}
                    hint={`${tl.effective_credit_days} effective days`}
                    tone={tl.is_overdue && tl.status !== "PAID_ON_TIME" ? "rose" : undefined}
                  />
                  <MiniStat
                    icon={<Landmark className="h-3.5 w-3.5" />}
                    label="Statutory limit (45d)"
                    value={tl.statutory_limit_date_in}
                    hint={`${tl.days_to_statutory_limit >= 0 ? `${tl.days_to_statutory_limit}d left` : `${Math.abs(tl.days_to_statutory_limit)}d past`}`}
                  />
                  <MiniStat
                    icon={<TrendingUp className="h-3.5 w-3.5" />}
                    label={tl.is_overdue ? "Overdue by" : "Days remaining"}
                    value={tl.is_overdue ? `${tl.days_overdue} days` : `${tl.days_remaining} days`}
                    hint={
                      tl.paid_date_in
                        ? `Paid ${tl.paid_date_in}`
                        : tl.is_overdue
                          ? `Interest days: ${tl.days_late_interest}`
                          : `Next: ${milestoneLabel(tl.recommended_milestone)}`
                    }
                    tone={tl.is_overdue && tl.status !== "PAID_ON_TIME" ? "rose" : "emerald"}
                  />
                </div>
              </section>

              <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
                {/* §15 basis & milestones */}
                <SectionCard
                  title="MSMED §15 timeline detail"
                  subtitle="Calendar-day basis & escalation milestones"
                  icon={<CalendarClock className="h-4 w-4" />}
                  bodyClassName="space-y-4 p-5"
                >
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-3">
                    <KeyValue label="Section" value={tl.msmed_section} mono />
                    <KeyValue label="Basis" value={<span className="capitalize">{tl.basis.replace(/_/g, " ")}</span>} />
                    <KeyValue label="Credit days claimed" value={tl.credit_days_claimed == null ? "—" : `${tl.credit_days_claimed} days`} />
                    <KeyValue label="Effective credit period" value={`${tl.effective_credit_days} days`} />
                    <KeyValue
                      label="Written agreement"
                      value={tl.has_written_agreement ? "Yes — §15 cap applies" : "No — 15-day default applies"}
                    />
                    <KeyValue label="Urgency" value={<span className="capitalize">{tl.urgency.replace(/_/g, " ")}</span>} />
                  </dl>

                  <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 px-3.5 py-3">
                    <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-[0.08em] text-slate-500">
                      <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" /> §15 basis note
                    </div>
                    <p className="mt-1.5 text-[11.5px] leading-5 text-slate-700">{tl.basis_note}</p>
                  </div>

                  <div
                    className={cn(
                      "rounded-xl border px-3.5 py-3",
                      riskMeta(tl.section_43bh_risk).badge.replace("ring-", "border-"),
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11.5px] font-bold text-slate-900">Income-tax §43B(h) exposure for buyer</span>
                      <RiskPill risk={tl.section_43bh_risk} />
                    </div>
                    <p className="mt-1.5 text-[11.5px] leading-5 text-slate-700">{tl.section_43bh?.note || "—"}</p>
                  </div>

                  {tl.recommended_milestone ? (
                    <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-3">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11.5px] font-bold text-slate-900">
                          Recommended milestone: {milestoneLabel(tl.recommended_milestone)}
                        </span>
                        <span className="rounded-md bg-slate-100 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-slate-500">
                          {tl.recommended_milestone}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] leading-4.5 text-slate-500">
                        {milestoneDescription(tl.recommended_milestone)}
                      </p>
                    </div>
                  ) : null}

                  {Object.keys(tl.milestones_in || {}).length > 0 ? (
                    <div className="overflow-hidden rounded-xl border border-slate-200/80">
                      <table className="w-full border-collapse text-left text-[11.5px]">
                        <thead className="bg-slate-50 text-[10px] font-bold uppercase tracking-wide text-slate-500">
                          <tr>
                            <th className="px-3 py-2">Milestone</th>
                            <th className="px-3 py-2 text-right">Scheduled</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {Object.entries(tl.milestones_in).map(([key, label]) => (
                            <tr key={key} className={cn(key === tl.recommended_milestone && "bg-emerald-50/50")}>
                              <td className="px-3 py-2 font-medium text-slate-700">{milestoneLabel(key)}</td>
                              <td className="px-3 py-2 text-right font-semibold tabular text-slate-900">{label}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : null}
                </SectionCard>

                {/* §16 Interest */}
                <SectionCard
                  title="MSMED §16 statutory interest"
                  subtitle={`${multiple}× RBI bank rate · compounded monthly`}
                  icon={<IndianRupee className="h-4 w-4" />}
                  bodyClassName="space-y-4 p-5"
                  actions={
                    interest ? (
                      <Badge className="bg-rose-50 text-rose-700 ring-rose-200">Accruing</Badge>
                    ) : (
                      <Badge className="bg-slate-100 text-slate-600 ring-slate-200">₹0 accrual</Badge>
                    )
                  }
                >
                  {interest ? (
                    <>
                      <div className="rounded-2xl border border-rose-200 bg-gradient-to-br from-rose-50 to-amber-50/60 p-4">
                        <div className="text-[10px] font-bold uppercase tracking-[0.1em] text-rose-700/80">
                          Interest accrued over {interest.overdue_days} overdue days
                        </div>
                        <div className="mt-1 font-display text-[30px] font-extrabold leading-none tracking-[-0.02em] text-rose-800 tabular">
                          {interest.interest_in}
                        </div>
                        <div className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-1 text-[12px] text-slate-700">
                          <span>
                            Principal <span className="font-bold tabular text-slate-900">{interest.principal_in}</span>
                          </span>
                          <span className="text-slate-400">+</span>
                          <span>
                            Interest <span className="font-bold tabular text-rose-700">{interest.interest_in}</span>
                          </span>
                          <span className="text-slate-400">=</span>
                          <span>
                            Total payable{" "}
                            <span className="font-display text-[15px] font-extrabold tabular text-slate-900">
                              {interest.total_payable_in}
                            </span>
                          </span>
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                        <MiniStat label="RBI bank rate" value={`${interest.rbi_bank_rate_pct}%`} hint="Notified rate" />
                        <MiniStat
                          label="Statutory rate"
                          value={`${interest.statutory_annual_rate_pct}% p.a.`}
                          hint={`${multiple}× bank rate`}
                          tone="rose"
                        />
                        <MiniStat label="Monthly rate" value={`${interest.monthly_rate_pct}%`} hint="Compounded monthly" />
                        <MiniStat label="Overdue days" value={`${interest.overdue_days}d`} hint="Calendar days after §15 due" />
                        <MiniStat label="Full months" value={`${interest.full_months}`} hint="Compounding periods" />
                        <MiniStat
                          label="Residual days"
                          value={`${interest.residual_days}d`}
                          hint="Pro-rata on factor"
                        />
                      </div>

                      <div className="rounded-xl bg-slate-950 px-3.5 py-3 font-mono text-[11px] leading-5 text-emerald-200">
                        {interest.formula || "—"}
                      </div>
                      {interest.legal_basis ? (
                        <p className="text-[11px] leading-4.5 text-slate-500">{interest.legal_basis}</p>
                      ) : null}
                    </>
                  ) : (
                    <div className="space-y-3">
                      <EmptyBlock
                        icon={
                          tl.status === "PAID_ON_TIME" ? (
                            <CheckCircle2 className="h-7 w-7 text-emerald-500" />
                          ) : (
                            <IndianRupee className="h-7 w-7" />
                          )
                        }
                        title={
                          tl.status === "PAID_ON_TIME"
                            ? "No interest — paid within the §15 window"
                            : "No §16 interest accrued yet"
                        }
                        hint={
                          tl.status === "PAID_ON_TIME"
                            ? `Payment on ${tl.paid_date_in} was within the ${tl.effective_credit_days}-day credit period due ${tl.due_date_in}.`
                            : !tl.interest_eligible
                              ? tl.basis_note ||
                                "§16 interest becomes claimable only after the MSMED §15 due date passes without payment."
                              : Number(form.principal) > 0
                                ? "The invoice is not overdue as of the chosen date."
                                : "Enter an invoice principal above ₹0 to quantify the §16 interest claim."
                        }
                      />
                      <div className="rounded-xl bg-slate-50 px-3.5 py-3 text-[11.5px] leading-5 text-slate-600 ring-1 ring-inset ring-slate-200/70">
                        <span className="font-semibold text-slate-800">§16 formula: </span>
                        Compound interest = Principal × [(1 + {annualRate}% ÷ 12)<sup>full months</sup> × (1 + {annualRate}% ÷ 365 ×
                        residual days) − 1], calculated on the unpaid amount from the day after the §15 due date until
                        payment.
                      </div>
                    </div>
                  )}
                </SectionCard>
              </div>

              {/* Formula / guardrail strip */}
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-emerald-200/70 bg-emerald-50/50 px-4 py-3 text-[11.5px] leading-5 text-emerald-900/80">
                <span className="inline-flex items-start gap-2">
                  <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                  <span>
                    <span className="font-semibold text-emerald-950">Guardrail 1 — Zero LLM Math.</span> Every day count,
                    cap, interest factor and rupee figure on this page is produced by deterministic Python
                    (`calculate_msme_timeline` / `calculate_statutory_interest`), not by a language model.
                  </span>
                </span>
                <span className="font-mono text-[10.5px] text-emerald-800/70">
                  as_of {tl.as_of_in} · acc {formatShortDate(tl.acceptance_date)} · due {formatShortDate(tl.due_date)}
                </span>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function MiniStat({
  icon,
  label,
  value,
  hint,
  tone,
}: {
  icon?: React.ReactNode;
  label: string;
  value: string;
  hint?: string;
  tone?: "rose" | "emerald";
}) {
  return (
    <div
      className={cn(
        "rounded-xl border bg-white/80 px-3 py-2.5",
        tone === "rose"
          ? "border-rose-200/80"
          : tone === "emerald"
            ? "border-emerald-200/80"
            : "border-slate-200/80",
      )}
    >
      <div className="flex items-center gap-1.5 text-[9.5px] font-bold uppercase tracking-[0.08em] text-slate-500">
        {icon}
        {label}
      </div>
      <div
        className={cn(
          "mt-1 font-display text-[16px] font-extrabold leading-tight tracking-[-0.01em] tabular",
          tone === "rose" ? "text-rose-700" : "text-slate-900",
        )}
      >
        {value}
      </div>
      {hint ? <div className="mt-0.5 text-[10.5px] text-slate-500">{hint}</div> : null}
    </div>
  );
}

// Keep formatter import referenced for tree-shake-safe usage in future tooltips
void formatInr;
