"use client";

import { useMemo, useState, type ReactNode } from "react";
import {
  Activity,
  ArrowUpRight,
  Bot,
  CheckCircle2,
  Clock,
  Database,
  GitBranch,
  Inbox,
  Layers,
  RefreshCw,
  Search,
  Server,
  ShieldCheck,
  Sparkles,
  Timer,
  TriangleAlert,
  Zap,
} from "lucide-react";
import type { AgentRun, IntegrationsOverview } from "@/lib/types";
import {
  actionLabel,
  agentLabel,
  formatDateTime,
  formatDuration,
  modeLabel,
  modelLabel,
  timeAgo,
} from "@/lib/format";
import { Badge, EmptyBlock, SectionCard, Spinner, cn } from "./ui";

const AGENT_FILTERS: { key: string; label: string }[] = [
  { key: "all", label: "All agents" },
  { key: "DocIngestionPipeline", label: "Ingestion pipeline" },
  { key: "DisputeAndAcceptanceAgent", label: "Dispute & acceptance" },
  { key: "FollowUpAgent", label: "Follow-up" },
  { key: "PayGuardRootAgent", label: "Root orchestrator" },
  { key: "HITLApproval", label: "HITL gate" },
];

const AGENT_ROSTER: {
  name: string;
  role: string;
  model: "fast" | "reasoning" | "human";
  tools: string;
  icon: ReactNode;
}[] = [
  {
    name: "DocIngestionPipeline",
    role: "ADK SequentialAgent · DocParserAgent → ThreeWayMatchAgent. Extracts PO / Challan-GRN / E-way bill / Invoice via google-genai structured output and invokes the deterministic 3-way match firewall.",
    model: "fast",
    tools: "parse_case_documents · run_match_for_case",
    icon: <Layers className="h-3.5 w-3.5" />,
  },
  {
    name: "DisputeAndAcceptanceAgent",
    role: "ADK LlmAgent. Triages buyer Email/WhatsApp replies, extracts GRN number, SAP booking, payment ETA and flags silent disputes (quality hold, rate mismatch…).",
    model: "reasoning",
    tools: "triage_buyer_replies · queue_outbound_message",
    icon: <Bot className="h-3.5 w-3.5" />,
  },
  {
    name: "FollowUpAgent",
    role: "ADK LlmAgent. Composes milestone-aware follow-ups (post-delivery → statutory threshold) grounded in the §15 timeline and evidence pack.",
    model: "reasoning",
    tools: "get_msmed_timeline · queue_outbound_message",
    icon: <Inbox className="h-3.5 w-3.5" />,
  },
  {
    name: "PayGuardRootAgent",
    role: "ADK root router. Delegates supplier events to the specialised sub-agents with accounting MCP access.",
    model: "reasoning",
    tools: "sub_agents · accounting MCP tools",
    icon: <GitBranch className="h-3.5 w-3.5" />,
  },
];

interface ActivityViewProps {
  activity: AgentRun[];
  integrations: IntegrationsOverview | null;
  loading?: boolean;
  refreshing: boolean;
  onRefresh: () => void;
  onOpenCase: (caseId: number) => void;
  onOpenIntegrations: () => void;
}

