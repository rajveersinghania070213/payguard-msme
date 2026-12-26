"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  Building2,
  Check,
  ChevronDown,
  ClipboardCopy,
  ClipboardList,
  FileCheck2,
  FileText,
  ReceiptText,
  Truck,
  Upload,
  X,
} from "lucide-react";
import type { CaseDetail, DocumentItem, ParsedDocument, ParsedLineItem, ParsedParty } from "@/lib/types";
import { docTypeLabel, formatInr, formatQty, shortHash } from "@/lib/format";
import { Badge, EmptyBlock, SectionCard, Spinner, cn } from "../ui";

const DOC_ICONS: Record<string, typeof FileText> = {
  PO: ClipboardList,
  CHALLAN_GRN: Truck,
  CHALLAN: Truck,
  EWAY_BILL: FileCheck2,
  TAX_INVOICE: ReceiptText,
  OTHER: FileText,
};

const MONEY_KEYS = new Set(["taxable_value", "cgst", "sgst", "igst", "total_value"]);
const DATE_KEYS = new Set([
  "po_date",
  "challan_date",
  "grn_date",
  "generated_date",
  "valid_until",
  "invoice_date",
]);
const BOOL_KEYS = new Set(["has_written_agreement", "signed", "stamp_present", "reverse_charge"]);
const LONG_TEXT_KEYS = new Set(["declaration", "payment_terms", "bank_details", "remarks", "ship_to", "delivery_destination"]);

const FIELD_LABELS: Record<string, string> = {
  po_number: "PO Number",
  po_date: "PO Date",
  challan_number: "Challan Number",
  challan_date: "Challan Date",
  grn_number: "GRN Number",
  grn_date: "GRN Date",
  grn_posted: "GRN Posted",
  received_by: "Received By",
  signed: "Receiver Signature",
  stamp_present: "Plant Stamp",
  remarks: "Remarks",
  eway_bill_number: "E-Way Bill Number",
  generated_date: "Generated Date",
  valid_until: "Valid Until",
  from_gstin: "From GSTIN",
  to_gstin: "To GSTIN",
  transporter_name: "Transporter",
  vehicle_number: "Vehicle Number",
  distance_km: "Distance (km)",
  invoice_number: "Invoice Number",
  invoice_date: "Invoice Date",
  place_of_supply: "Place of Supply",
  taxable_value: "Taxable Value",
  cgst: "CGST",
  sgst: "SGST",
  igst: "IGST",
  total_value: "Total Value",
  total_quantity: "Total Quantity",
  credit_days: "Credit Days",
  payment_terms: "Payment Terms",
  delivery_destination: "Delivery Destination",
  has_written_agreement: "Written Credit Agreement",
  declaration: "Declaration",
  bank_details: "Bank Details",
  reverse_charge: "Reverse Charge",
  ship_to: "Ship To",
};

function fieldLabel(key: string): string {
  if (FIELD_LABELS[key]) return FIELD_LABELS[key];
  return key
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .replace(/\bGstin\b/g, "GSTIN")
    .replace(/\bHsn\b/g, "HSN")
    .replace(/\bPo\b/g, "PO")
    .replace(/\bGrn\b/g, "GRN")
    .replace(/\bEway\b/g, "E-Way")
    .replace(/\bGst\b/g, "GST")
    .replace(/\bIgst\b/g, "IGST")
    .replace(/\bCgst\b/g, "CGST")
    .replace(/\bSgst\b/g, "SGST")
    .replace(/\bUdyam\b/g, "Udyam");
}

function isoToIndian(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  return `${m[3]}-${m[2]}-${m[1]}`;
}

function extractionLabel(method: string | null | undefined): string {
  if (!method) return "Not extracted";
  const m = method.toLowerCase();
  if (m.includes("gemini")) return "Gemini multimodal";
  if (m.includes("ollama") || m.includes("litellm")) return "Local Ollama (LiteLLM)";
  if (m.includes("rapidocr") || m.includes("local_ocr")) return "Local OCR (RapidOCR)";
  if (m.includes("heuristic") || m.includes("label")) return "Deterministic parser";
  if (m.includes("pdf")) return "PDF text parser";
  return method;
}

