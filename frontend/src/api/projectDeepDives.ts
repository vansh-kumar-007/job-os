import { apiFetch } from "./client";

export type DeepDiveStatus = "draft" | "reviewed" | "approved" | "superseded" | "archived";
export type ClaimClassification =
  | "verified"
  | "user_confirmed"
  | "inferred_needs_confirmation"
  | "unsupported";

export interface DeepDiveEvidenceRef {
  source_type: string;
  source_ref_id: number | null;
  title: string;
  file_rel_path: string | null;
  symbol_name: string | null;
  excerpt: string | null;
}

export interface PortfolioProjectOverview {
  repository_id: number;
  name: string;
  full_name: string;
  html_url: string;
  description: string | null;
  primary_language: string | null;
  category: string;
  clone_status: string;
  has_analysis_snapshot: boolean;
  snapshot_id: number | null;
  snapshot_version: number | null;
  primary_architecture: string | null;
  evidence_confidence: string | null;
  detected_frameworks: string[];
  detected_databases: string[];
  ownership_type: string;
  completion_status: string;
  verified_skills_count: number;
  latest_deep_dive_id: number | null;
  latest_deep_dive_version: number | null;
  latest_deep_dive_status: DeepDiveStatus | null;
  latest_deep_dive_is_stale: boolean;
}

export interface DeepDiveClaim {
  id: number;
  deep_dive_id: number;
  section_key: string;
  claim_text: string;
  classification: ClaimClassification;
  evidence_refs: DeepDiveEvidenceRef[];
  user_status: "pending" | "confirmed" | "rejected";
  user_note: string | null;
  is_metric_claim: boolean;
  is_ownership_claim: boolean;
  created_at: string;
  updated_at: string;
}

export interface DeepDiveQuestion {
  id: number;
  deep_dive_id: number;
  question_kind: "tradeoff" | "question_bank";
  category: string;
  question_order: number;
  question_text: string;
  evidence_status:
    | "verified"
    | "user_confirmed"
    | "inferred_needs_confirmation"
    | "needs_user_confirmation";
  generated_concise_answer: string | null;
  edited_concise_answer: string | null;
  effective_concise_answer: string | null;
  technical_reasoning: string | null;
  tradeoff_explanation: string | null;
  evidence_refs: DeepDiveEvidenceRef[];
  caveat_or_limitation: string | null;
  follow_up_questions: string[];
  missing_info_prompt: string | null;
  is_manually_edited: boolean;
  created_at: string;
  updated_at: string;
}

export interface DeepDiveJobEmphasis {
  job_id: number | null;
  job_title: string | null;
  company_name: string | null;
  supported_requirements: string[];
  partial_or_transferable: string[];
  unsupported_requirements: string[];
  recommended_focus_topics: string[];
  ranking_score: number | null;
  disclaimer: string;
}

