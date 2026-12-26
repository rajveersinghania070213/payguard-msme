"use client";

import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  CircleSlash,
  GitCompareArrows,
  Layers,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import type { CaseDetail, CheckItem, MatchReport } from "@/lib/types";
import { formatInr, formatQty, shortHash, timeAgo } from "@/lib/format";
import { Badge, CheckBadge, EmptyBlock, SectionCard, cn } from "../ui";

type Filter = "all" | "problems" | "pass";

function taxStructureLabel(value: unknown): string {
  const v = String(value || "");
  if (v === "INTRA_STATE") return "CGST + SGST · intra-state";
  if (v === "INTER_STATE") return "IGST · inter-state";
  return v || "—";
}

function LineComparison({ report }: { report: MatchReport }) {
  const rows = report.line_matches || [];
  if (!rows.length) return null;
  const mismatches = rows.filter((r) => r.status !== "MATCH").length;
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <h4 className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.08em] text-slate-500">
          <GitCompareArrows className="h-3.5 w-3.5" /> Line-level 3-way comparison
        </h4>
        {mismatches > 0 ? (
          <Badge className="bg-rose-50 text-rose-700 ring-rose-200">{mismatches} line issue{mismatches === 1 ? "" : "s"}</Badge>
        ) : (
          <Badge className="bg-emerald-50 text-emerald-700 ring-emerald-200">All lines match</Badge>
        )}
      </div>
      <div className="overflow-x-auto rounded-xl border border-slate-200/80">
        <table className="w-full min-w-[720px] border-collapse text-left text-[11.5px]">
          <thead className="bg-slate-50 text-[10px] font-bold uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-2.5 py-2">Line</th>
              <th className="px-2.5 py-2">Item / HSN</th>
              <th className="px-2.5 py-2 text-right">PO qty</th>
              <th className="px-2.5 py-2 text-right">GRN qty</th>
              <th className="px-2.5 py-2 text-right">Inv qty</th>
              <th className="px-2.5 py-2 text-right">PO rate</th>
              <th className="px-2.5 py-2 text-right">Inv rate</th>
              <th className="px-2.5 py-2 text-right">Inv taxable</th>
              <th className="px-2.5 py-2">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r, idx) => {
              const bad = r.status === "MISMATCH" || r.status === "UNMATCHED_INVOICE";
              const warn = r.status === "NOT_INVOICED" || r.status === "DELIVERED_NOT_BILLED";
              return (
                <tr
                  key={idx}
                  className={cn("align-top", bad && "bg-rose-50/50", warn && "bg-amber-50/40")}
                  title={r.issues?.length ? r.issues.join(" · ") : undefined}
                >
                  <td className="px-2.5 py-2 font-mono text-[10.5px] text-slate-500">{r.line_no ?? "—"}</td>
                  <td className="px-2.5 py-2">
                    <div className="max-w-[160px] truncate font-medium text-slate-800">{r.description || "—"}</div>
                    <div className="font-mono text-[10px] text-slate-500">HSN {r.hsn_code || "—"}</div>
                  </td>
                  <td className="px-2.5 py-2 text-right tabular">{formatQty(r.po_qty)}</td>
                  <td className="px-2.5 py-2 text-right tabular">{formatQty(r.challan_qty)}</td>
                  <td className={cn("px-2.5 py-2 text-right tabular", bad && "font-semibold text-rose-700")}>
                    {formatQty(r.invoice_qty)}
                  </td>
                  <td className="px-2.5 py-2 text-right tabular">{r.po_rate != null ? formatInr(r.po_rate) : "—"}</td>
                  <td className={cn("px-2.5 py-2 text-right tabular", bad && "font-semibold text-rose-700")}>
                    {r.invoice_rate != null ? formatInr(r.invoice_rate) : "—"}
                  </td>
                  <td className="px-2.5 py-2 text-right tabular">
                    {r.invoice_taxable != null ? formatInr(r.invoice_taxable) : "—"}
                  </td>
                  <td className="px-2.5 py-2">
                    <span
                      className={cn(
                        "inline-flex rounded-md px-1.5 py-0.5 text-[10px] font-bold ring-1 ring-inset",
                        bad
                          ? "bg-rose-100 text-rose-700 ring-rose-200"
                          : warn
                            ? "bg-amber-100 text-amber-800 ring-amber-200"
                            : "bg-emerald-100 text-emerald-700 ring-emerald-200",
                      )}
                    >
                      {r.status.replace(/_/g, " ")}
                    </span>
                    {r.issues?.length ? (
                      <div className="mt-1 max-w-[150px] text-[10px] leading-3.5 text-rose-700">{r.issues.join(", ")}</div>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function CheckRow({ c }: { c: CheckItem }) {
  const fail = c.status === "FAIL";
  const warn = c.status === "WARN";
  return (
    <div
      className={cn(
        "flex items-start gap-2.5 rounded-xl border px-3 py-2.5",
        fail
          ? "border-rose-200 bg-rose-50/60"
          : warn
            ? "border-amber-200 bg-amber-50/60"
            : "border-slate-200/70 bg-white",
      )}
    >
      <CheckBadge status={c.status} />
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-2">
          <p
            className={cn(
              "text-[12.5px] font-semibold leading-4.5",
              fail ? "text-rose-900" : warn ? "text-amber-900" : "text-slate-800",
            )}
          >
            {c.label}
          </p>
          <span className="shrink-0 font-mono text-[9px] text-slate-400">{c.id}</span>
        </div>
        <p className={cn("mt-0.5 text-[11.5px] leading-4.5", fail ? "text-rose-800" : warn ? "text-amber-800" : "text-slate-600")}>
          {c.detail}
        </p>
        {(fail || warn) && (c.expected || c.actual) ? (
          <div className="mt-1.5 grid gap-1 rounded-lg bg-white/70 px-2.5 py-1.5 text-[10.5px] ring-1 ring-inset ring-black/[0.04] sm:grid-cols-2">
            <div className="min-w-0">
              <span className="font-bold uppercase tracking-wide text-slate-400">Expected</span>
              <p className="break-words font-medium text-slate-700">{c.expected || "—"}</p>
            </div>
            <div className="min-w-0">
              <span className="font-bold uppercase tracking-wide text-slate-400">Actual</span>
              <p className="break-words font-medium text-slate-700">{c.actual || "—"}</p>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function MatchFirewall({ detail }: { detail: CaseDetail }) {
  const report = detail.match_report;
  const initialFilter: Filter = report && report.blockers.length + report.warnings.length > 0 ? "problems" : "all";
  const [filter, setFilter] = useState<Filter>(initialFilter);

  useEffect(() => {
    setFilter(report && report.blockers.length + report.warnings.length > 0 ? "problems" : "all");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [report?.id]);

  const checks = report?.checks || [];
  const grouped = useMemo(() => {
    if (!report) return [];
    const filtered = checks.filter((c) => {
      if (filter === "problems") return c.status === "FAIL" || c.status === "WARN";
      if (filter === "pass") return c.status === "PASS";
      return true;
    });
    const order: string[] = [];
    const map = new Map<string, CheckItem[]>();
    for (const c of filtered) {
      const cat = c.category || "Checks";
      if (!map.has(cat)) {
        map.set(cat, []);
        order.push(cat);
      }
      map.get(cat)!.push(c);
    }
    return order.map((cat) => ({
      category: cat,
      all: checks.filter((c) => (c.category || "Checks") === cat),
      items: map.get(cat) || [],
    }));
  }, [report, checks, filter]);

  const failureCount = report ? report.blockers.length : 0;
  const warningCount = report ? report.warnings.length : 0;
  const passedCount = report ? report.counts?.passed ?? checks.filter((c) => c.status === "PASS").length : 0;
  const totalCount = report ? report.counts?.total ?? checks.length : 0;
  const computed = report?.computed || {};
  const declaredTax =
    Number(computed.declared_cgst || 0) + Number(computed.declared_sgst || 0) + Number(computed.declared_igst || 0);
  const expectedTax = computed.expected_tax;
  const hasMetrics =
    computed.invoice_total != null || computed.po_value != null || computed.expected_cgst != null || computed.tax_structure != null;

  return (
    <SectionCard
      title="3-Way Match Firewall"
      subtitle="Deterministic Python checks — GSTIN checksums, line qty/rate/HSN, GST split, totals, GRN & E-way compliance"
      icon={<ShieldCheck className="h-4 w-4" />}
      bodyClassName="p-4 sm:p-5"
      actions={
        report ? (
          <span className="rounded-full bg-slate-100 px-2.5 py-1 font-mono text-[10px] font-semibold text-slate-500 ring-1 ring-inset ring-slate-200">
            engine {report.engine_version || "—"}
          </span>
        ) : undefined
      }
    >
      {!report ? (
        <EmptyBlock
          icon={<CircleSlash className="h-7 w-7" />}
          title="Firewall has not run yet"
          hint="Attach the four documents and click “Re-run Ingest” — the deterministic engine will parse them and run every 3-way match check."
        />
      ) : (
        <div className="space-y-4">
          {/* Verdict banner */}
          {report.verdict === "PASS" ? (
            <div className="relative overflow-hidden rounded-2xl border border-emerald-200 bg-gradient-to-br from-emerald-50 via-emerald-50/70 to-teal-50 p-4">
              <div className="flex items-start gap-3">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white shadow-md shadow-emerald-900/20">
                  <CheckCircle2 className="h-5 w-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-display text-[16px] font-extrabold tracking-[-0.01em] text-emerald-950">
                      3-way match PASSED
                    </h3>
                    <Badge className="bg-emerald-600 text-white ring-emerald-600">CLEARED FOR SUBMISSION</Badge>
                  </div>
                  <p className="mt-1 text-[12px] leading-5 text-emerald-900/90">{report.summary}</p>
                  <div className="mt-2.5 flex flex-wrap gap-1.5 text-[10.5px] font-semibold">
                    <span className="rounded-lg bg-white/80 px-2 py-1 text-emerald-800 ring-1 ring-inset ring-emerald-200">
                      {passedCount}/{totalCount} checks green
                    </span>
                    <span className="rounded-lg bg-white/80 px-2 py-1 text-emerald-800 ring-1 ring-inset ring-emerald-200">
                      Exposure ₹0.00
                    </span>
                    {warningCount > 0 ? (
                      <span className="rounded-lg bg-amber-50 px-2 py-1 text-amber-800 ring-1 ring-inset ring-amber-200">
                        {warningCount} warning{warningCount === 1 ? "" : "s"}
                      </span>
                    ) : null}
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="relative overflow-hidden rounded-2xl border border-rose-200 bg-gradient-to-br from-rose-50 via-rose-50/70 to-orange-50 p-4">
              <div className="flex items-start gap-3">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-rose-600 text-white shadow-md shadow-rose-900/20">
                  <ShieldAlert className="h-5 w-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-display text-[16px] font-extrabold tracking-[-0.01em] text-rose-950">
                      3-way match FAILED — submission blocked
                    </h3>
                    <Badge className="bg-rose-600 text-white ring-rose-600">
                      {failureCount} BLOCKER{failureCount === 1 ? "" : "S"}
                    </Badge>
                  </div>
                  <p className="mt-1 text-[12px] leading-5 text-rose-900/90">{report.summary}</p>
                  <div className="mt-2.5 flex flex-wrap gap-1.5 text-[10.5px] font-semibold">
                    <span className="rounded-lg bg-white/85 px-2 py-1 text-rose-800 ring-1 ring-inset ring-rose-200">
                      {passedCount}/{totalCount} checks passed
                    </span>
                    {computed.exposure_amount != null && Number(computed.exposure_amount) > 0 ? (
                      <span className="rounded-lg bg-white/85 px-2 py-1 text-rose-800 ring-1 ring-inset ring-rose-200">
                        Exposure {formatInr(Number(computed.exposure_amount))}
                      </span>
                    ) : null}
                    {warningCount > 0 ? (
                      <span className="rounded-lg bg-amber-50 px-2 py-1 text-amber-800 ring-1 ring-inset ring-amber-200">
                        {warningCount} warning{warningCount === 1 ? "" : "s"}
                      </span>
                    ) : null}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Blockers */}
          {failureCount > 0 ? (
            <div>
              <h4 className="mb-1.5 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.08em] text-rose-700">
                <AlertTriangle className="h-3.5 w-3.5" /> Why the firewall blocked submission
              </h4>
              <ol className="space-y-2">
                {report.blockers.map((b, i) => (
                  <li
                    key={`${b.code}-${i}`}
                    className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-white px-3 py-2.5 shadow-sm shadow-rose-900/[0.03]"
                  >
                    <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-rose-600 text-[10px] font-bold text-white">
                      {i + 1}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-[12.5px] font-bold text-slate-900">{b.label}</span>
                        <span className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-rose-700 ring-1 ring-inset ring-rose-200">
                          {b.code}
                        </span>
                      </div>
                      <p className="mt-0.5 text-[11.5px] leading-4.5 text-slate-600">{b.detail}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          ) : null}

          {/* Warnings */}
          {warningCount > 0 ? (
            <div>
              <h4 className="mb-1.5 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.08em] text-amber-700">
                <AlertTriangle className="h-3.5 w-3.5" /> Advisories (non-blocking)
              </h4>
              <ul className="space-y-1.5">
                {report.warnings.map((w, i) => (
                  <li
                    key={`${w.code}-${i}`}
                    className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50/60 px-3 py-2 text-[11.5px] leading-4.5 text-amber-900"
                  >
                    <span className="mt-0.5 rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold ring-1 ring-inset ring-amber-200">
                      {w.code}
                    </span>
                    <span>
                      <span className="font-semibold">{w.label}:</span> {w.detail}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {/* Key metrics */}
          {hasMetrics ? (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              <Metric label="Invoice value" value={computed.invoice_total != null ? formatInr(Number(computed.invoice_total)) : "—"} />
              <Metric label="PO value" value={computed.po_value != null ? formatInr(Number(computed.po_value)) : "—"} />
              <Metric label="Tax structure" value={taxStructureLabel(computed.tax_structure)} small />
              <Metric
                label="Expected tax"
                value={expectedTax != null ? formatInr(Number(expectedTax)) : "—"}
                hint={
                  computed.expected_cgst != null
                    ? `CGST ${formatInr(Number(computed.expected_cgst || 0))} + SGST ${formatInr(Number(computed.expected_sgst || 0))} + IGST ${formatInr(Number(computed.expected_igst || 0))}`
                    : undefined
                }
              />
              <Metric label="Declared tax" value={formatInr(declaredTax)} small />
              <Metric
                label="Exposure"
                value={
                  computed.exposure_amount != null && Number(computed.exposure_amount) > 0
                    ? formatInr(Number(computed.exposure_amount))
                    : "₹0.00"
                }
                danger={computed.exposure_amount != null && Number(computed.exposure_amount) > 0}
              />
            </div>
          ) : null}

          <LineComparison report={report} />

          {/* Checks */}
          <div>
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <h4 className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.08em] text-slate-500">
                <Layers className="h-3.5 w-3.5" /> Deterministic check log
              </h4>
              <div className="inline-flex rounded-lg bg-slate-100 p-0.5 text-[10.5px] font-semibold">
                <FilterPill active={filter === "all"} onClick={() => setFilter("all")}>
                  All {totalCount}
                </FilterPill>
                {failureCount + warningCount > 0 ? (
                  <FilterPill active={filter === "problems"} onClick={() => setFilter("problems")}>
                    Issues {failureCount + warningCount}
                  </FilterPill>
                ) : null}
                <FilterPill active={filter === "pass"} onClick={() => setFilter("pass")}>
                  Passed {passedCount}
                </FilterPill>
              </div>
            </div>

            <div className="max-h-[540px] space-y-4 overflow-y-auto pr-1.5">
              {grouped.length === 0 ? (
                <p className="rounded-xl border border-dashed border-slate-200 px-3 py-5 text-center text-xs text-slate-500">
                  No checks in this filter.
                </p>
              ) : (
                grouped.map((g) => {
                  const gFail = g.all.filter((c) => c.status !== "PASS").length;
                  return (
                    <div key={g.category}>
                      <div className="mb-1.5 flex items-center justify-between gap-2">
                        <span className="text-[10.5px] font-bold uppercase tracking-[0.08em] text-slate-500">
                          {g.category}
                        </span>
                        <span className={cn("text-[10px] font-semibold tabular", gFail > 0 ? "text-rose-600" : "text-emerald-600")}>
                          {g.items.length} shown · {g.all.length - gFail}/{g.all.length} pass
                        </span>
                      </div>
                      <div className="space-y-1.5">
                        {g.items.map((c) => (
                          <CheckRow key={c.id} c={c} />
                        ))}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* Provenance footer */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3 text-[10.5px] text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="h-3 w-3 text-emerald-600" />
              Verdict computed by deterministic Python — zero LLM math
            </span>
            <span className="font-mono" title={report.documents_fingerprint}>
              docs {shortHash(report.documents_fingerprint, 16)} · {timeAgo(report.created_at)}
            </span>
          </div>
        </div>
      )}
    </SectionCard>
  );
}

function FilterPill({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "rounded-md px-2 py-1 transition",
        active ? "bg-white text-slate-900 shadow-sm ring-1 ring-inset ring-slate-200" : "text-slate-500 hover:text-slate-800",
      )}
    >
      {children}
    </button>
  );
}

function Metric({
  label,
  value,
  hint,
  danger,
  small,
}: {
  label: string;
  value: string;
  hint?: string;
  danger?: boolean;
  small?: boolean;
}) {
  return (
    <div
      className={cn(
        "rounded-xl border px-3 py-2",
        danger ? "border-rose-200 bg-rose-50/60" : "border-slate-200/70 bg-slate-50/70",
      )}
      title={hint}
    >
      <div className="text-[9.5px] font-bold uppercase tracking-[0.08em] text-slate-400">{label}</div>
      <div
        className={cn(
          "mt-0.5 font-semibold tabular text-slate-900",
          small ? "text-[11.5px] leading-4.5" : "text-[13px]",
          danger && "text-rose-700",
        )}
      >
        {value}
      </div>
      {hint ? <div className="mt-0.5 truncate text-[9.5px] text-slate-400">{hint}</div> : null}
    </div>
  );
}
