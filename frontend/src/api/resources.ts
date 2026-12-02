import { apiFetch } from "./client";

export type ResourceType =
  | "docs"
  | "course"
  | "video"
  | "article"
  | "practice"
  | "interview_exp"
  | "note"
  | "file";

export type CostClassification =
  | "free"
  | "free_course_paid_certificate"
  | "freemium"
  | "paid"
  | "unknown";

export type ResourceStatus = "to_review" | "active" | "in_progress" | "completed" | "archived";

export interface ResourceItem {
  id: number;
  title: string;
  resource_type: ResourceType;
  url: string | null;
  canonical_url: string | null;
  local_rel_path: string | null;
  cost_classification: CostClassification;
  source_origin: string;
  summary: string | null;
  notes: string | null;
  tags: string[];
  status: ResourceStatus;
  is_archived: boolean;
  content_sha256: string | null;
  deduplicated_existing: boolean;
  linked_companies: Array<{
    company_id: number;
    company_name: string;
    company_slug: string;
    relevance_note: string | null;
  }>;
  linked_job_ids: number[];
  linked_skill_ids: number[];
  linked_certification_ids: number[];
  files: Array<{
    id: number;
    original_filename: string;
    safe_filename: string;
    relative_path: string;
    size_bytes: number;
    sha256: string;
  }>;
  created_at: string;
  updated_at: string;
}

export interface ResourceSuggestionItem {
  id: number;
  company_id: number;
  title: string;
  url: string;
  canonical_url: string;
  suggested_type: string;
  cost_classification: CostClassification;
  reason: string | null;
  status: "pending" | "approved" | "rejected";
  approved_resource_id: number | null;
  created_at: string;
}

export interface WorkspaceSyncReport {
  id: number | null;
  company_id: number;
  company_name: string;
  company_slug: string;
  agent_run_id: number | null;
  sync_mode: "preview" | "apply";
  status: string;
  manifest_rel_path: string;
  index_rel_path: string;
  files_created: number;
  files_updated: number;
  conflicts_detected: number;
  orphaned_files_detected: number;
  errors_count: number;
  actions: Array<{
    relative_path: string;
    action: string;
    reason: string;
  }>;
  discovered_files: Array<{
    relative_path: string;
    origin_kind: string;
    item_status: string;
    disk_sha256: string | null;
  }>;
  conflicts: Array<{
    relative_path: string;
    item_status: string;
    written_sha256: string | null;
    disk_sha256: string | null;
  }>;
}

export interface SyncAllWorkspacesResponse {
  total_companies: number;
  succeeded: number;
  conflicts_total: number;
  reports: WorkspaceSyncReport[];
}

export function fetchResources(params?: {
  company_id?: number;
  resource_type?: string;
  cost_classification?: string;
  status?: string;
  q?: string;
}): Promise<ResourceItem[]> {
  const sp = new URLSearchParams();
  if (params?.company_id) sp.set("company_id", String(params.company_id));
  if (params?.resource_type) sp.set("resource_type", params.resource_type);
  if (params?.cost_classification) sp.set("cost_classification", params.cost_classification);
  if (params?.status) sp.set("status", params.status);
  if (params?.q) sp.set("q", params.q);
  const qs = sp.toString();
  return apiFetch<ResourceItem[]>(`/resources${qs ? `?${qs}` : ""}`);
}

export function createResource(payload: {
  title: string;
  resource_type: ResourceType;
  url?: string;
  cost_classification: CostClassification;
  summary?: string;
  notes?: string;
  tags?: string[];
  company_ids?: number[];
  job_ids?: number[];
  skill_ids?: number[];
}): Promise<ResourceItem> {
  return apiFetch<ResourceItem>("/resources", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function uploadResourceFile(payload: {
  filename: string;
  content_base64: string;
  mime_type?: string;
  title?: string;
  resource_type?: ResourceType;
  cost_classification?: CostClassification;
  company_id?: number;
}): Promise<ResourceItem> {
  return apiFetch<ResourceItem>("/resources/upload", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateResource(
  resourceId: number,
  patch: { status?: ResourceStatus; cost_classification?: CostClassification; notes?: string },
): Promise<ResourceItem> {
  return apiFetch<ResourceItem>(`/resources/${resourceId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function deleteResource(resourceId: number): Promise<Record<string, unknown>> {
  return apiFetch<Record<string, unknown>>(`/resources/${resourceId}`, {
    method: "DELETE",
  });
}

export function collectCompanyResourceSuggestions(
  companyId: number,
): Promise<ResourceSuggestionItem[]> {
  return apiFetch<ResourceSuggestionItem[]>(
    `/companies/${companyId}/resources/collect-suggestions`,
    { method: "POST" },
  );
}

export function fetchCompanyResourceSuggestions(
  companyId: number,
): Promise<ResourceSuggestionItem[]> {
  return apiFetch<ResourceSuggestionItem[]>(`/companies/${companyId}/resources/suggestions`);
}

export function reviewResourceSuggestion(
  suggestionId: number,
  payload: { decision: "approve" | "reject"; cost_classification?: CostClassification },
): Promise<Record<string, unknown>> {
  return apiFetch<Record<string, unknown>>(
    `/resources/suggestions/${suggestionId}/review`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function syncCompanyWorkspace(
  companyId: number,
  payload: { mode: "preview" | "apply"; conflict_policy?: "preserve_local" | "overwrite_app" },
): Promise<WorkspaceSyncReport> {
  return apiFetch<WorkspaceSyncReport>(`/companies/${companyId}/workspace-sync`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function syncAllCompanyWorkspaces(
  payload: { mode?: "preview" | "apply" } = { mode: "apply" },
): Promise<SyncAllWorkspacesResponse> {
  return apiFetch<SyncAllWorkspacesResponse>("/companies/sync-all", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function importLocalWorkspaceFile(
  companyId: number,
  payload: { relative_path: string; title?: string; resource_type?: ResourceType },
): Promise<ResourceItem> {
  return apiFetch<ResourceItem>(`/companies/${companyId}/workspace-sync/import-file`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