function isLiveExtraction(method: string | null | undefined): boolean {
  if (!method) return false;
  const m = method.toLowerCase();
  return m.includes("gemini") || m.includes("ollama") || m.includes("litellm");
}

function renderFieldValue(key: string, value: unknown) {
  if (value === null || value === undefined || value === "") {
    return <span className="text-slate-300">—</span>;
  }
  if (typeof value === "boolean" || BOOL_KEYS.has(key)) {
    const truthy = value === true || String(value).toLowerCase() === "true" || value === "yes";
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset",
          truthy ? "bg-emerald-50 text-emerald-700 ring-emerald-200" : "bg-slate-100 text-slate-600 ring-slate-200",
        )}
      >
        {truthy ? <Check className="h-3 w-3" /> : <X className="h-3 w-3" />}
        {truthy ? "Yes" : "No"}
      </span>
    );
  }
  if (MONEY_KEYS.has(key) && typeof value === "number") {
    return <span className="font-semibold tabular text-slate-900">{formatInr(value)}</span>;
  }
  if (DATE_KEYS.has(key) && typeof value === "string") {
    return <span className="tabular">{isoToIndian(value)}</span>;
  }
  if (key === "credit_days") return <span>{String(value)} days</span>;
  if (key === "distance_km") return <span>{String(value)} km</span>;
  if (key === "place_of_supply") return <span className="font-mono">{String(value)}</span>;
  if (key === "from_gstin" || key === "to_gstin") return <span className="font-mono text-[12px]">{String(value)}</span>;
  if (typeof value === "number") return <span className="tabular">{value.toLocaleString("en-IN")}</span>;
  if (typeof value === "string") return <span>{value}</span>;
  return <span className="font-mono text-[11.5px]">{JSON.stringify(value)}</span>;
}

