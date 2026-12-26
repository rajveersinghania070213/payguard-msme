"use client";

import { useState } from "react";
import {
  ArrowUpRight,
  Bot,
  CheckCircle2,
  Clock3,
  Database,
  FileSpreadsheet,
  Inbox,
  IndianRupee,
  Layers,
  Link2,
  Mail,
  MessageCircle,
  Play,
  RefreshCw,
  Server,
  ShieldCheck,
  Sparkles,
  Timer,
  Wallet,
  Zap,
} from "lucide-react";
import type { IntegrationsOverview } from "@/lib/types";
import { api } from "@/lib/api";
import { aiBadge, errorMessage, formatDateTime, formatDuration, formatInr, timeAgo } from "@/lib/format";
import { Badge, EmptyBlock, KeyValue, SectionCard, Spinner, cn } from "./ui";

const PROVIDER_TONE: Record<string, string> = {
  tally_prime: "bg-amber-50 text-amber-800 ring-amber-200",
  zoho_books: "bg-sky-50 text-sky-800 ring-sky-200",
};

export function IntegrationsView({
  integrations,
  refreshing,
  onRefresh,
  onOpenCase,
  onOpenActivity,
  pushToast,
  onChanged,
}: {
  integrations: IntegrationsOverview | null;
  refreshing: boolean;
  onRefresh: () => void;
  onOpenCase: (caseId: number) => void;
  onOpenActivity: () => void;
  pushToast?: (kind: "success" | "error" | "info" | "warning", title: string, message?: string) => void;
  onChanged?: () => Promise<void> | void;
}) {
  const [busy, setBusy] = useState<"scan" | "imap" | "csv" | "wa" | null>(null);
  const [waPhone, setWaPhone] = useState("+91 98250 77012");
  const [waMessage, setWaMessage] = useState(
    "Namaste, gentle reminder: invoice SG/INV/2026-27/0187 is due for payment. Please confirm the payment run date.",
  );
  const [waLink, setWaLink] = useState<string | null>(null);

  if (!integrations) {
    return (
      <div className="space-y-5">
        <div className="shimmer h-28 rounded-3xl" />
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <div className="shimmer h-72 rounded-2xl" />
          <div className="shimmer h-72 rounded-2xl" />
        </div>
      </div>
    );
  }

  const comms = integrations.communications;
  const acct = integrations.accounting;
  const ledgerRows = Object.entries(acct.ledger?.by_provider || {});
  const providerLabel = (id: string) => acct.providers.find((p) => p.id === id)?.name || id;
  const ai = integrations.ai;
  const badge = aiBadge(ai);
  const tr = comms.transports;
  const acctTr = acct.transports;
  const auto = integrations.automation;

  async function handleScan() {
    setBusy("scan");
    try {
      const res = await api.followupScan({ notify_telegram: true });
      pushToast?.(
        "success",
        "MSMED follow-up scan complete",
        `Queued ${res.queued_count} milestone draft(s) as PENDING_APPROVAL across ${res.case_count} cases · skipped ${res.skipped.length} (cadence Day ${Object.keys(res.cadence).join("/")}). Nothing was sent.`,
      );
      await onChanged?.();
    } catch (err) {
      pushToast?.("error", "Follow-up scan failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleImap() {
    setBusy("imap");
    try {
      const res = await api.imapPoll({ unread_only: true, mark_seen: true });
      if (!res.configured && !res.ok) {
        pushToast?.("info", "IMAP not configured", res.note || "Set IMAP_HOST / IMAP_USERNAME / IMAP_PASSWORD (free app password) in backend/.env to poll buyer replies.");
      } else {
        pushToast?.(
          res.ok ? "success" : "warning",
          res.ok ? "IMAP inbox polled" : "IMAP poll issue",
          res.ok
            ? `Fetched ${res.polled} message(s), matched ${res.matched}, triaged ${res.processed_count ?? 0} — drafts stay PENDING_APPROVAL.`
            : res.error || "Could not reach the IMAP server.",
        );
      }
      await onChanged?.();
    } catch (err) {
      pushToast?.("error", "IMAP poll failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleCsv() {
    setBusy("csv");
    try {
      const res = await api.importCsv();
      pushToast?.(
        res.imported_count > 0 ? "success" : "info",
        "CSV inbox imported",
        `${res.rows} row(s) read · ${res.imported_count} synced · ${res.skipped_count} skipped${res.archived_files.length ? ` · archived ${res.archived_files.join(", ")}` : ""}.`,
      );
      await onChanged?.();
    } catch (err) {
      pushToast?.("error", "CSV import failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleWa() {
    setBusy("wa");
    setWaLink(null);
    try {
      const res = await api.whatsappLink({ phone: waPhone, message: waMessage });
      setWaLink(res.url);
      pushToast?.("success", "wa.me link ready", "Free click-to-chat link generated — tap Open in WhatsApp to send from your own number.");
    } catch (err) {
      pushToast?.("error", "Could not build WhatsApp link", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-5">
      {/* Header */}
      <section className="card relative overflow-hidden rounded-3xl p-5 sm:p-6">
        <div className="pointer-events-none absolute -right-16 -top-24 h-60 w-60 rounded-full bg-sky-400/10 blur-2xl" />
        <div className="relative flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.12em] text-emerald-300">
                <Link2 className="h-3 w-3" /> Integrations &amp; MCP Server Fabric
              </div>
              <div className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.12em] text-emerald-800 ring-1 ring-inset ring-emerald-200">
                <Sparkles className="h-3 w-3" /> 100% Free &amp; No-Subscription Edition
              </div>
            </div>
            <h2 className="mt-3 font-display text-[22px] font-extrabold tracking-[-0.02em] text-slate-900 sm:text-[25px]">
              Comms and accounting, exposed to ADK over FastMCP
            </h2>
            <p className="mt-1.5 text-[12.5px] leading-5 text-slate-600">
              Two stdio MCP servers run as isolated Python processes and are wired into agents via{" "}
              <span className="font-mono text-[11.5px] text-slate-800">McpToolset</span> with strict{" "}
              <span className="font-mono text-[11.5px] text-slate-800">tool_filter</span> lists. The comms server&apos;s
              dispatch tools are never exposed to any LLM. Every transport below is free: SMTP/IMAP app passwords,
              Telegram Bot API, <span className="font-mono text-[11px]">wa.me</span> click-to-chat links, local Tally XML
              and a CSV folder inbox — with mock fallbacks when nothing is configured.
            </p>
          </div>
          <button type="button" onClick={onRefresh} disabled={refreshing} className="btn btn-ghost">
            {refreshing ? <Spinner className="h-3.5 w-3.5" /> : <RefreshCw className="h-3.5 w-3.5" />}
            {refreshing ? "Refreshing…" : "Refresh fabric"}
          </button>
        </div>
      </section>

      {/* Two MCP servers */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Comms */}
        <SectionCard
          title={
            <span className="inline-flex items-center gap-2">
              <Inbox className="h-4 w-4 text-amber-600" /> Communications MCP
            </span>
          }
          subtitle={comms.name}
          bodyClassName="space-y-4 p-5"
          actions={
            <Badge className="bg-emerald-50 text-emerald-700 ring-emerald-200">
              <ShieldCheck className="h-3 w-3" /> Strict HITL
            </Badge>
          }
        >
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <StatTile icon={<Layers className="h-3.5 w-3.5" />} label="Thread messages" value={String(comms.thread_messages)} />
            <StatTile icon={<Mail className="h-3.5 w-3.5" />} label="Drafts total" value={String(comms.drafts_total)} />
            <StatTile
              icon={<Timer className="h-3.5 w-3.5" />}
              label="Pending approval"
              value={String(comms.drafts_pending)}
              highlight={comms.drafts_pending > 0}
            />
            <StatTile icon={<CheckCircle2 className="h-3.5 w-3.5" />} label="Dispatched" value={String(comms.dispatched)} good />
          </div>
          <div className="rounded-2xl border border-emerald-200/80 bg-emerald-50/60 p-3.5">
            <div className="flex items-start gap-2.5">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              <div>
                <p className="text-[11.5px] font-bold text-emerald-950">Guardrail 2 — tool-level HITL enforcement</p>
                <p className="mt-1 text-[11.5px] leading-4.5 text-emerald-900/80">{comms.hitl_guardrail}</p>
              </div>
            </div>
          </div>
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <KeyValue label="Transport" value={comms.transport} />
            <KeyValue
              label="Last dispatch"
              value={comms.last_dispatch_at ? `${formatDateTime(comms.last_dispatch_at)} (${timeAgo(comms.last_dispatch_at)})` : "No dispatches yet"}
            />
          </dl>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <ChannelRow
              icon={<Mail className="h-3 w-3" />}
              label="Email send"
              value={
                tr?.email?.smtp_configured
                  ? `SMTP · ${tr.email.smtp_host || "configured"}`
                  : "Mock SMTP outbox (local · free)"
              }
              ok={!!tr?.email?.smtp_configured}
            />
            <ChannelRow
              icon={<Inbox className="h-3 w-3" />}
              label="Inbox poll"
              value={
                tr?.inbox?.configured
                  ? `IMAP · every ${tr.inbox.poll_minutes || 15} min`
                  : `IMAP not configured · ${tr?.inbox?.poll_minutes || 15} min cadence ready`
              }
              ok={!!tr?.inbox?.configured}
            />
            <ChannelRow
              icon={<MessageCircle className="h-3 w-3" />}
              label="WhatsApp"
              value={`wa.me click-to-chat · ${tr?.whatsapp?.delivery_mode || "wa_me_deeplink"}`}
              ok
            />
            <ChannelRow
              icon={<Zap className="h-3 w-3" />}
              label="Telegram bot"
              value={
                tr?.telegram?.configured
                  ? "Configured · 1-tap approve/reject buttons"
                  : "Not configured · optional free BotFather token"
              }
              ok={!!tr?.telegram?.configured}
            />
          </div>
          <div className="flex flex-wrap gap-1.5">
            {["queue_outbound_message", "list_drafts", "send_inbound_reply"].map((t) => (
              <span key={t} className="rounded-md bg-emerald-50 px-2 py-1 font-mono text-[10px] font-semibold text-emerald-800 ring-1 ring-inset ring-emerald-200">
                agent-visible: {t}
              </span>
            ))}
            <span className="rounded-md bg-rose-50 px-2 py-1 font-mono text-[10px] font-semibold text-rose-700 ring-1 ring-inset ring-rose-200 line-through">
              approve_and_dispatch
            </span>
            <span className="rounded-md bg-rose-50 px-2 py-1 font-mono text-[10px] font-semibold text-rose-700 ring-1 ring-inset ring-rose-200 line-through">
              reject_queued_message
            </span>
          </div>
        </SectionCard>

        {/* Accounting */}
        <SectionCard
          title={
            <span className="inline-flex items-center gap-2">
              <Database className="h-4 w-4 text-sky-600" /> Accounting MCP
            </span>
          }
          subtitle={acct.name}
          bodyClassName="space-y-4 p-5"
          actions={
            <div className="flex flex-wrap gap-1.5">
              {acct.providers.map((p) => (
                <Badge key={p.id} className={cn("ring-1 ring-inset", PROVIDER_TONE[p.id] || "bg-slate-100 text-slate-600 ring-slate-200")}>
                  {p.name}
                </Badge>
              ))}
            </div>
          }
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <StatTile icon={<Wallet className="h-3.5 w-3.5" />} label="Synced invoices" value={String(acct.synced_count)} />
            <StatTile icon={<IndianRupee className="h-3.5 w-3.5" />} label="Synced value" value={formatInr(acct.synced_value)} good />
            <StatTile icon={<Layers className="h-3.5 w-3.5" />} label="Ledger entries" value={String(acct.ledger?.synced_count ?? acct.synced_count)} />
          </div>
          <div className="overflow-hidden rounded-xl border border-slate-200/80">
            <table className="w-full border-collapse text-left text-[11.5px]">
              <thead className="bg-slate-50 text-[10px] font-bold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-3 py-2">Ledger by provider</th>
                  <th className="px-3 py-2 text-right">Invoices</th>
                  <th className="px-3 py-2 text-right">Value synced</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {ledgerRows.length === 0 ? (
                  <tr>
                    <td colSpan={3} className="px-3 py-4 text-center text-[11.5px] text-slate-500">
                      No accounting syncs yet — open a case and click <span className="font-semibold">Sync</span> to push the invoice to Tally Prime or Zoho Books.
                    </td>
                  </tr>
                ) : (
                  ledgerRows.map(([pid, row]) => (
                    <tr key={pid}>
                      <td className="px-3 py-2">
                        <span className={cn("rounded-md px-1.5 py-0.5 text-[10.5px] font-bold ring-1 ring-inset", PROVIDER_TONE[pid] || "bg-slate-100 text-slate-600 ring-slate-200")}>
                          {providerLabel(pid)}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right font-semibold tabular text-slate-800">{row.count}</td>
                      <td className="px-3 py-2 text-right font-semibold tabular text-slate-900">{formatInr(row.total_value)}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <KeyValue label="Transport" value={acct.transport} />
            <KeyValue label="Idempotency" value="One sync row per (case, provider) — re-sync returns the same voucher" />
          </dl>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <ChannelRow
              icon={<Server className="h-3 w-3" />}
              label="Tally Prime XML gateway"
              value={
                acctTr?.tally_xml?.enabled
                  ? `Enabled · ${acctTr.tally_xml.url || "http://localhost:9000"}`
                  : "Disabled · mock ledger fallback (free)"
              }
              ok={!!acctTr?.tally_xml?.enabled}
            />
            <ChannelRow
              icon={<FileSpreadsheet className="h-3 w-3" />}
              label="CSV sales-register inbox"
              value={
                acctTr?.csv_inbox
                  ? `${acctTr.csv_inbox.pending_files} file(s) waiting${acctTr.csv_inbox.enabled ? " · watcher on" : " · watcher off (manual import)"}`
                  : "Manual CSV import"
              }
              ok={!!acctTr?.csv_inbox?.enabled}
            />
          </div>
        </SectionCard>
      </div>

      {/* Zero-cost automation & free channels */}
      <SectionCard
        title={
          <span className="inline-flex items-center gap-2">
            <Clock3 className="h-4 w-4 text-emerald-600" /> Automation &amp; free channels
          </span>
        }
        subtitle="APScheduler in-process (no Redis / Celery) · SQLite WAL · Telegram HITL · wa.me links · CSV inbox"
        bodyClassName="space-y-4 p-5"
        actions={
          <Badge className={auto?.running ? "bg-emerald-50 text-emerald-700 ring-emerald-200" : "bg-slate-100 text-slate-600 ring-slate-200"}>
            <span className={cn("h-1.5 w-1.5 rounded-full", auto?.running ? "bg-emerald-500" : "bg-slate-400")} />
            Scheduler {auto?.running ? "running" : auto?.enabled ? "enabled (idle)" : "off in this env"}
          </Badge>
        }
      >
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          {/* Scheduled jobs + manual triggers */}
          <div className="space-y-3">
            <div className="rounded-2xl border border-slate-200/80 bg-slate-50/70 p-3.5 text-[11.5px] leading-4.5 text-slate-600">
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-slate-800">Daily MSMED follow-up scan</span>
                <span className="font-mono text-[10.5px] text-slate-500">
                  {auto?.planned?.daily_followup_scan?.at || "09:00 Asia/Kolkata"}
                </span>
              </div>
              <p className="mt-1">
                Day 7 / 25 / 38 / 43 after acceptance → milestone draft queued as{" "}
                <span className="font-mono text-[10.5px] font-semibold text-amber-700">PENDING_APPROVAL</span> + Telegram
                card with 1-tap Approve / Reject.
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {[7, 25, 38, 43].map((day) => (
                  <span key={day} className="rounded-md bg-white px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-600 ring-1 ring-inset ring-slate-200">
                    Day {day} · {auto?.planned?.daily_followup_scan?.cadence?.[String(day)] || "—"}
                  </span>
                ))}
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleScan}
                  disabled={busy !== null}
                  className="btn btn-primary px-3 py-1.5 text-[11.5px]"
                >
                  {busy === "scan" ? <Spinner className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                  {busy === "scan" ? "Scanning…" : "Run follow-up scan now"}
                </button>
                <span className="text-[10.5px] text-slate-400">Drafts only — strict HITL.</span>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200/80 bg-slate-50/70 p-3.5 text-[11.5px] leading-4.5 text-slate-600">
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-slate-800">IMAP buyer-reply triage</span>
                <span className="font-mono text-[10.5px] text-slate-500">
                  every {auto?.planned?.imap_inbox_poll?.interval_minutes || tr?.inbox?.poll_minutes || 15} min
                </span>
              </div>
              <p className="mt-1">
                Fetches unread buyer replies via free Gmail / Outlook app password, matches invoice number or buyer AP
                e-mail, records the thread and runs the DisputeAndAcceptanceAgent.
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleImap}
                  disabled={busy !== null}
                  className="btn btn-ghost px-3 py-1.5 text-[11.5px]"
                >
                  {busy === "imap" ? <Spinner className="h-3.5 w-3.5" /> : <Inbox className="h-3.5 w-3.5" />}
                  {busy === "imap" ? "Polling…" : "Poll IMAP inbox now"}
                </button>
                <button
                  type="button"
                  onClick={handleCsv}
                  disabled={busy !== null}
                  className="btn btn-ghost px-3 py-1.5 text-[11.5px]"
                  title={acctTr?.csv_inbox?.directory ? `Folder: ${acctTr.csv_inbox.directory}` : undefined}
                >
                  {busy === "csv" ? <Spinner className="h-3.5 w-3.5" /> : <FileSpreadsheet className="h-3.5 w-3.5" />}
                  {busy === "csv" ? "Importing…" : "Import CSV inbox now"}
                </button>
                <span className="truncate font-mono text-[10px] text-slate-400" title={acctTr?.csv_inbox?.directory}>
                  {acctTr?.csv_inbox?.directory || "backend/data/accounting_inbox"}
                </span>
              </div>
            </div>
          </div>

          {/* wa.me link builder */}
          <div className="rounded-2xl border border-green-200/80 bg-green-50/50 p-3.5">
            <div className="flex items-center gap-1.5 text-[11.5px] font-bold text-green-900">
              <MessageCircle className="h-4 w-4 text-green-600" /> WhatsApp wa.me link builder (₹0, no Business API)
            </div>
            <p className="mt-1 text-[11px] leading-4.5 text-green-900/75">
              Generates a <span className="font-mono text-[10.5px]">https://wa.me/91…?text=…</span> link. The supplier
              taps it and sends the AI-drafted message from their own WhatsApp number.
            </p>
            <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-[160px_minmax(0,1fr)]">
              <input
                className="input text-[11.5px]"
                value={waPhone}
                onChange={(e) => setWaPhone(e.target.value)}
                placeholder="+91 98250 77012"
                aria-label="WhatsApp phone number"
              />
              <textarea
                className="input min-h-[64px] resize-y text-[11.5px] leading-5"
                value={waMessage}
                onChange={(e) => setWaMessage(e.target.value)}
                placeholder="Message to pre-fill"
                aria-label="WhatsApp message"
                rows={2}
              />
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleWa}
                disabled={busy !== null || !waPhone.trim()}
                className="btn bg-green-600 px-3 py-1.5 text-[11.5px] text-white shadow-sm hover:bg-green-700"
              >
                {busy === "wa" ? <Spinner className="h-3.5 w-3.5" /> : <Link2 className="h-3.5 w-3.5" />}
                {busy === "wa" ? "Generating…" : "Generate wa.me link"}
              </button>
              {waLink ? (
                <>
                  <a
                    href={waLink}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-lg bg-white px-2.5 py-1.5 text-[11.5px] font-semibold text-green-800 ring-1 ring-inset ring-green-300 transition hover:bg-green-100"
                  >
                    <MessageCircle className="h-3.5 w-3.5" /> Open in WhatsApp <ArrowUpRight className="h-3 w-3" />
                  </a>
                  <button
                    type="button"
                    onClick={() => {
                      void navigator.clipboard?.writeText(waLink);
                      pushToast?.("info", "Link copied", waLink);
                    }}
                    className="text-[11px] font-semibold text-green-800 underline-offset-2 hover:underline"
                  >
                    Copy link
                  </button>
                </>
              ) : null}
            </div>
            {waLink ? (
              <p className="mt-2 break-all rounded-lg bg-white/80 px-2.5 py-1.5 font-mono text-[10px] text-green-900 ring-1 ring-inset ring-green-200">
                {waLink}
              </p>
            ) : null}
          </div>
        </div>
      </SectionCard>

      {/* Sync log + runtime */}
      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <SectionCard
          title="Accounting sync log"
          subtitle="Mock vouchers created by the accounting MCP server"
          icon={<Server className="h-4 w-4" />}
          bodyClassName="p-0"
        >
          {acct.syncs.length === 0 ? (
            <div className="p-5">
              <EmptyBlock
                icon={<Database className="h-7 w-7" />}
                title="No invoices synced to accounting yet"
                hint="From any case workspace, choose Tally Prime or Zoho Books and click Sync. The connector returns a mock voucher number and posts to the in-memory ledger."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] border-collapse text-left text-[11.5px]">
                <thead className="bg-slate-50 text-[10px] font-bold uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-2.5">Voucher / External ID</th>
                    <th className="px-3 py-2.5">Provider</th>
                    <th className="px-3 py-2.5">Case</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Response</th>
                    <th className="px-3 py-2.5">Synced</th>
                    <th className="px-3 py-2.5" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {acct.syncs.map((s) => {
                    const resp = s.response || {};
                    return (
                      <tr key={s.id} className="align-top hover:bg-slate-50/70">
                        <td className="px-4 py-3">
                          <div className="font-mono text-[10.5px] font-bold text-slate-800">{s.external_id}</div>
                          <div className="mt-0.5 text-[10px] text-slate-400">sync #{s.id}</div>
                        </td>
                        <td className="px-3 py-3">
                          <span className={cn("rounded-md px-1.5 py-0.5 text-[10.5px] font-bold ring-1 ring-inset", PROVIDER_TONE[s.provider] || "bg-slate-100 text-slate-600 ring-slate-200")}>
                            {s.provider_label || providerLabel(s.provider)}
                          </span>
                        </td>
                        <td className="px-3 py-3">
                          {s.case_id ? (
                            <button
                              type="button"
                              onClick={() => onOpenCase(s.case_id as number)}
                              className="inline-flex items-center gap-1 rounded-md bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-white transition hover:bg-emerald-700"
                            >
                              Case #{s.case_id} <ArrowUpRight className="h-2.5 w-2.5" />
                            </button>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="px-3 py-3">
                          <Badge className="bg-emerald-50 text-emerald-700 ring-emerald-200">{s.status}</Badge>
                        </td>
                        <td className="max-w-[220px] px-3 py-3 text-[11px] leading-4.5 text-slate-600">
                          {String(resp.message || resp.invoice_number || "—")}
                        </td>
                        <td className="px-3 py-3 text-[10.5px] text-slate-500" title={formatDateTime(s.created_at)}>
                          {timeAgo(s.created_at)}
                        </td>
                        <td className="px-3 py-3 text-right">
                          {s.case_id ? (
                            <button
                              type="button"
                              onClick={() => onOpenCase(s.case_id as number)}
                              className="text-[11px] font-semibold text-emerald-700 hover:text-emerald-900"
                            >
                              Open case →
                            </button>
                          ) : null}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </SectionCard>

        <div className="space-y-5">
          <SectionCard
            title="Runtime & engine"
            subtitle="Local-first, single-tenant, ₹0 stack"
            icon={<Bot className="h-4 w-4" />}
            bodyClassName="space-y-3 p-5"
          >
            <div className="grid grid-cols-2 gap-3">
              <KeyValue label="Database" value={`${integrations.database.dialect} · ${integrations.database.cases} cases`} mono />
              <KeyValue
                label="AI provider"
                value={
                  <span className="inline-flex items-center gap-1.5">
                    <span className={cn("h-1.5 w-1.5 rounded-full", integrations.ai.live_ai_enabled ? "bg-emerald-500" : "bg-amber-500")} />
                    {badge.label}
                  </span>
                }
              />
            </div>
            <KeyValue label="AI mode" value={`AI_MODE=${integrations.ai.mode} · ${integrations.ai.provider || "offline"}`} mono />
            <KeyValue label="Framework" value={integrations.ai.framework || "Google ADK"} />
            <KeyValue
              label="Extraction route"
              value={
                integrations.ai.provider === "local"
                  ? integrations.ai.local_model_route || "litellm ollama_chat/<model>"
                  : integrations.ai.provider === "gemini_free"
                    ? "Google AI Studio free tier + exponential backoff"
                    : "Deterministic Python fallback"
              }
              mono
            />
            <KeyValue label="Fast model" value={integrations.ai.fast_model} mono />
            <KeyValue label="Reasoning model" value={integrations.ai.reasoning_model} mono />
            <KeyValue
              label="Response cache"
              value={
                integrations.ai.cache
                  ? `SQLite SHA-256 · ${integrations.ai.cache.entries ?? 0} entries · ${integrations.ai.cache.hits ?? 0} hits`
                  : "SQLite SHA-256"
              }
              mono
            />
            <button type="button" onClick={onOpenActivity} className="inline-flex items-center gap-1 text-[11.5px] font-semibold text-emerald-700 hover:text-emerald-900">
              View agent run log <ArrowUpRight className="h-3 w-3" />
            </button>
          </SectionCard>

          <SectionCard title="Statutory engine" subtitle="Deterministic constants" icon={<Sparkles className="h-4 w-4" />} bodyClassName="space-y-2.5 p-5 text-[11.5px]">
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">MSMED §15 cap (written agreement)</span>
              <span className="font-mono font-semibold text-slate-800">{integrations.statutory.msme_cap_days ?? 45} days</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">§15 default (no written agreement)</span>
              <span className="font-mono font-semibold text-slate-800">{integrations.statutory.msme_no_agreement_days ?? 15} days</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">RBI bank rate</span>
              <span className="font-mono font-semibold text-slate-800">{integrations.statutory.rbi_bank_rate_pct ?? 5.5}%</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">§16 interest (3×, compounded monthly)</span>
              <span className="font-mono font-semibold text-emerald-700">
                {Math.round((integrations.statutory.rbi_bank_rate_pct ?? 5.5) * (integrations.statutory.interest_multiple ?? 3) * 100) / 100}% p.a.
              </span>
            </div>
            <div className="rounded-xl bg-slate-50 px-3 py-2.5 text-[11px] leading-4.5 text-slate-600 ring-1 ring-inset ring-slate-200/70">
              <span className="font-semibold text-slate-800">Zero LLM math:</span> every GSTIN checksum, quantity chain, tax split, timeline
              day-count and §16 interest figure is computed in pure Python.
            </div>
          </SectionCard>
        </div>
      </div>
    </div>
  );
}

function ChannelRow({
  icon,
  label,
  value,
  ok,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  ok?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-2 rounded-xl border border-slate-200/80 bg-slate-50/70 px-3 py-2 text-[11px]">
      <span className="inline-flex shrink-0 items-center gap-1.5 font-semibold text-slate-600">
        {icon} {label}
      </span>
      <span className={cn("inline-flex items-center gap-1.5 text-right font-medium", ok ? "text-emerald-700" : "text-slate-500")}>
        <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", ok ? "bg-emerald-500" : "bg-slate-300")} />
        {value}
      </span>
    </div>
  );
}

function StatTile({
  icon,
  label,
  value,
  good,
  highlight,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  good?: boolean;
  highlight?: boolean;
}) {
  return (
    <div
      className={cn(
        "rounded-xl border px-3 py-2.5",
        highlight
          ? "border-amber-200 bg-amber-50/70"
          : good
            ? "border-emerald-200 bg-emerald-50/60"
            : "border-slate-200/80 bg-slate-50/70",
      )}
    >
      <div className="flex items-center gap-1.5 text-[9.5px] font-bold uppercase tracking-[0.08em] text-slate-500">
        {icon} {label}
      </div>
      <div className={cn("mt-1 text-[16px] font-extrabold tracking-[-0.01em] tabular", highlight ? "text-amber-900" : good ? "text-emerald-800" : "text-slate-900")}>
        {value}
      </div>
    </div>
  );
}
