// Shared API response types for the PayGuard MSME frontend.

export interface AiCacheStats {
  enabled?: boolean;
  entries?: number;
  hits?: number;
  misses?: number;
  path?: string;
  [key: string]: unknown;
}

export interface AIInfo {
  /** Raw PAYGUARD_AI_MODE / AI_MODE value: offline | local | gemini_free | auto | live */
  mode: string;
  /** Normalised provider: offline | local | gemini_free */
  provider?: string;
  provider_label?: string;
  live_ai_enabled: boolean;
  fast_model: string;
  reasoning_model: string;
  gemini_fast_model?: string;
  gemini_reasoning_model?: string;
  ollama_fast_model?: string;
  ollama_reasoning_model?: string;
  ollama_api_base?: string;
  ollama_reachable?: boolean | null;
  gemini_key_configured?: boolean;
  framework?: string;
  local_model_route?: string;
  cloud_free_route?: string;
  extraction_sdk?: string;
  cache?: AiCacheStats;
  rate_limit?: {
    retries?: number;
    base_delay_s?: number;
    fast_timeout_ms?: number;
    reasoning_timeout_ms?: number;
    [key: string]: number | undefined;
  };
  free_stack?: string[];
  engine?: string;
}

/** Resolve a normalised AI provider from legacy/new backend payloads. */
export function aiProvider(ai: AIInfo | null | undefined): "offline" | "local" | "gemini_free" {
  if (!ai) return "offline";
  if (ai.provider === "local" || ai.provider === "gemini_free" || ai.provider === "offline") return ai.provider;
  if (ai.mode === "local") return "local";
  if (ai.mode === "gemini_free" || ai.mode === "live" || ai.mode === "auto") {
    if (ai.mode === "auto") return ai.live_ai_enabled && ai.ollama_reachable !== false && !ai.gemini_key_configured ? "local" : "gemini_free";
    return "gemini_free";
  }
  return "offline";
}

export interface StatutoryInfo {
  rbi_bank_rate_pct: number;
  interest_multiple: number;
  statutory_annual_rate_pct?: number;
  msme_cap_days?: number;
  msme_no_agreement_days?: number;
  cap_days?: number;
  no_agreement_days?: number;
  sections?: string;
}

export interface Health {
  status: string;
  app: string;
  version: string;
  date: string;
  ai: AIInfo;
  statutory: StatutoryInfo;
}

export interface CheckItem {
  id: string;
  category: string;
  label: string;
  status: "PASS" | "FAIL" | "WARN" | string;
  expected: string;
  actual: string;
  detail: string;
}

export interface BlockerItem {
  code: string;
  category: string;
  label: string;
  detail: string;
}

export interface LineMatch {
  line_no: number | null;
  hsn_code: string;
  description: string;
  uom: string;
  po_qty: number | null;
  challan_qty: number | null;
  invoice_qty: number | null;
  po_rate: number | null;
  challan_rate: number | null;
  invoice_rate: number | null;
  gst_rate: number | null;
  invoice_gst_rate: number | null;
  invoice_taxable: number | null;
  status: string;
  issues: string[];
}

export interface ComputedTotals {
  tax_structure?: string;
  supplier_gstin?: string;
  supplier_state?: string;
  supplier_state_name?: string;
  place_of_supply?: string;
  place_of_supply_name?: string;
  buyer_gstin?: string;
  po_number?: string;
  invoice_number?: string;
  invoice_date?: string;
  grn_number?: string;
  grn_date?: string;
  po_value?: number;
  po_taxable?: number;
  invoice_value?: number;
  invoice_taxable?: number;
  declared_cgst?: number;
  declared_sgst?: number;
  declared_igst?: number;
  expected_cgst?: number;
  expected_sgst?: number;
  expected_igst?: number;
  expected_tax?: number;
  expected_total?: number;
  invoice_total?: number;
  sum_line_taxable?: number;
  exposure_amount?: number;
  eway_required?: boolean;
  eway_number?: string;
  udyam_number?: string;
  invoice_line_count?: number;
  po_line_count?: number;
  [key: string]: unknown;
}

