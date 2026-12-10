import { apiFetch } from "./client";

export type ATSPlatform = "greenhouse" | "lever" | "ashby" | "unknown";
export type PlatformConfidence = "high" | "medium" | "low" | "none";
export type MappingStatus =
  | "high_confidence"
  | "medium_confidence"
  | "low_confidence"
  | "unmapped"
  | "requires_user_confirmation";
export type UserMappingDecision =
  | "pending"
  | "confirmed"
  | "corrected"
  | "rejected"
  | "manual_fill_required";
export type AnalysisRunStatus =
  | "running"
  | "succeeded"
  | "partial"
  | "unsupported"
  | "login_required"
  | "blocked_ssrf"
  | "blocked_captcha"
  | "browser_unavailable"
  | "failed"
  | "cancelled";

export interface BrowserAvailability {
  playwright_installed: boolean;
  playwright_version: string | null;
  playwright_browsers_path: string | null;
  cached_chromium_available: boolean;
  chrome_path: string | null;
  edge_path: string | null;
  preferred_engine: string | null;
  is_ready: boolean;
  missing_prerequisite: string | null;
  manual_setup_hint: string | null;
}

export interface CandidateUrlOption {
  url: string;
  url_redacted: string;
  source: string;
  provider_hint: string;
}

export interface FormAnalyzeTargetPreview {
  job_id: number | null;
  application_id: number | null;
  job_title: string | null;
  company_name: string | null;
  candidate_urls: CandidateUrlOption[];
  recommended_url: string | null;
  recommended_url_redacted: string | null;
  hinted_platform: ATSPlatform;
  browser_availability: BrowserAvailability;
  read_only_notice: string;
}