function PartyCard({ role, party }: { role: string; party: ParsedParty }) {
  const items: [string, string | undefined][] = [
    ["Name", party.name],
    ["GSTIN", party.gstin],
    ["State code", party.state_code],
    ["Udyam No.", party.udyam_number],
    ["Udyam reg. on", party.udyam_registered_on ? isoToIndian(party.udyam_registered_on) : undefined],
    ["Email", party.email],
    ["Phone", party.phone],
    ["Address", party.address],
  ];
  const visible = items.filter(([, v]) => v !== undefined && v !== null && v !== "");
  if (!visible.length) return null;
  return (
    <div className="rounded-xl border border-slate-200/80 bg-white p-3">
      <div className="mb-2 flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.08em] text-slate-500">
        <Building2 className="h-3 w-3" /> {role}
      </div>
      <dl className="grid grid-cols-1 gap-x-4 gap-y-1.5 sm:grid-cols-2">
        {visible.map(([label, val]) => (
          <div key={label} className={cn(label === "Address" && "sm:col-span-2")}>
            <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">{label}</dt>
            <dd className={cn("text-[12px] text-slate-800", (label === "GSTIN" || label === "Udyam No.") && "font-mono text-[11.5px]")}>
              {val}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function LineItemsTable({ items }: { items: ParsedLineItem[] }) {
  if (!items?.length) return null;
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200/80">
      <table className="w-full min-w-[540px] border-collapse text-left text-[11.5px]">
        <thead className="bg-slate-50 text-[10px] font-bold uppercase tracking-wide text-slate-500">
          <tr>
            <th className="px-3 py-2">#</th>
            <th className="px-3 py-2">Description</th>
            <th className="px-3 py-2">HSN</th>
            <th className="px-3 py-2 text-right">Qty</th>
            <th className="px-3 py-2 text-right">Rate</th>
            <th className="px-3 py-2 text-right">Taxable</th>
            <th className="px-3 py-2 text-right">GST</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {items.map((ln, idx) => (
            <tr key={idx} className="align-top">
              <td className="px-3 py-2 text-slate-400">{idx + 1}</td>
              <td className="px-3 py-2 font-medium text-slate-800">{ln.description || "—"}</td>
              <td className="px-3 py-2 font-mono text-[11px] text-slate-600">{ln.hsn_code || "—"}</td>
              <td className="px-3 py-2 text-right tabular">
                {formatQty(ln.quantity)} <span className="text-[10px] text-slate-400">{ln.uom || ""}</span>
              </td>
              <td className="px-3 py-2 text-right tabular">{formatInr(ln.unit_rate)}</td>
              <td className="px-3 py-2 text-right font-semibold tabular">{formatInr(ln.taxable_value)}</td>
              <td className="px-3 py-2 text-right tabular">{ln.gst_rate != null ? `${ln.gst_rate}%` : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ParsedDocView({ doc, parsed }: { doc: DocumentItem; parsed: ParsedDocument | null }) {
  const [copied, setCopied] = useState(false);
  const data = parsed || doc.parsed || {};
  const entries = useMemo(() => {
    const skip = new Set(["doc_type", "line_items", "supplier", "buyer"]);
    const allKeys = Object.keys(data).filter((k) => !skip.has(k) && data[k] !== null && data[k] !== undefined);
    const known = Object.keys(FIELD_LABELS).filter((k) => allKeys.includes(k));
    const extra = allKeys.filter((k) => !FIELD_LABELS[k]);
    return [...known, ...extra];
  }, [data]);

  const lineItems = (Array.isArray(data.line_items) ? data.line_items : []) as ParsedLineItem[];
  const supplier = (data.supplier || null) as ParsedParty | null;
  const buyer = (data.buyer || null) as ParsedParty | null;

  async function copyHash() {
    try {
      await navigator.clipboard.writeText(doc.sha256);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable */
    }
  }

  const Icon = DOC_ICONS[doc.doc_type] || FileText;

  return (
    <div className="space-y-3.5">
      <div className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-slate-200/80 bg-slate-50/60 px-3.5 py-3">
        <div className="flex min-w-0 items-start gap-2.5">
          <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-emerald-300">
            <Icon className="h-4 w-4" />
          </span>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[13px] font-bold text-slate-900">{docTypeLabel(doc.doc_type)}</span>
              <Badge
                className={cn(
                  "ring-1 ring-inset",
                  isLiveExtraction(doc.extraction_method)
                    ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                    : "bg-slate-100 text-slate-600 ring-slate-200",
                )}
              >
                {extractionLabel(doc.extraction_method)}
              </Badge>
              {doc.extraction_confidence != null ? (
                <span className="text-[10.5px] font-medium text-slate-500">
                  confidence {(doc.extraction_confidence * 100).toFixed(0)}%
                </span>
              ) : null}
            </div>
            <p className="mt-0.5 truncate text-[11.5px] text-slate-500">
              {doc.file_name} · {doc.mime_type} · source {doc.source}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={copyHash}
          className="inline-flex max-w-full items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2 py-1 font-mono text-[10px] text-slate-500 transition hover:border-slate-300 hover:text-slate-700"
          title={`SHA-256: ${doc.sha256}`}
        >
          <ClipboardCopy className="h-3 w-3 shrink-0" />
          <span className="truncate">sha256:{shortHash(doc.sha256, 14)}</span>
          {copied ? <span className="font-sans font-semibold text-emerald-600">Copied</span> : null}
        </button>
      </div>

      {entries.length > 0 ? (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {entries.map((key) => {
            const value = data[key];
            const isLong = LONG_TEXT_KEYS.has(key) || (typeof value === "string" && value.length > 80);
            return (
              <div
                key={key}
                className={cn(
                  "rounded-xl border border-slate-200/70 bg-white px-3 py-2",
                  isLong && "sm:col-span-2",
                )}
              >
                <div className="text-[10px] font-bold uppercase tracking-[0.07em] text-slate-400">
                  {fieldLabel(key)}
                </div>
                <div className="mt-0.5 break-words text-[12.5px] leading-5 text-slate-800">
                  {renderFieldValue(key, value)}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <p className="rounded-xl border border-dashed border-slate-200 px-3 py-4 text-center text-xs text-slate-500">
          No structured fields extracted yet — run ingestion to parse this document.
        </p>
      )}

      {supplier || buyer ? (
        <div className="grid grid-cols-1 gap-2 lg:grid-cols-2">
          {supplier ? <PartyCard role="Supplier / Seller" party={supplier} /> : null}
          {buyer ? <PartyCard role="Buyer / Recipient" party={buyer} /> : null}
        </div>
      ) : null}

      {lineItems.length > 0 ? (
        <div>
          <div className="mb-1.5 text-[10.5px] font-bold uppercase tracking-[0.08em] text-slate-500">
            Line items ({lineItems.length})
          </div>
          <LineItemsTable items={lineItems} />
        </div>
      ) : null}

      {doc.raw_text ? (
        <details className="group rounded-xl border border-slate-200/80 bg-slate-950 text-slate-200">
          <summary className="flex cursor-pointer list-none items-center justify-between px-3.5 py-2.5 text-[11.5px] font-semibold text-slate-200">
            <span className="inline-flex items-center gap-1.5">
              <FileText className="h-3.5 w-3.5 text-emerald-300" /> Raw document text
            </span>
            <ChevronDown className="h-3.5 w-3.5 transition group-open:rotate-180" />
          </summary>
          <pre className="max-h-72 overflow-auto whitespace-pre-wrap border-t border-white/10 px-3.5 py-3 font-mono text-[10.5px] leading-5 text-slate-300">
            {doc.raw_text}
          </pre>
        </details>
      ) : null}
    </div>
  );
}

export function DocumentReview({
  detail,
  onUpload,
  uploading,
}: {
  detail: CaseDetail;
  onUpload: (files: File[], docType: string | undefined, ingest: boolean) => Promise<boolean>;
  uploading: boolean;
}) {
  const docs = detail.documents || [];
  const [selectedId, setSelectedId] = useState<number | null>(docs[0]?.id ?? null);
  const [files, setFiles] = useState<File[]>([]);
  const [docType, setDocType] = useState("");
  const [ingestAfter, setIngestAfter] = useState(true);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!docs.length) {
      setSelectedId(null);
      return;
    }
    if (selectedId == null || !docs.some((d) => d.id === selectedId)) {
      setSelectedId(docs[0].id);
    }
  }, [docs, selectedId]);

  const selected = docs.find((d) => d.id === selectedId) || docs[0] || null;
  const parsedKeyByType: Record<string, keyof CaseDetail["parsed"]> = {
    PO: "po",
    CHALLAN_GRN: "challan",
    CHALLAN: "challan",
    EWAY_BILL: "eway_bill",
    TAX_INVOICE: "invoice",
  };
  const parsedForSelected =
    selected != null
      ? (detail.parsed[parsedKeyByType[selected.doc_type]] as ParsedDocument | null) ||
        (selected.parsed as ParsedDocument | null)
      : null;

  async function handleUpload() {
    if (!files.length) return;
    const ok = await onUpload(files, files.length === 1 && docType ? docType : undefined, ingestAfter);
    if (ok) {
      setFiles([]);
      setDocType("");
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  return (
    <SectionCard
      title="Document Review"
      subtitle="Parsed fields from PO, GRN-stamped challan, E-way bill and tax invoice — every field machine-extracted"
      icon={<FileText className="h-4 w-4" />}
      bodyClassName="p-4 sm:p-5"
      actions={
        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10.5px] font-semibold text-slate-600 ring-1 ring-inset ring-slate-200">
          {docs.length} document{docs.length === 1 ? "" : "s"}
        </span>
      }
    >
      {docs.length === 0 ? (
        <EmptyBlock
          icon={<FileText className="h-7 w-7" />}
          title="No documents attached"
          hint="Upload the PO, delivery challan/GRN, E-way bill and tax invoice below — or seed the demo fixtures from the pipeline."
        />
      ) : (
        <>
          {/* Document tabs */}
          <div className="no-scrollbar -mx-1 mb-4 flex gap-2 overflow-x-auto px-1 pb-1">
            {docs.map((d) => {
              const Icon = DOC_ICONS[d.doc_type] || FileText;
              const active = selected?.id === d.id;
              return (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => setSelectedId(d.id)}
                  className={cn(
                    "flex min-w-[150px] max-w-[220px] shrink-0 items-center gap-2 rounded-xl border px-3 py-2 text-left transition",
                    active
                      ? "border-emerald-300 bg-emerald-50/70 shadow-sm ring-1 ring-emerald-200"
                      : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50",
                  )}
                >
                  <span
                    className={cn(
                      "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg",
                      active ? "bg-emerald-600 text-white" : "bg-slate-100 text-slate-500",
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" />
                  </span>
                  <span className="min-w-0">
                    <span className={cn("block truncate text-[11.5px] font-bold", active ? "text-emerald-900" : "text-slate-800")}>
                      {docTypeLabel(d.doc_type)}
                    </span>
                    <span className="block truncate text-[10px] text-slate-500">{d.file_name}</span>
                  </span>
                </button>
              );
            })}
          </div>

          {selected ? <ParsedDocView key={selected.id} doc={selected} parsed={parsedForSelected} /> : null}
        </>
      )}

      {/* Upload */}
      <div className="mt-5 rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-[12px] font-semibold text-slate-800">Upload or replace documents</p>
            <p className="mt-0.5 text-[10.5px] text-slate-500">
              Re-uploading the same type (PO / Challan-GRN / E-way bill / Tax invoice) replaces it and re-runs the firewall.
            </p>
          </div>
          <label className="btn btn-ghost cursor-pointer">
            <Upload className="h-3.5 w-3.5" />
            Choose files
            <input
              ref={inputRef}
              type="file"
              multiple
              className="hidden"
              onChange={(e) => setFiles(Array.from(e.target.files || []))}
            />
          </label>
        </div>
        {files.length > 0 ? (
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {files.map((f, i) => (
              <span
                key={`${f.name}-${i}`}
                className="inline-flex items-center gap-1 rounded-lg bg-white px-2 py-1 text-[10.5px] font-medium text-slate-700 ring-1 ring-inset ring-slate-200"
              >
                {f.name} <span className="text-slate-400">({Math.max(1, Math.round(f.size / 1024))} KB)</span>
              </span>
            ))}
          </div>
        ) : null}
        <div className="mt-3 flex flex-wrap items-end gap-2.5">
          <div className="w-full sm:w-44">
            <label className="label" htmlFor="upload-doc-type">
              Document type
            </label>
            <select
              id="upload-doc-type"
              className="input"
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              disabled={files.length > 1}
              title={files.length > 1 ? "Auto-detected per file when uploading multiple documents" : undefined}
            >
              <option value="">Auto-detect</option>
              <option value="PO">Purchase Order</option>
              <option value="CHALLAN_GRN">Delivery Challan / GRN</option>
              <option value="EWAY_BILL">E-Way Bill</option>
              <option value="TAX_INVOICE">Tax Invoice</option>
              <option value="OTHER">Other</option>
            </select>
          </div>
          <label className="flex items-center gap-2 pb-2 text-[11.5px] font-medium text-slate-600">
            <input
              type="checkbox"
              checked={ingestAfter}
              onChange={(e) => setIngestAfter(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-slate-300 accent-emerald-600"
            />
            Run ingestion + 3-way match after upload
          </label>
          <button
            type="button"
            onClick={handleUpload}
            disabled={!files.length || uploading}
            className="btn btn-dark ml-auto"
          >
            {uploading ? <Spinner className="h-3.5 w-3.5" /> : <Upload className="h-3.5 w-3.5" />}
            {uploading ? "Uploading…" : "Upload"}
          </button>
        </div>
      </div>
    </SectionCard>
  );
}
