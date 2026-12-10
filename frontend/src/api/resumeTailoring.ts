import { API_BASE, apiFetch } from "./client";

export type TailorRunStatus =
  | "draft_review"
  | "approved_ready"
  | "compiled"
  | "compile_failed"
  | "awaiting_original_resume";

export type ChangeReviewStatus =
  | "pending"
  | "approved"
  | "edited_approved"
  | "rejected"
  | "manual_review_required";

export interface ResumeTailorChange {
  id: number;
  tailor_run_id: number;
  job_id: number;
  change_order: number;
  span_id: string;
  section_name: string;
  span_kind: string;
  start_offset: number;
  end_offset: number;
  original_text: string;
  proposed_text: string;
  user_edited_text: string | null;
  effective_text: string;
  jd_requirement_id: number | null;
  evidence_map_id: number | null;
  evidence_source_type: string;
  evidence_source_ref_id: number | null;
  evidence_summary: string;
  rationale: string;
  change_status: ChangeReviewStatus;
  reviewer_note: string | null;
  created_at: string;
  updated_at: string;
}

export type ResumeVersionStatus =
  | "draft"
  | "changes_reviewed"
  | "ready_for_qa"
  | "qa_passed"
  | "qa_warning"
  | "approved"
  | "released"
  | "rejected"
  | "needs_revision"
  | "superseded";

export type VersionTransitionAction =
  | "mark_changes_reviewed"
  | "mark_ready_for_qa"
  | "approve"
  | "release"
  | "reject"
  | "request_revision"
  | "supersede";

export interface DiffSummaryChangeItem {
  change_id: number;
  section_name: string;
  span_kind: string;
  change_status: ChangeReviewStatus;
  original_text: string;
  applied_text: string;
  jd_requirement_id: number | null;
  evidence_map_id: number | null;
  evidence_source_type: string;
  evidence_source_ref_id: number | null;
  evidence_summary: string;
  rationale: string;
}

export interface ResumeVersionDiffSummary {
  version_id: number;
  version_number: number;
  job_id: number;
  tailor_run_id: number;
  baseline_tex_doc_id: number | null;
  baseline_pdf_doc_id: number | null;
  baseline_tex_sha256: string;
  parent_version_id: number | null;
  parent_version_number: number | null;
  jd_extraction_run_id: number | null;
  sections_modified: string[];
  bullets_changed: DiffSummaryChangeItem[];
  skills_added: string[];
  skills_removed: string[];
  proposed_vs_rejected: Record<string, number>;
  evidence_links: Array<Record<string, unknown>>;
  baseline_page_count: number | null;
  tailored_page_count: number | null;
  page_count_delta: number | null;
  qa_status: string | null;
  qa_run_id: number | null;
  warnings: string[];
  markdown_summary: string;
  generated_at: string;
}

