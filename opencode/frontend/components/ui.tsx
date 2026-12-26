"use client";

import type { ReactNode } from "react";
import { CheckCircle2, Clock, Loader2, MinusCircle } from "lucide-react";
import type { Timeline } from "@/lib/types";
import {
  clamp,
  draftStatusMeta,
  riskMeta,
  statusMeta,
  verdictMeta,
  type BadgeMeta,
} from "@/lib/format";

export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

export function Badge({
  children,
  className = "",
  dot,
  title,
}: {
  children: ReactNode;
  className?: string;
  dot?: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold leading-5 ring-1 ring-inset whitespace-nowrap",
        className,
      )}
    >
      {dot ? <span className={cn("h-1.5 w-1.5 rounded-full", dot)} /> : null}
      {children}
    </span>
  );
}

function MetaBadge({ meta, className = "", title }: { meta: BadgeMeta; className?: string; title?: string }) {
  return (
    <Badge className={cn(meta.badge, className)} dot={meta.dot} title={title}>
      {meta.label}
    </Badge>
  );
}

export function StatusPill({ status, className = "" }: { status: string | null | undefined; className?: string }) {
  return <MetaBadge meta={statusMeta(status)} className={className} />;
}

export function VerdictPill({ verdict, className = "" }: { verdict: string | null | undefined; className?: string }) {
  return <MetaBadge meta={verdictMeta(verdict)} className={className} />;
}

export function RiskPill({ risk, className = "" }: { risk: string | null | undefined; className?: string }) {
  return <MetaBadge meta={riskMeta(risk)} className={className} />;
}

export function DraftStatusPill({ status, className = "" }: { status: string | null | undefined; className?: string }) {
  return <MetaBadge meta={draftStatusMeta(status)} className={className} />;
}

export function Spinner({ className = "h-4 w-4" }: { className?: string }) {
  return <Loader2 className={cn("animate-spin", className)} aria-hidden="true" />;
}

