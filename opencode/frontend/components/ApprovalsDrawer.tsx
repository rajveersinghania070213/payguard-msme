"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Ban,
  Bot,
  CheckCircle2,
  Clock,
  ExternalLink,
  FileText,
  Inbox,
  Mail,
  MessageCircle,
  Pencil,
  Quote,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
  UserCheck,
  X,
} from "lucide-react";
import type { Draft } from "@/lib/types";
import { api, ApiError, type ApproveRequest } from "@/lib/api";
import {
  buildWhatsAppLink,
  channelLabel,
  disputeKindLabel,
  draftStatusMeta,
  errorMessage,
  formatDateTime,
  formatDuration,
  milestoneLabel,
  modelLabel,
  timeAgo,
} from "@/lib/format";
import { Badge, DraftStatusPill, EmptyBlock, Spinner, cn } from "./ui";

type DrawerTab = "pending" | "sent" | "rejected";

const TAB_STATUS: Record<DrawerTab, string> = {
  pending: "PENDING_APPROVAL",
  sent: "SENT",
  rejected: "REJECTED",
};

const DEFAULT_APPROVER = "Supplier (Founder)";

const TAB_META: Record<DrawerTab, { label: string; hint: string; active: string }> = {
  pending: {
    label: "Pending",
    hint: "Awaiting your review & approval",
    active: "border-amber-500 text-amber-900",
  },
  sent: {
    label: "Sent",
    hint: "Approved & dispatched via comms MCP",
    active: "border-emerald-600 text-emerald-800",
  },
  rejected: {
    label: "Rejected",
    hint: "Declined — can never be dispatched",
    active: "border-rose-500 text-rose-800",
  },
};

interface ApprovalsDrawerProps {
  open: boolean;
  focusDraftId?: string | null;
  onClose: () => void;
  onChanged: () => Promise<void> | void;
  onOpenCase: (caseId: number) => void;
  pushToast: (kind: "success" | "error" | "info" | "warning", title: string, message?: string) => void;
}

