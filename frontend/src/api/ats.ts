import { apiFetch } from "./client";
import type { CompanyMatchCheckResponse } from "./companies";
import type { DuplicateJobMatch, EmploymentType, SalaryPeriod, WorkMode } from "./jobs";

export type ATSProvider = "greenhouse" | "lever" | "ashby";
export type ATSRegion = "global" | "eu";
export type ATSValidationStatus = "unvalidated" | "valid" | "invalid" | "error";
export type ATSSyncMode = "test" | "preview" | "import";
export type ATSSyncStatus = "running" | "completed" | "partial_success" | "failed";
export type ATSPreviewPostingStatus =
  | "new"
  | "updated"
  | "unchanged"
  | "potential_duplicate";
export type ATSSyncItemOutcome =
  | "imported"
  | "updated"
  | "unchanged"
  | "duplicate_skipped"
  | "failed";

export interface ATSSourceSummaryRef {
  id: number;
  company_id: number;
  company_name: string;
  provider: ATSProvider;
  board_identifier: string;
  ats_region: ATSRegion;
  enabled: boolean;
}

export interface ATSIdentifierExtractResponse {
  provider: ATSProvider;
  board_identifier: string;
  ats_region: ATSRegion;
  board_url: string;
  inferred_company_name: string;
  company_match?: CompanyMatchCheckResponse | null;
  existing_source?: ATSSourceSummaryRef | null;
}

export interface ATSTestConnectionResponse {
  ok: boolean;
  provider: ATSProvider;
  board_identifier: string;
  ats_region: ATSRegion;
  endpoint_url: string;
  status_kind: string;
  message: string;
  total_postings: number;
  excluded_unlisted_count: number;
  sample_titles: string[];
  latency_ms: number;
}

export interface ATSSyncRun {
  id: number;
  source_id: number;
  provider: ATSProvider;
  mode: ATSSyncMode;
  status: ATSSyncStatus;
  started_at: string;
  finished_at: string | null;
  total_retrieved: number;
  new_count: number;
  updated_count: number;
  unchanged_count: number;
  duplicate_count: number;
  failed_count: number;
  delisted_count: number;
  error_summary: string | null;
  details: Record<string, unknown>;
}

export interface ATSSourceItem {
  id: number;
  company_id: number;
  company_name: string;
  company_slug: string;
  workspace_rel_path: string;
  provider: ATSProvider;
  board_identifier: string;
  ats_region: ATSRegion;
  board_url: string | null;
  enabled: boolean;
  validation_status: ATSValidationStatus;
  last_error: string | null;
  last_validated_at: string | null;
  last_sync_attempt_at: string | null;
  last_successful_sync_at: string | null;
  last_posting_count: number | null;
  notes: string | null;
  linked_active_postings_count: number;
  delisted_postings_count: number;
  latest_run: ATSSyncRun | null;
  created_at: string;
  updated_at: string;
}

export interface ATSPreviewPostingItem {
  external_posting_id: string;
  internal_job_id: string | null;
  title: string;
  company_name: string;
  canonical_url: string | null;
  apply_url: string | null;
  location: string | null;
  secondary_locations: string[];
  departments: string[];
  offices: string[];
  work_mode: WorkMode;
  employment_type: EmploymentType;
  salary_disclosed: boolean;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_period: SalaryPeriod;
  extracted_skills: string[];
  posted_at: string | null;
  provider_updated_at: string | null;
  status: ATSPreviewPostingStatus;
  existing_job_id: number | null;
  changed_fields: string[];
  preserved_user_fields: string[];
  duplicate_candidates: DuplicateJobMatch[];
}

export interface ATSPreviewResponse {
  source: ATSSourceItem;
  run_id: number;
  endpoint_url: string;
  fetched_at: string;
  total_retrieved: number;
  excluded_unlisted_count: number;
  new_count: number;
  updated_count: number;
  unchanged_count: number;
  potential_duplicate_count: number;
  would_delist_count: number;
  warnings: string[];
  postings: ATSPreviewPostingItem[];
}

export interface ATSSyncItemResult {
  external_posting_id: string;
  title: string;
  outcome: ATSSyncItemOutcome;
  job_id: number | null;
  reason: string | null;
}

export interface ATSSyncExecutionResponse {
  source: ATSSourceItem;
  run: ATSSyncRun;
  excluded_unlisted_count: number;
  warnings: string[];
  items: ATSSyncItemResult[];
}

export function extractAtsIdentifier(
  inputValue: string,
  providerHint?: ATSProvider | null,
  atsRegion?: ATSRegion | null,
): Promise<ATSIdentifierExtractResponse> {
  return apiFetch<ATSIdentifierExtractResponse>("/ats/extract-identifier", {
    method: "POST",
    body: JSON.stringify({
      input_value: inputValue,
      provider_hint: providerHint ?? null,
      ats_region: atsRegion ?? null,
    }),
  });
}

export function testAtsConnection(payload: {
  source_id?: number;
  board_url_or_token?: string;
  provider?: ATSProvider | null;
  ats_region?: ATSRegion;
}): Promise<ATSTestConnectionResponse> {
  return apiFetch<ATSTestConnectionResponse>("/ats/test-connection", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listAtsSources(params?: {
  company_id?: number;
  provider?: ATSProvider;
  enabled?: boolean;
}): Promise<ATSSourceItem[]> {
  const sp = new URLSearchParams();
  if (params?.company_id !== undefined) sp.set("company_id", String(params.company_id));
  if (params?.provider) sp.set("provider", params.provider);
  if (params?.enabled !== undefined) sp.set("enabled", String(params.enabled));
  const qs = sp.toString();
  return apiFetch<ATSSourceItem[]>(`/ats/sources${qs ? `?${qs}` : ""}`);
}

export function createAtsSource(payload: {
  company_id?: number | null;
  company_name?: string | null;
  board_url_or_token: string;
  provider?: ATSProvider | null;
  ats_region?: ATSRegion | null;
  enabled?: boolean;
  notes?: string | null;
  validate_connection?: boolean;
}): Promise<ATSSourceItem> {
  return apiFetch<ATSSourceItem>("/ats/sources", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAtsSource(
  sourceId: number,
  payload: { enabled?: boolean; ats_region?: ATSRegion; notes?: string | null },
): Promise<ATSSourceItem> {
  return apiFetch<ATSSourceItem>(`/ats/sources/${sourceId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteAtsSource(sourceId: number): Promise<void> {
  return apiFetch<void>(`/ats/sources/${sourceId}`, { method: "DELETE" });
}

export function previewAtsSource(sourceId: number): Promise<ATSPreviewResponse> {
  return apiFetch<ATSPreviewResponse>(`/ats/sources/${sourceId}/preview`, {
    method: "POST",
  });
}

export function syncAtsSource(
  sourceId: number,
  payload: {
    import_all?: boolean;
    selected_external_ids?: string[];
    allow_duplicate_external_ids?: string[];
    allow_all_duplicates?: boolean;
    mark_missing_delisted?: boolean;
  },
): Promise<ATSSyncExecutionResponse> {
  return apiFetch<ATSSyncExecutionResponse>(`/ats/sources/${sourceId}/sync`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listAtsSyncRuns(sourceId: number, limit = 15): Promise<ATSSyncRun[]> {
  return apiFetch<ATSSyncRun[]>(`/ats/sources/${sourceId}/runs?limit=${limit}`);
}
