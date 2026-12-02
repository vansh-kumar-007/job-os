import { apiFetch } from "./client";

export interface CsvRowValidationError {
  row_number: number;
  field_name: string;
  problem: string;
  suggested_correction: string;
}

export interface CsvDuplicateRef {
  id: number | null;
  csv_row_number: number | null;
  title: string;
  company_name: string;
  match_reason: string;
}

export interface CsvPreviewRow {
  row_number: number;
  validation_status: "valid" | "invalid" | "potential_duplicate";
  outcome: string;
  outcome_reason: string | null;
  imported_job_id: number | null;
  raw_row: Record<string, string>;
  title: string | null;
  company_name: string | null;
  location: string | null;
  work_mode: string;
  employment_type: string;
  apply_url: string | null;
  source_name: string;
  posted_at: string | null;
  deadline_at: string | null;
  extracted_skills: string[];
  errors: CsvRowValidationError[];
  warnings: string[];
  duplicate_candidates: CsvDuplicateRef[];
}

export interface CsvBatchPreview {
  batch_id: number;
  filename: string;
  encoding: string;
  status: "previewed" | "completed" | "partial_success" | "failed" | "cancelled";
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  duplicate_rows: number;
  imported_count: number;
  updated_count: number;
  skipped_count: number;
  failed_count: number;
  missing_required_count: number;
  headers: string[];
  column_mapping: Record<string, string | null>;
  unknown_headers: string[];
  available_target_fields: string[];
  warnings: string[];
  rows: CsvPreviewRow[];
  created_at: string;
  completed_at: string | null;
}

export function csvTemplateDownloadUrl(): string {
  const base = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";
  return `${base}/jobs/import/csv/template`;
}

export function csvSummaryDownloadUrl(batchId: number): string {
  const base = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";
  return `${base}/jobs/import/csv/${batchId}/summary.csv`;
}

export function previewCsvUpload(payload: {
  filename: string;
  csv_content?: string | null;
  csv_base64?: string | null;
  column_mapping?: Record<string, string | null>;
  remember_mappings?: boolean;
}): Promise<CsvBatchPreview> {
  return apiFetch<CsvBatchPreview>("/jobs/import/csv/preview", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function remapCsvBatch(
  batchId: number,
  columnMapping: Record<string, string | null>,
  rememberMappings = true,
): Promise<CsvBatchPreview> {
  return apiFetch<CsvBatchPreview>(`/jobs/import/csv/${batchId}/remap`, {
    method: "POST",
    body: JSON.stringify({
      column_mapping: columnMapping,
      remember_mappings: rememberMappings,
    }),
  });
}

export function commitCsvBatch(
  batchId: number,
  payload: {
    mode?: "valid_only" | "selected";
    selected_row_numbers?: number[];
    allow_duplicate_row_numbers?: number[];
    allow_all_duplicates?: boolean;
    cancel?: boolean;
  },
): Promise<CsvBatchPreview> {
  return apiFetch<CsvBatchPreview>(`/jobs/import/csv/${batchId}/commit`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