export function ActivityView({
  activity,
  integrations,
  loading,
  refreshing,
  onRefresh,
  onOpenCase,
  onOpenIntegrations,
}: ActivityViewProps) {
  const [agent, setAgent] = useState("all");
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<Record<number, boolean>>({});

  const stats = useMemo(() => {
    const total = activity.length;
    const live = activity.filter((r) => r.details?.mode === "live").length;
    const fallback = activity.filter((r) => !!r.details?.error).length;
    const latencies = activity.map((r) => r.latency_ms || 0).filter((ms) => ms > 0);
    const avg = latencies.length ? Math.round(latencies.reduce((a, b) => a + b, 0) / latencies.length) : 0;
    const byAgent = new Map<string, number>();
    for (const r of activity) byAgent.set(r.agent_name, (byAgent.get(r.agent_name) || 0) + 1);
    return { total, live, fallback, avg, byAgent };
  }, [activity]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return activity.filter((r) => {
      if (agent !== "all" && r.agent_name !== agent) return false;
      if (!q) return true;
      const hay = `${r.case_no || ""} ${r.agent_name} ${r.action} ${r.summary} ${r.model}`.toLowerCase();
      return hay.includes(q);
    });
  }, [activity, agent, query]);

  const counts = (key: string) => (key === "all" ? activity.length : stats.byAgent.get(key) || 0);
  const ai = integrations?.ai;

  return (
    <div className="space-y-5">
      {/* Header */}
      <section className="card relative overflow-hidden rounded-3xl p-5 sm:p-6">
        <div className="pointer-events-none absolute -right-16 -top-20 h-56 w-56 rounded-full bg-emerald-400/10 blur-2xl" />
        <div className="relative flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.12em] text-emerald-300">
              <Activity className="h-3 w-3" /> Agent Activity &amp; ADK Run Log
            </div>
            <h2 className="mt-3 font-display text-[22px] font-extrabold tracking-[-0.02em] text-slate-900 sm:text-[25px]">
              Every AI decision is traced, timed and reconciled
            </h2>
            <p className="mt-1.5 text-[12.5px] leading-5 text-slate-600">
              Live Google ADK runs are recorded with model, tool calls and latency — on-device via Ollama + LiteLLM, or
              on the Gemini free tier when configured. If the model is unavailable or skips a tool, the deterministic
              baseline guarantees the verdict, timeline and draft invariants — and the fallback is flagged right here.
            </p>
          </div>
          <button type="button" onClick={onRefresh} disabled={refreshing} className="btn btn-ghost">
            {refreshing ? <Spinner className="h-3.5 w-3.5" /> : <RefreshCw className="h-3.5 w-3.5" />}
            {refreshing ? "Refreshing…" : "Refresh log"}
          </button>
        </div>

        <div className="relative mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <ActivityStat icon={<Bot className="h-4 w-4" />} label="Total runs" value={String(stats.total)} hint="Most recent 80" tone="slate" />
          <ActivityStat
            icon={<Sparkles className="h-4 w-4" />}
            label="Live AI runs"
            value={String(stats.live)}
            hint={`${stats.total - stats.live} deterministic`}
            tone="emerald"
          />
          <ActivityStat
            icon={<TriangleAlert className="h-4 w-4" />}
            label="Auto-fallback runs"
            value={String(stats.fallback)}
            hint="Live error → deterministic"
            tone={stats.fallback > 0 ? "amber" : "slate"}
          />
          <ActivityStat
            icon={<Timer className="h-4 w-4" />}
            label="Avg latency"
            value={formatDuration(stats.avg)}
            hint="Agent runs with timing"
            tone="sky"
          />
        </div>
      </section>

      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        {/* Feed */}
        <SectionCard
          title="Run feed"
          subtitle="Newest first · expand any run for tool calls, parse methods and reconciliation details"
          icon={<Activity className="h-4 w-4" />}
          bodyClassName="p-4 sm:p-5"
          actions={
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search case, agent, summary…"
                className="input w-48 py-1.5 pl-8 text-[12px] sm:w-60"
              />
            </div>
          }
        >
          {/* Agent filter pills */}
          <div className="no-scrollbar -mx-1 mb-4 flex gap-1.5 overflow-x-auto px-1 pb-1">
            {AGENT_FILTERS.map((f) => {
              const n = counts(f.key);
              const active = agent === f.key;
              return (
                <button
                  key={f.key}
                  type="button"
                  onClick={() => setAgent(f.key)}
                  className={cn(
                    "inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-[11.5px] font-semibold transition",
                    active
                      ? "bg-slate-900 text-white shadow-sm"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200/80 hover:text-slate-900",
                  )}
                >
                  {f.label}
                  <span
                    className={cn(
                      "rounded-full px-1.5 text-[10px] font-bold tabular",
                      active ? "bg-white/15 text-emerald-200" : "bg-white text-slate-500",
                    )}
                  >
                    {n}
                  </span>
                </button>
              );
            })}
          </div>

          {loading && activity.length === 0 ? (
            <div className="flex flex-col items-center gap-2 py-14 text-slate-400">
              <Spinner className="h-5 w-5" />
              <span className="text-xs">Loading agent runs…</span>
            </div>
          ) : filtered.length === 0 ? (
            <EmptyBlock
              icon={<Bot className="h-7 w-7" />}
              title={activity.length === 0 ? "No agent runs yet" : "No runs match this filter"}
              hint={
                activity.length === 0
                  ? "Seed the demo fixtures from the sidebar or pipeline — DocIngestionPipeline, DisputeAndAcceptanceAgent and FollowUpAgent runs will appear here."
                  : "Try a different agent filter or clear the search."
              }
              action={
                activity.length > 0 ? (
                  <button
                    type="button"
                    onClick={() => {
                      setAgent("all");
                      setQuery("");
                    }}
                    className="btn btn-ghost"
                  >
                    Clear filters
                  </button>
                ) : undefined
              }
            />
          ) : (
            <ol className="relative space-y-2.5 before:absolute before:bottom-2 before:left-[15px] before:top-2 before:w-px before:bg-slate-200">
              {filtered.map((r) => {
                const isOpen = !!expanded[r.id];
                const isLive = r.details?.mode === "live";
                const err = r.details?.error as string | null | undefined;
                const toolCalls = Array.isArray(r.details?.tool_calls)
                  ? (r.details.tool_calls as unknown[]).map((t) => (typeof t === "string" ? t : String(t)))
                  : [];
                const finalText = (r.details?.final_text as string | undefined) || "";
                const parseMethods = Array.isArray(r.details?.parse_methods)
                  ? (r.details.parse_methods as { file_name?: string; doc_type?: string; method?: string; error?: string | null }[])
                  : [];
                return (
                  <li key={r.id} className="relative flex gap-3">
                    <span
                      className={cn(
                        "relative z-[1] mt-3 flex h-[31px] w-[31px] shrink-0 items-center justify-center rounded-full ring-4 ring-slate-50",
                        isLive ? "bg-emerald-600 text-white" : "bg-slate-800 text-emerald-300",
                      )}
                    >
                      <Zap className="h-3.5 w-3.5" />
                    </span>
                    <article className="min-w-0 flex-1 rounded-2xl border border-slate-200/80 bg-white p-3.5 shadow-sm transition hover:border-slate-300">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-[12.5px] font-bold text-slate-900">{agentLabel(r.agent_name)}</span>
                            <Badge className="bg-slate-100 text-slate-600 ring-slate-200">{actionLabel(r.action)}</Badge>
                            <Badge
                              className={cn(
                                "ring-1 ring-inset",
                                isLive
                                  ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                                  : "bg-slate-100 text-slate-600 ring-slate-200",
                              )}
                            >
                              {modeLabel(r.details?.mode)}
                            </Badge>
                            {err ? (
                              <Badge className="bg-amber-50 text-amber-800 ring-amber-200">
                                <TriangleAlert className="h-3 w-3" /> Fallback used
                              </Badge>
                            ) : null}
                            {r.status !== "OK" ? (
                              <Badge className="bg-rose-50 text-rose-700 ring-rose-200">{r.status}</Badge>
                            ) : null}
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10.5px] text-slate-400">
                            {r.case_no && r.case_id ? (
                              <button
                                type="button"
                                onClick={() => onOpenCase(r.case_id as number)}
                                className="inline-flex items-center gap-0.5 rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[9.5px] font-bold text-white transition hover:bg-emerald-700"
                              >
                                {r.case_no} <ArrowUpRight className="h-2.5 w-2.5" />
                              </button>
                            ) : (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-slate-500">
                                system
                              </span>
                            )}
                            <span className="font-mono">{modelLabel(r.model)}</span>
                            <span>·</span>
                            <span className="inline-flex items-center gap-1">
                              <Clock className="h-3 w-3" /> {formatDuration(r.latency_ms)}
                            </span>
                            <span>·</span>
                            <span title={formatDateTime(r.created_at)}>{timeAgo(r.created_at)}</span>
                          </div>
                        </div>
                        <span className="font-mono text-[10px] text-slate-300">#{r.id}</span>
                      </div>

                      <p className="mt-2 text-[12px] leading-5 text-slate-700">{r.summary || "—"}</p>

                      {err ? (
                        <div className="mt-2 rounded-xl border border-amber-200 bg-amber-50/70 px-3 py-2 text-[11px] leading-4.5 text-amber-900">
                          <span className="font-semibold">Live run error:</span> {String(err)}
                        </div>
                      ) : null}

                      {parseMethods.length > 0 ? (
                        <div className="mt-2 flex flex-wrap gap-1">
                          {parseMethods.map((p, i) => (
                            <span
                              key={i}
                              className={cn(
                                "rounded-md px-1.5 py-0.5 text-[10px] font-medium ring-1 ring-inset",
                                ["gemini", "ollama", "litellm"].some((k) => String(p.method || "").toLowerCase().includes(k))
                                  ? "bg-emerald-50 text-emerald-800 ring-emerald-200"
                                  : p.error
                                    ? "bg-rose-50 text-rose-700 ring-rose-200"
                                    : "bg-slate-50 text-slate-600 ring-slate-200",
                              )}
                              title={p.error || p.file_name}
                            >
                              {p.doc_type || "DOC"}:{" "}
                              {p.error
                                ? "error"
                                : String(p.method || "—")
                                    .replace("gemini:", "Gemini ")
                                    .replace("ollama:", "Ollama ")}
                            </span>
                          ))}
                        </div>
                      ) : null}

                      <div className="mt-2.5 flex flex-wrap items-center gap-2">
                        {toolCalls.length > 0 ? (
                          <div className="flex min-w-0 flex-1 flex-wrap gap-1">
                            {toolCalls.slice(0, isOpen ? 20 : 4).map((t, i) => (
                              <span
                                key={i}
                                className="max-w-full truncate rounded-md bg-slate-900 px-1.5 py-0.5 font-mono text-[9.5px] font-medium text-emerald-300"
                                title={t}
                              >
                                {t}
                              </span>
                            ))}
                            {!isOpen && toolCalls.length > 4 ? (
                              <span className="text-[10px] text-slate-400">+{toolCalls.length - 4} more</span>
                            ) : null}
                          </div>
                        ) : (
                          <span className="flex-1" />
                        )}
                        <button
                          type="button"
                          onClick={() => setExpanded((prev) => ({ ...prev, [r.id]: !prev[r.id] }))}
                          className="shrink-0 rounded-lg px-2 py-1 text-[10.5px] font-semibold text-slate-500 transition hover:bg-slate-100 hover:text-slate-900"
                        >
                          {isOpen ? "Hide details" : "Details"}
                        </button>
                      </div>

                      {isOpen ? (
                        <div className="animate-fade-in mt-2.5 space-y-2 border-t border-slate-100 pt-2.5">
                          {finalText ? (
                            <div className="rounded-xl bg-slate-50 px-3 py-2 text-[11px] italic leading-4.5 text-slate-600 ring-1 ring-inset ring-slate-200/70">
                              Final agent message: &ldquo;{finalText}&rdquo;
                            </div>
                          ) : null}
                          <details className="rounded-xl bg-slate-950 px-3 py-2 text-slate-200">
                            <summary className="cursor-pointer text-[10.5px] font-semibold text-slate-300">
                              Raw run details (JSON)
                            </summary>
                            <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-words font-mono text-[10px] leading-4.5 text-slate-300">
                              {JSON.stringify(r.details, null, 2)}
                            </pre>
                          </details>
                        </div>
                      ) : null}
                    </article>
                  </li>
                );
              })}
            </ol>
          )}
        </SectionCard>

        {/* Right rail */}
        <div className="space-y-5">
          <SectionCard
            title="ADK agent roster"
            subtitle="LlmAgents orchestrate; Python computes"
            icon={<Bot className="h-4 w-4" />}
            bodyClassName="space-y-3 p-4"
          >
            {AGENT_ROSTER.map((a) => (
              <div key={a.name} className="rounded-2xl border border-slate-200/80 bg-white p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-emerald-300">
                      {a.icon}
                    </span>
                    <span className="truncate font-mono text-[11px] font-bold text-slate-800">{a.name}</span>
                  </div>
                  <Badge
                    className={cn(
                      "ring-1 ring-inset",
                      a.model === "fast"
                        ? "bg-sky-50 text-sky-700 ring-sky-200"
                        : "bg-violet-50 text-violet-700 ring-violet-200",
                    )}
                  >
                    {a.model === "fast" ? "fast" : a.model === "reasoning" ? "reasoning" : a.model}
                  </Badge>
                </div>
                <p className="mt-2 text-[11.5px] leading-4.5 text-slate-600">{a.role}</p>
                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px]">
                  <span className="font-mono text-slate-500">
                    {a.model === "fast" ? ai?.fast_model || "qwen3:4b" : ai?.reasoning_model || "qwen3:8b"}
                  </span>
                  <span className="text-slate-300">·</span>
                  <span className="font-mono text-slate-500">{a.tools}</span>
                </div>
              </div>
            ))}
          </SectionCard>

          <SectionCard
            title="MCP fabric"
            subtitle="FastMCP stdio servers"
            icon={<Server className="h-4 w-4" />}
            bodyClassName="space-y-2.5 p-4"
          >
            <button
              type="button"
              onClick={onOpenIntegrations}
              className="flex w-full items-center gap-2.5 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-left transition hover:border-emerald-300 hover:bg-emerald-50/40"
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-amber-50 text-amber-700 ring-1 ring-inset ring-amber-200">
                <Inbox className="h-4 w-4" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[12px] font-bold text-slate-900">Comms MCP</span>
                <span className="block truncate text-[10.5px] text-slate-500">
                  Email (SMTP / mock) + WhatsApp wa.me · Telegram HITL · queue only
                </span>
              </span>
              <span className="rounded-full bg-emerald-50 px-1.5 py-0.5 text-[10px] font-bold text-emerald-700 ring-1 ring-inset ring-emerald-200">
                <ShieldCheck className="inline h-3 w-3" /> HITL
              </span>
            </button>
            <button
              type="button"
              onClick={onOpenIntegrations}
              className="flex w-full items-center gap-2.5 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-left transition hover:border-emerald-300 hover:bg-emerald-50/40"
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-50 text-sky-700 ring-1 ring-inset ring-sky-200">
                <Database className="h-4 w-4" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[12px] font-bold text-slate-900">Accounting MCP</span>
                <span className="block truncate text-[10.5px] text-slate-500">
                  Tally XML / CSV inbox / mock ledger · idempotent sync
                </span>
              </span>
              <ArrowUpRight className="h-3.5 w-3.5 text-slate-400" />
            </button>
            <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2 text-[10.5px] text-slate-500 ring-1 ring-inset ring-slate-200/70">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" /> {integrations?.database?.cases ?? 0} cases in{" "}
                {integrations?.database?.dialect || "sqlite"}
              </span>
              <span className="font-mono">{integrations?.ai?.framework ? "ADK" : "—"}</span>
            </div>
          </SectionCard>
        </div>
      </div>
    </div>
  );
}

function ActivityStat({
  icon,
  label,
  value,
  hint,
  tone,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  hint: string;
  tone: "emerald" | "amber" | "sky" | "slate";
}) {
  const t = {
    emerald: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    amber: "bg-amber-50 text-amber-700 ring-amber-200",
    sky: "bg-sky-50 text-sky-700 ring-sky-200",
    slate: "bg-slate-100 text-slate-600 ring-slate-200",
  }[tone];
  return (
    <div className="rounded-2xl border border-slate-200/80 bg-white/80 p-3.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] font-bold uppercase tracking-[0.09em] text-slate-500">{label}</span>
        <span className={cn("flex h-7 w-7 items-center justify-center rounded-lg ring-1 ring-inset", t)}>{icon}</span>
      </div>
      <div className="mt-2 font-display text-[22px] font-extrabold leading-none tracking-[-0.02em] text-slate-900 tabular">
        {value}
      </div>
      <div className="mt-1 text-[10.5px] text-slate-500">{hint}</div>
    </div>
  );
}
