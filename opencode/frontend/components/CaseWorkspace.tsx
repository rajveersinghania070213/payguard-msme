"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BellRing,
  CheckCircle2,
  ChevronDown,
  Database,
  FileDown,
  FileJson,
  Info,
  Link2,
  MessageSquareText,
  RotateCcw,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import type {
  AnalyzeReplyResponse,
  CaseDetail,
  FollowupResponse,
  IngestResponse,
} from "@/lib/types";
import { api, openEvidencePack, type AnalyzeReplyRequest, type DraftFollowupRequest } from "@/lib/api";
import {
  channelLabel,
  disputeKindLabel,
  errorMessage,
  formatDuration,
  milestoneDescription,
  milestoneLabel,
  modeLabel,
  modelLabel,
  timeAgo,
} from "@/lib/format";
import {
  Badge,
  RiskPill,
  Spinner,
  StatusPill,
  VerdictPill,
  cn,
} from "./ui";
import { DocumentReview } from "./case/DocumentReview";
import { MatchFirewall } from "./case/MatchFirewall";
import { CaseTabs } from "./case/CasePanels";

type ComposerKind = "reply" | "followup" | null;

export function CaseWorkspace({
  detail,
  onCaseUpdated,
  onOpenApprovals,
  onBack,
  pushToast,
}: {
  detail: CaseDetail;
  onCaseUpdated: (d: CaseDetail) => void;
  onOpenApprovals: (draftId?: string) => void;
  onBack: () => void;
  pushToast: (kind: "success" | "error" | "info" | "warning", title: string, message?: string) => void;
}) {
  const [composer, setComposer] = useState<ComposerKind>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [ingestResult, setIngestResult] = useState<IngestResponse | null>(null);
  const [replyResult, setReplyResult] = useState<AnalyzeReplyResponse | null>(null);
  const [syncProvider, setSyncProvider] = useState("tally_prime");

  // Reply composer form
  const [replyChannel, setReplyChannel] = useState("EMAIL");
  const [replyMessage, setReplyMessage] = useState("");
  const [replySubject, setReplySubject] = useState("");
  const [draftClarification, setDraftClarification] = useState(true);
  const [replyError, setReplyError] = useState<string | null>(null);

  // Follow-up composer form
  const [followMilestone, setFollowMilestone] = useState("");
  const [followChannel, setFollowChannel] = useState("EMAIL");
  const [followNote, setFollowNote] = useState("");
  const [followError, setFollowError] = useState<string | null>(null);

  // Reset transient UI on case switch
  useEffect(() => {
    setComposer(null);
    setIngestResult(null);
    setReplyResult(null);
    setReplyError(null);
    setFollowError(null);
    setReplyMessage("");
    setReplySubject("");
    setFollowNote("");
    setFollowMilestone("");
    setFollowChannel("EMAIL");
    setReplyChannel("EMAIL");
  }, [detail.id]);

  const anyBusy = busy !== null;
  const recommended = detail.timeline?.recommended_milestone || null;

  async function openEvidence(format: "json" | "pdf") {
    if (busy) return;
    setBusy("evidence");
    try {
      await openEvidencePack(detail.id, format, "open");
      pushToast(
        "success",
        format === "pdf" ? "Evidence Pack PDF opened" : "Evidence Pack JSON opened",
        `${detail.invoice_number || `Case #${detail.id}`} · documents, 3-way match, §43B(h)/§16 workings`,
      );
    } catch (err) {
      pushToast("error", "Could not open evidence pack", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleIngest() {
    setBusy("ingest");
    try {
      const res = await api.ingest(detail.id);
      setIngestResult(res);
      onCaseUpdated(res.case);
      pushToast(
        res.verdict === "PASS" ? "success" : "warning",
        `Ingestion complete — verdict ${res.verdict}`,
        `${modeLabel(res.mode)} · ${formatDuration(res.latency_ms)}${
          res.blocker_codes.length ? ` · blockers: ${res.blocker_codes.join(", ")}` : " · no blockers"
        }`,
      );
    } catch (err) {
      pushToast("error", "Ingestion failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleReplySubmit() {
    setBusy("reply");
    setReplyError(null);
    try {
      const payload: AnalyzeReplyRequest = {
        channel: replyChannel,
        draft_clarification: draftClarification,
      };
      if (replyMessage.trim()) payload.message = replyMessage.trim();
      if (replySubject.trim()) payload.subject = replySubject.trim();
      const res = await api.analyzeReply(detail.id, payload);
      setReplyResult(res);
      onCaseUpdated(res.case);
      setReplyMessage("");
      setReplySubject("");
      if (res.analysis.dispute_detected) {
        pushToast(
          "warning",
          `Dispute detected — ${disputeKindLabel(res.analysis.dispute_kind)}`,
          res.draft
            ? `Clarification draft ${res.draft.draft_id} queued as PENDING_APPROVAL — nothing sent.`
            : "No draft was queued.",
        );
      } else {
        pushToast(
          "success",
          "Buyer reply analysed — no dispute detected",
          res.analysis.facts.sap_booking_id
            ? `SAP booking ${res.analysis.facts.sap_booking_id} recorded.`
            : res.analysis.summary || "Acceptance facts updated.",
        );
      }
    } catch (err) {
      setReplyError(errorMessage(err));
      pushToast("error", "Reply analysis failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleFollowupSubmit() {
    setBusy("followup");
    setFollowError(null);
    try {
      const payload: DraftFollowupRequest = { channel: followChannel };
      if (followMilestone) payload.milestone = followMilestone;
      if (followNote.trim()) payload.note = followNote.trim();
      const res = await api.draftFollowup(detail.id, payload);
      onCaseUpdated(res.case);
      const draftId = res.draft?.draft_id;
      pushToast(
        "success",
        res.reused_existing
          ? `Existing draft ${draftId} is already pending approval`
          : `Draft ${draftId} queued as PENDING_APPROVAL`,
        `${milestoneLabel(res.draft?.milestone)} · ${channelLabel(res.draft?.channel)} → ${res.draft?.recipient}. Nothing is sent until you approve it.`,
      );
      setFollowNote("");
      setComposer(null);
      if (draftId) onOpenApprovals(draftId);
    } catch (err) {
      setFollowError(errorMessage(err));
      pushToast("error", "Follow-up drafting failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleUpload(files: File[], docType: string | undefined, ingest: boolean): Promise<boolean> {
    setBusy("upload");
    try {
      const res = await api.uploadDocuments(detail.id, files, { docType, ingest });
      onCaseUpdated(res.case);
      if (res.ingested && res.ingest) {
        setIngestResult(res.ingest);
        pushToast(
          res.ingest.verdict === "PASS" ? "success" : "warning",
          `Uploaded ${res.uploaded.length} document${res.uploaded.length === 1 ? "" : "s"} — verdict ${res.ingest.verdict}`,
          res.ingest.blocker_codes.length
            ? `Blockers: ${res.ingest.blocker_codes.join(", ")}`
            : "Firewall passed with no blockers.",
        );
      } else {
        pushToast("success", `Uploaded ${res.uploaded.length} document${res.uploaded.length === 1 ? "" : "s"}`, "Stored on the case without re-running ingestion.");
      }
      return true;
    } catch (err) {
      pushToast("error", "Upload failed", errorMessage(err));
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function handleSync() {
    setBusy("sync");
    try {
      const res = await api.syncAccounting(detail.id, syncProvider);
      onCaseUpdated(res.case);
      pushToast(
        "success",
        `${res.result.provider}: ${res.result.status}`,
        `Voucher ${res.result.voucher_no}${res.new_rows === 0 ? " · already synced (idempotent)" : " · sync recorded"}`,
      );
    } catch (err) {
      pushToast("error", "Accounting sync failed", errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  const ids = detail.identifiers;
  const dueMeta = detail.timeline;

  return (
    <div className="space-y-5">
      {/* ── Case header ─────────────────────────────────────── */}
      <section className="card overflow-hidden rounded-2xl">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/70 px-5 py-2.5">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1.5 text-[11.5px] font-semibold text-slate-500 transition hover:text-slate-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Prevention Pipeline
          </button>
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[11px] font-bold tracking-wide text-slate-600">{detail.case_no}</span>
            <StatusPill status={detail.status} />
            <VerdictPill verdict={detail.match_verdict} />
            {dueMeta ? <RiskPill risk={dueMeta.section_43bh_risk} /> : null}
            {detail.pending_approvals.length > 0 ? (
              <button
                type="button"
                onClick={() => onOpenApprovals(detail.pending_approvals[0]?.draft_id)}
                className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-bold text-amber-900 ring-1 ring-inset ring-amber-300 transition hover:bg-amber-200"
              >
                <BellRing className="h-3 w-3" /> {detail.pending_approvals.length} draft
                {detail.pending_approvals.length === 1 ? "" : "s"} awaiting approval
              </button>
            ) : null}
          </div>
        </div>

        <div className="p-5">
          <div className="flex flex-col gap-5 xl:flex-row xl:items-start xl:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <h2 className="font-display text-[22px] font-extrabold tracking-[-0.025em] text-slate-900">
                  {detail.invoice_number || "Awaiting invoice parse"}
                </h2>
                <span className="font-display text-[22px] font-extrabold tracking-[-0.02em] text-emerald-700 tabular">
                  {detail.total_value_in}
                </span>
              </div>
              <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[12.5px] text-slate-600">
                <span className="font-semibold text-slate-800">{detail.supplier_name}</span>
                <ArrowRight className="h-3.5 w-3.5 text-slate-400" />
                <span className="font-semibold text-slate-800">{detail.buyer_name}</span>
                <span className="text-slate-400">·</span>
                <span className="text-slate-500">{detail.buyer?.state_name || detail.supplier?.state_name || ""}</span>
              </p>
              <div className="mt-3 flex flex-wrap gap-1.5 text-[10.5px]">
                <MetaChip label="PO" value={ids.po_number || "—"} />
                <MetaChip label="Invoice date" value={detail.invoice_date_in || "—"} />
                <MetaChip label="Acceptance" value={ids.acceptance_date_in || "—"} />
                <MetaChip label="GRN" value={ids.grn_number ? `${ids.grn_number}${ids.grn_date_in ? ` · ${ids.grn_date_in}` : ""}` : detail.grn_missing ? "Missing" : "—"} warn={detail.grn_missing} />
                <MetaChip label="E-Way bill" value={ids.eway_bill_number || "—"} />
                {ids.sap_booking_id ? <MetaChip label="SAP booking" value={ids.sap_booking_id} /> : null}
                <MetaChip
                  label="§15 due"
                  value={
                    dueMeta
                      ? `${dueMeta.due_date_in}${
                          dueMeta.is_overdue
                            ? ` · overdue ${dueMeta.days_overdue}d`
                            : dueMeta.days_remaining === 0
                              ? " · due today"
                              : ` · ${dueMeta.days_remaining}d left`
                        }`
                      : "—"
                  }
                  danger={!!dueMeta?.is_overdue || detail.status === "OVERDUE"}
                />
              </div>
            </div>

            {/* Actions */}
            <div className="flex flex-wrap items-center gap-2 xl:justify-end">
              <button type="button" onClick={handleIngest} disabled={anyBusy} className="btn btn-ghost" title="Re-run DocIngestionPipeline + deterministic 3-way match firewall">
                {busy === "ingest" ? <Spinner className="h-3.5 w-3.5" /> : <RotateCcw className="h-3.5 w-3.5" />}
                {busy === "ingest" ? "Running firewall…" : "Re-run Ingest"}
              </button>
              <button
                type="button"
                onClick={() => setComposer(composer === "reply" ? null : "reply")}
                className={cn("btn", composer === "reply" ? "btn-dark ring-2 ring-slate-900/20" : "btn-dark")}
              >
                <MessageSquareText className="h-3.5 w-3.5" /> Analyze Buyer Reply
              </button>
              <button
                type="button"
                onClick={() => setComposer(composer === "followup" ? null : "followup")}
                className={cn("btn btn-primary", composer === "followup" && "ring-2 ring-emerald-600/30")}
              >
                <Send className="h-3.5 w-3.5" /> Draft Follow-up
              </button>
              <div className="inline-flex overflow-hidden rounded-xl border border-slate-200 bg-white">
                <button
                  type="button"
                  onClick={() => void openEvidence("json")}
                  disabled={busy === "evidence"}
                  className="inline-flex items-center gap-1.5 px-2.5 py-2 text-[12px] font-semibold text-slate-600 transition hover:bg-slate-50 hover:text-slate-900 disabled:opacity-50"
                  title="Open the pre-litigation evidence pack (JSON) for TReDS / MSME ODR"
                >
                  <FileJson className="h-3.5 w-3.5" /> JSON
                </button>
                <span className="w-px bg-slate-200" />
                <button
                  type="button"
                  onClick={() => void openEvidence("pdf")}
                  disabled={busy === "evidence"}
                  className="inline-flex items-center gap-1.5 px-2.5 py-2 text-[12px] font-semibold text-slate-600 transition hover:bg-slate-50 hover:text-slate-900 disabled:opacity-50"
                  title="Download the evidence dossier PDF (TReDS / MSME ODR / §16 notice)"
                >
                  <FileDown className="h-3.5 w-3.5" /> Evidence PDF
                </button>
              </div>
              <div className="inline-flex items-center overflow-hidden rounded-xl border border-slate-200 bg-white">
                <span className="pl-2.5 text-slate-400">
                  <Link2 className="h-3.5 w-3.5" />
                </span>
                <select
                  value={syncProvider}
                  onChange={(e) => setSyncProvider(e.target.value)}
                  className="border-0 bg-transparent px-1.5 py-2 text-[12px] font-semibold text-slate-700 focus:outline-none"
                  title="Accounting connector"
                >
                  <option value="tally_prime">Tally Prime</option>
                  <option value="zoho_books">Zoho Books</option>
                </select>
                <button
                  type="button"
                  onClick={handleSync}
                  disabled={anyBusy}
                  className="inline-flex items-center gap-1.5 border-l border-slate-200 px-2.5 py-2 text-[12px] font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
                  title="Push this invoice to the mock accounting MCP connector"
                >
                  {busy === "sync" ? <Spinner className="h-3.5 w-3.5" /> : <Database className="h-3.5 w-3.5" />}
                  Sync
                </button>
              </div>
            </div>
          </div>

          {/* Ingest result banner */}
          {ingestResult ? (
            <div
              className={cn(
                "animate-fade-in mt-4 rounded-2xl border p-3.5",
                ingestResult.verdict === "PASS"
                  ? "border-emerald-200 bg-emerald-50/70"
                  : "border-rose-200 bg-rose-50/70",
              )}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2.5">
                  {ingestResult.verdict === "PASS" ? (
                    <CheckCircle2 className="mt-0.5 h-4.5 w-4.5 shrink-0 text-emerald-600" />
                  ) : (
                    <AlertTriangle className="mt-0.5 h-4.5 w-4.5 shrink-0 text-rose-600" />
                  )}
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className={cn("text-[12.5px] font-bold", ingestResult.verdict === "PASS" ? "text-emerald-900" : "text-rose-900")}>
                        DocIngestionPipeline — verdict {ingestResult.verdict}
                      </span>
                      <Badge
                        className={cn(
                          "ring-1 ring-inset",
                          ingestResult.mode === "live"
                            ? "bg-emerald-100 text-emerald-800 ring-emerald-200"
                            : "bg-white text-slate-600 ring-slate-200",
                        )}
                      >
                        {modeLabel(ingestResult.mode)}
                      </Badge>
                      <span className="text-[10.5px] text-slate-500">
                        {modelLabel(ingestResult.model)} · {formatDuration(ingestResult.latency_ms)}
                        {ingestResult.counts ? ` · ${ingestResult.counts.passed}/${ingestResult.counts.total} checks passed` : ""}
                      </span>
                    </div>
                    <p className={cn("mt-1 text-[11.5px] leading-4.5", ingestResult.verdict === "PASS" ? "text-emerald-900/90" : "text-rose-900/90")}>
                      {ingestResult.summary}
                    </p>
                    {ingestResult.parse_methods?.length ? (
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {ingestResult.parse_methods.map((p, i) => (
                          <span key={i} className="rounded-md bg-white/80 px-1.5 py-0.5 text-[10px] font-medium text-slate-600 ring-1 ring-inset ring-slate-200" title={p.error || undefined}>
                            {p.file_name}: {p.method || "—"}
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {ingestResult.blocker_codes.length > 0 ? (
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {ingestResult.blocker_codes.map((code) => (
                          <span key={code} className="rounded bg-rose-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-rose-800">
                            {code}
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {ingestResult.error ? (
                      <p className="mt-1.5 text-[10.5px] text-amber-800">
                        Live agent fallback: {ingestResult.error} — deterministic parser guaranteed the verdict.
                      </p>
                    ) : null}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setIngestResult(null)}
                  className="rounded-md p-1 text-slate-400 hover:bg-white hover:text-slate-700"
                  aria-label="Dismiss ingestion result"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ) : null}

          {/* ── Composers ─────────────────────────────────────── */}
          {composer === "reply" ? (
            <div className="animate-fade-in mt-4 rounded-2xl border border-slate-800/10 bg-gradient-to-br from-slate-900 to-slate-800 p-4 text-white shadow-lg shadow-slate-900/10">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="inline-flex items-center gap-1.5 font-display text-[14px] font-bold">
                    <MessageSquareText className="h-4 w-4 text-emerald-300" /> Analyze buyer reply
                  </h3>
                  <p className="mt-0.5 text-[11.5px] leading-4.5 text-slate-300">
                    DisputeAndAcceptanceAgent reads the buyer thread — AP email &amp; plant WhatsApp — extracts GRN / SAP
                    booking / payment ETA facts, flags silent disputes and can queue an evidence-backed clarification draft
                    (always <span className="font-semibold text-amber-300">PENDING_APPROVAL</span>).
                  </p>
                </div>
                <button type="button" onClick={() => setComposer(null)} className="rounded-lg p-1 text-slate-400 hover:bg-white/10 hover:text-white" aria-label="Close composer">
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="mt-3 grid gap-2.5 lg:grid-cols-[minmax(0,1fr)_180px]">
                <div>
                  <label className="mb-1 block text-[10px] font-bold uppercase tracking-[0.08em] text-slate-400">
                    New inbound message (optional)
                  </label>
                  <textarea
                    rows={4}
                    value={replyMessage}
                    onChange={(e) => setReplyMessage(e.target.value)}
                    placeholder="Paste a fresh buyer email / WhatsApp message here. Leave blank to re-triage the existing buyer messages on this case."
                    className="w-full rounded-xl border border-white/10 bg-white/[0.06] px-3 py-2.5 text-[12.5px] leading-5 text-white placeholder:text-slate-400 focus:border-emerald-400/60 focus:outline-none focus:ring-2 focus:ring-emerald-400/20"
                  />
                </div>
                <div className="space-y-2.5">
                  <div>
                    <label className="mb-1 block text-[10px] font-bold uppercase tracking-[0.08em] text-slate-400">Channel</label>
                    <select
                      value={replyChannel}
                      onChange={(e) => setReplyChannel(e.target.value)}
                      className="w-full rounded-xl border border-white/10 bg-slate-800 px-2.5 py-2 text-[12.5px] font-medium text-white focus:border-emerald-400/60 focus:outline-none"
                    >
                      <option value="EMAIL">Email (AP shared services)</option>
                      <option value="WHATSAPP">WhatsApp (plant stores)</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-[10px] font-bold uppercase tracking-[0.08em] text-slate-400">Subject (optional)</label>
                    <input
                      value={replySubject}
                      onChange={(e) => setReplySubject(e.target.value)}
                      placeholder="RE: Invoice …"
                      className="w-full rounded-xl border border-white/10 bg-white/[0.06] px-2.5 py-2 text-[12px] text-white placeholder:text-slate-500 focus:border-emerald-400/60 focus:outline-none"
                    />
                  </div>
                  <label className="flex items-start gap-2 text-[11px] leading-4 text-slate-300">
                    <input
                      type="checkbox"
                      checked={draftClarification}
                      onChange={(e) => setDraftClarification(e.target.checked)}
                      className="mt-0.5 h-3.5 w-3.5 rounded border-white/20 accent-emerald-500"
                    />
                    Queue clarification draft on dispute
                  </label>
                </div>
              </div>
              {replyError ? (
                <p className="mt-2 rounded-lg bg-rose-500/20 px-3 py-2 text-[11.5px] text-rose-200">{replyError}</p>
              ) : null}
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button type="button" onClick={handleReplySubmit} disabled={anyBusy} className="btn btn-primary">
                  {busy === "reply" ? <Spinner className="h-3.5 w-3.5" /> : <Sparkles className="h-3.5 w-3.5" />}
                  {busy === "reply" ? "Triage running…" : replyMessage.trim() ? "Analyze new message" : "Triage existing thread"}
                </button>
                <span className="text-[10.5px] text-slate-400">
                  Never sends anything — only queues drafts for your approval.
                </span>
              </div>

              {replyResult ? <ReplyResultCard result={replyResult} onOpenApprovals={onOpenApprovals} /> : null}
            </div>
          ) : null}

          {composer === "followup" ? (
            <div className="animate-fade-in mt-4 rounded-2xl border border-emerald-200 bg-gradient-to-br from-emerald-50/90 to-teal-50/60 p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="inline-flex items-center gap-1.5 font-display text-[14px] font-bold text-emerald-950">
                    <Send className="h-4 w-4 text-emerald-600" /> Draft follow-up for approval
                  </h3>
                  <p className="mt-0.5 text-[11.5px] leading-4.5 text-emerald-900/80">
                    FollowUpAgent composes a milestone-aware message grounded in the case timeline and evidence. It is saved as{" "}
                    <span className="font-semibold">PENDING_APPROVAL</span> — you review and approve before dispatch.
                  </p>
                </div>
                <button type="button" onClick={() => setComposer(null)} className="rounded-lg p-1 text-emerald-800/60 hover:bg-white hover:text-emerald-900" aria-label="Close composer">
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="mt-3 grid gap-2.5 lg:grid-cols-3">
                <div>
                  <label className="label" htmlFor="follow-milestone">
                    Milestone
                  </label>
                  <select
                    id="follow-milestone"
                    className="input"
                    value={followMilestone}
                    onChange={(e) => setFollowMilestone(e.target.value)}
                  >
                    <option value="">Auto — recommended{recommended ? ` (${milestoneLabel(recommended)})` : ""}</option>
                    <option value="POST_DELIVERY">Post-delivery</option>
                    <option value="MID_CYCLE">Mid-cycle</option>
                    <option value="PRE_DUE_DATE">Pre-due date</option>
                    <option value="STATUTORY_THRESHOLD">Statutory threshold</option>
                  </select>
                </div>
                <div>
                  <label className="label" htmlFor="follow-channel">
                    Channel
                  </label>
                  <select id="follow-channel" className="input" value={followChannel} onChange={(e) => setFollowChannel(e.target.value)}>
                    <option value="EMAIL">Email — {detail.buyer?.ap_email || "buyer AP"}</option>
                    <option value="WHATSAPP">WhatsApp — {detail.buyer?.ap_whatsapp || "buyer AP"}</option>
                  </select>
                </div>
                <div className="lg:col-span-3">
                  <label className="label" htmlFor="follow-note">
                    Optional note for the agent
                  </label>
                  <textarea
                    id="follow-note"
                    rows={2}
                    className="input"
                    placeholder="e.g. Mention the SAP booking reference and ask for the payment run date."
                    value={followNote}
                    onChange={(e) => setFollowNote(e.target.value)}
                  />
                </div>
              </div>
              <p className="mt-2 inline-flex items-start gap-1.5 text-[11px] leading-4.5 text-emerald-900/80">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                {milestoneDescription(followMilestone || recommended || "POST_DELIVERY")}
              </p>
              {followError ? (
                <p className="mt-2 rounded-lg bg-rose-100 px-3 py-2 text-[11.5px] text-rose-800">{followError}</p>
              ) : null}
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button type="button" onClick={handleFollowupSubmit} disabled={anyBusy} className="btn btn-primary">
                  {busy === "followup" ? <Spinner className="h-3.5 w-3.5" /> : <Send className="h-3.5 w-3.5" />}
                  {busy === "followup" ? "Drafting…" : "Draft for approval"}
                </button>
                <span className="text-[10.5px] text-emerald-900/70">
                  {detail.timeline
                    ? `Day ${detail.timeline.days_since_acceptance} of ${detail.timeline.effective_credit_days}d credit · §15 due ${detail.timeline.due_date_in}`
                    : "No timeline anchor yet"}
                </span>
              </div>
            </div>
          ) : null}
        </div>
      </section>

      {/* ── Split screen: Document Review | 3-Way Match Firewall ─ */}
      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
        <DocumentReview detail={detail} onUpload={handleUpload} uploading={busy === "upload"} />
        <MatchFirewall detail={detail} />
      </div>

      {/* ── Timeline, threads, drafts, runs ──────────────────── */}
      <CaseTabs
        detail={detail}
        onOpenApprovals={onOpenApprovals}
        onOpenReplyComposer={() => setComposer("reply")}
        onOpenFollowupComposer={() => setComposer("followup")}
      />

      <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[10.5px] text-slate-400">
        <span>
          Last updated {timeAgo(detail.updated_at)}
          {detail.last_agent_run_at ? ` · last agent run ${timeAgo(detail.last_agent_run_at)}` : ""}
        </span>
        <span className="inline-flex items-center gap-1">
          <ChevronDown className="h-3 w-3" /> Evidence pack URLs: JSON &amp; PDF available above
        </span>
      </div>
    </div>
  );
}

function MetaChip({
  label,
  value,
  warn,
  danger,
}: {
  label: string;
  value: string;
  warn?: boolean;
  danger?: boolean;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-lg px-2 py-1 font-medium ring-1 ring-inset",
        danger
          ? "bg-rose-50 text-rose-800 ring-rose-200"
          : warn
            ? "bg-amber-50 text-amber-800 ring-amber-200"
            : "bg-slate-50 text-slate-600 ring-slate-200/80",
      )}
    >
      <span className="text-[9.5px] font-bold uppercase tracking-wide text-slate-400">{label}</span>
      <span className={cn("tabular", (label === "GRN" || label === "E-Way bill" || label === "PO") && "font-mono text-[10px]")}>
        {value}
      </span>
    </span>
  );
}

function ReplyResultCard({
  result,
  onOpenApprovals,
}: {
  result: AnalyzeReplyResponse;
  onOpenApprovals: (draftId?: string) => void;
}) {
  const a = result.analysis;
  const facts = a.facts || {};
  return (
    <div className="animate-fade-in mt-4 rounded-2xl bg-white p-3.5 text-slate-900 ring-1 ring-inset ring-white/20">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-start gap-2.5">
          {a.dispute_detected ? (
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
          ) : (
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
          )}
          <div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[13px] font-bold text-slate-900">
                {a.dispute_detected
                  ? `Dispute detected — ${disputeKindLabel(a.dispute_kind)}`
                  : "No dispute detected — acceptance facts updated"}
              </span>
              {a.dispute_detected ? (
                <Badge className="bg-amber-50 text-amber-800 ring-amber-200">
                  severity {a.severity || "—"}
                  {a.confidence != null ? ` · ${Math.round(a.confidence * 100)}% confidence` : ""}
                </Badge>
              ) : null}
              <Badge className="bg-slate-100 text-slate-600 ring-slate-200">
                {modeLabel(result.mode)} · {formatDuration(result.latency_ms)}
              </Badge>
              <Badge className="bg-slate-100 text-slate-600 ring-slate-200">
                {a.message_count} message{a.message_count === 1 ? "" : "s"} triaged
              </Badge>
            </div>
            <p className="mt-1 text-[12px] leading-5 text-slate-600">{a.summary || a.reason}</p>
            {a.reason && a.reason !== a.summary ? (
              <p className="mt-0.5 text-[11.5px] text-slate-500">{a.reason}</p>
            ) : null}
          </div>
        </div>
      </div>

      {a.primary_quote ? (
        <blockquote className="mt-3 rounded-xl border-l-4 border-amber-400 bg-amber-50/70 px-3.5 py-2.5 text-[12px] italic leading-5 text-amber-950">
          &ldquo;{a.primary_quote}&rdquo;
          {a.evidence_snippets?.length > 1 ? (
            <span className="mt-1 block text-[10.5px] not-italic text-amber-800/70">
              + {a.evidence_snippets.length - 1} more evidence snippet(s) from{" "}
              {Array.from(new Set(a.evidence_snippets.map((e) => e.channel).filter(Boolean))).join(" & ")}
            </span>
          ) : null}
        </blockquote>
      ) : null}

      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <FactTile label="GRN number" value={facts.grn_number || "—"} />
        <FactTile label="GRN date" value={facts.grn_date || "—"} />
        <FactTile label="SAP booking" value={facts.sap_booking_id || "—"} highlight={!!facts.sap_booking_id} />
        <FactTile label="Payment expected" value={facts.expected_payment_date || "—"} highlight={!!facts.expected_payment_date} />
      </div>

      {(a.positive_notes?.length ?? 0) > 0 || (facts.positives?.length ?? 0) > 0 ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {(a.positive_notes || facts.positives || []).map((p, i) => (
            <span key={i} className="rounded-lg bg-emerald-50 px-2 py-0.5 text-[10.5px] font-medium text-emerald-800 ring-1 ring-inset ring-emerald-200">
              ✓ {String(p).replace(/_/g, " ")}
            </span>
          ))}
        </div>
      ) : null}

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5">
        <span className="text-[11px] text-slate-500">
          {a.detected_by ? `Detected by ${a.detected_by}` : a.summary}
          {facts.extraction_method ? ` · extraction: ${facts.extraction_method}` : ""}
          {result.error ? ` · live fallback: ${result.error}` : ""}
        </span>
        <div className="flex flex-wrap items-center gap-2">
          {result.draft && result.draft.status === "PENDING_APPROVAL" ? (
            <>
              <span className="rounded-lg bg-amber-50 px-2 py-1 text-[11px] font-semibold text-amber-900 ring-1 ring-inset ring-amber-200">
                Draft {result.draft.draft_id} queued — {milestoneLabel(result.draft.milestone)}
              </span>
              <button
                type="button"
                onClick={() => onOpenApprovals(result.draft!.draft_id)}
                className="btn btn-primary py-1.5 text-[11.5px]"
              >
                Review draft <ArrowRight className="h-3 w-3" />
              </button>
            </>
          ) : (
            <span className="text-[11px] text-slate-500">
              {a.dispute_detected ? "No new draft queued" : "No draft needed — nothing sent"}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

function FactTile({ label, value, highlight }: { label: string; value: string; highlight?: boolean }) {
  return (
    <div className={cn("rounded-xl border px-2.5 py-2", highlight ? "border-emerald-200 bg-emerald-50/70" : "border-slate-200 bg-slate-50/70")}>
      <div className="text-[9px] font-bold uppercase tracking-[0.08em] text-slate-400">{label}</div>
      <div className="mt-0.5 break-words font-mono text-[11px] font-semibold text-slate-800">{value}</div>
    </div>
  );
}