export interface MatchReport {
  id: number;
  case_id: number;
  verdict: "PASS" | "FAIL" | string;
  summary: string;
  checks: CheckItem[];
  line_matches: LineMatch[];
  blockers: BlockerItem[];
  warnings: BlockerItem[];
  counts: { total: number; passed: number; failed: number; warnings: number };
  computed: ComputedTotals;
  engine_version: string;
  documents_fingerprint: string;
  created_at: string | null;
}

export interface Timeline {
  acceptance_date: string;
  acceptance_date_in: string;
  as_of: string;
  as_of_in: string;
  credit_days_claimed: number | null;
  has_written_agreement: boolean;
  effective_credit_days: number;
  statutory_cap_days: number;
  capped: boolean;
  basis: string;
  basis_note: string;
  due_date: string;
  due_date_in: string;
  statutory_limit_date: string;
  statutory_limit_date_in: string;
  days_to_statutory_limit: number;
  days_since_acceptance: number;
  days_remaining: number;
  days_overdue: number;
  days_late_interest: number;
  status: string;
  is_overdue: boolean;
  interest_eligible: boolean;
  paid_date: string;
  paid_date_in: string;
  section_43bh: { risk_level: string; risk: boolean; note: string };
  section_43bh_risk: "HIGH" | "WATCH" | "CLEARED" | string;
  milestones: Record<string, string>;
  milestones_in: Record<string, string>;
  recommended_milestone: string | null;
  urgency: string;
  msmed_section: string;
  computed_by?: string;
}

export interface Interest {
  principal: number;
  principal_in: string;
  overdue_days: number;
  rbi_bank_rate_pct: number;
  statutory_annual_rate_pct: number;
  monthly_rate_pct: number;
  full_months: number;
  residual_days: number;
  compounding_factor: number;
  interest: number;
  interest_in: string;
  total_payable: number;
  total_payable_in: string;
  as_of?: string;
  formula?: string;
  legal_basis?: string;
  computed_by?: string;
}

export interface SupplierInfo {
  id?: number;
  name: string;
  gstin: string;
  state_code: string;
  state_name?: string;
  udyam_number: string;
  udyam_registered_on: string | null;
  udyam_registered_on_in?: string | null;
  address: string;
  email: string;
  phone: string;
}

export interface BuyerInfo {
  id?: number;
  name: string;
  gstin: string;
  state_code: string;
  state_name?: string;
  ap_email: string;
  ap_whatsapp: string;
  credit_days: number;
  has_written_agreement: boolean;
}

export interface DocumentItem {
  id: number;
  doc_type: string;
  file_name: string;
  mime_type: string;
  source: string;
  sha256: string;
  uploaded_at: string | null;
  extraction_method: string | null;
  extraction_confidence: number | null;
  parsed: Record<string, unknown> | null;
  raw_text?: string;
}

export interface ParsedLineItem {
  description?: string;
  hsn_code?: string;
  quantity?: number;
  uom?: string;
  unit_rate?: number;
  taxable_value?: number;
  gst_rate?: number;
}

export interface ParsedParty {
  name?: string;
  gstin?: string;
  state_code?: string;
  address?: string;
  udyam_number?: string;
  udyam_registered_on?: string;
  email?: string;
  phone?: string;
}

export interface ParsedDocument {
  doc_type?: string;
  line_items?: ParsedLineItem[];
  supplier?: ParsedParty;
  buyer?: ParsedParty;
  [key: string]: unknown;
}

export interface ParsedDocsMap {
  po: ParsedDocument | null;
  challan: ParsedDocument | null;
  eway_bill: ParsedDocument | null;
  invoice: ParsedDocument | null;
}

