"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { AnimatePresence, motion } from "motion/react";
import { FileUp, Loader2, Plus, ShieldCheck, X } from "lucide-react";
import { useAuth } from "@/components/auth/AuthProvider";
import { api } from "@/lib/api";
import { errorMessage } from "@/lib/format";

export interface NewInvoiceCreatedInfo {
  uploaded: number;
  ingestVerdict: string | null;
  uploadError: string | null;
}

interface NewInvoiceDialogProps {
  open: boolean;
  onClose: () => void;
  onCreated: (caseId: number, info: NewInvoiceCreatedInfo) => void;
}

const INPUT_CLS =
  "h-10 w-full rounded-xl border border-border bg-white px-3 text-[12.5px] text-ink outline-none transition placeholder:text-ink-subtle focus:border-pine/45 focus:ring-2 focus:ring-pine/10";
const LABEL_CLS = "font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-ink-subtle";

/**
 * Create a private invoice case inside the signed-in user's workspace. Documents are optional:
 * when attached they are uploaded to the new case and the deterministic 3-way match runs immediately.
 */
export function NewInvoiceDialog({ open, onClose, onCreated }: NewInvoiceDialogProps) {
  const { user } = useAuth();
  const formId = useId();
  const fileRef = useRef<HTMLInputElement>(null);
  const [supplierName, setSupplierName] = useState("");
  const [gstin, setGstin] = useState("");
  const [udyam, setUdyam] = useState("");
  const [buyerName, setBuyerName] = useState("");
  const [buyerEmail, setBuyerEmail] = useState("");
  const [buyerPhone, setBuyerPhone] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [poNumber, setPoNumber] = useState("");
  const [creditDays, setCreditDays] = useState("45");
  const [writtenAgreement, setWrittenAgreement] = useState(true);
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setSupplierName(user.company || "");
    setGstin("");
    setUdyam("");
    setBuyerName("");
    setBuyerEmail("");
    setBuyerPhone("");
    setInvoiceNumber("");
    setPoNumber("");
    setCreditDays("45");
    setWrittenAgreement(true);
    setFiles([]);
    setError(null);
    setBusy(false);
  }, [open, user.company]);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !busy) onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy, onClose]);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setError(null);
    const supplier = supplierName.trim();
    const buyer = buyerName.trim();
    if (supplier.length < 2) {
      setError("Enter your MSME / supplier name (who raised the invoice).");
      return;
    }
    if (buyer.length < 2) {
      setError("Enter the corporate buyer's name as it appears on the purchase order.");
      return;
    }
    if (!invoiceNumber.trim()) {
      setError("Enter the tax invoice number so PayGuard can match it against buyer replies.");
      return;
    }
    const days = Number(creditDays);
    if (!Number.isFinite(days) || days < 1 || days > 365) {
      setError("Credit days must be a number between 1 and 365.");
      return;
    }

    setBusy(true);
    try {
      const created = await api.createCase({
        supplier: {
          name: supplier,
          ...(gstin.trim() ? { gstin: gstin.trim().toUpperCase() } : {}),
          ...(udyam.trim() ? { udyam_number: udyam.trim().toUpperCase() } : {}),
        },
        buyer: {
          name: buyer,
          ...(buyerEmail.trim() ? { ap_email: buyerEmail.trim() } : {}),
          ...(buyerPhone.trim() ? { ap_whatsapp: buyerPhone.trim() } : {}),
          credit_days: Math.round(days),
        },
        invoice_number: invoiceNumber.trim(),
        ...(poNumber.trim() ? { po_number: poNumber.trim() } : {}),
        credit_days: Math.round(days),
        has_written_agreement: writtenAgreement,
      });
      const caseId = created.case.id;
      let uploaded = 0;
      let ingestVerdict: string | null = null;
      let uploadError: string | null = null;
      if (files.length) {
        try {
          const up = await api.uploadDocuments(caseId, files, { ingest: true });
          uploaded = up.uploaded.length;
          ingestVerdict = up.ingest?.verdict ?? null;
        } catch (err) {
          uploadError = errorMessage(err);
        }
      }
      onCreated(caseId, { uploaded, ingestVerdict, uploadError });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          key="new-invoice"
          className="fixed inset-0 z-[70] flex items-start justify-center overflow-y-auto bg-petrol/50 px-4 py-8 backdrop-blur-[2px] sm:items-center"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.16 }}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !busy) onClose();
          }}
        >
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-labelledby={`${formId}-title`}
            data-testid="new-invoice-dialog"
            initial={{ opacity: 0, y: 16, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 10, scale: 0.98 }}
            transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
            className="relative w-full max-w-[640px] overflow-hidden rounded-2xl border border-border bg-surface shadow-float"
          >
            <span aria-hidden="true" className="absolute inset-x-0 top-0 h-1 bg-[linear-gradient(90deg,#0C353C_0%,#146664_50%,#C25E32_100%)]" />
            <div className="flex items-start justify-between gap-4 px-5 pb-3 pt-5 sm:px-6">
              <div className="flex items-start gap-3">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-pine-soft text-pine">
                  <ShieldCheck className="h-[18px] w-[18px]" strokeWidth={1.8} />
                </span>
                <div>
                  <h2 id={`${formId}-title`} className="font-display text-[19px] font-bold tracking-[-0.02em] text-petrol">
                    Add an invoice to your workspace
                  </h2>
                  <p className="mt-0.5 text-[12px] leading-relaxed text-ink-muted">
                    Only your workspace can see this case. Attach the PO, GRN and tax invoice to run the 3-way match and
                    start the MSMED §15 clock.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={onClose}
                disabled={busy}
                aria-label="Close"
                className="rounded-lg p-1.5 text-ink-subtle transition hover:bg-canvas hover:text-petrol disabled:opacity-50"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="space-y-4 px-5 pb-5 sm:px-6 sm:pb-6" noValidate>
              {error ? (
                <p role="alert" className="rounded-xl border border-brick/25 bg-brick-soft px-3.5 py-2.5 text-[12px] font-medium leading-relaxed text-brick">
                  {error}
                </p>
              ) : null}

              <fieldset className="space-y-2.5">
                <legend className={LABEL_CLS}>Your MSME (supplier)</legend>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <label className="block sm:col-span-2">
                    <span className="sr-only">Supplier name</span>
                    <input
                      id="ni-supplier"
                      value={supplierName}
                      onChange={(e) => setSupplierName(e.target.value)}
                      placeholder="Supplier / MSME name *"
                      className={INPUT_CLS}
                      autoComplete="organization"
                      disabled={busy}
                    />
                  </label>
                  <input
                    id="ni-supplier-gstin"
                    value={gstin}
                    onChange={(e) => setGstin(e.target.value)}
                    placeholder="Supplier GSTIN (optional)"
                    className={`${INPUT_CLS} font-mono uppercase`}
                    maxLength={15}
                    disabled={busy}
                    aria-label="Supplier GSTIN"
                  />
                  <input
                    id="ni-udyam"
                    value={udyam}
                    onChange={(e) => setUdyam(e.target.value)}
                    placeholder="Udyam registration no. (optional)"
                    className={`${INPUT_CLS} font-mono uppercase`}
                    disabled={busy}
                    aria-label="Udyam registration number"
                  />
                </div>
              </fieldset>

              <fieldset className="space-y-2.5">
                <legend className={LABEL_CLS}>Corporate buyer</legend>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <input
                    id="ni-buyer"
                    value={buyerName}
                    onChange={(e) => setBuyerName(e.target.value)}
                    placeholder="Buyer company name *"
                    className={`${INPUT_CLS} sm:col-span-2`}
                    disabled={busy}
                    aria-label="Buyer company name"
                  />
                  <input
                    id="ni-buyer-email"
                    type="email"
                    value={buyerEmail}
                    onChange={(e) => setBuyerEmail(e.target.value)}
                    placeholder="Buyer AP email (optional)"
                    className={INPUT_CLS}
                    disabled={busy}
                    aria-label="Buyer accounts payable email"
                  />
                  <input
                    id="ni-buyer-phone"
                    value={buyerPhone}
                    onChange={(e) => setBuyerPhone(e.target.value)}
                    placeholder="Buyer WhatsApp no. (optional)"
                    className={`${INPUT_CLS} font-mono`}
                    disabled={busy}
                    aria-label="Buyer WhatsApp number"
                  />
                </div>
              </fieldset>

              <fieldset className="space-y-2.5">
                <legend className={LABEL_CLS}>Invoice &amp; MSMED terms</legend>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                  <input
                    id="ni-invoice"
                    value={invoiceNumber}
                    onChange={(e) => setInvoiceNumber(e.target.value)}
                    placeholder="Invoice number *"
                    className={`${INPUT_CLS} font-mono sm:col-span-1`}
                    disabled={busy}
                    aria-label="Invoice number"
                  />
                  <input
                    id="ni-po"
                    value={poNumber}
                    onChange={(e) => setPoNumber(e.target.value)}
                    placeholder="PO number (optional)"
                    className={`${INPUT_CLS} font-mono`}
                    disabled={busy}
                    aria-label="Purchase order number"
                  />
                  <label className="flex items-center gap-2">
                    <span className="sr-only">Credit days</span>
                    <input
                      id="ni-credit-days"
                      type="number"
                      min={1}
                      max={365}
                      value={creditDays}
                      onChange={(e) => setCreditDays(e.target.value)}
                      className={`${INPUT_CLS} font-mono tabular-nums`}
                      disabled={busy}
                      aria-label="Agreed credit days"
                    />
                    <span className="whitespace-nowrap text-[11px] font-semibold text-ink-muted">credit days</span>
                  </label>
                </div>
                <label className="flex items-center gap-2 text-[11.5px] text-ink-muted">
                  <input
                    id="ni-written-agreement"
                    type="checkbox"
                    checked={writtenAgreement}
                    onChange={(e) => setWrittenAgreement(e.target.checked)}
                    className="h-3.5 w-3.5 accent-pine"
                    disabled={busy}
                  />
                  Written agreement exists (45-day MSMED cap; otherwise 15 days)
                </label>
              </fieldset>

              <div className="rounded-xl border border-dashed border-pine/35 bg-canvas/50 px-3.5 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-[12px] font-bold text-petrol">
                      Documents <span className="font-normal text-ink-subtle">· optional, run the 3-way match right away</span>
                    </p>
                    <p className="mt-0.5 truncate text-[10.5px] text-ink-subtle">
                      {files.length
                        ? files.map((f) => f.name).join(", ")
                        : "PO, GRN / delivery challan, e-way bill, tax invoice — PDF, image or .txt"}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => fileRef.current?.click()}
                    disabled={busy}
                    className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-border bg-white px-2.5 text-[11.5px] font-semibold text-petrol transition hover:border-pine/40 disabled:opacity-60"
                  >
                    <FileUp className="h-3.5 w-3.5" strokeWidth={1.8} />
                    Choose files
                  </button>
                  <input
                    ref={fileRef}
                    id="ni-files"
                    type="file"
                    multiple
                    accept=".pdf,.png,.jpg,.jpeg,.txt"
                    className="hidden"
                    onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={onClose}
                  disabled={busy}
                  className="h-10 rounded-xl border border-border bg-white px-4 text-[12.5px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas disabled:opacity-60"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={busy}
                  className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-pine-dark px-5 text-[12.5px] font-bold text-white shadow-[0_8px_20px_rgba(14,77,74,0.22)] transition hover:bg-petrol disabled:opacity-60"
                >
                  {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" strokeWidth={2} />}
                  {busy ? (files.length ? "Creating & running 3-way match…" : "Creating case…") : "Create invoice case"}
                </button>
              </div>
            </form>
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
