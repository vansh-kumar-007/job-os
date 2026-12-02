import { apiFetch } from "./client";
import type { CompanyMatchCheckResponse } from "./companies";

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

export interface JobItem {
  id: number;
  company_id: number | null;
  dedup_fingerprint: string;
  title: string;
  company_name: string;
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
  created_at: string;
  updated_at: string;
}

export interface JobDetail extends JobItem {
  jd_raw_text: string;
  jd_parsed: Record<string, unknown>;
  sources: JobSource[];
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

export function fetchJobs(filters: {
  q?: string;
  work_mode?: WorkMode | "";
  employment_type?: EmploymentType | "";
} = {}): Promise<JobItem[]> {
  const qs = new URLSearchParams();
  if (filters.q && filters.q.trim()) qs.set("q", filters.q.trim());
  if (filters.work_mode) qs.set("work_mode", filters.work_mode);
  if (filters.employment_type) qs.set("employment_type", filters.employment_type);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<JobItem[]>(`/jobs${suffix}`);
}

export function fetchJobDetail(jobId: number): Promise<JobDetail> {
  return apiFetch<JobDetail>(`/jobs/${jobId}`);
}

export function deleteJob(jobId: number): Promise<void> {
  return apiFetch<void>(`/jobs/${jobId}`, { method: "DELETE" });
}
