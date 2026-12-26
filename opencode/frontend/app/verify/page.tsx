"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type MouseEvent as ReactMouseEvent } from "react";
import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  FileText,
  Loader2,
  Plus,
  RefreshCw,
  ScanLine,
  ShieldAlert,
  Sparkles,
  Truck,
  UploadCloud,
  XCircle,
} from "lucide-react";
import { AccountMenu } from "@/components/AccountMenu";
import { NewInvoiceDialog, type NewInvoiceCreatedInfo } from "@/components/NewInvoiceDialog";
import { Logo, ShieldMark } from "@/components/Logo";
import { ToastStack, useToasts } from "@/components/Toast";
import { api, openEvidencePack } from "@/lib/api";
import type { CaseDetail, CheckItem } from "@/lib/types";
import { clamp, errorMessage } from "@/lib/format";

/* ──────────────────────────  audit view model  ────────────────────────── */

type BoxTone = "pine" | "steel" | "copper" | "brick";

interface AuditCard {
  name: string;
  ref: string;
  badge: string;
  badgeTone: BoxTone;
  strip: string;
}

interface AuditData {
  live: boolean;
  caseId: number | null;
  supplier: string;
  buyer: string;
  sellerGstin: string;
  buyerGstin: string;
  invoiceNo: string;
  invoiceDate: string;
  poNo: string;
  grnNo: string;
  hsn: string;
  hsnDesc: string;
  poQty: number;
  grnQty: number;
  invQty: number;
  rate: number;
  poValue: number;
  grnValue: number;
  invValue: number;
  taxable: number;
  taxLabel: string;
  tax: number;
  total: number;
  day: number;
  windowDays: number;
  verdict: string;
  headline: string;
  shortfallQty: number;
  shortfallValue: number;
  grnMissing: boolean;
  cards: AuditCard[];
  calloutTitle: string;
  calloutBody: string;
  calloutTone: "brick" | "pine";
  checks: { label: string; ok: boolean }[];
  confidence: string;
  evidencePdfUrl: string | null;
}

const TONE_STYLES: Record<BoxTone, { border: string; chip: string; badge: string; stroke: string; ring: string }> = {
  pine: { border: "border-pine", chip: "bg-pine text-white", badge: "bg-pine-soft text-pine", stroke: "#146664", ring: "ring-pine/30" },
  steel: { border: "border-steel", chip: "bg-steel text-white", badge: "bg-steel-soft text-steel", stroke: "#335C75", ring: "ring-steel/30" },
  copper: { border: "border-copper", chip: "bg-copper text-white", badge: "bg-copper-soft text-copper", stroke: "#C25E32", ring: "ring-copper/30" },
  brick: { border: "border-brick", chip: "bg-brick text-white", badge: "bg-brick-soft text-brick", stroke: "#B83B48", ring: "ring-brick/30" },
};

function wholeInr(n: number): string {
  return `₹${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(Math.round(n))}`;
}

function n(v: unknown): number {
  const x = Number(v);
  return Number.isFinite(x) ? x : 0;
}

function checkPass(checks: CheckItem[], pattern: RegExp): boolean | null {
  const found = checks.filter((c) => pattern.test(`${c.id} ${c.category} ${c.label}`));
  if (!found.length) return null;
  return found.every((c) => c.status !== "FAIL");
}

