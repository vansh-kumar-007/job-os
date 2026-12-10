import { API_BASE, apiFetch } from "./client";
import type { ContactDetail, InteractionChannel, RelationshipStatus } from "./contacts";
import type { PaginatedResponse } from "./search";

export type OutreachPurpose =
  | "cold_recruiter_intro"
  | "cold_hiring_manager_intro"
  | "alumni_networking"
  | "connection_request"
  | "referral_request"
  | "job_opportunity_enquiry"
  | "application_follow_up"
  | "post_application_follow_up"
  | "interview_follow_up"
  | "thank_you"
  | "post_conversation_follow_up"
  | "reconnect";

export type OutreachChannel =
  | "email"
  | "linkedin_connection"
  | "linkedin_message"
  | "follow_up";

export type OutreachTone =
  | "professional_direct"
  | "warm_conversational"
  | "concise"
  | "formal";

export type OutreachLength = "short" | "medium" | "standard";
export type OutreachProviderMode = "deterministic" | "ollama" | "gemini_free";
export type OutreachDraftStatus =
  | "draft"
  | "edited"
  | "ready_to_send"
  | "confirmed_sent"
  | "archived";

export interface OutreachEvidenceRef {
  evidence_key: string;
  source_type: string;
  source_id: number | null;
  source_title: string;
  supporting_excerpt: string | null;
  confidence_or_level: string | null;
  source_url: string | null;
}

export interface OutreachExcludedClaim {
  source_type: string;
  excerpt: string;
  reason: string;
}

export interface OutreachDraftVersionItem {
  id: number;
  draft_id: number;
  version_number: number;
  subject_snapshot: string | null;
  body_snapshot: string;
  provider: string;
  edit_kind: string;
  change_note: string | null;
  created_at: string;
}

