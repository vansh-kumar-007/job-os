import { apiFetch } from "./client";
import type { ATSPlatform, BrowserAvailability } from "./formAnalyzer";

export type AutofillSessionStatus =
  | "ready_for_review"
  | "awaiting_approval"
  | "approved"
  | "filling"
  | "paused_for_human"
  | "filled_pending_review"
  | "blocked"
  | "cancelled"
  | "expired";

export type FieldApprovalDecision =
  | "pending"
  | "approved"
  | "rejected"
  | "manual_required"
  | "leave_blank";

export type FieldExecutionStatus =
  | "pending"
  | "filled"
  | "uploaded"
  | "skipped"
  | "manual_required"
  | "blocked"
  | "failed";

export interface EligibleDocumentCandidate {
  document_kind:
    | "resume_tailored_version"
    | "resume_document"
    | "cover_letter"
    | "certification_attachment";
  source_record_id: number;
  display_label: string;
  original_filename: string;
  version_label: string | null;
  stored_rel_path: string;
  live_sha256: string | null;
  expected_sha256: string | null;
  file_exists: boolean;
  file_size_bytes: number | null;
  file_extension: string | null;
  p705_status: string | null;
  p704_qa_run_id: number | null;
  p704_qa_status: string | null;
  qa_verified: boolean;
  hash_verified: boolean;
  is_stale: boolean;
  is_eligible_for_autofill: boolean;
  preferred_resume: boolean;
  block_reason: string | null;
  warnings: string[];
}

export interface AutofillDocumentApproval {
  id: number;
  session_id: number;
  session_field_id: number;
  document_kind: EligibleDocumentCandidate["document_kind"];
  source_record_id: number;
  display_label: string;
  original_filename: string;
  version_label: string | null;
  stored_rel_path: string;
  expected_sha256: string;
  verified_file_size_bytes: number;
  p705_status: string | null;
  p704_qa_run_id: number | null;
  p704_qa_status: string | null;
  qa_verified: boolean;
  is_stale: boolean;
  validation_warnings: string[];
  approval_status: "pending" | "approved" | "rejected";
  approved_at: string | null;
  upload_status: "pending" | "uploaded" | "blocked" | "skipped" | "failed";
  created_at: string;
  updated_at: string;
}

export interface AutofillSessionField {
  id: number;
  session_id: number;
  snapshot_field_id: number;
  field_order: number;
  stable_field_key: string;
  label: string;
  canonical_field_type: string;
  control_type: string;
  required_status: "required" | "optional" | "uncertain";
  source_entity: string | null;
  source_field: string | null;
  source_record_id: number | null;
  source_label: string | null;
  mapping_confidence: string;
  is_sensitive_or_legal: boolean;
  is_upload_field: boolean;
  always_manual_only: boolean;
  proposed_value: string | null;
  proposed_value_masked: string | null;
  approved_value: string | null;
  approved_value_masked: string | null;
  user_edited: boolean;
  approval_status: FieldApprovalDecision;
  execution_status: FieldExecutionStatus;
  execution_message: string | null;
  warnings: string[];
  option_labels: string[];
  accepted_file_types: string[];
  document_approval: AutofillDocumentApproval | null;
  updated_at: string;
}