export interface Dispute {
  id: number;
  case_id: number;
  kind: string;
  source: string | null;
  thread_id: string | null;
  message_id: string | null;
  reason_text: string | null;
  evidence_refs: string[];
  status: string;
  detected_by: string | null;
  created_at: string | null;
}

export interface ThreadMessage {
  id: number;
  case_id: number;
  thread_id: string;
  channel: string;
  direction: "INBOUND" | "OUTBOUND" | string;
  sender: string;
  recipient: string;
  subject: string;
  body: string;
  received_at: string | null;
  extracted: Record<string, unknown> | null;
  processed: boolean;
  created_at: string | null;
}

export interface Draft {
  id?: number;
  draft_id: string;
  case_id: number | string;
  channel: string;
  recipient: string;
  subject: string;
  body: string;
  milestone: string;
  status: "PENDING_APPROVAL" | "SENT" | "REJECTED" | string;
  ai_rationale: string;
  evidence_refs: string[];
  linked_dispute_kind: string | null;
  model_used: string;
  edited_by_human: boolean;
  created_at: string | null;
  approved_at: string | null;
  sent_at: string | null;
  // enriched in API responses
  case_no?: string;
  invoice_number?: string;
  supplier_name?: string;
  buyer_name?: string;
  buyer_ap_email?: string;
  buyer_ap_whatsapp?: string;
  invoice_value?: number;
  invoice_value_in?: string;
  case_status?: string;
  approved_by?: string;
  rejection_reason?: string | null;
  /** Free `https://wa.me/91...?text=...` deep link for WhatsApp drafts (pre- and post-approval). */
  whatsapp_url?: string | null;
  dispatch?: Record<string, unknown> | null;
}

export interface AgentRun {
  id: number;
  case_id: number | null;
  agent_name: string;
  action: string;
  status: string;
  model: string;
  latency_ms: number;
  summary: string;
  details: Record<string, any>;
  created_at: string | null;
  case_no?: string | null;
}

export interface CaseCard {
  id: number;
  case_no: string;
  supplier_id: number;
  buyer_id: number;
  supplier_name: string;
  buyer_name: string;
  invoice_number: string;
  invoice_date: string | null;
  invoice_date_in: string | null;
  po_number: string;
  po_date: string | null;
  po_date_in: string | null;
  taxable_value: number;
  total_value: number;
  total_value_in: string;
  status: string;
  stored_status: string;
  match_verdict: "PASS" | "FAIL" | null;
  blocker_count: number;
  warning_count: number;
  top_blockers: { code: string; label: string; category: string }[];
  grn_number: string;
  grn_date: string | null;
  grn_date_in: string | null;
  grn_missing: boolean;
  eway_bill_number: string;
  sap_booking_id: string;
  dispute: { id: number; kind: string; source: string; reason_text: string | null } | null;
  dispute_kind: string | null;
  acceptance_date: string | null;
  acceptance_date_in: string | null;
  due_date: string | null;
  due_date_in: string | null;
  expected_payment_date: string | null;
  expected_payment_date_in: string | null;
  timeline: Timeline | null;
  interest: Interest | null;
  recommended_milestone: string | null;
  risk_43bh: string | null;
  urgency: string | null;
  pending_drafts: number;
  pending_approval_ids: string[];
  created_at: string | null;
  updated_at: string | null;
  last_agent_run_at: string | null;
}

