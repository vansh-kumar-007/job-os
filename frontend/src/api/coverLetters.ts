import { API_BASE, apiFetch } from "./client";

export type CoverLetterTone =
  | "professional_direct"
  | "confident_natural"
  | "concise";

export type CoverLetterReviewStatus =
  | "draft"
  | "reviewed"
  | "approved"
  | "rejected";

export interface CoverLetterEvidenceItem {
  evidence_key: string;
  source_type: string;
  source_ref_id: number | null;
  source_title: string;
  supporting_excerpt: string | null;
  jd_requirement_id: number | null;
  verification_level: "verified" | "user_confirmed" | "user_supplied";
}

export interface CoverLetterCompanyClaimCitation {
  claim_id: number;
  claim_category: string;
  claim_text: string;
  confidence_level: "Verified" | "Likely" | "Unverified";
  verification_status: string;
  source_url: string;
  included_in_draft: boolean;
  exclusion_reason: string | null;
}

export interface CoverLetterItem {
  id: number;
  job_id: number;
  company_id: number | null;
  tailored_version_id: number | null;
  agent_run_id: number | null;
  version_number: number;
  tone: CoverLetterTone;
  provider: string;
  model_name: string | null;
  candidate_name: string | null;
  user_motivation: string | null;
  generated_content_md: string;
  generated_content_txt: string;
  user_edited_content_md: string | null;
  active_content_md: string;
  active_content_txt: string;
  generated_sha256: string;
  edited_sha256: string | null;
  evidence_manifest: CoverLetterEvidenceItem[];
  company_claims: CoverLetterCompanyClaimCitation[];
  ungrounded_sentences: string[];
  warnings: string[];
  review_status: CoverLetterReviewStatus;
  approved_by_user: boolean;
  approved_at: string | null;
  linked_application_id: number | null;
  artifact_folder_rel_path: string;
  markdown_rel_path: string;
  text_rel_path: string;
  evidence_manifest_rel_path: string;
  created_at: string;
  updated_at: string;
}

export interface CoverLetterAuditLog {
  id: number;
  cover_letter_id: number;
  job_id: number;
  action: string;
  actor: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface CoverLetterWorkspace {
  job_id: number;
  job_title: string;
  company_name: string;
  company_id: number | null;
  approved_tailored_versions_count: number;
  latest_approved_version_id: number | null;
  verified_claims_available: number;
  likely_claims_available: number;
  unverified_claims_excluded: number;
  cover_letters: CoverLetterItem[];
  audit_logs: CoverLetterAuditLog[];
}

export function fetchCoverLetterWorkspace(
  jobId: number,
): Promise<CoverLetterWorkspace> {
  return apiFetch<CoverLetterWorkspace>(`/jobs/${jobId}/cover-letters`);
}

export function generateCoverLetter(
  jobId: number,
  payload: {
    tailored_version_id?: number | null;
    tone: CoverLetterTone;
    user_motivation?: string;
    include_likely_company_claims?: boolean;
    exclude_unverified_company_claims?: boolean;
    use_local_ollama?: boolean;
  },
): Promise<CoverLetterItem> {
  return apiFetch<CoverLetterItem>(`/jobs/${jobId}/cover-letters/generate`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function editCoverLetter(
  jobId: number,
  coverLetterId: number,
  payload: { user_edited_content_md: string; review_note?: string },
): Promise<CoverLetterItem> {
  return apiFetch<CoverLetterItem>(
    `/jobs/${jobId}/cover-letters/${coverLetterId}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function approveCoverLetter(
  jobId: number,
  coverLetterId: number,
  payload: {
    approve: boolean;
    allow_ungrounded_ack?: boolean;
    application_id?: number | null;
    reason?: string;
  },
): Promise<CoverLetterItem> {
  return apiFetch<CoverLetterItem>(
    `/jobs/${jobId}/cover-letters/${coverLetterId}/approve`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function coverLetterFileUrl(
  coverLetterId: number,
  fmt: "md" | "txt" | "manifest",
): string {
  return `${API_BASE}/jobs/cover-letters/${coverLetterId}/files/${fmt}`;
}
