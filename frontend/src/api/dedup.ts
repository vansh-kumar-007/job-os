import { apiFetch } from "./client";

export type DedupConfidenceTier =
  | "exact_match"
  | "high_confidence_duplicate"
  | "possible_duplicate"
  | "similar_opportunity"
  | "distinct_job";

export type DedupCandidateStatus =
  | "pending_review"
  | "merged"
  | "kept_separate"
  | "similar_distinct"
  | "dismissed";

export interface DedupSignalBreakdown {
  company_score: number;
  url_score: number;
  requisition_score: number;
  title_score: number;
  description_score: number;
  location_work_mode_score: number;
  skills_score: number;
  salary_score: number;
  window_score: number;
  mismatch_penalty: number;
  raw_total: number;
  final_score: number;
}

export interface DedupJobSideSummary {
  id: number;
  title: string;
  company_name: string;
  canonical_url: string | null;
  primary_apply_url: string | null;
  location: string | null;
  work_mode: string;
  employment_type: string;
  salary_disclosed: boolean;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_period: string | null;
  posted_at: string | null;
  deadline_at: string | null;
  is_active: boolean;
  extracted_skills: string[];
  requisition_ids: string[];
  source_providers: string[];
  source_links_count: number;
  applications_count: number;
  user_edited_fields: string[];
  jd_excerpt: string;
  created_at: string;
}

export interface DedupCandidate {
  id: number;
  job_a_id: number;
  job_b_id: number;
  recommended_survivor_job_id: number;
  confidence_tier: DedupConfidenceTier;
  confidence_score: number;
  matched_signals: string[];
  mismatch_blockers: string[];
  differences: Record<string, unknown>;
  signal_breakdown: DedupSignalBreakdown;
  status: DedupCandidateStatus;
  decision_note: string | null;
  detected_at: string;
  updated_at: string;
  resolved_at: string | null;
  job_a: DedupJobSideSummary;
  job_b: DedupJobSideSummary;
}

export interface DedupScanResponse {
  scanned_jobs: number;
  pairs_evaluated: number;
  new_candidates: number;
  updated_candidates: number;
  unchanged_candidates: number;
  pending_count: number;
  candidates: DedupCandidate[];
}

export interface DedupMergeResponse {
  action: "auto_linked" | "merged" | "kept_separate" | "similar_distinct" | "dismissed";
  candidate_id: number | null;
  survivor_job_id: number | null;
  merged_job_id: number | null;
  swapped_survivor: boolean;
  moved_records: Record<string, number>;
  decision_log_id: number;
  message: string;
}

export interface DedupDecisionLog {
  id: number;
  candidate_id: number | null;
  survivor_job_id: number | null;
  merged_job_id: number | null;
  action: "auto_linked" | "merged" | "kept_separate" | "similar_distinct" | "dismissed";
  confidence_tier: string;
  confidence_score: number;
  matched_signals: string[];
  mismatch_blockers: string[];
  moved_records: Record<string, number>;
  merged_job_snapshot: Record<string, unknown>;
  note: string | null;
  created_at: string;
}

export function scanDedupCandidates(params?: {
  min_score?: number;
  include_similar?: boolean;
}): Promise<DedupScanResponse> {
  return apiFetch<DedupScanResponse>("/dedup/scan", {
    method: "POST",
    body: JSON.stringify(params ?? {}),
  });
}

export function listDedupCandidates(
  status: DedupCandidateStatus | "all" = "pending_review",
): Promise<DedupCandidate[]> {
  return apiFetch<DedupCandidate[]>(`/dedup/candidates?status=${encodeURIComponent(status)}`);
}

export function resolveDedupCandidate(
  candidateId: number,
  payload: {
    action: "merge" | "keep_separate" | "similar_distinct" | "dismiss";
    canonical_job_id?: number;
    note?: string;
  },
): Promise<DedupMergeResponse> {
  return apiFetch<DedupMergeResponse>(`/dedup/candidates/${candidateId}/resolve`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function mergeJobsDirectly(payload: {
  canonical_job_id: number;
  duplicate_job_id: number;
  note?: string;
}): Promise<DedupMergeResponse> {
  return apiFetch<DedupMergeResponse>("/dedup/merge", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listDedupDecisions(limit = 50): Promise<DedupDecisionLog[]> {
  return apiFetch<DedupDecisionLog[]>(`/dedup/decisions?limit=${limit}`);
}
