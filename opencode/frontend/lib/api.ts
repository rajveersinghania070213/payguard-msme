// Typed API client for the PayGuard MSME FastAPI backend.
//
// Every request carries the signed-in user's Supabase access token as a Bearer header so the
// backend can resolve the caller's private workspace. On a 401 we broadcast `payguard:unauthorized`
// so AuthProvider can return the user to the sign-in screen.

import { getSupabaseBrowserClient } from "./supabase/client";
import type {
  ActivityResponse,
  AnalyzeReplyResponse,
  ApprovalsResponse,
  ApproveResponse,
  AutomationStatus,
  CaseDetail,
  CsvImportResponse,
  Dashboard,
  Draft,
  FixtureMeta,
  FollowupResponse,
  FollowupScanResponse,
  Health,
  ImapPollResponse,
  IngestResponse,
  IntegrationsOverview,
  RejectResponse,
  SeedResponse,
  SimulateResponse,
  SyncResponse,
  UploadResponse,
  WhatsappLinkResponse,
  WorkspaceInfo,
} from "./types";

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

export const UNAUTHORIZED_EVENT = "payguard:unauthorized";

export function absoluteApiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_BASE}${path.startsWith("/") ? "" : "/"}${path}`;
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(message: string, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = message;
  }
}

/** Current Supabase access token for the signed-in browser session (null when signed out). */
export async function getAccessToken(): Promise<string | null> {
  if (typeof window === "undefined") return null;
  try {
    const supabase = getSupabaseBrowserClient();
    if (!supabase) return null;
    const { data } = await supabase.auth.getSession();
    return data.session?.access_token ?? null;
  } catch {
    return null;
  }
}

function notifyUnauthorized() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  }
}

async function buildHeaders(init: RequestInit | undefined, accept: string): Promise<Headers> {
  const headers = new Headers(init?.headers || {});
  if (!headers.has("Accept")) headers.set("Accept", accept);
  const isForm = typeof FormData !== "undefined" && init?.body instanceof FormData;
  if (!isForm && init?.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!headers.has("Authorization")) {
    const token = await getAccessToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }
  return headers;
}

function extractErrorDetail(payload: unknown, fallback: string): string {
  if (payload == null) return fallback;
  if (typeof payload === "string") return payload || fallback;
  if (typeof payload === "object") {
    const obj = payload as Record<string, unknown>;
    const detail = obj.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      const parts = detail
        .map((item) => {
          if (typeof item === "string") return item;
          if (item && typeof item === "object") {
            const rec = item as Record<string, unknown>;
            const loc = Array.isArray(rec.loc) ? rec.loc.join(".") : "";
            const msg = typeof rec.msg === "string" ? rec.msg : JSON.stringify(rec);
            return loc ? `${loc}: ${msg}` : msg;
          }
          return String(item);
        })
        .filter(Boolean);
      if (parts.length) return parts.join(" · ");
    }
    if (typeof obj.message === "string") return obj.message;
  }
  return fallback;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = await buildHeaders(init, "application/json");

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...init, headers, cache: "no-store" });
  } catch (err) {
    throw new ApiError(
      `Cannot reach the PayGuard backend at ${API_BASE}. Is uvicorn running on port 8000?`,
      0,
    );
  }

  const contentType = res.headers.get("content-type") || "";
  let payload: unknown = null;
  if (contentType.includes("application/json")) {
    try {
      payload = await res.json();
    } catch {
      payload = null;
    }
  } else if (res.status !== 204) {
    try {
      payload = await res.text();
    } catch {
      payload = null;
    }
  }

  if (!res.ok) {
    if (res.status === 401) notifyUnauthorized();
    const fallback =
      res.status === 401
        ? "Your session is invalid or has expired. Sign in again."
        : res.status === 404
          ? "Not found"
          : res.status === 409
            ? "Conflict — this item was already processed"
            : `Request failed (HTTP ${res.status})`;
    throw new ApiError(extractErrorDetail(payload, fallback), res.status);
  }

  return payload as T;
}

export interface DownloadedFile {
  blob: Blob;
  filename: string;
  contentType: string;
}

function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null;
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (utf8?.[1]) {
    try {
      return decodeURIComponent(utf8[1]);
    } catch {
      /* fall through to the plain filename */
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain?.[1]?.trim() || null;
}

/** Fetch a protected file (e.g. evidence pack PDF/JSON) with the Bearer token attached. */
export async function fetchAuthenticatedFile(path: string, fallbackName = "download"): Promise<DownloadedFile> {
  const headers = await buildHeaders(undefined, "*/*");
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { headers, cache: "no-store" });
  } catch {
    throw new ApiError(
      `Cannot reach the PayGuard backend at ${API_BASE}. Is uvicorn running on port 8000?`,
      0,
    );
  }
  if (!res.ok) {
    if (res.status === 401) notifyUnauthorized();
    let payload: unknown = null;
    try {
      payload = await res.json();
    } catch {
      payload = null;
    }
    throw new ApiError(extractErrorDetail(payload, `Download failed (HTTP ${res.status})`), res.status);
  }
  const blob = await res.blob();
  return {
    blob,
    filename: filenameFromDisposition(res.headers.get("content-disposition")) || fallbackName,
    contentType: res.headers.get("content-type") || blob.type || "application/octet-stream",
  };
}

function triggerBlobDownload(url: string, filename: string) {
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/**
 * Open or download the workspace's evidence dossier for a case.
 * Opens the blank tab synchronously (inside the click) before awaiting the authenticated fetch,
 * so popup blockers don't block it, then points that tab at the blob URL.
 */
export async function openEvidencePack(
  caseId: number,
  format: "pdf" | "json" = "pdf",
  mode: "open" | "download" = "open",
): Promise<void> {
  let popup: Window | null = null;
  if (mode === "open") {
    popup = window.open("about:blank", "_blank");
    if (popup) {
      try {
        popup.opener = null;
      } catch {
        /* ignore */
      }
    }
  }
  try {
    const file = await fetchAuthenticatedFile(
      `/api/cases/${caseId}/evidence-pack?format=${format}`,
      `payguard-evidence-case-${caseId}.${format}`,
    );
    const url = URL.createObjectURL(file.blob);
    if (mode === "open" && popup) {
      popup.location.replace(url);
      window.setTimeout(() => URL.revokeObjectURL(url), 120_000);
    } else {
      if (popup) {
        try {
          popup.close();
        } catch {
          /* ignore */
        }
      }
      triggerBlobDownload(url, file.filename);
      window.setTimeout(() => URL.revokeObjectURL(url), 15_000);
    }
  } catch (err) {
    if (popup) {
      try {
        popup.close();
      } catch {
        /* ignore */
      }
    }
    throw err;
  }
}

export interface AnalyzeReplyRequest {
  message?: string;
  channel?: string;
  sender?: string;
  subject?: string;
  received_at?: string;
  draft_clarification?: boolean;
}

export interface DraftFollowupRequest {
  milestone?: string | null;
  channel?: string | null;
  note?: string | null;
}

export interface ApproveRequest {
  subject?: string;
  body?: string;
  approved_by?: string;
}

export interface CreateCaseRequest {
  supplier: {
    name: string;
    gstin?: string;
    state_code?: string;
    udyam_number?: string;
    email?: string;
    phone?: string;
  };
  buyer: {
    name: string;
    gstin?: string;
    state_code?: string;
    ap_email?: string;
    ap_whatsapp?: string;
    credit_days?: number;
  };
  invoice_number?: string;
  po_number?: string;
  credit_days?: number;
  has_written_agreement?: boolean;
}

export const api = {
  health: () => request<Health>("/api/health"),

  workspace: () => request<{ workspace: WorkspaceInfo }>("/api/workspace"),

  dashboard: () => request<Dashboard>("/api/dashboard"),

  fixtures: () => request<{ today: string; fixtures: FixtureMeta[] }>("/api/fixtures"),

  cases: () => request<{ today: string; cases: Dashboard["pipeline"] }>("/api/cases"),

  caseDetail: (id: number) => request<CaseDetail>(`/api/cases/${id}`),

  createCase: (body: CreateCaseRequest) =>
    request<{ case: CaseDetail }>("/api/cases", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  seed: (opts?: { reset?: boolean; ingest?: boolean; live?: boolean | null; fixture_ids?: string[] }) =>
    request<SeedResponse>("/api/seed", {
      method: "POST",
      body: JSON.stringify({
        reset: opts?.reset ?? false,
        ingest: opts?.ingest ?? true,
        live: opts?.live ?? undefined,
        fixture_ids: opts?.fixture_ids,
      }),
    }),

  ingest: (id: number, opts?: { live?: boolean | null; note?: string }) =>
    request<IngestResponse & { case: import("./types").CaseDetail }>(`/api/cases/${id}/ingest`, {
      method: "POST",
      body: JSON.stringify({ live: opts?.live ?? undefined, note: opts?.note ?? null }),
    }),

  analyzeReply: (id: number, body: AnalyzeReplyRequest, live?: boolean | null) => {
    const qs = live === true ? "?live=true" : live === false ? "?live=false" : "";
    return request<AnalyzeReplyResponse>(`/api/cases/${id}/analyze-reply${qs}`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  draftFollowup: (id: number, body: DraftFollowupRequest, live?: boolean | null) => {
    const qs = live === true ? "?live=true" : live === false ? "?live=false" : "";
    return request<FollowupResponse>(`/api/cases/${id}/draft-followup${qs}`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  uploadDocuments: (id: number, files: File[], opts?: { docType?: string; ingest?: boolean }) => {
    const form = new FormData();
    for (const f of files) form.append("files", f, f.name);
    if (opts?.docType) form.append("doc_type", opts.docType);
    form.append("ingest", opts?.ingest === false ? "false" : "true");
    return request<UploadResponse>(`/api/cases/${id}/upload`, { method: "POST", body: form });
  },

  approvals: (status = "PENDING_APPROVAL") =>
    request<ApprovalsResponse>(`/api/approvals?status=${encodeURIComponent(status)}`),

  approve: (draftId: string, body: ApproveRequest) =>
    request<ApproveResponse>(`/api/approvals/${encodeURIComponent(draftId)}/approve`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  reject: (draftId: string, body: { reason?: string }) =>
    request<RejectResponse>(`/api/approvals/${encodeURIComponent(draftId)}/reject`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  integrations: () => request<IntegrationsOverview>("/api/integrations"),

  activity: (limit = 80) => request<ActivityResponse>(`/api/activity?limit=${limit}`),

  syncAccounting: (caseId: number, provider: string) =>
    request<SyncResponse>(`/api/integrations/sync/${caseId}`, {
      method: "POST",
      body: JSON.stringify({ provider }),
    }),

  simulateTimeline: (body: {
    acceptance_date: string;
    credit_days?: number | null;
    has_written_agreement?: boolean;
    as_of?: string | null;
    paid_date?: string | null;
    principal?: number | null;
  }) =>
    request<SimulateResponse>("/api/timeline/simulate", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  orchestrate: (body: { case_id: number; event: string; payload?: Record<string, unknown> }) =>
    request<Record<string, any>>("/api/orchestrate", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // ── Zero-cost edition: wa.me links, CSV inbox, APScheduler automation ──
  whatsappLink: (body: { phone?: string; message?: string; draft_id?: string }) =>
    request<WhatsappLinkResponse>("/api/whatsapp/link", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  automationStatus: () => request<AutomationStatus>("/api/automation/status"),

  followupScan: (body?: {
    today?: string | null;
    milestone?: string | null;
    days?: number | null;
    live?: boolean | null;
    notify_telegram?: boolean;
    force?: boolean;
  }) =>
    request<FollowupScanResponse>("/api/automation/followups/scan", {
      method: "POST",
      body: JSON.stringify(body || {}),
    }),

  imapPoll: (body?: { limit?: number | null; unread_only?: boolean; mark_seen?: boolean; live?: boolean | null }) =>
    request<ImapPollResponse>("/api/automation/imap/poll", {
      method: "POST",
      body: JSON.stringify(body || {}),
    }),

  importCsv: (body?: { directory?: string | null }) =>
    request<CsvImportResponse>("/api/integrations/accounting/import-csv", {
      method: "POST",
      body: JSON.stringify(body || {}),
    }),
};

export function draftIsPending(d: Draft | null | undefined): boolean {
  return !!d && d.status === "PENDING_APPROVAL";
}
