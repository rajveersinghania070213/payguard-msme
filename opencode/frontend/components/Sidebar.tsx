"use client";

import {
  Activity,
  Database,
  FileSearch,
  Inbox,
  LayoutDashboard,
  Link2,
  Scale,
  ShieldCheck,
  Sparkles,
  type LucideIcon,
} from "lucide-react";
import type { AIInfo } from "@/lib/types";
import { aiBadge } from "@/lib/format";
import { cn } from "./ui";

export type TabKey = "pipeline" | "case" | "activity" | "integrations" | "simulator";

interface NavItem {
  key: TabKey | "approvals";
  label: string;
  icon: LucideIcon;
  hint?: string;
}

const NAV: NavItem[] = [
  { key: "pipeline", label: "Prevention Pipeline", icon: LayoutDashboard, hint: "Executive dashboard" },
  { key: "case", label: "Case Workspace", icon: FileSearch, hint: "Split-screen document review" },
  { key: "approvals", label: "Approval Queue", icon: Inbox, hint: "Human-in-the-loop dispatch" },
  { key: "activity", label: "Agent Activity", icon: Activity, hint: "ADK run log" },
  { key: "integrations", label: "Integrations", icon: Link2, hint: "Comms & accounting MCP" },
  { key: "simulator", label: "Statutory Simulator", icon: Scale, hint: "MSMED §15 / §16 calculator" },
];

