"use client";

import { CalendarDays, Database, Inbox, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import type { AIInfo, Health } from "@/lib/types";
import { aiBadge } from "@/lib/format";
import { cn, Spinner } from "./ui";

export function Topbar({
  title,
  subtitle,
  health,
  ai,
  asOfIn,
  pendingCount,
  onOpenApprovals,
  onRefresh,
  refreshing,
  onSeed,
  seeding,
  caseNo,
}: {
  title: string;
  subtitle?: string;
  health: Health | null;
  ai: AIInfo | null;
  asOfIn?: string | null;
  pendingCount: number;
  onOpenApprovals: () => void;
  onRefresh: () => void;
  refreshing: boolean;
  onSeed: () => void;
  seeding: boolean;
  caseNo?: string | null;
}) {
  const badge = aiBadge(ai);
  const badgeTone =
    badge.tone === "emerald"
      ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
      : badge.tone === "rose"
        ? "bg-rose-50 text-rose-700 ring-rose-200"
        : "bg-amber-50 text-amber-800 ring-amber-200";

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/80 backdrop-blur-xl">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-teal-600 text-white shadow-md shadow-emerald-900/20 lg:hidden">
            <ShieldCheck className="h-4.5 w-4.5" strokeWidth={2.4} />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="truncate font-display text-[17px] font-extrabold tracking-[-0.02em] text-slate-900 sm:text-lg">
                {title}
              </h1>
              {caseNo ? (
                <span className="hidden rounded-md bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-white sm:inline">
                  {caseNo}
                </span>
              ) : null}
            </div>
            {subtitle ? <p className="mt-0.5 hidden truncate text-xs text-slate-500 sm:block">{subtitle}</p> : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={cn(
              "hidden items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ring-1 ring-inset md:inline-flex",
              badgeTone,
            )}
            title={badge.title}
          >
            <Sparkles className="h-3 w-3" />
            {badge.label}
          </span>

          {asOfIn ? (
            <span className="hidden items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-600 ring-1 ring-inset ring-slate-200 xl:inline-flex">
              <CalendarDays className="h-3 w-3" />
              As of {asOfIn}
            </span>
          ) : null}

          <button
            type="button"
            onClick={onRefresh}
            disabled={refreshing}
            className="btn btn-ghost px-2.5 py-2"
            title="Refresh data from the backend"
            aria-label="Refresh data"
          >
            {refreshing ? <Spinner className="h-3.5 w-3.5" /> : <RefreshCw className="h-3.5 w-3.5" />}
            <span className="hidden sm:inline">Refresh</span>
          </button>

          <button
            type="button"
            onClick={onOpenApprovals}
            className={cn(
              "btn relative",
              pendingCount > 0 ? "btn-dark" : "btn-ghost",
            )}
            title="Open human-in-the-loop approval queue"
          >
            <Inbox className="h-3.5 w-3.5" />
            <span>Approvals</span>
            {pendingCount > 0 ? (
              <span className="ml-0.5 inline-flex h-4.5 min-w-[18px] items-center justify-center rounded-full bg-amber-400 px-1 text-[10px] font-extrabold text-slate-900">
                {pendingCount}
              </span>
            ) : null}
          </button>

          <button type="button" onClick={onSeed} disabled={seeding} className="btn btn-primary hidden sm:inline-flex">
            {seeding ? <Spinner className="h-3.5 w-3.5" /> : <Database className="h-3.5 w-3.5" />}
            {seeding ? "Seeding…" : "Seed Demo"}
          </button>
        </div>
      </div>
    </header>
  );
}