export interface CaseDetail extends CaseCard {
  supplier: SupplierInfo;
  buyer: BuyerInfo;
  invoice: {
    number: string;
    date: string | null;
    date_in: string | null;
    taxable_value: number;
    taxable_value_in: string;
    total_value: number;
    total_value_in: string;
    credit_days: number;
    has_written_agreement: boolean;
    eway_bill_number: string;
    place_of_supply: string;
    place_of_supply_name: string;
  };
  identifiers: {
    po_number: string;
    po_date: string | null;
    po_date_in: string | null;
    grn_number: string;
    grn_date: string | null;
    grn_date_in: string | null;
    sap_booking_id: string;
    eway_bill_number: string;
    delivery_date: string | null;
    delivery_date_in: string | null;
    acceptance_date: string | null;
    acceptance_date_in: string | null;
    expected_payment_date: string | null;
    expected_payment_date_in: string | null;
    due_date: string | null;
    due_date_in: string | null;
  };
  documents: DocumentItem[];
  parsed: ParsedDocsMap;
  match_report: MatchReport | null;
  disputes: Dispute[];
  open_dispute: Dispute | null;
  threads: ThreadMessage[];
  drafts: Draft[];
  pending_approvals: Draft[];
  agent_runs: AgentRun[];
  evidence_pack_url: string;
  evidence_pack_pdf_url: string;
}

export interface AttentionItem {
  id: number;
  case_no: string;
  supplier_name: string;
  buyer_name: string;
  invoice_number: string;
  invoice_value: number;
  invoice_value_in: string;
  status: string;
  match_verdict: string | null;
  dispute_kind: string | null;
  due_date: string | null;
  due_date_in: string | null;
  days_remaining: number | null;
  days_overdue: number | null;
  risk_43bh: string | null;
  pending_drafts: number;
  reason: string;
}

export interface WorkspaceInfo {
  id: string;
  telegram_code: string;
  email: string;
  name: string;
  company: string;
  role: string;
  created_at: string;
  case_count?: number;
  is_empty?: boolean;
  telegram_start?: string;
  telegram_bot_configured?: boolean;
  csv_inbox_folder?: string;
}

export interface Dashboard {
  as_of: string;
  as_of_in: string;
  generated_at: string;
  total_at_risk: number;
  total_at_risk_in: string;
  total_at_risk_short_in: string;
  blocked_value: number;
  blocked_value_in: string;
  disputed_value: number;
  disputed_value_in: string;
  overdue_value: number;
  overdue_value_in: string;
  cleared_value: number;
  cleared_value_in: string;
  paid_value: number;
  paid_value_in: string;
  missing_grn_count: number;
  open_disputes_count: number;
  pending_approvals_count: number;
  overdue_count: number;
  high_43bh_risk_count: number;
  interest_accrued: number;
  interest_accrued_in: string;
  case_count: number;
  unpaid_count: number;
  status_counts: Record<string, number>;
  verdict_counts: { PASS: number; FAIL: number; PENDING: number };
  statutory: StatutoryInfo;
  ai: AIInfo;
  attention: AttentionItem[];
  pipeline: CaseCard[];
  workspace?: WorkspaceInfo;
}

export interface SeedResponse {
  seeded: CaseCard[];
  dashboard: Dashboard;
}

export interface IngestResponse {
  verdict: string;
  summary: string;
  blocker_codes: string[];
  warnings: BlockerItem[];
  counts: { total: number; passed: number; failed: number; warnings: number } | null;
  mode: string;
  model: string;
  latency_ms: number;
  tool_calls: string[];
  parse_methods: { file_name: string; doc_type: string; method: string; error?: string | null }[];
  final_text: string;
  error: string | null;
  match_report_id: number;
  case?: CaseDetail;
}

export interface ReplyFacts {
  grn_number?: string | null;
  grn_date?: string | null;
  sap_booking_id?: string | null;
  expected_payment_date?: string | null;
  payment_scheduled?: boolean | null;
  invoice_verified?: boolean | null;
  grn_posted?: boolean | null;
  positives?: string[];
  extraction_method?: string | null;
  llm_filled_fields?: string[];
}

export interface AnalysisEvidenceSnippet {
  channel?: string;
  direction?: string;
  sender?: string;
  quote?: string;
  message_id?: string;
  received_at?: string;
  [key: string]: unknown;
}

