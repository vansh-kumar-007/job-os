import { apiFetch } from "./client";
import type { DuplicateJobMatch, EmploymentType, SalaryPeriod, WorkMode } from "./jobs";

export type FeedProvider = "remotive" | "himalayas" | "jobicy" | "the_muse" | "adzuna_in";
export type FeedAvailabilityStatus =
  | "available"
  | "optional_credentials_required"
  | "blocked"
  | "disabled";
export type FeedSyncMode = "test" | "search_preview" | "sync";
export type FeedSyncStatus =
  | "running"
  | "completed"
  | "partial_success"
  | "failed"
  | "rate_limited"
  | "blocked";

export interface FeedSearchParams {
  keyword?: string | null;
  company?: string | null;
  location?: string | null;
  country?: string | null;
  geo?: string | null;
  category?: string | null;
  industry?: string | null;
  seniority?: string | null;
  employment_type?: EmploymentType | null;
  work_mode?: WorkMode | null;
  india_remote_only?: boolean;
  salary_min?: number | null;
  posted_after?: string | null;
  timezone?: string | null;
  limit?: number;
}

export interface FeedSyncRun {
  id: number;
  source_id: number;
  provider: FeedProvider;
  mode: FeedSyncMode;
  status: FeedSyncStatus;
  query_params: Record<string, unknown>;
  started_at: string;
  finished_at: string | null;
  total_retrieved: number;
  after_local_filter_count: number;
  new_count: number;
  updated_count: number;
  unchanged_count: number;
  duplicate_count: number;
  expired_count: number;
  failed_count: number;
  error_summary: string | null;
  details: Record<string, unknown>;
}

export interface FeedSourceItem {
  id: number;
  provider: FeedProvider;
  display_name: string;
  enabled: boolean;
  availability_status: FeedAvailabilityStatus;
  availability_reason: string | null;
  base_url: string;
  docs_url: string;
  attribution_text: string;
  attribution_url: string;
  requires_key: boolean;
  optional_key_supported: boolean;
  credentials_configured: boolean;
  rate_limit_rule: Record<string, unknown>;
  default_query: Record<string, unknown>;
  last_sync_attempt_at: string | null;
  last_successful_sync_at: string | null;
  last_error: string | null;
  last_rate_limit_reset_at: string | null;
  last_available_count: number | null;
  syncs_today_count: number;
  syncs_today_date: string | null;
  rate_limit_status: string;
  linked_jobs_count: number;
  active_jobs_count: number;
  latest_run: FeedSyncRun | null;
  created_at: string;
  updated_at: string;
}

export interface FeedPreviewPostingItem {
  external_job_id: string;
  title: string;
  company_name: string;
  source_provider: FeedProvider;
  source_job_url: string | null;
  apply_url: string | null;
  attribution_text: string | null;
  attribution_url: string | null;
  location: string | null;
  geo_restrictions: string[];
  india_eligible: boolean | null;
  india_eligibility_reason: string;
  work_mode: WorkMode;
  employment_type: EmploymentType;
  seniority: string;
  categories: string[];
  salary_disclosed: boolean;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_period: SalaryPeriod;
  salary_is_estimated: boolean;
  salary_raw_text: string | null;
  extracted_skills: string[];
  source_publication_date: string | null;
  source_expiry_date: string | null;
  status: "new" | "updated" | "unchanged" | "potential_duplicate";
  existing_job_id: number | null;
  changed_fields: string[];
  preserved_user_fields: string[];
  duplicate_candidates: DuplicateJobMatch[];
}

export interface FeedSearchPreviewResponse {
  source: FeedSourceItem;
  run_id: number;
  endpoint_url: string;
  fetched_at: string;
  total_retrieved: number;
  after_local_filter_count: number;
  applied_upstream_filters: Record<string, unknown>;
  local_filters_applied: string[];
  new_count: number;
  updated_count: number;
  unchanged_count: number;
  potential_duplicate_count: number;
  warnings: string[];
  postings: FeedPreviewPostingItem[];
}

export interface FeedSyncItemResult {
  external_job_id: string;
  title: string;
  outcome: "imported" | "updated" | "unchanged" | "duplicate_skipped" | "failed";
  job_id: number | null;
  reason: string | null;
}

export interface FeedSyncExecutionResponse {
  source: FeedSourceItem;
  run: FeedSyncRun;
  applied_upstream_filters: Record<string, unknown>;
  local_filters_applied: string[];
  warnings: string[];
  items: FeedSyncItemResult[];
}

export interface FeedTestConnectionResponse {
  ok: boolean;
  provider: FeedProvider;
  status_kind: string;
  message: string;
  endpoint_url: string;
  total_postings: number;
  sample_titles: string[];
  latency_ms: number;
}

export interface FeedInterestPresetsResponse {
  target_roles: string[];
  target_locations: string[];
  india_cities: string[];
}

export function fetchFeedPresets(): Promise<FeedInterestPresetsResponse> {
  return apiFetch<FeedInterestPresetsResponse>("/feeds/presets");
}

export function listFeedSources(): Promise<FeedSourceItem[]> {
  return apiFetch<FeedSourceItem[]>("/feeds/sources");
}

export function updateFeedSource(
  sourceId: number,
  payload: { enabled?: boolean; default_query?: FeedSearchParams | null },
): Promise<FeedSourceItem> {
  return apiFetch<FeedSourceItem>(`/feeds/sources/${sourceId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function testFeedSource(sourceId: number): Promise<FeedTestConnectionResponse> {
  return apiFetch<FeedTestConnectionResponse>(`/feeds/sources/${sourceId}/test`, {
    method: "POST",
  });
}

export function previewFeedJobs(
  sourceId: number,
  params: FeedSearchParams,
): Promise<FeedSearchPreviewResponse> {
  return apiFetch<FeedSearchPreviewResponse>(`/feeds/sources/${sourceId}/preview`, {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export function syncFeedJobs(
  sourceId: number,
  payload: {
    query: FeedSearchParams;
    import_all?: boolean;
    selected_external_ids?: string[];
    allow_all_duplicates?: boolean;
    allow_duplicate_external_ids?: string[];
    force_bypass_cooldown?: boolean;
  },
): Promise<FeedSyncExecutionResponse> {
  return apiFetch<FeedSyncExecutionResponse>(`/feeds/sources/${sourceId}/sync`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function checkFeedExpiries(
  sourceId: number,
): Promise<{ checked: number; marked_closed: number }> {
  return apiFetch<{ checked: number; marked_closed: number }>(
    `/feeds/sources/${sourceId}/check-expiries`,
    { method: "POST" },
  );
}

export function listFeedRuns(sourceId: number, limit = 15): Promise<FeedSyncRun[]> {
  return apiFetch<FeedSyncRun[]>(`/feeds/sources/${sourceId}/runs?limit=${limit}`);
}