export interface AutofillSessionEvent {
  id: number;
  session_id: number;
  event_type: string;
  from_status: string | null;
  to_status: string | null;
  actor: string;
  reason: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AutofillSessionDetail {
  id: number;
  application_id: number;
  job_id: number;
  snapshot_id: number;
  platform: ATSPlatform;
  target_origin: string;
  target_url_redacted: string;
  schema_sha256: string;
  candidate_data_fingerprint: string;
  status: AutofillSessionStatus;
  pause_reason_code: string | null;
  pause_reason_detail: string | null;
  visible_browser: boolean;
  has_active_token: boolean;
  token_consumed: boolean;
  approved_at: string | null;
  approval_expires_at: string | null;
  token_consumed_at: string | null;
  populated_fields_count: number;
  manual_required_count: number;
  skipped_fields_count: number;
  failed_fields_count: number;
  warnings: string[];
  last_step_label: string | null;
  browser_engine: string | null;
  playwright_version: string | null;
  recovery_note: string | null;
  browser_live: boolean;
  can_submit_manually_in_browser: boolean;
  created_at: string;
  updated_at: string;
  fields: AutofillSessionField[];
  events: AutofillSessionEvent[];
}

export interface SessionApproveResult {
  session: AutofillSessionDetail;
  approval_token: string;
  expires_at: string;
  binding_summary: Record<string, unknown>;
}

export interface AutofillWorkspace {
  application_id: number;
  job_id: number;
  job_title: string;
  company_name: string;
  browser_availability: BrowserAvailability;
  eligible_documents: EligibleDocumentCandidate[];
  sessions: AutofillSessionDetail[];
  active_session: AutofillSessionDetail | null;
}

export function fetchAutofillWorkspace(applicationId: number): Promise<AutofillWorkspace> {
  return apiFetch<AutofillWorkspace>(
    `/api/v1/automation/autofill/workspace?application_id=${applicationId}`,
  );
}

export function prepareAutofillSession(payload: {
  application_id: number;
  snapshot_id?: number | null;
  visible_browser?: boolean;
}): Promise<AutofillSessionDetail> {
  return apiFetch<AutofillSessionDetail>("/api/v1/automation/autofill/sessions/prepare", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAutofillFields(
  sessionId: number,
  decisions: {
    session_field_id: number;
    approval_status: FieldApprovalDecision;
    approved_value?: string | null;
    user_edited?: boolean;
  }[],
): Promise<AutofillSessionDetail> {
  return apiFetch<AutofillSessionDetail>(
    `/api/v1/automation/autofill/sessions/${sessionId}/fields`,
    {
      method: "PATCH",
      body: JSON.stringify({ decisions }),
    },
  );
}

export function selectAutofillDocument(
  sessionId: number,
  payload: {
    session_field_id: number;
    document_kind: EligibleDocumentCandidate["document_kind"];
    source_record_id: number;
    approve: boolean;
  },
): Promise<AutofillSessionDetail> {
  return apiFetch<AutofillSessionDetail>(
    `/api/v1/automation/autofill/sessions/${sessionId}/documents`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function approveAutofillSession(
  sessionId: number,
  payload: {
    confirm_exact_application: boolean;
    confirm_values_reviewed: boolean;
    ttl_minutes?: number;
  },
): Promise<SessionApproveResult> {
  return apiFetch<SessionApproveResult>(
    `/api/v1/automation/autofill/sessions/${sessionId}/approve`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function executeAutofillSession(
  sessionId: number,
  payload: {
    approval_token: string;
    target_url?: string | null;
  },
): Promise<AutofillSessionDetail> {
  return apiFetch<AutofillSessionDetail>(
    `/api/v1/automation/autofill/sessions/${sessionId}/execute`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function pauseAutofillSession(
  sessionId: number,
  reason?: string,
): Promise<AutofillSessionDetail> {
  return apiFetch<AutofillSessionDetail>(
    `/api/v1/automation/autofill/sessions/${sessionId}/pause`,
    {
      method: "POST",
      body: JSON.stringify({ reason: reason ?? null }),
    },
  );
}

export function resumeAutofillSession(
  sessionId: number,
  payload: { confirm_human_step_completed: boolean; note?: string | null },
): Promise<AutofillSessionDetail> {
  return apiFetch<AutofillSessionDetail>(
    `/api/v1/automation/autofill/sessions/${sessionId}/resume`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function cancelAutofillSession(
  sessionId: number,
  reason?: string,
): Promise<AutofillSessionDetail> {
  return apiFetch<AutofillSessionDetail>(
    `/api/v1/automation/autofill/sessions/${sessionId}/cancel`,
    {
      method: "POST",
      body: JSON.stringify({ reason: reason ?? null }),
    },
  );
}