export interface DeepDiveVersionSummary {
  id: number;
  version_number: number;
  status: DeepDiveStatus;
  job_id: number | null;
  job_title: string | null;
  snapshot_id: number | null;
  generation_mode: "deterministic" | "ollama_assisted";
  is_stale: boolean;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectDeepDiveDetail {
  id: number;
  repository_id: number;
  repository_name: string;
  repository_full_name: string;
  repository_url: string;
  job_id: number | null;
  job_title: string | null;
  snapshot_id: number | null;
  snapshot_version: number | null;
  version_number: number;
  parent_version_id: number | null;
  source_fingerprint: string;
  is_stale: boolean;
  stale_reasons: string[];
  status: DeepDiveStatus;
  generation_mode: "deterministic" | "ollama_assisted";
  model_name: string | null;
  agent_run_id: number | null;
  generated_pitch_30s: string;
  edited_pitch_30s: string | null;
  effective_pitch_30s: string;
  pitch_30s_word_count: number;
  generated_pitch_2m: string;
  edited_pitch_2m: string | null;
  effective_pitch_2m: string;
  pitch_2m_word_count: number;
  generated_architecture_md: string;
  edited_architecture_md: string | null;
  effective_architecture_md: string;
  architecture_mermaid: string | null;
  has_manual_edits: boolean;
  warnings: string[];
  job_emphasis: DeepDiveJobEmphasis;
  generation_notes: string | null;
  claims: DeepDiveClaim[];
  tradeoff_questions: DeepDiveQuestion[];
  question_bank: DeepDiveQuestion[];
  version_history: DeepDiveVersionSummary[];
  audit_logs: Array<{
    id: number;
    deep_dive_id: number;
    repository_id: number;
    action: string;
    actor: string;
    details: Record<string, unknown>;
    created_at: string;
  }>;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectDeepDiveRegeneratePreview {
  repository_id: number;
  existing_approved_id: number | null;
  existing_approved_version: number | null;
  existing_is_stale: boolean;
  stale_reasons: string[];
  existing_manual_edit_count: number;
  existing_confirmed_claims_count: number;
  preserved_note: string;
  proposed_pitch_30s: string;
  proposed_pitch_30s_words: number;
  proposed_pitch_2m: string;
  proposed_pitch_2m_words: number;
  proposed_architecture_summary: string;
  warnings: string[];
  job_emphasis: DeepDiveJobEmphasis;
}

export async function fetchPortfolioProjectsForDeepDive(): Promise<PortfolioProjectOverview[]> {
  return apiFetch<PortfolioProjectOverview[]>("/interviews/projects");
}

export async function fetchProjectDeepDives(
  repositoryId?: number,
): Promise<ProjectDeepDiveDetail[]> {
  const qs = repositoryId !== undefined ? `?repository_id=${repositoryId}` : "";
  return apiFetch<ProjectDeepDiveDetail[]>(`/interviews/deep-dives${qs}`);
}

export async function fetchProjectDeepDiveDetail(
  deepDiveId: number,
): Promise<ProjectDeepDiveDetail> {
  return apiFetch<ProjectDeepDiveDetail>(`/interviews/deep-dives/${deepDiveId}`);
}

export async function previewRegenerateDeepDive(payload: {
  repository_id: number;
  job_id?: number | null;
  use_local_ollama?: boolean;
}): Promise<ProjectDeepDiveRegeneratePreview> {
  return apiFetch<ProjectDeepDiveRegeneratePreview>(
    "/interviews/deep-dives/preview-regenerate",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export async function generateProjectDeepDive(payload: {
  repository_id: number;
  job_id?: number | null;
  use_local_ollama?: boolean;
  generation_notes?: string;
  supersede_existing_approved?: boolean;
}): Promise<ProjectDeepDiveDetail> {
  return apiFetch<ProjectDeepDiveDetail>("/interviews/deep-dives", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateDeepDiveSections(
  deepDiveId: number,
  payload: {
    edited_pitch_30s?: string;
    edited_pitch_2m?: string;
    edited_architecture_md?: string;
    generation_notes?: string;
  },
): Promise<ProjectDeepDiveDetail> {
  return apiFetch<ProjectDeepDiveDetail>(`/interviews/deep-dives/${deepDiveId}/sections`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function reviewDeepDiveClaim(
  deepDiveId: number,
  claimId: number,
  payload: { user_status: "pending" | "confirmed" | "rejected"; user_note?: string },
): Promise<ProjectDeepDiveDetail> {
  return apiFetch<ProjectDeepDiveDetail>(
    `/interviews/deep-dives/${deepDiveId}/claims/${claimId}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export async function updateDeepDiveQuestion(
  deepDiveId: number,
  questionId: number,
  payload: {
    edited_concise_answer?: string;
    technical_reasoning?: string;
    tradeoff_explanation?: string;
    caveat_or_limitation?: string;
    confirm_evidence?: boolean;
  },
): Promise<ProjectDeepDiveDetail> {
  return apiFetch<ProjectDeepDiveDetail>(
    `/interviews/deep-dives/${deepDiveId}/questions/${questionId}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export async function approveProjectDeepDive(
  deepDiveId: number,
  note?: string,
): Promise<ProjectDeepDiveDetail> {
  return apiFetch<ProjectDeepDiveDetail>(`/interviews/deep-dives/${deepDiveId}/approve`, {
    method: "POST",
    body: JSON.stringify({ actor: "user", note, supersede_prior_approved: true }),
  });
}

export function getDeepDiveExportUrl(deepDiveId: number, fmt: "md" | "txt"): string {
  return `/api/v1/interviews/deep-dives/${deepDiveId}/export/${fmt}`;
}
