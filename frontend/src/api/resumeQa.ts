import { API_BASE, apiFetch } from "./client";

export type PageLimitPolicy =
  | "exact_one_page"
  | "max_one_page"
  | "max_two_pages"
  | "no_strict_limit";

export type QACheckStatus = "passed" | "warning" | "failed" | "blocked" | "not_applicable";
export type QAOverallStatus = "passed" | "passed_with_warnings" | "failed" | "blocked" | "not_run";

export interface QACheckResult {
  check_key: string;
  title: string;
  status: QACheckStatus;
  blocking: boolean;
  summary: string;
  details: string[];
}

export interface PDFHyperlinkFinding {
  page_number: number;
  display_text: string | null;
  destination_url: string;
  link_type: string;
  validation_status: string;
  failure_reason: string | null;
  external_http_status: number | null;
}

export interface SpellingFinding {
  word: string;
  page_number: number;
  kind: "likely_spelling_error" | "unknown_word";
  context_excerpt: string;
  suggestions: string[];
}

export interface JDKeywordMatchItem {
  requirement_id: number;
  display_label: string;
  classification: string;
  category_group: string;
  match_status: "exact_match" | "normalized_or_synonym_match" | "missing_from_pdf";
  found_pages: number[];
  matched_phrase: string | null;
  evidence_classification: string | null;
  in_pdf_without_verified_evidence: boolean;
  evidenced_but_missing_from_pdf: boolean;
}

export interface JDKnowledgeCoverageReport {
  job_id: number;
  job_title: string;
  is_ats_score: false;
  disclaimer: string;
  formula_description: string;
  total_requirements: number;
  matched_count: number;
  missing_count: number;
  coverage_pct: number;
  items: JDKeywordMatchItem[];
  missing_keywords: string[];
  evidenced_but_missing_from_pdf: string[];
  in_pdf_without_verified_evidence: string[];
  limitations: string[];
}

export interface PdfQaRun {
  id: number;
  target_kind: "tailored_version" | "resume_document";
  tailored_version_id: number | null;
  resume_document_id: number | null;
  job_id: number | null;
  agent_run_id: number | null;
  pdf_rel_path: string;
  pdf_sha256: string;
  is_stale_hash: boolean;
  qa_policy_version: string;
  page_limit_policy: PageLimitPolicy;
  strict_page_limit: boolean;
  check_external_links: boolean;
  overall_status: QAOverallStatus;
  page_count: number | null;
  text_char_count: number;
  extracted_text_preview: string;
  extracted_text_rel_path: string | null;
  json_report_rel_path: string | null;
  markdown_report_rel_path: string | null;
  checks: QACheckResult[];
  hyperlinks: PDFHyperlinkFinding[];
  spelling_findings: SpellingFinding[];
  coverage_report: JDKnowledgeCoverageReport | null;
  warnings: string[];
  blocking_errors: string[];
  summary_text: string;
  created_at: string;
}

export interface PdfQaHistory {
  target_kind: "tailored_version" | "resume_document";
  target_id: number;
  current_pdf_sha256: string | null;
  latest_run: PdfQaRun | null;
  latest_passed_run: PdfQaRun | null;
  history: PdfQaRun[];
}

export interface CustomDictionaryTerm {
  id: number;
  term: string;
  normalized_term: string;
  category: "user_custom" | "technical" | "company" | "name";
  notes: string | null;
  created_at: string;
}

export function fetchPdfQaHistory(
  targetKind: "tailored_version" | "resume_document",
  targetId: number,
): Promise<PdfQaHistory> {
  return apiFetch<PdfQaHistory>(
    `/resumes/qa/history?target_kind=${targetKind}&target_id=${targetId}`,
  );
}

export function runPdfQa(payload: {
  target_kind: "tailored_version" | "resume_document";
  tailored_version_id?: number;
  resume_document_id?: number;
  job_id?: number;
  page_limit_policy?: PageLimitPolicy;
  strict_page_limit?: boolean;
  check_external_links?: boolean;
}): Promise<PdfQaRun> {
  return apiFetch<PdfQaRun>("/resumes/qa/run", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listCustomDictionary(): Promise<CustomDictionaryTerm[]> {
  return apiFetch<CustomDictionaryTerm[]>("/resumes/qa/dictionary");
}

export function addCustomDictionaryTerm(payload: {
  term: string;
  category?: "user_custom" | "technical" | "company" | "name";
  notes?: string;
}): Promise<CustomDictionaryTerm> {
  return apiFetch<CustomDictionaryTerm>("/resumes/qa/dictionary", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteCustomDictionaryTerm(termId: number): Promise<{ deleted_id: number }> {
  return apiFetch<{ deleted_id: number }>(`/resumes/qa/dictionary/${termId}`, {
    method: "DELETE",
  });
}

export function qaReportDownloadUrl(qaRunId: number, fmt: "json" | "markdown"): string {
  return `${API_BASE}/resumes/qa/runs/${qaRunId}/report/${fmt}`;
}