export function SectionCard({
  children,
  className = "",
  title,
  subtitle,
  icon,
  actions,
  bodyClassName = "",
}: {
  children: ReactNode;
  className?: string;
  title?: ReactNode;
  subtitle?: ReactNode;
  icon?: ReactNode;
  actions?: ReactNode;
  bodyClassName?: string;
}) {
  return (
    <section className={cn("card rounded-2xl", className)}>
      {title ? (
        <header className="flex items-start justify-between gap-3 border-b border-slate-200/80 px-5 py-3.5">
          <div className="flex min-w-0 items-start gap-2.5">
            {icon ? <span className="mt-0.5 text-slate-500">{icon}</span> : null}
            <div className="min-w-0">
              <h2 className="font-display text-[15px] font-bold tracking-[-0.01em] text-slate-900">{title}</h2>
              {subtitle ? <p className="mt-0.5 text-xs leading-5 text-slate-500">{subtitle}</p> : null}
            </div>
          </div>
          {actions ? <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">{actions}</div> : null}
        </header>
      ) : null}
      <div className={cn("p-5", bodyClassName)}>{children}</div>
    </section>
  );
}

export function KeyValue({ label, value, mono }: { label: ReactNode; value: ReactNode; mono?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-slate-400">{label}</dt>
      <dd className={cn("mt-0.5 break-words text-[13px] font-medium text-slate-800", mono && "font-mono text-[12px]")}>
        {value ?? "—"}
      </dd>
    </div>
  );
}

export function DayProgress({
  timeline,
  status,
  showCaption = true,
  className = "",
  size = "md",
}: {
  timeline: Timeline | null | undefined;
  status?: string | null;
  showCaption?: boolean;
  className?: string;
  size?: "sm" | "md";
}) {
  if (!timeline) {
    return (
      <div className={cn("text-xs text-slate-400", className)}>
        <span className="inline-flex items-center gap-1.5">
          <Clock className="h-3.5 w-3.5" /> Awaiting acceptance anchor
        </span>
      </div>
    );
  }
  const cap = Math.max(1, timeline.statutory_cap_days || 45);
  const effective = Math.max(1, timeline.effective_credit_days || 30);
  const day = clamp(timeline.days_since_acceptance, 0, cap);
  const pct = (day / cap) * 100;
  const duePct = clamp((effective / cap) * 100, 2, 100);
  const paid = timeline.status === "PAID_ON_TIME" || timeline.status === "PAID_LATE";
  const overdue = timeline.is_overdue || timeline.status === "OVERDUE" || timeline.status === "PAID_LATE" || status === "OVERDUE";
  const warn = !overdue && (status === "BLOCKED" || status === "DISPUTE_FLAGGED" || status === "DRAFT");
  const barTone = paid && timeline.status === "PAID_ON_TIME"
    ? "from-emerald-500 to-green-500"
    : overdue || (paid && timeline.status === "PAID_LATE")
      ? "from-rose-500 to-red-500"
      : warn
        ? "from-amber-400 to-orange-400"
        : "from-emerald-500 to-teal-400";

  const dayLabel =
    timeline.days_since_acceptance < 0
      ? `Starts ${timeline.acceptance_date_in}`
      : paid
        ? timeline.status === "PAID_ON_TIME"
          ? `Paid on time · ${timeline.paid_date_in}`
          : `Paid ${timeline.days_overdue}d late`
        : `Day ${timeline.days_since_acceptance} of ${cap}`;

  const caption = paid
    ? timeline.status === "PAID_ON_TIME"
      ? "§43B(h) deduction protected"
      : `Interest claimable for ${timeline.days_overdue}d`
    : timeline.is_overdue
      ? `Overdue ${timeline.days_overdue}d · §16 interest accrues`
      : timeline.days_remaining === 0
        ? `Due today · ${timeline.due_date_in}`
        : `${timeline.days_remaining}d to §15 due · ${timeline.due_date_in}`;

  const h = size === "sm" ? "h-1.5" : "h-2";

  return (
    <div className={cn("min-w-0", className)}>
      {showCaption ? (
        <div className="mb-1.5 flex items-baseline justify-between gap-2 text-[11px]">
          <span className={cn("font-semibold tabular", overdue ? "text-rose-600" : warn ? "text-amber-700" : "text-slate-700")}>
            {dayLabel}
          </span>
          <span className={cn("truncate text-[10.5px]", overdue ? "font-medium text-rose-600" : "text-slate-500")}>{caption}</span>
        </div>
      ) : null}
      <div
        className={cn("relative w-full rounded-full bg-slate-100 ring-1 ring-inset ring-slate-200/70", h)}
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={cap}
        aria-valuenow={Math.round(day)}
        aria-label="MSMED §15 credit window (Day 0 to 45)"
        title={`Acceptance ${timeline.acceptance_date_in} · §15 due ${timeline.due_date_in} · Day ${timeline.days_since_acceptance} of ${cap} (effective credit ${effective}d)`}
      >
        <div
          className={cn("h-full rounded-full bg-gradient-to-r transition-all", barTone)}
          style={{ width: `${Math.max(pct, 2)}%` }}
        />
        {!paid ? (
          <span
            className="absolute -top-1 -bottom-1 w-[2px] rounded-full bg-slate-800/80"
            style={{ left: `calc(${duePct}% - 1px)` }}
            title={`MSMED §15 due date: ${timeline.due_date_in} (${effective} days)`}
          />
        ) : null}
      </div>
    </div>
  );
}

export function CheckBadge({ status }: { status: string }) {
  if (status === "PASS") {
    return (
      <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-emerald-50 text-emerald-600 ring-1 ring-inset ring-emerald-200">
        <CheckCircle2 className="h-3.5 w-3.5" />
      </span>
    );
  }
  if (status === "FAIL") {
    return (
      <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-rose-50 text-rose-600 ring-1 ring-inset ring-rose-200">
        <MinusCircle className="h-3.5 w-3.5" />
      </span>
    );
  }
  if (status === "WARN") {
    return (
      <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-amber-50 text-amber-600 ring-1 ring-inset ring-amber-200">
        <Clock className="h-3.5 w-3.5" />
      </span>
    );
  }
  return <span className="h-5 w-5 shrink-0 rounded-full bg-slate-100 ring-1 ring-inset ring-slate-200" />;
}

export function EmptyBlock({
  icon,
  title,
  hint,
  action,
}: {
  icon?: ReactNode;
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/50 px-4 py-8 text-center">
      {icon ? <div className="mb-2 text-slate-400">{icon}</div> : null}
      <p className="text-sm font-semibold text-slate-700">{title}</p>
      {hint ? <p className="mt-1 max-w-md text-xs leading-5 text-slate-500">{hint}</p> : null}
      {action ? <div className="mt-3">{action}</div> : null}
    </div>
  );
}