export interface ReplyAnalysis {
  message_count: number;
  facts: ReplyFacts;
  per_message?: Record<string, any>[];
  dispute_detected: boolean;
  dispute_kind: string | null;
  kinds_found: string[];
  severity: string | null;
  confidence: number | null;
  reason: string;
  summary: string;
  primary_quote: string;
  evidence_snippets: AnalysisEvidenceSnippet[];
  requires_draft: boolean;
  suggested_channel: string | null;
  positive_notes: string[];
  detected_by: string | null;
}

export interface AnalyzeReplyResponse {
  analysis: ReplyAnalysis;
  draft: Draft | null;
  new_drafts: Draft[];
  mode: string;
  model: string;
  latency_ms: number;
  tool_calls: string[];
  final_text: string;
  error: string | null;
  message: Record<string, any> | null;
  status: string;
  case: CaseDetail;
}

export interface FollowupResponse {
  draft: Draft | null;
  mode: string;
  model: string;
  latency_ms: number;
  tool_calls: string[];
  final_text: string;
  error: string | null;
  reused_existing: boolean;
  timeline: Timeline | null;
  case: CaseDetail;
}

export interface ApprovalsResponse {
  status: string;
  approvals: Draft[];
}

export interface ApproveResponse {
  draft: Draft;
  dispatch: {
    status: string;
    provider: string;
    message: string;
    transport?: string | null;
    message_id?: string | null;
    whatsapp_url?: string | null;
    delivery_mode?: string | null;
    [key: string]: unknown;
  };
  outbox_count: number;
  case: CaseDetail | null;
  message: string;
}

export interface RejectResponse {
  draft: Draft;
  result: Record<string, unknown>;
  case: CaseDetail | null;
  message: string;
}

export interface ActivityResponse {
  activity: AgentRun[];
}

export interface AutomationJob {
  id: string;
  name: string;
  next_run_at: string | null;
}

export interface AutomationStatus {
  enabled: boolean;
  running: boolean;
  timezone: string;
  jobs: AutomationJob[];
  planned: {
    imap_inbox_poll: { enabled: boolean; interval_minutes: number };
    daily_followup_scan: {
      enabled: boolean;
      at: string;
      cadence_days: number[];
      cadence: Record<string, string>;
    };
  };
  integrations?: {
    smtp_configured: boolean;
    imap_configured: boolean;
    telegram_configured: boolean;
    tally_enabled: boolean;
    csv_watcher_enabled: boolean;
    ai_mode: string;
    ai_provider: string;
  };
  workspace?: WorkspaceInfo;
  csv_inbox?: string;
  csv_watcher?: {
    enabled: boolean;
    running: boolean;
    directory: string;
    pending_files: number;
    last_run_at: string | null;
    last_error: string | null;
    workspace_id: string | null;
  };
  telegram?: {
    routing_code: string;
    start_command: string;
    bot_configured: boolean;
    hitl_buttons: boolean;
  };
}

export interface IntegrationsOverview {
  communications: {
    name: string;
    transport: string;
    thread_messages: number;
    drafts_total: number;
    drafts_pending: number;
    dispatched: number;
    last_dispatch_at: string | null;
    hitl_guardrail: string;
    cost?: string;
    transports?: {
      email?: {
        send: string;
        smtp_configured: boolean;
        smtp_host?: string | null;
        from_email?: string | null;
      };
      inbox?: { configured: boolean; imap_host?: string | null; poll_minutes: number };
      whatsapp?: { delivery_mode: string; provider: string; configured: boolean; cost: string };
      telegram?: { configured: boolean; bot_configured: boolean; webhook_path: string; hitl_buttons: boolean };
    };
  };
  accounting: {
    name: string;
    transport: string;
    providers: { id: string; name: string }[];
    synced_count: number;
    synced_value: number;
    ledger: {
      synced_count: number;
      total_value?: number;
      by_provider: Record<string, { count: number; total_value: number }>;
    };
    syncs: {
      id: number;
      case_id: number | null;
      provider: string;
      provider_label?: string;
      external_id: string;
      status: string;
      response: Record<string, any>;
      created_at: string | null;
    }[];
    transports?: {
      tally_xml?: { enabled: boolean; url?: string | null; company?: string | null };
      csv_inbox?: { enabled: boolean; directory: string; pending_files: number };
      mock_ledger?: { enabled: boolean };
    };
  };
  automation?: AutomationStatus;
  workspace?: WorkspaceInfo;
  database: { dialect: string; cases: number; scope?: string; workspace_id?: string };
  ai: AIInfo;
  statutory: StatutoryInfo;
}

