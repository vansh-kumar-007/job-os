import { apiFetch } from "./client";
import type { PaginatedResponse } from "./search";

export type CompanyPriority = "high" | "medium" | "low";
export type WorkspaceStatus = "pending" | "initialized" | "failed";

export interface CompanyMatchCandidate {
  id: number;
  slug: string;
  name: string;
  workspace_rel_path: string;
  workspace_status: WorkspaceStatus;
  match_type: "exact" | "similar";
}

export interface CompanyMatchCheckResponse {
  query_name: string;
  normalized_name: string;
  exact_match: CompanyMatchCandidate | null;
  similar_matches: CompanyMatchCandidate[];
}

export interface CompanyItem {
  id: number;
  slug: string;
  normalized_name: string;
  name: string;
  website_url: string | null;
  careers_url: string | null;
  industry: string | null;
  company_size: string | null;
  hq_location: string | null;
  india_locations: string[];
  priority: CompanyPriority;
  workspace_rel_path: string;
  workspace_status: WorkspaceStatus;
  workspace_error: string | null;
  notes: string | null;
  linked_job_count: number;
  created_at: string;
  updated_at: string;
}

export interface WorkspaceSubdirStatus {
  name: string;
  relative_path: string;
  exists: boolean;
  file_count: number;
  files: string[];
}

export interface CompanyLinkedJobSummary {
  id: number;
  title: string;
  location: string | null;
  work_mode: string;
  employment_type: string;
  workspace_jd_path: string | null;
  created_at: string;
}

export interface CompanyDetail extends CompanyItem {
  company_json_exists: boolean;
  workspace_subdirs: WorkspaceSubdirStatus[];
  linked_jobs: CompanyLinkedJobSummary[];
}

export interface CompanyCreatePayload {
  name: string;
  website_url: string | null;
  careers_url: string | null;
  industry: string | null;
  company_size: string | null;
  hq_location: string | null;
  india_locations: string[];
  priority: CompanyPriority;
  notes: string | null;
  allow_similar_duplicate: boolean;
}

export interface CompanyUpdatePayload {
  name?: string;
  website_url?: string | null;
  careers_url?: string | null;
  industry?: string | null;
  company_size?: string | null;
  hq_location?: string | null;
  india_locations?: string[];
  priority?: CompanyPriority;
  notes?: string | null;
}

export function checkCompanyMatch(name: string): Promise<CompanyMatchCheckResponse> {
  return apiFetch<CompanyMatchCheckResponse>(
    `/companies/match?name=${encodeURIComponent(name.trim())}`,
  );
}

export interface CompanyListFilters {
  q?: string;
  priority?: CompanyPriority | "";
  workspace_status?: WorkspaceStatus | "";
  industry?: string;
  location?: string;
  sort_by?: string;
  sort_order?: "asc" | "desc";
  limit?: number;
  offset?: number;
}

function buildCompanyQs(filters: CompanyListFilters): string {
  const qs = new URLSearchParams();
  if (filters.q && filters.q.trim()) qs.set("q", filters.q.trim());
  if (filters.priority) qs.set("priority", filters.priority);
  if (filters.workspace_status) qs.set("workspace_status", filters.workspace_status);
  if (filters.industry && filters.industry.trim()) qs.set("industry", filters.industry.trim());
  if (filters.location && filters.location.trim()) qs.set("location", filters.location.trim());
  if (filters.sort_by) qs.set("sort_by", filters.sort_by);
  if (filters.sort_order) qs.set("sort_order", filters.sort_order);
  if (filters.limit !== undefined) qs.set("limit", String(filters.limit));
  if (filters.offset !== undefined) qs.set("offset", String(filters.offset));
  const suffix = qs.toString();
  return suffix ? `?${suffix}` : "";
}

export function fetchCompanies(filters: CompanyListFilters = {}): Promise<CompanyItem[]> {
  return apiFetch<CompanyItem[]>(`/companies${buildCompanyQs(filters)}`);
}

export function browseCompanies(
  filters: CompanyListFilters = {},
): Promise<PaginatedResponse<CompanyItem>> {
  return apiFetch<PaginatedResponse<CompanyItem>>(`/companies/browse${buildCompanyQs(filters)}`);
}

export function createCompany(payload: CompanyCreatePayload): Promise<CompanyDetail> {
  return apiFetch<CompanyDetail>("/companies", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchCompanyDetail(companyId: number): Promise<CompanyDetail> {
  return apiFetch<CompanyDetail>(`/companies/${companyId}`);
}

export function updateCompany(
  companyId: number,
  payload: CompanyUpdatePayload,
): Promise<CompanyDetail> {
  return apiFetch<CompanyDetail>(`/companies/${companyId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function syncCompanyWorkspace(companyId: number): Promise<CompanyDetail> {
  return apiFetch<CompanyDetail>(`/companies/${companyId}/workspace/sync`, {
    method: "POST",
  });
}

export function deleteCompany(companyId: number): Promise<void> {
  return apiFetch<void>(`/companies/${companyId}`, { method: "DELETE" });
}