export interface FormFieldMapping {
  id: number;
  snapshot_id: number;
  field_id: number;
  suggested_source_entity: string | null;
  suggested_source_field: string | null;
  suggested_source_record_id: number | null;
  suggested_source_label: string | null;
  preview_value_hint: string | null;
  mapping_status: MappingStatus;
  mapping_reason: string;
  requires_manual_confirmation: boolean;
  is_sensitive_field: boolean;
  user_decision: UserMappingDecision;
  user_source_entity: string | null;
  user_source_field: string | null;
  user_source_record_id: number | null;
  user_override_note: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FormFieldItem {
  id: number;
  snapshot_id: number;
  field_order: number;
  stable_field_key: string;
  canonical_field_type: string;
  field_group: string;
  label: string;
  section_heading: string | null;
  control_type: string;
  required_status: "required" | "optional" | "uncertain";
  is_visible: boolean;
  is_multi_select: boolean;
  is_embedded_frame: boolean;
  conditional_visibility_hint: string | null;
  placeholder: string | null;
  aria_label: string | null;
  aria_description: string | null;
  min_length: number | null;
  max_length: number | null;
  numeric_min: number | null;
  numeric_max: number | null;
  validation_pattern: string | null;
  accepted_file_types: string[];
  file_max_size_hint: string | null;
  option_labels: string[];
  platform_metadata: Record<string, unknown>;
  extraction_confidence: "high" | "medium" | "low";
  warnings: string[];
  requires_manual_review: boolean;
  mapping: FormFieldMapping | null;
}

export interface FormSnapshotDiff {
  parent_snapshot_id: number;
  parent_version: number;
  schema_changed: boolean;
  added_fields: { stable_field_key: string; label: string }[];
  removed_fields: { stable_field_key: string; label: string }[];
  label_changes: { stable_field_key: string; old_label: string; new_label: string }[];
  required_changes: {
    stable_field_key: string;
    label: string;
    old_required: string;
    new_required: string;
  }[];
  option_changes: {
    stable_field_key: string;
    label: string;
    added_options: string[];
    removed_options: string[];
  }[];
  validation_changes: {
    stable_field_key: string;
    label: string;
    old: Record<string, unknown>;
    new: Record<string, unknown>;
  }[];
}

export interface FormAnalysisSnapshotSummary {
  id: number;
  run_id: number;
  job_id: number | null;
  application_id: number | null;
  parent_snapshot_id: number | null;
  snapshot_version: number;
  platform: ATSPlatform;
  platform_confidence: PlatformConfidence;
  is_supported: boolean;
  requires_manual_inspection: boolean;
  target_origin: string;
  target_url_redacted: string;
  detected_step_label: string | null;
  has_uninspected_steps: boolean;
  schema_sha256: string;
  analyzer_version: string;
  review_status: "unreviewed" | "reviewed" | "superseded";
  is_stale: boolean;
  stale_reason: string | null;
  total_fields: number;
  required_fields_count: number;
  optional_fields_count: number;
  uncertain_required_count: number;
  unmapped_fields_count: number;
  requires_confirmation_count: number;
  required_file_uploads_count: number;
  unsupported_controls_count: number;
  created_at: string;
  updated_at: string;
}

export interface FormAnalysisSnapshotDetail extends FormAnalysisSnapshotSummary {
  detected_step_index: number | null;
  estimated_total_steps: number | null;
  uninspected_step_notes: string[];
  warnings: string[];
  detection_evidence: string[];
  summary_groups: Record<string, number>;
  diff_from_parent: FormSnapshotDiff | null;
  fields: FormFieldItem[];
  audit_logs: {
    id: number;
    action: string;
    details: Record<string, unknown>;
    created_at: string;
  }[];
  read_only_notice: string;
}

export interface FormAnalysisRun {
  id: number;
  job_id: number | null;
  application_id: number | null;
  requested_url_redacted: string;
  requested_origin: string | null;
  resolved_url_redacted: string | null;
  resolved_origin: string | null;
  status: AnalysisRunStatus;
  detected_platform: ATSPlatform;
  platform_confidence: PlatformConfidence;
  is_supported: boolean;
  requires_manual_inspection: boolean;
  detection_evidence: string[];
  browser_engine: string | null;
  playwright_version: string | null;
  blocked_reason: string | null;
  warnings: string[];
  started_at: string;
  completed_at: string | null;
  duration_ms: number | null;
}

export interface FormAnalyzeActionResponse {
  run: FormAnalysisRun;
  snapshot: FormAnalysisSnapshotDetail | null;
  notice: string;
}

export interface FormAnalyzerWorkspace {
  browser_availability: BrowserAvailability;
  target_preview: FormAnalyzeTargetPreview | null;
  runs: FormAnalysisRun[];
  snapshots: FormAnalysisSnapshotSummary[];
  latest_snapshot: FormAnalysisSnapshotDetail | null;
  candidate_mapping_sources: { entity: string; label: string }[];
}

export function fetchAnalyzerWorkspace(params: {
  jobId?: number | null;
  applicationId?: number | null;
}): Promise<FormAnalyzerWorkspace> {
  const qs = new URLSearchParams();
  if (params.jobId) qs.set("job_id", String(params.jobId));
  if (params.applicationId) qs.set("application_id", String(params.applicationId));
  return apiFetch<FormAnalyzerWorkspace>(`/automation/form-analyzer/workspace?${qs.toString()}`);
}

export function analyzeApplicationForm(payload: {
  job_id?: number | null;
  application_id?: number | null;
  target_url?: string | null;
  confirm_target_navigation: boolean;
}): Promise<FormAnalyzeActionResponse> {
  return apiFetch<FormAnalyzeActionResponse>("/automation/form-analyzer/analyze", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchFormSnapshot(snapshotId: number): Promise<FormAnalysisSnapshotDetail> {
  return apiFetch<FormAnalysisSnapshotDetail>(
    `/automation/form-analyzer/snapshots/${snapshotId}`,
  );
}

export function updateFieldMapping(
  snapshotId: number,
  fieldId: number,
  payload: {
    user_decision: UserMappingDecision;
    user_source_entity?: string | null;
    user_source_field?: string | null;
    user_source_record_id?: number | null;
    user_override_note?: string | null;
  },
): Promise<FormAnalysisSnapshotDetail> {
  return apiFetch<FormAnalysisSnapshotDetail>(
    `/automation/form-analyzer/snapshots/${snapshotId}/fields/${fieldId}/mapping`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function markSnapshotReviewed(
  snapshotId: number,
  note?: string,
): Promise<FormAnalysisSnapshotDetail> {
  return apiFetch<FormAnalysisSnapshotDetail>(
    `/automation/form-analyzer/snapshots/${snapshotId}/review`,
    {
      method: "POST",
      body: JSON.stringify({ review_status: "reviewed", note: note ?? null }),
    },
  );
}
