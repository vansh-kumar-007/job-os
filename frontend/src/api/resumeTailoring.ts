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
  created_at: string;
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
  kind: "tex" | "pdf" | "diff" | "preview",
  page = 1,
): string {
  return `${API_BASE}/jobs/resume-tailoring/versions/${versionId}/files/${kind}${
    kind === "preview" ? `?page=${page}` : ""
  }`;
}

export function baselinePreviewUrl(pdfDocId: number, page = 1): string {
  return `${API_BASE}/resumes/documents/${pdfDocId}/preview/${page}`;
}
