import { apiFetch } from "./client";
import type { ATSPlatform } from "./formAnalyzer";

export type VerificationState =
  | "verified_submitted"
  | "likely_submitted"
  | "submission_status_unknown"
  | "submission_failed"
  | "not_submitted";

export interface PreSubmitReviewSummary {
  application_id: number;
  job_id: number;
  job_title: string;
  company_name: string;
  platform: ATSPlatform;
  target_url_redacted: string | null;
  autofill_session_id: number | null;
  approved_documents: {
    filename: string;
    version: string;
    sha256_prefix: string;
    p704_qa_status: string | null;
    upload_status: string;
  }[];
  populated_fields: { label: string; required_status: string; execution_status: string }[];
  manual_or_left_fields: { label: string; required_status: string; execution_status: string }[];
  legal_or_sensitive_fields: { label: string; required_status: string; execution_status: string }[];
  warnings: string[];
  duplicate_detected: boolean;
  existing_verification_state: VerificationState | null;
  existing_application_status: string | null;
  duplicate_warning: string | null;
}

export interface SubmissionProofArtifact {
  id: number;
  application_id: number;
  verification_id: number;
  platform: ATSPlatform;
  capture_mode: "targeted_region" | "viewport_fallback" | "user_uploaded_manual";
  preview_rel_path: string | null;
  saved_rel_path: string | null;
  image_url: string;
  screenshot_sha256: string;
  file_size_bytes: number;
  redaction_status: string;
  user_approved: boolean;
  user_rejected: boolean;
  approved_at: string | null;
  capture_notes: string | null;
  captured_at: string;
  created_at: string;
}

export interface SubmissionVerificationEvent {
  id: number;
  verification_id: number;
  application_id: number;
  event_type: string;
  verification_state: VerificationState;
  actor: string;
  notes: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface SubmissionVerification {
  id: number;
  application_id: number;
  job_id: number;
  autofill_session_id: number | null;
  snapshot_id: number | null;
  platform: ATSPlatform;
  target_origin: string | null;
  confirmation_url_redacted: string | null;
  verification_state: VerificationState;
  user_confirmed_submitted: boolean;
  submission_observed_flag: boolean;
  submission_http_status: number | null;
  employer_confirmation_detected: boolean;
  user_manually_verified: boolean;
  pre_submit_review_confirmed: boolean;
  pre_submit_summary: Record<string, unknown>;
  confirmation_id: string | null;
  confirmation_id_status: "detected" | "not_detected" | "user_entered";
  confirmation_id_source: string | null;
  confirmation_id_confidence: string | null;
  evidence_signals: string[];
  warnings: string[];
  failure_or_unknown_reason: string | null;
  duplicate_override_confirmed: boolean;
  duplicate_override_reason: string | null;
  application_updated: boolean;
  created_at: string;
  updated_at: string;
  proofs: SubmissionProofArtifact[];
  events: SubmissionVerificationEvent[];
}

export interface SubmissionWorkspace {
  application_id: number;
  job_id: number;
  current_application_status: string;
  browser_live_for_active_session: boolean;
  duplicate_submitted_exists: boolean;
  unknown_submission_exists: boolean;
  retry_block_warning: string | null;
  verifications: SubmissionVerification[];
  latest_verification: SubmissionVerification | null;
}

export function fetchSubmissionWorkspace(applicationId: number): Promise<SubmissionWorkspace> {
  return apiFetch<SubmissionWorkspace>(
    `/api/v1/automation/submissions/workspace?application_id=${applicationId}`,
  );
}

export function previewPreSubmitReview(payload: {
  application_id: number;
  autofill_session_id?: number | null;
  allow_duplicate_override?: boolean;
  duplicate_override_reason?: string | null;
}): Promise<PreSubmitReviewSummary> {
  return apiFetch<PreSubmitReviewSummary>("/api/v1/automation/submissions/pre-submit-review", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function authorizeSubmissionHandoff(payload: {
  application_id: number;
  autofill_session_id?: number | null;
  confirm_application_reviewed: boolean;
  authorize_post_observation?: boolean;
  allowed_form_action_path?: string | null;
  allow_duplicate_override?: boolean;
  duplicate_override_reason?: string | null;
}): Promise<SubmissionVerification> {
  return apiFetch<SubmissionVerification>("/api/v1/automation/submissions/handoff", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function verifyBrowserSubmission(
  verificationId: number,
  payload: {
    user_confirmed_submitted: boolean;
    capture_screenshot_preview?: boolean;
    update_application_lifecycle?: boolean;
  },
): Promise<SubmissionVerification> {
  return apiFetch<SubmissionVerification>(
    `/api/v1/automation/submissions/${verificationId}/verify-browser`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function recordManualSubmissionOutcome(
  verificationId: number,
  payload: {
    verification_state: VerificationState;
    user_confirmed_submitted: boolean;
    confirmation_id?: string | null;
    confirmation_url?: string | null;
    notes?: string | null;
    update_application_lifecycle?: boolean;
  },
): Promise<SubmissionVerification> {
  return apiFetch<SubmissionVerification>(
    `/api/v1/automation/submissions/${verificationId}/manual-outcome`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function updateConfirmationId(
  verificationId: number,
  payload: { confirmation_id: string; note?: string | null },
): Promise<SubmissionVerification> {
  return apiFetch<SubmissionVerification>(
    `/api/v1/automation/submissions/${verificationId}/confirmation-id`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function reviewScreenshotProof(
  proofId: number,
  payload: { approve: boolean; note?: string | null },
): Promise<SubmissionVerification> {
  return apiFetch<SubmissionVerification>(
    `/api/v1/automation/submissions/proofs/${proofId}/approve`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export async function uploadManualProof(
  verificationId: number,
  file: File,
  note?: string,
): Promise<SubmissionVerification> {
  const buf = await file.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 1) {
    bin += String.fromCharCode(bytes[i]);
  }
  const b64 = btoa(bin);
  return apiFetch<SubmissionVerification>(
    `/api/v1/automation/submissions/${verificationId}/proofs/manual-upload`,
    {
      method: "POST",
      body: JSON.stringify({
        filename: file.name,
        content_base64: b64,
        note: note ?? null,
      }),
    },
  );
}