export interface WhatsappLinkResponse {
  ok: boolean;
  url: string;
  whatsapp_url: string;
  phone: string;
  draft_id: string | null;
  channel: string;
  provider: string;
  delivery_mode: string;
  cost: string;
  note: string;
}

export interface FollowupScanResponse {
  ok: boolean;
  as_of: string;
  cadence: Record<string, string>;
  milestone_filter: string | null;
  case_count: number;
  candidate_count: number;
  queued_count: number;
  queued: {
    case_id: number;
    case_no: string;
    invoice_number: string;
    milestone: string;
    cadence_day: number;
    days_since_acceptance: number;
    channel: string;
    draft_id: string | null;
    draft: Draft | null;
    mode?: string;
    reused_existing?: boolean;
    telegram?: { sent?: boolean; configured?: boolean; error?: string | null };
  }[];
  skipped: { case_id?: number; case_no?: string; milestone?: string; days_since_acceptance?: number; reason: string }[];
  telegram_notified: number;
  guardrail: string;
}

export interface ImapPollResponse {
  ok: boolean;
  configured: boolean;
  source: string;
  polled: number;
  matched: number;
  processed_count?: number;
  processed?: {
    case_id: number;
    case_no: string;
    invoice_number: string;
    message_id: string;
    subject: string;
    matched_by: string;
    dispute_detected: boolean | null;
    dispute_kind: string | null;
    facts: Record<string, string | null | undefined>;
    draft_id?: string | null;
    mode?: string;
  }[];
  skipped?: Record<string, unknown>[];
  note?: string;
  error?: string;
}

export interface CsvImportResponse {
  ok: boolean;
  directory: string;
  rows: number;
  imported_count: number;
  skipped_count: number;
  imported: {
    case_id: number;
    case_no: string;
    invoice_number: string;
    provider: string;
    voucher_no?: string;
    source_file?: string;
  }[];
  skipped: { invoice_number?: string; case_no?: string; reason: string; source_file?: string }[];
  archived_files: string[];
  ledger?: { synced_total: number; by_provider: Record<string, number> };
}

export interface SyncResponse {
  result: {
    status: string;
    provider: string;
    voucher_no: string;
    external_id: string;
    configuration?: string;
    invoice?: Record<string, unknown>;
    message: string;
  };
  new_rows: number;
  syncs: Record<string, any>[];
  case: CaseDetail;
}

export interface SimulateResponse {
  inputs: {
    acceptance_date: string;
    acceptance_date_in: string;
    credit_days: number | null;
    has_written_agreement: boolean;
    as_of: string;
    as_of_in: string;
    paid_date: string | null;
    principal: number | null;
  };
  timeline: Timeline;
  interest: Interest | null;
  statutory_rate: { rbi_bank_rate_pct: number; multiple: number; annual_rate_pct: number };
}

export interface UploadResponse {
  uploaded: DocumentItem[];
  ingested: boolean;
  ingest: IngestResponse | null;
  ingest_error?: string;
  case: CaseDetail;
}

export interface FixtureMeta {
  id: string;
  title: string;
  story: string;
  case_no: string;
  invoice_number: string;
  po_number: string;
  supplier_name: string;
  buyer_name: string;
  expected: Record<string, any>;
}
