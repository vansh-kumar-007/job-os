import { apiFetch } from "./client";
import type { CompanyMatchCheckResponse } from "./companies";
import type { PaginatedResponse } from "./search";

export type WorkMode = "remote" | "hybrid" | "onsite" | "unknown";
export type EmploymentType =
  | "full_time"
  | "internship"
  | "intern_to_fte"
  | "contract"
  | "unknown";
export type SalaryPeriod = "annual" | "monthly" | "hourly" | "unspecified";
export type ImportMethod = "url_fetch" | "manual_paste" | "manual_entry";
export type FetchStatus =
  | "fetched"
  | "blocked_by_robots"
  | "blocked_fallback"
  | "fetch_failed"
  | "unsafe_url"
  | "manual_paste";

export interface DuplicateJobMatch {
  id: number;
  title: string;
  company_name: string;
  canonical_url: string | null;
  match_reason: string;
}

export interface ExtractedJobDraft {
  title: string | null;
  company_name: string | null;
  canonical_url: string | null;
  location: string | null;
  work_mode: WorkMode;
  employment_type: EmploymentType;
  yoe_min: number | null;
  yoe_max: number | null;
  salary_disclosed: boolean;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_period: SalaryPeriod;
  min_cgpa: number | null;
  eligible_grad_years: number[];
  allowed_degrees: string[];
  extracted_skills: string[];
  sections: Record<string, string[]>;
  jd_raw_text: string;
}

export interface JobImportPreview {
  fetch_status: FetchStatus;
  import_method: ImportMethod;
  extraction_confidence: "high" | "medium" | "low";
  missing_fields: string[];
  warnings: string[];
  draft: ExtractedJobDraft;
  duplicate_candidates: DuplicateJobMatch[];
  company_match?: CompanyMatchCheckResponse | null;
}

export interface JobSource {
  id: number;
  job_id: number;
  source_name: string;
  source_url: string | null;
  fetch_status: string;
  fetched_at: string;
}

export interface JobSourceLinkSummary {
  source_provider: string;
  external_job_id: string;
  requisition_id: string | null;
  source_job_url: string | null;
  apply_url: string | null;
  attribution_text: string | null;
  attribution_url: string | null;
  source_publication_date: string | null;
  source_expiry_date: string | null;
  is_active_on_source: boolean;
  first_seen_at: string;
  last_seen_at: string;
}

export interface JobItem {
  id: number;
  company_id: number | null;
  dedup_fingerprint: string;
  title: string;
  company_name: string;
  canonical_url: string | null;
  primary_apply_url?: string | null;
  source_providers?: string[];
  location: string | null;
  work_mode: WorkMode;
  employment_type: EmploymentType;
  yoe_min: number | null;
  yoe_max: number | null;
  salary_disclosed: boolean;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_period: SalaryPeriod | null;
  min_cgpa: number | null;
  eligible_grad_years: number[];
  allowed_degrees: string[];
  extracted_skills: string[];
  import_method: ImportMethod;
  posted_at: string | null;
  deadline_at: string | null;
  workspace_jd_path: string | null;
  is_active: boolean;
  latest_eligibility_status?: string | null;
  latest_fit_score?: number | null;
  created_at: string;
  updated_at: string;
}

export interface JobDetail extends JobItem {
  jd_raw_text: string;
  jd_parsed: Record<string, unknown>;
  sources: JobSource[];
  source_links?: JobSourceLinkSummary[];
}

export interface JobCreatePayload {
  title: string;
  company_name: string;
  company_id?: number | null;
  auto_create_company?: boolean;
  canonical_url: string | null;
  location: string | null;
  work_mode: WorkMode;
  employment_type: EmploymentType;
  yoe_min: number | null;
  yoe_max: number | null;
  salary_disclosed: boolean;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_period: SalaryPeriod;
  min_cgpa: number | null;
  eligible_grad_years: number[];
  allowed_degrees: string[];
  extracted_skills: string[];
  jd_raw_text: string;
  jd_parsed: Record<string, unknown>;
  import_method: ImportMethod;
  allow_duplicate: boolean;
}

export function previewJobUrl(url: string): Promise<JobImportPreview> {
  return apiFetch<JobImportPreview>("/jobs/import/preview-url", {
    method: "POST",
    body: JSON.stringify({ url }),
  });
}

export function parseJobText(payload: {
  jd_raw_text: string;
  source_url?: string | null;
  title_hint?: string | null;
  company_hint?: string | null;
}): Promise<JobImportPreview> {
  return apiFetch<JobImportPreview>("/jobs/import/parse", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createJob(payload: JobCreatePayload): Promise<JobDetail> {
  return apiFetch<JobDetail>("/jobs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface JobListFilters {
  q?: string;
  company?: string;
  location?: string;
  work_mode?: WorkMode | "";
  employment_type?: EmploymentType | "";
  eligibility?: string;
  fit_tier?: string;
  skill?: string;
  source_provider?: string;
  job_status?: string;
  imported_from?: string;
  imported_to?: string;
  sort_by?: string;
  sort_order?: "asc" | "desc";
  limit?: number;
  offset?: number;
}

function buildJobsQs(filters: JobListFilters): string {
  const qs = new URLSearchParams();
  if (filters.q && filters.q.trim()) qs.set("q", filters.q.trim());
  if (filters.company && filters.company.trim()) qs.set("company", filters.company.trim());
  if (filters.location && filters.location.trim()) qs.set("location", filters.location.trim());
  if (filters.work_mode) qs.set("work_mode", filters.work_mode);
  if (filters.employment_type) qs.set("employment_type", filters.employment_type);
  if (filters.eligibility) qs.set("eligibility", filters.eligibility);
  if (filters.fit_tier) qs.set("fit_tier", filters.fit_tier);
  if (filters.skill && filters.skill.trim()) qs.set("skill", filters.skill.trim());
  if (filters.source_provider && filters.source_provider.trim()) {
    qs.set("source_provider", filters.source_provider.trim());
  }
  if (filters.job_status) qs.set("job_status", filters.job_status);
  if (filters.imported_from) qs.set("imported_from", filters.imported_from);
  if (filters.imported_to) qs.set("imported_to", filters.imported_to);
  if (filters.sort_by) qs.set("sort_by", filters.sort_by);
  if (filters.sort_order) qs.set("sort_order", filters.sort_order);
  if (filters.limit !== undefined) qs.set("limit", String(filters.limit));
  if (filters.offset !== undefined) qs.set("offset", String(filters.offset));
  const suffix = qs.toString();
  return suffix ? `?${suffix}` : "";
}

export function fetchJobs(filters: JobListFilters = {}): Promise<JobItem[]> {
  return apiFetch<JobItem[]>(`/jobs${buildJobsQs(filters)}`);
}

export function browseJobs(
  filters: JobListFilters = {},
): Promise<PaginatedResponse<JobItem>> {
  return apiFetch<PaginatedResponse<JobItem>>(`/jobs/browse${buildJobsQs(filters)}`);
}

export function fetchJobDetail(jobId: number): Promise<JobDetail> {
  return apiFetch<JobDetail>(`/jobs/${jobId}`);
}

export function deleteJob(jobId: number): Promise<void> {
  return apiFetch<void>(`/jobs/${jobId}`, { method: "DELETE" });
}