export interface ResumeVersionApprovalEvent {
  id: number;
  version_id: number;
  job_id: number;
  event_type: string;
  from_status: string | null;
  to_status: string;
  actor: string;
  qa_run_id: number | null;
  pdf_sha256: string | null;
  acknowledged_warnings: string[];
  reason: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface ResumeTailoredVersion {
  id: number;
  job_id: number;
  tailor_run_id: number;
  company_id: number | null;
  version_number: number;
  version_folder_rel_path: string;
  tailored_tex_rel_path: string;
  tailored_tex_sha256: string;
  baseline_tex_sha256: string;
  baseline_tex_unmodified: boolean;
  preamble_preserved: boolean;
  compiled_pdf_rel_path: string | null;
  compiled_pdf_sha256: string | null;
  compiler_run_id: number | null;
  compile_status:
    | "succeeded"
    | "failed"
    | "bundle_not_cached"
    | "compiler_unavailable"
    | "security_blocked";
  baseline_page_count: number | null;
  tailored_page_count: number | null;
  page_overflow_warning: boolean;
  paper_size: string | null;
  page_dimensions: string | null;
  preview_rel_paths: string[];
  diff_patch_rel_path: string;
  change_plan_rel_path: string;
  evidence_manifest_rel_path: string;
  build_metadata_rel_path: string;
  qa_warnings: string[];
  approved_by_user: boolean;
  parent_version_id?: number | null;
  jd_extraction_run_id?: number | null;
  latest_qa_run_id?: number | null;
  latest_qa_status?: string | null;
  version_status?: ResumeVersionStatus;
  approved_pdf_sha256?: string | null;
  live_pdf_sha256?: string | null;
  pdf_hash_matches_approval?: boolean;
  qa_stale_due_to_hash?: boolean;
  approved_by?: string | null;
  approved_at?: string | null;
  released_at?: string | null;
  linked_application_id?: number | null;
  acknowledged_warnings?: string[];
  decision_reason?: string | null;
  superseded_by_version_id?: number | null;
  diff_summary?: ResumeVersionDiffSummary | null;
  updated_at?: string | null;
  created_at: string;
}

export interface ResumeVersionDetail {
  version: ResumeTailoredVersion;
  diff_summary: ResumeVersionDiffSummary;
  events: ResumeVersionApprovalEvent[];
}

export interface ResumeVersionComparison {
  job_id: number;
  version_a_id: number;
  version_a_number: number;
  version_b_id: number;
  version_b_number: number;
  preamble_identical: boolean;
  page_count_a: number | null;
  page_count_b: number | null;
  page_count_delta: number | null;
  qa_status_a: string | null;
  qa_status_b: string | null;
  version_status_a: ResumeVersionStatus;
  version_status_b: ResumeVersionStatus;
  skills_only_in_a: string[];
  skills_only_in_b: string[];
  unified_tex_diff: string;
  diff_summary_a: ResumeVersionDiffSummary;
  diff_summary_b: ResumeVersionDiffSummary;
  changes_summary: string;
}

export interface ResumeTailorRun {
  id: number;
  job_id: number;
  company_id: number | null;
  baseline_pair_id: number | null;
  baseline_tex_doc_id: number | null;
  baseline_pdf_doc_id: number | null;
  baseline_tex_sha256: string | null;
  agent_run_id: number | null;
  provider: string;
  model_name: string | null;
  status: TailorRunStatus;
  preamble_sha256: string | null;
  unparseable_blocks_count: number;
  warnings: string[];
  parsed_structure: Record<string, unknown>;
  changes: ResumeTailorChange[];
  unified_diff_preview: string;
  created_at: string;
  updated_at: string;
}

export interface ResumeTailoringWorkspace {
  job_id: number;
  job_title: string;
  company_name: string;
  baseline_found: boolean;
  baseline_tex_doc_id: number | null;
  baseline_pdf_doc_id: number | null;
  baseline_tex_sha256: string | null;
  baseline_pdf_page_count: number | null;
  baseline_preview_count: number;
  latest_run: ResumeTailorRun | null;
  versions: ResumeTailoredVersion[];
}

export function fetchTailoringWorkspace(
  jobId: number,
): Promise<ResumeTailoringWorkspace> {
  return apiFetch<ResumeTailoringWorkspace>(`/jobs/${jobId}/resume-tailoring`);
}

export function generateTailorDraft(
  jobId: number,
  options: { use_local_ollama?: boolean; max_changes?: number } = {},
): Promise<ResumeTailorRun> {
  return apiFetch<ResumeTailorRun>(`/jobs/${jobId}/resume-tailoring/draft`, {
    method: "POST",
    body: JSON.stringify(options),
  });
}

export function reviewTailorChange(
  jobId: number,
  runId: number,
  changeId: number,
  payload: {
    decision: "approved" | "edited_approved" | "rejected";
    user_edited_text?: string;
    reviewer_note?: string;
  },
): Promise<ResumeTailorRun> {
  return apiFetch<ResumeTailorRun>(
    `/jobs/${jobId}/resume-tailoring/runs/${runId}/changes/${changeId}/review`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function compileApprovedVersion(
  jobId: number,
  runId: number,
  options: {
    compile_even_with_zero_approved_changes?: boolean;
    only_cached_latex?: boolean;
  } = {},
): Promise<ResumeTailoredVersion> {
  return apiFetch<ResumeTailoredVersion>(
    `/jobs/${jobId}/resume-tailoring/runs/${runId}/compile`,
    {
      method: "POST",
      body: JSON.stringify(options),
    },
  );
}

export function tailoredVersionFileUrl(
  versionId: number,
  kind: "tex" | "pdf" | "diff" | "preview" | "summary",
  page = 1,
): string {
  return `${API_BASE}/jobs/resume-tailoring/versions/${versionId}/files/${kind}${
    kind === "preview" ? `?page=${page}` : ""
  }`;
}

export function fetchResumeVersionDetail(
  jobId: number,
  versionId: number,
): Promise<ResumeVersionDetail> {
  return apiFetch<ResumeVersionDetail>(
    `/jobs/${jobId}/resume-tailoring/versions/${versionId}`,
  );
}

export function regenerateVersionDiffSummary(
  jobId: number,
  versionId: number,
): Promise<ResumeVersionDiffSummary> {
  return apiFetch<ResumeVersionDiffSummary>(
    `/jobs/${jobId}/resume-tailoring/versions/${versionId}/diff-summary`,
    { method: "POST" },
  );
}

export function transitionResumeVersion(
  jobId: number,
  versionId: number,
  payload: {
    action: VersionTransitionAction;
    actor?: string;
    reason?: string;
    acknowledge_warnings?: boolean;
    acknowledged_warnings?: string[];
    application_id?: number | null;
    supersede_prior_approved?: boolean;
  },
): Promise<ResumeVersionDetail> {
  return apiFetch<ResumeVersionDetail>(
    `/jobs/${jobId}/resume-tailoring/versions/${versionId}/transition`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function compareResumeVersions(
  jobId: number,
  versionAId: number,
  versionBId: number,
): Promise<ResumeVersionComparison> {
  return apiFetch<ResumeVersionComparison>(
    `/jobs/${jobId}/resume-tailoring/compare?version_a_id=${versionAId}&version_b_id=${versionBId}`,
  );
}

export function baselinePreviewUrl(pdfDocId: number, page = 1): string {
  return `${API_BASE}/resumes/documents/${pdfDocId}/preview/${page}`;
}