export function ApprovalsDrawer({
  open,
  focusDraftId,
  onClose,
  onChanged,
  onOpenCase,
  pushToast,
}: ApprovalsDrawerProps) {
  const [tab, setTab] = useState<DrawerTab>("pending");
  const [lists, setLists] = useState<Record<DrawerTab, Draft[]>>({ pending: [], sent: [], rejected: [] });
  const [loading, setLoading] = useState(false);
  const [loadedOnce, setLoadedOnce] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  // Editor state (mirrors the selected draft)
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [approvedBy, setApprovedBy] = useState(DEFAULT_APPROVER);
  const [showReject, setShowReject] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const applyForm = useCallback((d: Draft) => {
    setSelectedId(d.draft_id);
    setSubject(d.subject || "");
    setBody(d.body || "");
    setApprovedBy(DEFAULT_APPROVER);
    setRejectReason("");
    setShowReject(false);
    setError(null);
  }, []);

  const pick = useCallback(
    (d: Draft, nextTab?: DrawerTab) => {
      if (nextTab) setTab(nextTab);
      applyForm(d);
    },
    [applyForm],
  );

  const fetchAll = useCallback(async () => {
    const [p, s, r] = await Promise.all([
      api.approvals(TAB_STATUS.pending),
      api.approvals(TAB_STATUS.sent),
      api.approvals(TAB_STATUS.rejected),
    ]);
    return {
      pending: p.approvals || [],
      sent: s.approvals || [],
      rejected: r.approvals || [],
    } satisfies Record<DrawerTab, Draft[]>;
  }, []);

  const refresh = useCallback(
    async (select?: { tab: DrawerTab; draftId?: string | null } | null) => {
      try {
        const fresh = await fetchAll();
        setLists(fresh);
        setLoadedOnce(true);
        if (select) {
          const list = fresh[select.tab];
          const target = list.find((d) => d.draft_id === select.draftId) || list[0] || null;
          if (target) {
            pick(target, select.tab);
          } else {
            setTab(select.tab);
            setSelectedId(null);
          }
          return;
        }
        // Preserve current selection when possible; otherwise fall back to first item.
        const currentId = selectedId;
        for (const key of [tab, "pending", "sent", "rejected"] as DrawerTab[]) {
          const found = currentId ? fresh[key].find((d) => d.draft_id === currentId) : null;
          if (found) {
            pick(found, key);
            return;
          }
        }
        const fallback = fresh[tab][0] || fresh.pending[0] || fresh.sent[0] || fresh.rejected[0] || null;
        if (fallback) {
          const key: DrawerTab =
            fresh[tab].some((d) => d.draft_id === fallback.draft_id)
              ? tab
              : fresh.pending.includes(fallback)
                ? "pending"
                : fresh.sent.includes(fallback)
                  ? "sent"
                  : "rejected";
          pick(fallback, key);
        } else {
          setSelectedId(null);
        }
      } catch (err) {
        setError(errorMessage(err));
      }
    },
    [fetchAll, pick, selectedId, tab],
  );

  // Load when opened (or when a specific draft is requested)
  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setLoadedOnce(false);
    (async () => {
      try {
        const fresh = await fetchAll();
        if (cancelled) return;
        setLists(fresh);
        setLoadedOnce(true);
        const focus = focusDraftId
          ? fresh.pending.find((d) => d.draft_id === focusDraftId) ||
            fresh.sent.find((d) => d.draft_id === focusDraftId) ||
            fresh.rejected.find((d) => d.draft_id === focusDraftId)
          : null;
        if (focus) {
          const key: DrawerTab = fresh.pending.includes(focus)
            ? "pending"
            : fresh.sent.includes(focus)
              ? "sent"
              : "rejected";
          setTab(key);
          applyForm(focus);
        } else if (focusDraftId) {
          // Requested draft not found — show pending tab as a safe fallback
          setTab("pending");
          if (fresh.pending[0]) applyForm(fresh.pending[0]);
          else setSelectedId(null);
        } else {
          setTab("pending");
          if (fresh.pending[0]) applyForm(fresh.pending[0]);
          else setSelectedId(null);
        }
      } catch (err) {
        if (!cancelled) setError(errorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, focusDraftId]);

  // Esc to close + body scroll lock
  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !busy) onClose();
    }
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [open, busy, onClose]);

  const list = lists[tab];
  const selected = useMemo(() => {
    for (const key of ["pending", "sent", "rejected"] as DrawerTab[]) {
      const found = lists[key].find((d) => d.draft_id === selectedId);
      if (found) return { draft: found, inTab: key };
    }
    return null;
  }, [lists, selectedId]);

  const draft = selected?.draft || null;
  const isPending = draft?.status === "PENDING_APPROVAL";
  const edited =
    !!draft && (subject.trim() !== (draft.subject || "").trim() || body !== (draft.body || "").trim());
  const bodyEmpty = !body.trim();
  const isWhatsApp = String(draft?.channel || "EMAIL").toUpperCase() === "WHATSAPP";
  // Live wa.me deep link for WhatsApp drafts — recomputed from the edited body so the supplier
  // opens WhatsApp with exactly the text they reviewed. Sent drafts use the server-generated link.
  const waUrl = useMemo(() => {
    if (!draft || !isWhatsApp) return null;
    if (draft.status === "SENT" && draft.whatsapp_url) return draft.whatsapp_url;
    return buildWhatsAppLink(draft.recipient, body) || draft.whatsapp_url || null;
  }, [draft, isWhatsApp, body]);

  function handleTabChange(next: DrawerTab) {
    setTab(next);
    setError(null);
    const first = lists[next][0];
    if (first) applyForm(first);
    else setSelectedId(null);
  }

  function handleResetEdits() {
    if (!draft) return;
    setSubject(draft.subject || "");
    setBody(draft.body || "");
    setError(null);
  }

  async function handleApprove() {
    if (!draft || busy) return;
    if (bodyEmpty) {
      setError("Message body cannot be empty.");
      return;
    }
    setBusy("approve");
    setError(null);
    const payload: ApproveRequest = { approved_by: approvedBy.trim() || DEFAULT_APPROVER };
    if (subject.trim() && subject.trim() !== (draft.subject || "").trim()) payload.subject = subject.trim();
    if (body !== (draft.body || "")) payload.body = body;
    try {
      const res = await api.approve(draft.draft_id, payload);
      pushToast(
        "success",
        "Approved & dispatched",
        res.message ||
          `Sent via ${channelLabel(res.draft.channel)} to ${res.draft.recipient} (provider: ${res.dispatch?.provider || "comms"}).`,
      );
      await onChanged();
      await refresh({ tab: "sent", draftId: draft.draft_id });
    } catch (err) {
      const msg = errorMessage(err);
      setError(msg);
      const stale = err instanceof ApiError && (err.status === 409 || err.status === 404);
      pushToast(
        "error",
        stale ? "Draft already processed" : "Approval failed",
        msg,
      );
      if (stale) {
        await onChanged();
        await refresh(null);
      }
    } finally {
      setBusy(null);
    }
  }

  async function handleReject() {
    if (!draft || busy) return;
    setBusy("reject");
    setError(null);
    try {
      const res = await api.reject(draft.draft_id, { reason: rejectReason.trim() });
      pushToast("info", "Draft rejected", res.message || `Draft ${draft.draft_id} rejected — it can never be dispatched.`);
      setShowReject(false);
      setRejectReason("");
      await onChanged();
      await refresh({ tab: "rejected", draftId: draft.draft_id });
    } catch (err) {
      const msg = errorMessage(err);
      setError(msg);
      const stale = err instanceof ApiError && (err.status === 409 || err.status === 404);
      pushToast("error", stale ? "Draft already processed" : "Reject failed", msg);
      if (stale) {
        await onChanged();
        await refresh(null);
      }
    } finally {
      setBusy(null);
    }
  }

  function handleOpenCase() {
    if (!draft) return;
    const caseId = Number(draft.case_id);
    onClose();
    if (Number.isFinite(caseId) && caseId > 0) onOpenCase(caseId);
  }

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="HITL Approval Queue">
      <div
        className="absolute inset-0 bg-slate-950/50 backdrop-blur-[2px]"
        onClick={() => {
          if (!busy) onClose();
        }}
      />

      <aside className="animate-slide-in absolute inset-y-0 right-0 flex w-full max-w-[1080px] flex-col bg-slate-50 shadow-2xl shadow-slate-950/40">
        {/* Header */}
        <header className="relative overflow-hidden bg-gradient-to-r from-slate-950 via-slate-900 to-emerald-950 px-5 py-4 text-white">
          <div className="pointer-events-none absolute -right-10 -top-16 h-44 w-44 rounded-full bg-emerald-400/15 blur-2xl" />
          <div className="relative flex items-start justify-between gap-3">
            <div className="flex min-w-0 items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-400/15 text-amber-300 ring-1 ring-inset ring-amber-300/25">
                <Inbox className="h-5 w-5" />
              </span>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-display text-[18px] font-extrabold tracking-[-0.02em]">HITL Approval Queue</h2>
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-400/15 px-2 py-0.5 text-[10px] font-bold uppercase tracking-[0.08em] text-emerald-200 ring-1 ring-inset ring-emerald-400/25">
                    <ShieldCheck className="h-3 w-3" /> Strict HITL
                  </span>
                </div>
                <p className="mt-0.5 text-[11.5px] leading-4.5 text-slate-300">
                  AI-drafted emails &amp; WhatsApp notes wait here. Edit if you like — nothing leaves until you approve.
                  Email dispatches via SMTP (or the local mock outbox); WhatsApp opens as a free{" "}
                  <span className="font-mono text-[10.5px]">wa.me</span> link.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                if (!busy) onClose();
              }}
              className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/10 hover:text-white"
              aria-label="Close approval queue"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </header>

        {/* Tabs */}
        <div className="flex items-stretch gap-1 overflow-x-auto border-b border-slate-200 bg-white px-4">
          {(Object.keys(TAB_META) as DrawerTab[]).map((key) => {
            const meta = TAB_META[key];
            const count = lists[key].length;
            const active = tab === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => handleTabChange(key)}
                className={cn(
                  "inline-flex shrink-0 items-center gap-2 border-b-2 px-3.5 py-3 text-[12.5px] font-semibold transition",
                  active
                    ? cn(meta.active, "bg-slate-50/60")
                    : "border-transparent text-slate-500 hover:text-slate-800",
                )}
                title={meta.hint}
              >
                {meta.label}
                <span
                  className={cn(
                    "rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular ring-1 ring-inset",
                    key === "pending" && count > 0
                      ? "bg-amber-100 text-amber-900 ring-amber-300"
                      : "bg-slate-100 text-slate-600 ring-slate-200",
                  )}
                >
                  {count}
                </span>
              </button>
            );
          })}
          <span className="ml-auto hidden items-center gap-1.5 self-center text-[10.5px] text-slate-400 sm:inline-flex">
            <Clock className="h-3 w-3" /> Live queue · synced with comms MCP
          </span>
        </div>

        {/* Body */}
        <div className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto md:grid-cols-[330px_minmax(0,1fr)] md:overflow-hidden">
          {/* Left: list */}
          <div className="border-b border-slate-200 bg-white/70 md:overflow-y-auto md:border-b-0 md:border-r">
            {loading && !loadedOnce ? (
              <div className="flex flex-col items-center justify-center gap-2 py-16 text-slate-400">
                <Spinner className="h-5 w-5" />
                <span className="text-[11.5px]">Loading queue…</span>
              </div>
            ) : list.length === 0 ? (
              <div className="p-4">
                <EmptyBlock
                  icon={tab === "pending" ? <CheckCircle2 className="h-7 w-7 text-emerald-500" /> : <Inbox className="h-7 w-7" />}
                  title={
                    tab === "pending"
                      ? "Queue clear — nothing waiting"
                      : tab === "sent"
                        ? "No dispatched messages yet"
                        : "No rejected drafts"
                  }
                  hint={
                    tab === "pending"
                      ? "Trigger “Analyze Buyer Reply” on a case with a buyer dispute, or “Draft Follow-up” to queue a new message for approval."
                      : tab === "sent"
                        ? "Approved drafts appear here with dispatch timestamps from the comms MCP server."
                        : "Rejected drafts stay here as an audit trail and can never be sent."
                  }
                />
              </div>
            ) : (
              <ul className="divide-y divide-slate-100">
                {list.map((d) => {
                  const active = d.draft_id === selectedId;
                  const isPendingCard = d.status === "PENDING_APPROVAL";
                  return (
                    <li key={d.draft_id}>
                      <button
                        type="button"
                        onClick={() => pick(d)}
                        className={cn(
                          "group relative block w-full px-4 py-3 text-left transition",
                          active ? "bg-emerald-50/70" : "hover:bg-slate-50",
                        )}
                      >
                        {active ? (
                          <span className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-emerald-500" />
                        ) : null}
                        <div className="flex items-center justify-between gap-2">
                          <span className="flex min-w-0 items-center gap-1.5">
                            <span className="font-mono text-[11px] font-bold text-slate-800">{d.draft_id}</span>
                            {isPendingCard ? (
                              <span className="h-1.5 w-1.5 shrink-0 animate-pulse-soft rounded-full bg-amber-500" />
                            ) : null}
                          </span>
                          <DraftStatusPill status={d.status} />
                        </div>
                        <p className="mt-1 truncate text-[12px] font-semibold text-slate-900">
                          {d.subject || "(no subject)"}
                        </p>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          {d.case_no ? (
                            <span className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-white">
                              {d.case_no}
                            </span>
                          ) : null}
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[9.5px] font-semibold text-slate-600">
                            {milestoneLabel(d.milestone)}
                          </span>
                          {d.linked_dispute_kind ? (
                            <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-800 ring-1 ring-inset ring-amber-200">
                              {disputeKindLabel(d.linked_dispute_kind)}
                            </span>
                          ) : null}
                        </div>
                        <div className="mt-1.5 flex items-center justify-between gap-2 text-[10.5px] text-slate-500">
                          <span className="inline-flex min-w-0 items-center gap-1 truncate">
                            {d.channel === "WHATSAPP" ? (
                              <MessageCircle className="h-3 w-3 shrink-0 text-green-600" />
                            ) : (
                              <Mail className="h-3 w-3 shrink-0 text-slate-400" />
                            )}
                            <span className="truncate">{d.recipient}</span>
                          </span>
                          <span className="shrink-0 text-slate-400">{timeAgo(d.created_at)}</span>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          {/* Right: detail / editor */}
          <div className="min-w-0 bg-slate-50/60 md:overflow-y-auto">
            {!draft ? (
              <div className="flex h-full items-center justify-center p-6">
                <div className="max-w-sm text-center">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-white text-slate-400 shadow-sm ring-1 ring-inset ring-slate-200">
                    <FileText className="h-5 w-5" />
                  </div>
                  <p className="mt-3 font-display text-[15px] font-bold text-slate-800">Select a draft to review</p>
                  <p className="mt-1 text-[12px] leading-5 text-slate-500">
                    Every outbound buyer message is drafted by an ADK agent as{" "}
                    <span className="font-mono text-[11px] font-semibold text-amber-700">PENDING_APPROVAL</span> and
                    dispatched only by your explicit approval.
                  </p>
                </div>
              </div>
            ) : (
              <div className="space-y-4 p-4 sm:p-5">
                {/* Case context */}
                <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded-md bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
                          {draft.case_no || `case #${draft.case_id}`}
                        </span>
                        <span className="text-[12.5px] font-bold text-slate-900">
                          {draft.invoice_number || "Invoice"}
                        </span>
                        {draft.invoice_value_in ? (
                          <span className="text-[12.5px] font-bold tabular text-emerald-700">{draft.invoice_value_in}</span>
                        ) : null}
                      </div>
                      <p className="mt-1 text-[11.5px] text-slate-500">
                        {draft.supplier_name || "Supplier"} <ArrowRight className="inline h-3 w-3 text-slate-400" />{" "}
                        <span className="font-medium text-slate-700">{draft.buyer_name || "Buyer"}</span>
                      </p>
                    </div>
                    <button type="button" onClick={handleOpenCase} className="btn btn-ghost px-2.5 py-1.5 text-[11.5px]">
                      Open case workspace <ArrowRight className="h-3 w-3" />
                    </button>
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-1.5">
                    <DraftStatusPill status={draft.status} />
                    <Badge className="bg-slate-100 text-slate-600 ring-slate-200">
                      {draft.channel === "WHATSAPP" ? (
                        <MessageCircle className="h-3 w-3 text-green-600" />
                      ) : (
                        <Mail className="h-3 w-3 text-slate-500" />
                      )}
                      {channelLabel(draft.channel)} → {draft.recipient}
                    </Badge>
                    <Badge className="bg-slate-100 text-slate-600 ring-slate-200">{milestoneLabel(draft.milestone)}</Badge>
                    {draft.linked_dispute_kind ? (
                      <Badge className="bg-amber-50 text-amber-800 ring-amber-200">
                        <TriangleAlert className="h-3 w-3" /> {disputeKindLabel(draft.linked_dispute_kind)}
                      </Badge>
                    ) : null}
                    {draft.edited_by_human ? (
                      <Badge className="bg-sky-50 text-sky-700 ring-sky-200">
                        <Pencil className="h-3 w-3" /> Human-edited
                      </Badge>
                    ) : null}
                    <span className="text-[10.5px] text-slate-400">
                      drafted {formatDateTime(draft.created_at)}
                    </span>
                  </div>
                </div>

                {/* Rationale + evidence */}
                {draft.ai_rationale || (draft.evidence_refs && draft.evidence_refs.length > 0) ? (
                  <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                    {draft.ai_rationale ? (
                      <div className="rounded-2xl border border-sky-200/70 bg-sky-50/60 p-3.5">
                        <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-[0.08em] text-sky-800">
                          <Sparkles className="h-3.5 w-3.5" /> Why the agent drafted this
                        </div>
                        <p className="mt-1.5 text-[11.5px] leading-5 text-sky-950/90">{draft.ai_rationale}</p>
                      </div>
                    ) : null}
                    {draft.evidence_refs && draft.evidence_refs.length > 0 ? (
                      <div className="rounded-2xl border border-slate-200 bg-white p-3.5">
                        <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-[0.08em] text-slate-500">
                          <Quote className="h-3.5 w-3.5" /> Evidence cited ({draft.evidence_refs.length})
                        </div>
                        <ul className="mt-2 max-h-32 space-y-1.5 overflow-y-auto pr-1">
                          {draft.evidence_refs.map((ref, i) => (
                            <li
                              key={i}
                              className="rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] leading-4.5 text-slate-700 ring-1 ring-inset ring-slate-200/70"
                            >
                              {ref}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {/* Message */}
                <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <h3 className="inline-flex items-center gap-1.5 font-display text-[14px] font-bold text-slate-900">
                      <FileText className="h-4 w-4 text-slate-400" />
                      {isPending ? "Review & edit before dispatch" : "Dispatched message"}
                    </h3>
                    {isPending ? (
                      <div className="flex items-center gap-1.5">
                        {edited ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-semibold text-sky-800 ring-1 ring-inset ring-sky-200">
                            <Pencil className="h-2.5 w-2.5" /> Edited — saved as human edit
                          </span>
                        ) : (
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-500">
                            Original AI draft
                          </span>
                        )}
                        {edited ? (
                          <button
                            type="button"
                            onClick={handleResetEdits}
                            disabled={!!busy}
                            className="inline-flex items-center gap-1 rounded-lg px-1.5 py-0.5 text-[10.5px] font-semibold text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                          >
                            <RotateCcw className="h-3 w-3" /> Reset
                          </button>
                        ) : null}
                      </div>
                    ) : null}
                  </div>

                  {isPending ? (
                    <div className="space-y-3">
                      <div>
                        <label htmlFor="approval-subject" className="label">
                          Subject
                        </label>
                        <input
                          id="approval-subject"
                          className="input font-medium"
                          value={subject}
                          onChange={(e) => setSubject(e.target.value)}
                          placeholder="Email / WhatsApp subject line"
                          disabled={!!busy}
                        />
                      </div>
                      <div>
                        <label htmlFor="approval-body" className="label">
                          Message body
                        </label>
                        <textarea
                          id="approval-body"
                          className="input min-h-[220px] resize-y font-sans text-[12.5px] leading-6"
                          value={body}
                          onChange={(e) => setBody(e.target.value)}
                          disabled={!!busy}
                          rows={11}
                        />
                        <div className="mt-1 flex items-center justify-between text-[10.5px] text-slate-400">
                          <span>
                            {body.length} characters · sends via {channelLabel(draft.channel)} to{" "}
                            <span className="font-medium text-slate-600">{draft.recipient}</span>
                          </span>
                          {bodyEmpty ? <span className="font-semibold text-rose-600">Body is empty</span> : null}
                        </div>
                      </div>
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[minmax(0,260px)_minmax(0,1fr)] sm:items-end">
                        <div>
                          <label htmlFor="approval-approved-by" className="label">
                            Approved by
                          </label>
                          <input
                            id="approval-approved-by"
                            className="input"
                            value={approvedBy}
                            onChange={(e) => setApprovedBy(e.target.value)}
                            placeholder={DEFAULT_APPROVER}
                            disabled={!!busy}
                          />
                        </div>
                        <div className="flex items-start gap-2 rounded-xl bg-slate-50 px-3 py-2 text-[10.5px] leading-4 text-slate-500 ring-1 ring-inset ring-slate-200/70">
                          <Bot className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                          <span>
                            Auto-drafted by {modelLabel(draft.model_used)}. On approval this calls{" "}
                            <span className="font-mono text-[10px] font-semibold text-slate-700">approve_and_dispatch</span>{" "}
                            on the comms MCP server and writes an outbound thread message.{" "}
                            {isWhatsApp ? (
                              <>
                                WhatsApp delivery is a free{" "}
                                <span className="font-mono text-[10px] font-semibold text-slate-700">wa.me</span>{" "}
                                click-to-chat link generated from the final body.
                              </>
                            ) : (
                              <>
                                Email is sent through SMTP when configured (app password), otherwise it is recorded in the
                                local mock outbox.
                              </>
                            )}
                          </span>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      <div className="rounded-xl bg-slate-50 px-3.5 py-2.5 ring-1 ring-inset ring-slate-200/80">
                        <div className="text-[10px] font-bold uppercase tracking-[0.08em] text-slate-400">Subject</div>
                        <div className="mt-0.5 text-[12.5px] font-semibold text-slate-900">
                          {draft.subject || "(no subject)"}
                        </div>
                      </div>
                      <div className="whitespace-pre-wrap rounded-xl bg-slate-50 px-3.5 py-3 text-[12.5px] leading-6 text-slate-700 ring-1 ring-inset ring-slate-200/80">
                        {draft.body}
                      </div>
                      <div className="flex flex-wrap gap-2 text-[11px]">
                        {draft.status === "SENT" ? (
                          <>
                            <span className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 px-2.5 py-1.5 font-semibold text-emerald-800 ring-1 ring-inset ring-emerald-200">
                              <CheckCircle2 className="h-3.5 w-3.5" /> Dispatched via {channelLabel(draft.channel)}
                            </span>
                            {draft.dispatch && typeof draft.dispatch.provider === "string" ? (
                              <span className="inline-flex items-center gap-1.5 rounded-lg bg-white px-2.5 py-1.5 font-mono text-[10.5px] text-slate-600 ring-1 ring-inset ring-slate-200">
                                {draft.dispatch.provider}
                                {typeof draft.dispatch.transport === "string" && draft.dispatch.transport !== draft.dispatch.provider
                                  ? ` · ${draft.dispatch.transport}`
                                  : ""}
                              </span>
                            ) : null}
                            <span className="inline-flex items-center gap-1.5 rounded-lg bg-white px-2.5 py-1.5 text-slate-600 ring-1 ring-inset ring-slate-200">
                              <Clock className="h-3.5 w-3.5 text-slate-400" /> Sent {formatDateTime(draft.sent_at || draft.approved_at)}
                            </span>
                            {draft.approved_by ? (
                              <span className="inline-flex items-center gap-1.5 rounded-lg bg-white px-2.5 py-1.5 text-slate-600 ring-1 ring-inset ring-slate-200">
                                <UserCheck className="h-3.5 w-3.5 text-slate-400" /> {draft.approved_by}
                              </span>
                            ) : null}
                          </>
                        ) : (
                          <>
                            <span className="inline-flex items-center gap-1.5 rounded-lg bg-rose-50 px-2.5 py-1.5 font-semibold text-rose-800 ring-1 ring-inset ring-rose-200">
                              <Ban className="h-3.5 w-3.5" /> Rejected — never dispatched
                            </span>
                            {draft.rejection_reason ? (
                              <span className="inline-flex items-center gap-1.5 rounded-lg bg-white px-2.5 py-1.5 text-slate-600 ring-1 ring-inset ring-slate-200">
                                Reason: {draft.rejection_reason}
                              </span>
                            ) : null}
                          </>
                        )}
                        {isWhatsApp && waUrl ? (
                          <a
                            href={waUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1.5 rounded-lg bg-green-600 px-2.5 py-1.5 font-semibold text-white shadow-sm transition hover:bg-green-700"
                          >
                            <MessageCircle className="h-3.5 w-3.5" /> Open in WhatsApp
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        ) : null}
                      </div>
                    </div>
                  )}

                  {error ? (
                    <div className="mt-3 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2.5 text-[11.5px] leading-4.5 text-rose-800">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                      <span>{error}</span>
                    </div>
                  ) : null}

                  {isPending ? (
                    <div className="mt-4 border-t border-slate-100 pt-4">
                      {!showReject ? (
                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            onClick={handleApprove}
                            disabled={!!busy || bodyEmpty}
                            className="btn btn-primary px-4 py-2.5 text-[13px]"
                            title={
                              isWhatsApp
                                ? "Approve and generate the free wa.me WhatsApp link for this message"
                                : "Approve and send this email via SMTP (or the local mock outbox when SMTP is not configured)"
                            }
                          >
                            {busy === "approve" ? (
                              <Spinner className="h-4 w-4" />
                            ) : isWhatsApp ? (
                              <MessageCircle className="h-4 w-4" />
                            ) : (
                              <Send className="h-4 w-4" />
                            )}
                            {busy === "approve"
                              ? "Dispatching…"
                              : isWhatsApp
                                ? "Approve & Generate WhatsApp link"
                                : "Approve & Email via SMTP"}
                          </button>
                          {isWhatsApp && waUrl ? (
                            <a
                              href={waUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className={cn(
                                "btn bg-green-600 px-3.5 py-2.5 text-[13px] text-white shadow-sm hover:bg-green-700",
                                busy ? "pointer-events-none opacity-60" : "",
                              )}
                              title="Open WhatsApp with this message pre-filled (free wa.me click-to-chat) — you tap Send from your own number"
                            >
                              <MessageCircle className="h-4 w-4" /> Open in WhatsApp
                              <ExternalLink className="h-3.5 w-3.5" />
                            </a>
                          ) : null}
                          <button
                            type="button"
                            onClick={() => {
                              setShowReject(true);
                              setError(null);
                            }}
                            disabled={!!busy}
                            className="btn btn-danger"
                          >
                            <Ban className="h-3.5 w-3.5" /> Reject
                          </button>
                          <span className="ml-auto inline-flex items-center gap-1.5 text-[10.5px] text-slate-400">
                            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" /> Outbound dispatch requires this
                            click
                          </span>
                        </div>
                      ) : (
                        <div className="rounded-xl border border-rose-200 bg-rose-50/60 p-3.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="inline-flex items-center gap-1.5 text-[12px] font-bold text-rose-900">
                              <Ban className="h-3.5 w-3.5" /> Reject draft {draft.draft_id}?
                            </span>
                            <button
                              type="button"
                              onClick={() => {
                                setShowReject(false);
                                setRejectReason("");
                                setError(null);
                              }}
                              disabled={!!busy}
                              className="text-[11px] font-semibold text-slate-500 hover:text-slate-800"
                            >
                              Cancel
                            </button>
                          </div>
                          <p className="mt-1 text-[11px] leading-4.5 text-rose-800/80">
                            Rejected drafts are marked REJECTED and can never be dispatched. Optionally record why.
                          </p>
                          <input
                            className="input mt-2.5"
                            value={rejectReason}
                            onChange={(e) => setRejectReason(e.target.value)}
                            placeholder="Reason (optional) — e.g. tone too firm, buyer already confirmed"
                            disabled={!!busy}
                          />
                          <div className="mt-2.5 flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={handleReject}
                              disabled={!!busy}
                              className="btn bg-rose-600 text-white shadow-sm hover:bg-rose-700"
                            >
                              {busy === "reject" ? <Spinner className="h-3.5 w-3.5" /> : <Ban className="h-3.5 w-3.5" />}
                              {busy === "reject" ? "Rejecting…" : "Confirm reject"}
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="mt-4 border-t border-slate-100 pt-4">
                      <button type="button" onClick={handleOpenCase} className="btn btn-ghost">
                        Open case workspace <ArrowRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </div>

                {/* Footer guardrail */}
                <div className="flex items-start gap-2 rounded-2xl border border-emerald-200/70 bg-emerald-50/50 px-3.5 py-3 text-[11px] leading-4.5 text-emerald-900/80">
                  <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                  <span>
                    <span className="font-semibold text-emerald-900">Guardrail 2 — Strict HITL.</span> ADK agents can
                    only queue drafts via{" "}
                    <span className="font-mono text-[10.5px]">queue_outbound_message</span>; the dispatch tool{" "}
                    <span className="font-mono text-[10.5px]">approve_and_dispatch</span> is excluded from every agent
                    toolset and is reachable only through your approval here.
                  </span>
                </div>
              </div>
            )}
          </div>
        </div>
      </aside>
    </div>
  );
}