function buildLiveAudit(d: CaseDetail): AuditData {
  const report = d.match_report;
  const checks = report?.checks ?? [];
  const line = report?.line_matches?.[0];
  const poQty = n(line?.po_qty);
  const grnQty = n(line?.challan_qty);
  const invQty = n(line?.invoice_qty) || poQty;
  const rate = n(line?.invoice_rate) || n(line?.po_rate) || n(line?.challan_rate);
  const hsn = line?.hsn_code || "—";
  const hsnDesc = line?.description || "As per PO";

  const taxable = n(d.invoice.taxable_value) || n(report?.computed?.invoice_taxable) || n(d.taxable_value);
  const total = n(d.invoice.total_value) || n(d.total_value);
  const tax = Math.max(0, total - taxable);
  const taxRate = taxable > 0 ? Math.round((tax / taxable) * 100) : 18;
  const interState = d.supplier.state_code !== d.buyer.state_code;
  const taxLabel = `${interState ? "IGST" : "CGST+SGST"} ${taxRate}%`;

  const shortfallQty = Math.max(0, invQty - grnQty);
  const shortfallValue = shortfallQty * rate;
  const grnMissing = !!d.grn_missing || grnQty <= 0;
  const poValue = poQty * rate || n(report?.computed?.po_taxable) || taxable;
  const grnValue = grnQty * rate;
  const invValue = taxable || invQty * rate;

  const blockers = report?.blockers ?? [];
  const invoiceBlockers = blockers.filter((b) =>
    /LINE_\d+_(HSN|RATE|QTY)|TAX_MATH|INVOICE_WITHIN_PO_VALUE|INVOICE_NUMBER|SUPPLIER_GSTIN|BUYER_GSTIN/.test(b.code),
  );
  const invoiceMatches = invoiceBlockers.length === 0 && (poQty === 0 || invQty === poQty);
  const verdict = report?.verdict || d.match_verdict || "PENDING";

  const gstOk = checkPass(checks, /gstin/i) ?? Boolean(d.supplier.gstin);
  const hsnOk = checkPass(checks, /hsn/i) ?? !(line?.issues ?? []).some((i) => /hsn/i.test(i));
  const udyamOk = Boolean(d.supplier.udyam_number) && (checkPass(checks, /udyam/i) ?? true);
  const taxOk = checkPass(checks, /tax_math|tax math|tax split|gst split|gst math/i) ?? !blockers.some((b) => /TAX/i.test(b.code));

  const headline =
    shortfallQty > 0
      ? "Quantity Shortfall"
      : verdict === "FAIL"
        ? blockers[0]?.label || "3-Way Variance"
        : "3-Way Match Pass";

  let calloutTitle: string;
  let calloutBody: string;
  let calloutTone: "brick" | "pine";
  if (shortfallQty > 0) {
    const rawGrn = d.grn_number || d.identifiers.grn_number || "—";
    const grnLabel = /^grn\b/i.test(rawGrn) ? rawGrn : `GRN ${rawGrn}`;
    calloutTitle = `Shortfall: ${shortfallQty} units (-${wholeInr(shortfallValue)})`;
    calloutBody = `${grnLabel} records ${grnQty} units against ${d.po_number} for ${poQty}. Do not submit the invoice — raise a quantity clarification first.`;
    calloutTone = "brick";
  } else if (verdict === "FAIL") {
    calloutTitle = "3-Way Match blocked";
    calloutBody = report?.summary || blockers.map((b) => b.label).join(" · ") || "Firewall blockers need to be cured before submission.";
    calloutTone = "brick";
  } else {
    calloutTitle = "3-Way Match passed";
    calloutBody = report?.summary || "PO, GRN, e-way bill and tax invoice reconcile. Safe to submit.";
    calloutTone = "pine";
  }

  const counts = report?.counts;
  const confidence = counts && counts.total > 0 ? `${((counts.passed / counts.total) * 100).toFixed(1)}%` : "—";

  const timeline = d.timeline;
  return {
    live: true,
    caseId: d.id,
    supplier: d.supplier_name,
    buyer: d.buyer_name,
    sellerGstin: d.supplier.gstin || "—",
    buyerGstin: d.buyer.gstin || "—",
    invoiceNo: d.invoice_number,
    invoiceDate: d.invoice.date_in || d.invoice_date_in || "—",
    poNo: d.po_number || "—",
    grnNo: d.grn_number || d.identifiers.grn_number || "—",
    hsn,
    hsnDesc,
    poQty,
    grnQty,
    invQty,
    rate,
    poValue,
    grnValue,
    invValue,
    taxable,
    taxLabel,
    tax,
    total,
    day: Math.max(0, timeline?.days_since_acceptance ?? 0),
    windowDays: timeline?.effective_credit_days || 45,
    verdict,
    headline,
    shortfallQty,
    shortfallValue,
    grnMissing,
    cards: [
      { name: "Purchase Order", ref: `${d.po_number || "—"} · ${poQty || "—"} units · ${wholeInr(poValue)}`, badge: "Matched", badgeTone: "pine", strip: "bg-pine" },
      {
        name: "Delivery Challan GRN",
        ref: `${d.grn_number || d.identifiers.grn_number || "No GRN"} · ${grnQty} units · ${wholeInr(grnValue)}`,
        badge: grnMissing ? "Missing GRN" : shortfallQty > 0 ? "Variance" : "Matched",
        badgeTone: grnMissing ? "brick" : shortfallQty > 0 ? "copper" : "pine",
        strip: "bg-copper",
      },
      {
        name: "Tax Invoice",
        ref: `${d.invoice_number} · ${invQty || "—"} units · ${wholeInr(invValue)}`,
        badge: invoiceMatches ? "Matches PO" : "Variance",
        badgeTone: invoiceMatches ? "steel" : "copper",
        strip: "bg-steel",
      },
    ],
    calloutTitle,
    calloutBody,
    calloutTone,
    checks: [
      { label: "Supplier GSTIN", ok: gstOk },
      { label: `HSN Code ${hsn}`, ok: hsnOk },
      { label: "Udyam Registration", ok: udyamOk },
      { label: `${taxRate}% GST Math`, ok: taxOk },
    ],
    confidence,
    evidencePdfUrl: `/api/cases/${d.id}/evidence-pack?format=pdf`,
  };
}

/* ──────────────────────────  page  ────────────────────────── */

interface ConnectorState {
  boxIndex: number;
  cardIndex: number;
  d: string;
  stroke: string;
}