export function Sidebar({
  tab,
  onNavigate,
  hasSelectedCase,
  pendingCount,
  caseCount,
  ai,
  seeding,
  onSeed,
  backendDown,
}: {
  tab: TabKey;
  onNavigate: (item: TabKey | "approvals") => void;
  hasSelectedCase: boolean;
  pendingCount: number;
  caseCount: number;
  ai: AIInfo | null;
  seeding: boolean;
  onSeed: () => void;
  backendDown: boolean;
}) {
  const live = !!ai && ai.live_ai_enabled && ai.mode !== "offline";
  const badge = aiBadge(ai);

  return (
    <aside className="sidebar-bg sticky top-0 hidden h-screen w-[248px] shrink-0 flex-col overflow-y-auto text-slate-300 lg:flex">
      {/* Brand */}
      <div className="px-5 pb-5 pt-6">
        <div className="flex items-center gap-3">
          <div className="relative flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-teal-600 shadow-lg shadow-emerald-900/40">
            <ShieldCheck className="h-5 w-5 text-white" strokeWidth={2.4} />
          </div>
          <div className="leading-tight">
            <div className="flex items-center gap-1.5">
              <span className="font-display text-[17px] font-extrabold tracking-[-0.02em] text-white">PayGuard</span>
              <span className="rounded-md bg-emerald-400/15 px-1.5 py-0.5 text-[9.5px] font-bold uppercase tracking-[0.08em] text-emerald-300 ring-1 ring-inset ring-emerald-400/30">
                MSME
              </span>
            </div>
            <p className="mt-0.5 text-[10.5px] font-medium tracking-wide text-slate-400">Payment Prevention OS · India</p>
          </div>
        </div>
      </div>

      {/* Navigation */}
      <nav className="flex-1 space-y-1 px-3">
        <p className="px-2 pb-1.5 pt-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">
          Command Center
        </p>
        {NAV.map((item) => {
          const Icon = item.icon;
          const isApprovals = item.key === "approvals";
          const active = !isApprovals && tab === item.key;
          const disabled = item.key === "case" && !hasSelectedCase;
          const badge = isApprovals ? pendingCount : item.key === "pipeline" ? caseCount : 0;
          return (
            <button
              key={item.key}
              type="button"
              disabled={disabled}
              onClick={() => onNavigate(item.key)}
              title={disabled ? "Select a case from the pipeline first" : item.hint}
              className={cn(
                "group flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2.5 text-left text-[13px] font-medium transition-all",
                active
                  ? "bg-white/[0.09] text-white shadow-inner ring-1 ring-inset ring-white/10"
                  : "text-slate-400 hover:bg-white/[0.05] hover:text-slate-100",
                disabled && "cursor-not-allowed opacity-40 hover:bg-transparent hover:text-slate-400",
              )}
            >
              <span
                className={cn(
                  "flex h-7 w-7 items-center justify-center rounded-lg transition-colors",
                  active ? "bg-emerald-400/20 text-emerald-300" : "bg-white/[0.04] text-slate-400 group-hover:text-slate-200",
                )}
              >
                <Icon className="h-3.5 w-3.5" />
              </span>
              <span className="flex-1 truncate">{item.label}</span>
              {badge > 0 ? (
                <span
                  className={cn(
                    "rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular ring-1 ring-inset",
                    isApprovals
                      ? "bg-amber-400/15 text-amber-300 ring-amber-400/30"
                      : "bg-white/[0.06] text-slate-300 ring-white/10",
                  )}
                >
                  {badge}
                </span>
              ) : null}
            </button>
          );
        })}
      </nav>

      {/* AI Engine Status */}
      <div className="mt-4 px-3">
        <div className="rounded-2xl border border-white/[0.08] bg-white/[0.035] p-3.5">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-[0.1em] text-slate-400">
              <Sparkles className="h-3 w-3 text-emerald-300" /> AI Engine
            </span>
            <span
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ring-inset",
                live
                  ? "bg-emerald-400/10 text-emerald-300 ring-emerald-400/25"
                  : "bg-amber-400/10 text-amber-300 ring-amber-400/25",
              )}
            >
              <span className={cn("h-1.5 w-1.5 rounded-full", live ? "bg-emerald-400" : "bg-amber-400")} />
              {backendDown ? "Offline" : badge.label}
            </span>
          </div>
          <div className="mt-2.5 space-y-1.5 text-[11px] leading-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">Provider</span>
              <span className="truncate font-medium text-slate-300">{ai?.provider_label || "Open-source stack"}</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">Framework</span>
              <span className="truncate font-medium text-slate-300">Google ADK</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">Fast model</span>
              <span className="truncate font-mono text-[10.5px] text-slate-300">{ai?.fast_model || "—"}</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">Reasoning</span>
              <span className="truncate font-mono text-[10.5px] text-slate-300">{ai?.reasoning_model || "—"}</span>
            </div>
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5">
            <span className="rounded-md bg-white/[0.05] px-1.5 py-0.5 text-[9.5px] font-semibold text-slate-400 ring-1 ring-inset ring-white/[0.06]">
              ₹0 stack
            </span>
            <span className="rounded-md bg-white/[0.05] px-1.5 py-0.5 text-[9.5px] font-semibold text-slate-400 ring-1 ring-inset ring-white/[0.06]">
              Strict HITL
            </span>
          </div>
        </div>
      </div>

      {/* Footer */}
      <div className="mt-3 space-y-2 px-4 pb-5">
        <button
          type="button"
          onClick={onSeed}
          disabled={seeding}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-white/10 bg-white/[0.05] px-3 py-2 text-[12px] font-semibold text-slate-200 transition hover:bg-white/[0.09] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Database className={cn("h-3.5 w-3.5", seeding && "animate-pulse")} />
          {seeding ? "Seeding fixtures…" : "Load demo fixtures"}
        </button>
        <p className="text-center text-[10px] leading-4 text-slate-500">
          MSMED Act §15 / §16 · Income-tax §43B(h)
        </p>
      </div>
    </aside>
  );
}

export function MobileNav({
  tab,
  onNavigate,
  hasSelectedCase,
  pendingCount,
}: {
  tab: TabKey;
  onNavigate: (item: TabKey | "approvals") => void;
  hasSelectedCase: boolean;
  pendingCount: number;
}) {
  return (
    <div className="no-scrollbar flex gap-1 overflow-x-auto border-b border-slate-200 bg-white px-3 py-2 lg:hidden">
      {NAV.map((item) => {
        const Icon = item.icon;
        const isApprovals = item.key === "approvals";
        const active = !isApprovals && tab === item.key;
        const disabled = item.key === "case" && !hasSelectedCase;
        const badge = isApprovals ? pendingCount : 0;
        return (
          <button
            key={item.key}
            type="button"
            disabled={disabled}
            onClick={() => onNavigate(item.key)}
            className={cn(
              "inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition",
              active ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-600",
              disabled && "opacity-40",
            )}
          >
            <Icon className="h-3.5 w-3.5" />
            {item.label}
            {badge > 0 ? (
              <span className="rounded-full bg-amber-400 px-1.5 text-[10px] font-bold text-slate-900">{badge}</span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