export interface OutreachDraftAuditLogItem {
  id: number;
  draft_id: number;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface OutreachPendingCloudApproval {
  run_id: number;
  approval_token: string | null;
  provider: string;
  model_name: string | null;
  privacy_gate_status: string;
  sanitized_payload: Record<string, unknown>;
  redacted_fields: string[];
  excluded_fields: string[];
  provider_terms_notice: string | null;
  block_reason: string | null;
}

export interface OutreachDraftSummary {
  id: number;
  contact_id: number;
  contact_name: string;
  company_id: number | null;
  company_name: string | null;
  job_id: number | null;
  job_title: string | null;
  application_id: number | null;
  purpose: OutreachPurpose;
  purpose_label: string;
  channel: OutreachChannel;
  tone: OutreachTone;
  length_preference: OutreachLength;
  provider: "deterministic" | "local_llm" | "cloud_llm_with_consent";
  model_name: string | null;
  agent_run_id: number | null;
  status: OutreachDraftStatus;
  effective_subject: string | null;
  effective_body: string;
  char_count: number;
  current_version_number: number;
  has_manual_edits: boolean;
  confirmed_sent_at: string | null;
  confirmed_interaction_id: number | null;
  missing_context_warning_count: number;
  ungrounded_warning_count: number;
  created_at: string;
  updated_at: string;
}

export interface OutreachDraftDetail extends OutreachDraftSummary {
  user_talking_points: string | null;
  generated_subject: string | null;
  generated_body: string;
  edited_subject: string | null;
  edited_body: string | null;
  generated_sha256: string;
  edited_sha256: string | null;
  evidence_refs: OutreachEvidenceRef[];
  missing_context_warnings: string[];
  ungrounded_warnings: string[];
  excluded_claims: OutreachExcludedClaim[];
  safety_notices: string[];
  versions: OutreachDraftVersionItem[];
  audit_logs: OutreachDraftAuditLogItem[];
  manual_send_notice: string;
}

export interface OutreachDraftGeneratePayload {
  contact_id: number;
  company_id?: number | null;
  job_id?: number | null;
  application_id?: number | null;
  purpose: OutreachPurpose;
  channel: OutreachChannel;
  tone?: OutreachTone;
  length_preference?: OutreachLength;
  user_talking_points?: string | null;
  provider_mode?: OutreachProviderMode;
  model_name?: string | null;
  approval_token?: string | null;
  confirm_external_data_warning?: boolean;
}

export interface OutreachDraftActionResponse {
  status:
    | "created"
    | "fallback_deterministic"
    | "awaiting_approval"
    | "blocked_by_privacy"
    | "provider_unavailable";
  draft: OutreachDraftDetail | null;
  pending_cloud_approval: OutreachPendingCloudApproval | null;
  provider_notice: string;
}

export interface OutreachPurposeOption {
  purpose: OutreachPurpose;
  label: string;
  description: string;
}

export interface OutreachRecommendation {
  contact_id: number;
  contact_name: string;
  contact_category: string;
  relationship_status: string;
  do_not_contact: boolean;
  recommended_purpose: OutreachPurpose;
  purpose_reason: string;
  recommended_channel: OutreachChannel;
  has_confirmed_interactions: boolean;
  confirmed_interaction_count: number;
  last_interaction_at: string | null;
  last_interaction_channel: string | null;
  last_interaction_direction: string | null;
  last_interaction_summary: string | null;
  recent_contact_warning: string | null;
  due_follow_up_warning: string | null;
  available_purposes: OutreachPurposeOption[];
}

export function fetchOutreachRecommendations(contactId: number): Promise<OutreachRecommendation> {
  return apiFetch<OutreachRecommendation>(`/outreach/recommendations/${contactId}`);
}

export function listOutreachDrafts(params: {
  contact_id?: number;
  company_id?: number;
  job_id?: number;
  status?: string;
  q?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<PaginatedResponse<OutreachDraftSummary>> {
  const qs = new URLSearchParams();
  if (params.contact_id !== undefined) qs.set("contact_id", String(params.contact_id));
  if (params.company_id !== undefined) qs.set("company_id", String(params.company_id));
  if (params.job_id !== undefined) qs.set("job_id", String(params.job_id));
  if (params.status) qs.set("status", params.status);
  if (params.q) qs.set("q", params.q);
  if (params.limit !== undefined) qs.set("limit", String(params.limit));
  if (params.offset !== undefined) qs.set("offset", String(params.offset));
  const s = qs.toString();
  return apiFetch<PaginatedResponse<OutreachDraftSummary>>(
    `/outreach/drafts${s ? `?${s}` : ""}`,
  );
}

export function generateOutreachDraft(
  payload: OutreachDraftGeneratePayload,
): Promise<OutreachDraftActionResponse> {
  return apiFetch<OutreachDraftActionResponse>("/outreach/drafts", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function approveCloudOutreachDraft(
  runId: number,
  payload: {
    approve: boolean;
    approval_token: string;
    confirm_external_data_warning: boolean;
    decision_note?: string;
    draft_request: OutreachDraftGeneratePayload;
  },
): Promise<OutreachDraftActionResponse> {
  return apiFetch<OutreachDraftActionResponse>(`/outreach/drafts/approve-cloud/${runId}`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchOutreachDraft(draftId: number): Promise<OutreachDraftDetail> {
  return apiFetch<OutreachDraftDetail>(`/outreach/drafts/${draftId}`);
}

export function updateOutreachDraft(
  draftId: number,
  payload: {
    edited_subject?: string | null;
    edited_body: string;
    status?: "draft" | "edited" | "ready_to_send" | "archived";
    change_note?: string | null;
  },
): Promise<OutreachDraftDetail> {
  return apiFetch<OutreachDraftDetail>(`/outreach/drafts/${draftId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function getOutreachExportUrl(draftId: number, fmt: "md" | "txt"): string {
  return `${API_BASE}/outreach/drafts/${draftId}/export/${fmt}`;
}

export function confirmOutreachDraftSent(
  draftId: number,
  payload: {
    channel?: InteractionChannel | null;
    sent_at?: string | null;
    interaction_summary?: string | null;
    outcome?: string | null;
    private_notes?: string | null;
    follow_up_required?: boolean;
    schedule_follow_up_date?: string | null;
    schedule_follow_up_title?: string | null;
    complete_follow_up_id?: number | null;
    new_relationship_status?: RelationshipStatus | null;
  },
): Promise<{ draft: OutreachDraftDetail; contact: ContactDetail }> {
  return apiFetch<{ draft: OutreachDraftDetail; contact: ContactDetail }>(
    `/outreach/drafts/${draftId}/confirm-sent`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}