export default function VerifyPage() {
  const { toasts, push, dismiss } = useToasts();
  const [caseId, setCaseId] = useState<number | null>(null);
  const [liveDetail, setLiveDetail] = useState<CaseDetail | null>(null);
  const [firstCaseId, setFirstCaseId] = useState<number | null>(null);
  const [casesLoaded, setCasesLoaded] = useState(false);
  const [loadingCase, setLoadingCase] = useState(false);
  const [caseError, setCaseError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [newInvoiceOpen, setNewInvoiceOpen] = useState(false);
  const [scanKey, setScanKey] = useState(0);
  const [rescanning, setRescanning] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [connector, setConnector] = useState<ConnectorState | null>(null);
  const [showTrail, setShowTrail] = useState(false);

  const wrapRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  /* Resolve ?case= and this workspace's own invoices on mount */
  useEffect(() => {
    const raw = new URLSearchParams(window.location.search).get("case");
    const parsed = raw ? Number(raw) : NaN;
    const explicitCase = Number.isFinite(parsed) && parsed > 0 ? parsed : null;
    if (explicitCase != null) setCaseId(explicitCase);
    api
      .cases()
      .then((res) => {
        const first = res.cases[0]?.id ?? null;
        setFirstCaseId(first);
        if (explicitCase == null && first != null) setCaseId(first);
      })
      .catch(() => setFirstCaseId(null))
      .finally(() => setCasesLoaded(true));
  }, []);

  /* Load the selected case from this user's workspace */
  useEffect(() => {
    if (caseId == null) {
      setLiveDetail(null);
      setLoadingCase(false);
      return;
    }
    let cancelled = false;
    setLoadingCase(true);
    api
      .caseDetail(caseId)
      .then((d) => {
        if (!cancelled) {
          setLiveDetail(d);
          setCaseError(null);
          setLoadingCase(false);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setLiveDetail(null);
          setCaseError(errorMessage(err));
          setLoadingCase(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [caseId, reloadTick]);

  const audit = useMemo<AuditData | null>(() => (liveDetail ? buildLiveAudit(liveDetail) : null), [liveDetail]);

  /* Restart the scan sweep whenever the audited invoice changes */
  const auditInvoiceNo = audit?.invoiceNo ?? null;
  const auditCaseId = audit?.caseId ?? null;
  useEffect(() => {
    setScanKey((k) => k + 1);
    setShowTrail(false);
    setConnector(null);
  }, [auditInvoiceNo, auditCaseId]);

  const receivedPct = audit && audit.invQty > 0 ? clamp((audit.grnQty / audit.invQty) * 100, 0, 100) : 100;
  const isBrick = audit?.calloutTone === "brick";

  const boxes = useMemo(
    () =>
      audit
        ? [
            {
              label: audit.checks[0].ok ? "GSTIN Matched" : "GSTIN Mismatch",
              tone: (audit.checks[0].ok ? "pine" : "brick") as BoxTone,
              cardIndex: 0,
            },
            {
              label: `HSN ${audit.hsn}`,
              tone: "steel" as BoxTone,
              cardIndex: 2,
            },
            {
              label: audit.grnMissing ? "GRN MISSING" : `RECEIVED ${audit.grnQty} UNITS`,
              tone: (audit.shortfallQty > 0 ? "copper" : audit.grnMissing ? "brick" : "pine") as BoxTone,
              cardIndex: 1,
            },
          ]
        : [],
    [audit],
  );

  const trail = useMemo(() => {
    const report = liveDetail?.match_report;
    if (report?.checks?.length) {
      return report.checks.map((c) => ({ label: c.label, ok: c.status !== "FAIL", detail: c.detail, status: c.status }));
    }
    return (audit?.checks ?? []).map((c) => ({ label: c.label, ok: c.ok, detail: "", status: c.ok ? "PASS" : "FAIL" }));
  }, [liveDetail, audit]);

  /* Hover a bounding box → pulse a Bezier connector to the paired audit card */
  const handleBoxHover = useCallback(
    (boxIndex: number, e: ReactMouseEvent<HTMLElement>) => {
      const wrap = wrapRef.current;
      const cardIndex = boxes[boxIndex]?.cardIndex ?? 0;
      const card = wrap?.querySelector<HTMLElement>(`[data-audit-card="${cardIndex}"]`);
      if (!wrap || !card) return;
      const wr = wrap.getBoundingClientRect();
      const br = e.currentTarget.getBoundingClientRect();
      const cr = card.getBoundingClientRect();
      const x1 = br.right - wr.left;
      const y1 = br.top + br.height / 2 - wr.top;
      const x2 = cr.left - wr.left;
      const y2 = cr.top + cr.height / 2 - wr.top;
      const mid = x1 + (x2 - x1) * 0.5;
      setConnector({
        boxIndex,
        cardIndex,
        d: `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${mid.toFixed(1)} ${y1.toFixed(1)}, ${mid.toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`,
        stroke: TONE_STYLES[boxes[boxIndex]?.tone ?? "pine"].stroke,
      });
    },
    [boxes],
  );

  async function handleRescan() {
    setScanKey((k) => k + 1);
    if (audit?.caseId == null) return;
    setRescanning(true);
    try {
      const res = await api.ingest(audit.caseId);
      push("success", `Scan complete — ${res.verdict}`, res.summary);
      const fresh = await api.caseDetail(audit.caseId);
      setLiveDetail(fresh);
      setReloadTick((t) => t + 1);
    } catch (err) {
      push("error", "Re-scan failed", errorMessage(err));
    } finally {
      setRescanning(false);
    }
  }

  async function handleFiles(fileList: FileList | File[]) {
    const files = Array.from(fileList);
    if (!files.length) return;
    const target = audit?.caseId ?? firstCaseId;
    if (target == null) {
      push("info", "Add an invoice first", "Create an invoice case in your workspace, then upload its PO, GRN and tax invoice.");
      setNewInvoiceOpen(true);
      if (fileRef.current) fileRef.current.value = "";
      return;
    }
    setUploading(true);
    try {
      const res = await api.uploadDocuments(target, files, { ingest: true });
      push(
        "success",
        `Uploaded ${res.uploaded.length} document${res.uploaded.length === 1 ? "" : "s"}`,
        res.ingest ? `3-way verdict: ${res.ingest.verdict} · ${res.ingest.summary}` : "Stored on the case.",
      );
      setCaseId(res.case.id);
      setFirstCaseId((prev) => prev ?? res.case.id);
      setLiveDetail(res.case);
      setCaseError(null);
    } catch (err) {
      push("error", "Upload failed", errorMessage(err));
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    if (e.dataTransfer?.files?.length) void handleFiles(e.dataTransfer.files);
  }

  async function handleHoldAlert() {
    const target = audit?.caseId ?? firstCaseId;
    if (target == null) {
      push("info", "Add an invoice first", "Create an invoice case in your workspace before queueing a clarification draft.");
      setNewInvoiceOpen(true);
      return;
    }
    setBusyAction("hold");
    try {
      const res = await api.draftFollowup(target, { channel: "EMAIL", note: audit?.calloutTitle }, false);
      push(
        "success",
        res.draft ? `Draft ${res.draft.draft_id} queued for approval` : "Draft already pending",
        "Nothing is sent until you approve it in the HITL workbench.",
      );
      if (res.case && res.case.id !== caseId && res.case.id === target) {
        setCaseId(target);
        setLiveDetail(res.case);
      }
    } catch (err) {
      push("error", "Could not queue hold alert", errorMessage(err));
    } finally {
      setBusyAction(null);
    }
  }

  async function handleEvidencePdf() {
    if (audit?.caseId == null) return;
    setBusyAction("evidence");
    try {
      await openEvidencePack(audit.caseId, "pdf", "open");
      push("success", "Evidence Pack PDF opened", `${audit.invoiceNo} · documents, 3-way match, §43B(h)/§16 workings`);
    } catch (err) {
      push("error", "Could not open evidence pack", errorMessage(err));
    } finally {
      setBusyAction(null);
    }
  }

  function handleInvoiceCreated(createdCaseId: number, info: NewInvoiceCreatedInfo) {
    setNewInvoiceOpen(false);
    setCaseError(null);
    setFirstCaseId((prev) => prev ?? createdCaseId);
    if (info.uploadError) {
      push(
        "info",
        "Invoice created — document upload needs attention",
        `${info.uploadError} Drop the PO, GRN and tax invoice onto this case to run the 3-way match.`,
      );
    } else {
      push(
        "success",
        info.uploaded ? "Invoice created & documents verified" : "Invoice created in your workspace",
        info.uploaded
          ? `${info.uploaded} document${info.uploaded === 1 ? "" : "s"} uploaded${info.ingestVerdict ? ` · 3-way verdict ${info.ingestVerdict}` : ""}.`
          : "Drop the PO, GRN and tax invoice below to run the 3-way match.",
      );
    }
    if (createdCaseId === caseId) {
      setReloadTick((t) => t + 1);
    } else {
      setCaseId(createdCaseId);
    }
    if (typeof window !== "undefined") {
      window.history.replaceState(null, "", `/verify?case=${createdCaseId}`);
    }
  }

  function scanBox(boxIndex: number, labelPos: string) {
    const b = boxes[boxIndex];
    const style = TONE_STYLES[b.tone];
    const active = connector?.boxIndex === boxIndex || connector?.cardIndex === b.cardIndex;
    return (
      <motion.span
        key={`${scanKey}-box-${boxIndex}`}
        onMouseEnter={(e) => handleBoxHover(boxIndex, e)}
        onMouseLeave={() => setConnector(null)}
        initial={{ scale: 0.55, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ delay: 0.32 + boxIndex * 0.2, type: "spring", stiffness: 360, damping: 18 }}
        className={`pointer-events-auto absolute -inset-x-1.5 -inset-y-[3px] z-10 block cursor-crosshair rounded-md border-2 bg-transparent transition-shadow ${style.border} ${
          active ? `ring-4 ${style.ring}` : ""
        }`}
      >
        <span
          className={`absolute whitespace-nowrap rounded px-1.5 py-0.5 font-mono text-[8.5px] font-bold tracking-wide ${style.chip} ${labelPos}`}
        >
          {b.label}
        </span>
      </motion.span>
    );
  }

  /* No audit available: loading, error, or a brand-new empty workspace (never show another account's data) */
  if (!audit) {
    const busyLoading = !casesLoaded || loadingCase;
    return (
      <div className="flex min-h-screen flex-col bg-canvas">
        <header className="sticky top-0 z-40 bg-petrol text-white shadow-[0_4px_18px_rgba(12,53,60,0.25)]">
          <div className="flex min-h-16 flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5 sm:px-6">
            <Logo light />
            <span className="hidden h-6 w-px bg-white/15 sm:block" />
            <Link
              href="/dashboard"
              className="hidden items-center gap-1 text-[11.5px] font-semibold text-white/60 transition hover:text-white sm:inline-flex"
            >
              <ChevronLeft className="h-3.5 w-3.5" strokeWidth={2} /> Pipeline
            </Link>
            <div className="ml-auto flex items-center gap-2.5">
              <AccountMenu tone="dark" />
            </div>
          </div>
        </header>
        <main className="flex flex-1 items-center justify-center px-4 py-14 sm:px-6">
          <div
            data-testid="verify-empty"
            className="w-full max-w-[580px] rounded-2xl border border-border bg-surface p-7 text-center shadow-card sm:p-9"
          >
            <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-pine-soft text-pine">
              {busyLoading ? (
                <Loader2 className="h-5 w-5 animate-spin" />
              ) : caseError ? (
                <ShieldAlert className="h-6 w-6" strokeWidth={1.75} />
              ) : (
                <ScanLine className="h-6 w-6" strokeWidth={1.75} />
              )}
            </span>
            {busyLoading ? (
              <>
                <h1 className="mt-4 font-display text-[22px] font-extrabold tracking-[-0.025em] text-petrol">
                  Loading your audit workspace…
                </h1>
                <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink-muted">
                  Fetching only the invoices that belong to your account.
                </p>
              </>
            ) : caseError ? (
              <>
                <h1 className="mt-4 font-display text-[22px] font-extrabold tracking-[-0.025em] text-petrol">
                  Could not load this invoice
                </h1>
                <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink-muted">{caseError}</p>
                <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => {
                      setCaseError(null);
                      setCaseId(firstCaseId);
                      setReloadTick((t) => t + 1);
                    }}
                    disabled={firstCaseId == null}
                    className="inline-flex items-center gap-2 rounded-xl bg-pine-dark px-4 py-2.5 text-[12.5px] font-bold text-white transition hover:bg-petrol disabled:opacity-50"
                  >
                    <RefreshCw className="h-4 w-4" strokeWidth={1.9} />
                    {firstCaseId != null ? "Open my latest invoice" : "Retry"}
                  </button>
                  <Link
                    href="/dashboard"
                    className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-white px-4 py-2.5 text-[12.5px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas"
                  >
                    Back to pipeline <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.9} />
                  </Link>
                </div>
              </>
            ) : (
              <>
                <h1 className="mt-4 font-display text-[22px] font-extrabold tracking-[-0.025em] text-petrol">
                  No invoice to audit yet
                </h1>
                <p className="mx-auto mt-1.5 max-w-[460px] text-[12.5px] leading-relaxed text-ink-muted">
                  Your private 3-way match workspace is empty. Add your first invoice with its PO, GRN and tax invoice —
                  deterministic firewall checks run in pure Python before any AI extraction.
                </p>
                <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => setNewInvoiceOpen(true)}
                    className="inline-flex items-center gap-2 rounded-xl bg-pine-dark px-4 py-2.5 text-[12.5px] font-bold text-white shadow-[0_8px_20px_rgba(14,77,74,0.22)] transition hover:bg-petrol"
                  >
                    <Plus className="h-4 w-4" strokeWidth={2} />
                    Add your first invoice
                  </button>
                  <Link
                    href="/dashboard"
                    className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-white px-4 py-2.5 text-[12.5px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas"
                  >
                    Back to pipeline <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.9} />
                  </Link>
                </div>
                <p className="mt-3 text-[11px] text-ink-subtle">
                  Only invoices created or uploaded in your own workspace appear here.
                </p>
              </>
            )}
          </div>
        </main>
        <NewInvoiceDialog
          open={newInvoiceOpen}
          onClose={() => setNewInvoiceOpen(false)}
          onCreated={handleInvoiceCreated}
        />
        <ToastStack toasts={toasts} onDismiss={dismiss} />
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-white">
      {/* ── Petrol top header ─────────────────────────────────────── */}
      <header className="sticky top-0 z-40 bg-petrol text-white shadow-[0_4px_18px_rgba(12,53,60,0.25)]">
        <div className="flex min-h-16 flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5 sm:px-6">
          <Logo light />
          <span className="hidden h-6 w-px bg-white/15 sm:block" />
          <Link
            href="/dashboard"
            className="hidden items-center gap-1 text-[11.5px] font-semibold text-white/60 transition hover:text-white sm:inline-flex"
          >
            <ChevronLeft className="h-3.5 w-3.5" strokeWidth={2} /> Pipeline
          </Link>
          <p className="min-w-0 max-w-[300px] truncate font-mono text-[11.5px] font-semibold tabular-nums text-white/90 lg:max-w-[380px]">
            {audit.invoiceNo} · {audit.supplier} → {audit.buyer}
          </p>
          <div className="flex items-center gap-2">
            <span
              className={`rounded-full border px-2.5 py-1 text-[10.5px] font-bold ${
                isBrick
                  ? "border-brick/50 bg-brick/30 text-[#FFD5DA]"
                  : "border-pine/50 bg-pine/40 text-[#C9F2E6]"
              }`}
            >
              {audit.headline}
            </span>
            <span className="rounded-full border border-white/15 bg-white/10 px-2.5 py-1 font-mono text-[10.5px] font-semibold tabular-nums text-white/80">
              Day {audit.day} of {audit.windowDays}
            </span>
            {audit.live && (
              <span className="hidden rounded-full border border-champagne/40 bg-champagne/15 px-2.5 py-1 font-mono text-[10px] font-bold text-champagne md:inline-flex">
                LIVE · CASE #{audit.caseId}
              </span>
            )}
          </div>
          <div className="ml-auto flex items-center gap-2.5">
            <span className="hidden items-center gap-1.5 font-mono text-[10.5px] font-semibold text-[#B9D6D0] sm:inline-flex">
              <span className="relative flex h-1.5 w-1.5">
                <span className="pg-pulse-dot absolute inset-0 rounded-full bg-[#7FD1B9]" />
              </span>
              Audit: Active
            </span>
            <button
              onClick={handleRescan}
              disabled={rescanning}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/20 bg-white/10 px-3 text-[11.5px] font-semibold text-white backdrop-blur transition hover:bg-white/20 disabled:opacity-60"
            >
              {rescanning ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.9} />}
              Re-run AI Scan
            </button>
            <span className="hidden h-6 w-px bg-white/15 sm:block" />
            <AccountMenu tone="dark" />
          </div>
        </div>
      </header>

      {/* ── Split-screen audit ────────────────────────────────────── */}
      <div ref={wrapRef} className="relative grid flex-1 grid-cols-1 lg:grid-cols-2">
        {/* Connector overlay */}
        {connector && (
          <svg className="pointer-events-none absolute inset-0 z-30 h-full w-full" aria-hidden="true">
            <path d={connector.d} fill="none" stroke={connector.stroke} strokeWidth="2" strokeLinecap="round" className="pg-connector" />
            <circle cx={connector.d.split(" ")[1]} cy={connector.d.split(" ")[2]} r="3.5" fill={connector.stroke} />
          </svg>
        )}

        {/* Left pane: cool sage-mist document stage */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={`relative border-b border-border bg-doc-canvas px-5 pb-24 pt-7 transition-shadow sm:px-8 lg:border-b-0 lg:border-r ${
            dragging ? "ring-2 ring-inset ring-pine/50" : ""
          }`}
        >
          <div className="mx-auto max-w-[460px]">
            <div className="mb-4 flex items-center justify-between gap-3">
              <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-ink-subtle">
                Document Evidence · {audit.invoiceNo}
              </p>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white px-2.5 py-1 text-[10px] font-bold text-pine shadow-sm">
                <Sparkles className="h-3 w-3" strokeWidth={1.9} /> Live parse · your workspace
              </span>
            </div>

            {/* Scanned GST Tax Invoice */}
            <div className="relative rounded-2xl border border-border bg-white p-5 shadow-card sm:p-6">
              <div className="flex items-start justify-between gap-4 border-b border-dashed border-border pb-3.5">
                <div>
                  <p className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-copper">Tax Invoice</p>
                  <p className="mt-1 font-mono text-[15px] font-bold tabular-nums text-petrol">{audit.invoiceNo}</p>
                </div>
                <div className="text-right text-[10px] leading-relaxed text-ink-subtle">
                  <p>Original for Recipient</p>
                  <p className="font-mono font-semibold tabular-nums">{audit.invoiceDate}</p>
                </div>
              </div>

              <div className="mt-4 font-mono text-[11px] leading-relaxed text-[#223B40] sm:text-[11.5px]">
                <p className="flex justify-between gap-4"><span className="text-ink-subtle">Seller</span><span className="text-right font-semibold">{audit.supplier}</span></p>
                <p className="relative mt-4 flex justify-between gap-4">
                  <span className="text-ink-subtle">GSTIN</span>
                  <span className="tabular-nums">{audit.sellerGstin}</span>
                  {scanBox(0, "left-2 -top-[13px]")}
                </p>
                <p className="mt-1.5 flex justify-between gap-4"><span className="text-ink-subtle">Buyer</span><span className="text-right font-semibold">{audit.buyer}</span></p>
                <p className="mt-1.5 flex justify-between gap-4"><span className="text-ink-subtle">Buyer GSTIN</span><span className="tabular-nums">{audit.buyerGstin}</span></p>
                <div className="my-3 border-t border-dashed border-border" />
                <p className="relative flex justify-between gap-4">
                  <span className="text-ink-subtle">HSN</span>
                  <span className="text-right tabular-nums">{audit.hsn} · {audit.hsnDesc}</span>
                  {scanBox(1, "left-2 -top-[13px]")}
                </p>
                <p className="mt-3 flex justify-between gap-4"><span className="text-ink-subtle">PO Ref</span><span className="tabular-nums">{audit.poNo}</span></p>
                <p className="relative mt-4 flex justify-between gap-4">
                  <span className="text-ink-subtle">Qty</span>
                  <span className="tabular-nums">{audit.invQty || "—"} units @ {wholeInr(audit.rate)}</span>
                  {scanBox(2, "right-2 -top-[13px]")}
                </p>
                <p className="mt-2 flex justify-between gap-4"><span className="text-ink-subtle">Taxable</span><span className="tabular-nums">{wholeInr(audit.taxable)}</span></p>
                <p className="mt-1.5 flex justify-between gap-4"><span className="text-ink-subtle">{audit.taxLabel}</span><span className="tabular-nums">{wholeInr(audit.tax)}</span></p>
                <p className="mt-2.5 flex justify-between gap-4 border-t border-border pt-2.5 text-[13px] font-bold text-petrol"><span>Total</span><span className="tabular-nums">{wholeInr(audit.total)}</span></p>
              </div>

              {/* Rubber stamp */}
              <div className="mt-4 flex justify-end">
                <div className="flex h-[68px] w-[68px] -rotate-6 items-center justify-center rounded-full border-2 border-copper/60 text-center font-mono text-[8px] font-bold uppercase leading-tight tracking-wide text-copper/80">
                  Received<br />{audit.grnQty} units<br />{audit.grnNo}
                </div>
              </div>

              {/* Scan sweep */}
              <div key={`scan-${scanKey}`} className="pointer-events-none absolute inset-0 z-20">
                <motion.div
                  className="absolute inset-x-0 h-[3px] bg-[linear-gradient(90deg,transparent,#146664_18%,#E5C287_52%,#146664_86%,transparent)] shadow-[0_0_20px_rgba(20,102,100,0.55)]"
                  initial={{ top: "3%", opacity: 0 }}
                  animate={{ top: ["3%", "95%"], opacity: [0, 1, 1, 0] }}
                  transition={{ duration: 1.2, ease: "easeInOut", times: [0, 0.15, 0.85, 1] }}
                />
              </div>
            </div>

            {/* Stamped Delivery Challan */}
            <div className="mx-auto mt-3 w-[94%] rounded-xl border border-border bg-white/85 px-4 py-3 shadow-card backdrop-blur-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 font-mono text-[10.5px] font-semibold text-ink">
                  <Truck className="h-4 w-4 text-copper" strokeWidth={1.75} />
                  Delivery Challan {audit.grnNo}
                </span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[9.5px] font-bold ${
                    audit.grnMissing ? "bg-brick-soft text-brick" : "bg-copper-soft text-copper"
                  }`}
                >
                  {audit.grnMissing ? "GRN not received" : "Warehouse stamp matched"}
                </span>
              </div>
              <div className="mt-2 flex items-center justify-between gap-3 font-mono text-[10px] tabular-nums text-ink-subtle">
                <span>Delivered {audit.grnQty} of {audit.poQty} units</span>
                <span>{wholeInr(audit.grnValue)}</span>
              </div>
            </div>

            {/* Upload dropzone */}
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              disabled={uploading}
              className="mt-4 flex w-full items-center justify-between gap-3 rounded-xl border border-dashed border-pine/35 bg-white/70 px-4 py-3 text-left transition hover:border-pine/60 hover:bg-white disabled:opacity-60"
            >
              <span className="flex items-center gap-2.5">
                <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-pine-soft text-pine">
                  {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <UploadCloud className="h-4 w-4" strokeWidth={1.75} />}
                </span>
                <span>
                  <span className="block text-[12px] font-bold text-petrol">
                    {uploading ? "Running local OCR + 3-way check…" : "Drop a PO, GRN, e-way bill or invoice — or click to upload"}
                  </span>
                  <span className="mt-0.5 block text-[10.5px] text-ink-subtle">
                    PDF, image or .txt · RapidOCR on-device · POST /api/cases/{audit.caseId ?? firstCaseId ?? "{id}"}/upload
                  </span>
                </span>
              </span>
              <FileText className="hidden h-4 w-4 shrink-0 text-ink-subtle sm:block" strokeWidth={1.75} />
            </button>
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.txt"
              className="hidden"
              onChange={(e) => {
                if (e.target.files?.length) void handleFiles(e.target.files);
              }}
            />
          </div>

          {/* Floating bottom toolbar */}
          <div className="pointer-events-none absolute inset-x-0 bottom-5 z-20 flex justify-center px-4">
            <div className="pointer-events-auto inline-flex items-center gap-2.5 rounded-full border border-border bg-white/95 px-4 py-2 font-mono text-[10px] font-semibold tabular-nums text-ink-muted shadow-float backdrop-blur">
              <span>Zoom 100%</span>
              <span className="h-3 w-px bg-border" />
              <span>Confidence {audit.confidence}</span>
              <span className="h-3 w-px bg-border" />
              <span>Page 1 of 2</span>
            </div>
          </div>
        </div>

        {/* Right pane: pure white audit pane */}
        <div className="bg-white px-5 py-7 sm:px-8 lg:px-10">
          <div className="mx-auto max-w-[560px]">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h1 className="font-display text-[26px] font-extrabold tracking-[-0.03em] text-petrol sm:text-[30px]">
                  3-Way Match Audit
                </h1>
                <p className="mt-1 text-[12.5px] text-ink-muted">
                  Hover a highlighted field on the invoice to trace its paired verification card.
                </p>
              </div>
              <span className="rounded-lg border border-border bg-canvas px-2.5 py-1 font-mono text-[10px] font-semibold tabular-nums text-ink-muted">
                {liveDetail?.match_report?.counts?.total ?? audit.checks.length} checks · deterministic
              </span>
            </div>

            {/* Comparison cards */}
            <div className="mt-5 space-y-2.5">
              {audit.cards.map((card, i) => {
                const tone = TONE_STYLES[card.badgeTone];
                const highlighted = connector?.cardIndex === i;
                return (
                  <motion.div
                    key={card.name}
                    data-audit-card={i}
                    initial={{ opacity: 0, y: 14 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.08 + i * 0.08, duration: 0.4, ease: "easeOut" }}
                    onMouseEnter={() => setConnector((c) => (c ? { ...c, cardIndex: i } : c))}
                    className={`relative overflow-hidden rounded-xl border border-border bg-white py-3 pl-4 pr-3 shadow-[0_1px_3px_rgba(12,53,60,0.05)] transition-all duration-200 ${
                      highlighted ? `translate-x-1 shadow-card ring-2 ${tone.ring}` : ""
                    }`}
                  >
                    <span className={`absolute inset-y-0 left-0 w-1 ${card.strip}`} />
                    <div className="flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-[12.5px] font-bold text-petrol">{card.name}</p>
                        <p className="mt-0.5 truncate font-mono text-[10.5px] tabular-nums text-ink-subtle">{card.ref}</p>
                      </div>
                      <span className={`shrink-0 rounded-full px-2.5 py-1 text-[10px] font-bold ${tone.badge}`}>{card.badge}</span>
                    </div>
                  </motion.div>
                );
              })}
            </div>

            {/* Animated shortfall bar */}
            <div className="mt-6">
              <div className="mb-1.5 flex items-center justify-between gap-3 font-mono text-[10.5px] font-semibold tabular-nums">
                <span className="text-petrol">{audit.grnQty} received</span>
                <span className={audit.shortfallQty > 0 ? "text-copper" : "text-pine"}>
                  {audit.shortfallQty > 0 ? `-${audit.shortfallQty} shortfall` : "No shortfall"} · {audit.invQty || "—"} billed
                </span>
              </div>
              <div className="flex h-3.5 w-full overflow-hidden rounded-full bg-canvas">
                <motion.div
                  className="h-full rounded-l-full bg-[linear-gradient(90deg,#0C353C,#146664)]"
                  initial={{ width: 0 }}
                  animate={{ width: `${Math.min(100, receivedPct)}%` }}
                  transition={{ duration: 1, delay: 0.3, ease: [0.22, 1, 0.36, 1] }}
                />
                {audit.shortfallQty > 0 && (
                  <motion.div
                    className="h-full flex-1 bg-[repeating-linear-gradient(135deg,#C25E32,#C25E32_4px,#B83B48_4px,#B83B48_8px)]"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ delay: 0.7, duration: 0.4 }}
                  />
                )}
              </div>
            </div>

            {/* Callout with micro-shake + breathing border */}
            <motion.div
              key={`${audit.invoiceNo}-${audit.calloutTitle}`}
              initial={{ opacity: 0, y: 10, x: 0 }}
              animate={{ opacity: 1, y: 0, x: [0, -4, 4, -2, 2, 0] }}
              transition={{ delay: 0.5, duration: 0.5, ease: "easeOut" }}
              className={`relative mt-4 rounded-xl border p-4 ${
                isBrick ? "border-brick/25 bg-brick-soft" : "border-pine/25 bg-pine-soft"
              }`}
            >
              {isBrick && (
                <motion.span
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-0 rounded-xl border border-brick/50"
                  animate={{ opacity: [0.15, 0.7, 0.15], scale: [1, 1.012, 1] }}
                  transition={{ duration: 2.6, repeat: Infinity, ease: "easeInOut" }}
                />
              )}
              <p className={`text-[13.5px] font-bold ${isBrick ? "text-brick" : "text-pine"}`}>{audit.calloutTitle}</p>
              <p className={`mt-1 text-[12px] leading-relaxed ${isBrick ? "text-[#7A343B]" : "text-[#28514C]"}`}>
                {audit.calloutBody}
              </p>
            </motion.div>

            {/* Deterministic check list */}
            <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2">
              {audit.checks.map((c, i) => (
                <motion.div
                  key={c.label}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: 0.62 + i * 0.06, duration: 0.3 }}
                  className="flex items-center gap-2 rounded-lg bg-canvas/75 px-3 py-2.5 text-[12px] font-semibold text-[#2F4448]"
                >
                  {c.ok ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-pine" strokeWidth={1.9} />
                  ) : (
                    <XCircle className="h-4 w-4 shrink-0 text-brick" strokeWidth={1.9} />
                  )}
                  {c.label}
                </motion.div>
              ))}
            </div>

            {/* Audit trail drawer */}
            <AnimatePresence initial={false}>
              {showTrail && (
                <motion.div
                  key="trail"
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: "auto", opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={{ duration: 0.28, ease: "easeOut" }}
                  className="overflow-hidden"
                >
                  <div className="mt-4 rounded-xl border border-border bg-canvas/60 p-3.5">
                    <div className="flex items-center justify-between">
                      <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-ink-subtle">
                        Audit trail · {trail.length} checks
                      </p>
                      {audit.evidencePdfUrl && (
                        <button
                          type="button"
                          onClick={() => void handleEvidencePdf()}
                          disabled={busyAction === "evidence"}
                          className="text-[11px] font-bold text-pine hover:underline disabled:opacity-60"
                        >
                          {busyAction === "evidence" ? "Opening dossier…" : "Evidence Pack PDF ↗"}
                        </button>
                      )}
                    </div>
                    <div className="mt-2.5 max-h-[220px] space-y-1.5 overflow-y-auto pr-1">
                      {trail.map((t, i) => (
                        <div key={`${t.label}-${i}`} className="flex items-start gap-2 rounded-lg bg-white px-2.5 py-2 text-[11.5px]">
                          {t.ok ? (
                            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-pine" strokeWidth={1.9} />
                          ) : (
                            <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brick" strokeWidth={1.9} />
                          )}
                          <div className="min-w-0 flex-1">
                            <p className="font-semibold text-ink">{t.label}</p>
                            {t.detail && <p className="mt-0.5 text-[10.5px] leading-snug text-ink-subtle">{t.detail}</p>}
                          </div>
                          <span className={`font-mono text-[9px] font-bold ${t.ok ? "text-pine" : "text-brick"}`}>{t.status}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>

            {/* Actions */}
            <div className="mt-6 flex flex-wrap items-center gap-2.5">
              <button
                onClick={handleHoldAlert}
                disabled={busyAction === "hold"}
                className="inline-flex items-center gap-2 rounded-xl bg-copper px-5 py-3 text-[13px] font-bold text-white shadow-copper transition hover:bg-[#AB4E28] active:scale-[0.985] disabled:opacity-60"
              >
                {busyAction === "hold" ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <ShieldAlert className="h-4 w-4" strokeWidth={1.9} />
                )}
                Hold &amp; alert supplier
              </button>
              <button
                onClick={() => setShowTrail((v) => !v)}
                className="inline-flex items-center gap-2 rounded-xl border border-border bg-white px-5 py-3 text-[13px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas"
              >
                {showTrail ? "Hide audit trail" : "View audit trail"}
              </button>
              <Link href="/approvals" className="ml-auto inline-flex items-center gap-1 text-[12px] font-bold text-pine hover:underline">
                Open approval queue →
              </Link>
            </div>
            <p className="mt-3 flex items-center gap-1.5 text-[10.5px] text-ink-subtle">
              <ShieldMark size={13} />
              Deterministic Python checks run before any AI extraction. Nothing is dispatched without a human click.
            </p>
          </div>
        </div>
      </div>

      <NewInvoiceDialog
        open={newInvoiceOpen}
        onClose={() => setNewInvoiceOpen(false)}
        onCreated={handleInvoiceCreated}
      />
      <ToastStack toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
