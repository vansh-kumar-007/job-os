import { apiFetch } from "./client";

export interface LatexCompilerStatus {
  compiler_kind: "tectonic" | "miktex_portable" | "unavailable";
  executable_found: boolean;
  executable_path: string | null;
  executable_sha256: string | null;
  version: string | null;
  fallback_available: boolean;
  fallback_path: string | null;
  tectonic_cache_dir: string;
  latex_temp_dir: string;
  logs_dir: string;
  bundle_cached: boolean;
  bundle_cache_bytes: number;
  c_drive_clean: boolean;
  poppler_available: boolean;
  poppler_pdftoppm_path: string | null;
  ready_for_offline_compile: boolean;
  manual_prerequisite_notice: string | null;
  checked_at: string;
}

export interface LatexCompilerRun {
  id: number;
  compiler_kind: "tectonic" | "miktex_portable" | "unavailable";
  compiler_version: string | null;
  executable_path: string | null;
  run_kind: string;
  source_tex_sha256: string | null;
  status: string;
  output_pdf_rel_path: string | null;
  output_pdf_sha256: string | null;
  output_pdf_bytes: number | null;
  page_count: number | null;
  paper_size: string | null;
  page_dimensions: string | null;
  extracted_text_sample: string | null;
  log_rel_path: string | null;
  warnings: string[];
  error_code: string | null;
  error_summary: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface BaselineResumeCompare {
  compiler_run: LatexCompilerRun;
  original_resume_found: boolean;
  original_tex_doc_id: number | null;
  original_pdf_doc_id: number | null;
  original_tex_sha256: string | null;
  original_pdf_sha256: string | null;
  original_pdf_page_count: number | null;
  compiled_pdf_page_count: number | null;
  text_overlap_ratio: number | null;
  original_source_unmodified: boolean;
  notes: string | null;
}

export function fetchLatexCompilerStatus(): Promise<LatexCompilerStatus> {
  return apiFetch<LatexCompilerStatus>("/resumes/compiler/status");
}

export function runLatexSmokeCompile(): Promise<LatexCompilerRun> {
  return apiFetch<LatexCompilerRun>("/resumes/compiler/smoke-test", { method: "POST" });
}

export function runBaselineOriginalCompile(): Promise<BaselineResumeCompare> {
  return apiFetch<BaselineResumeCompare>("/resumes/compiler/baseline-original", {
    method: "POST",
  });
}

export function fetchLatexCompilerRuns(limit = 10): Promise<LatexCompilerRun[]> {
  return apiFetch<LatexCompilerRun[]>(`/resumes/compiler/runs?limit=${limit}`);
}
