import { apiFetch } from "./client";

export type JobGapScope =
  | "all"
  | "active"
  | "shortlisted"
  | "applied"
  | "saved"
  | "custom";

export type GapClassification =
  | "missing_skill"
  | "insufficient_proficiency"
  | "insufficient_evidence"
  | "already_demonstrated"
  | "needs_mapping_review"
  | "needs_requirement_review";

export type GapPriorityTier = "critical" | "high" | "medium" | "low" | "none";

export interface ContributingJobRef {
  job_id: number;
  title: string;
  company_name: string;
  company_id: number | null;
  application_status: string | null;
  classification: string;
  requirement_id: number;
  jd_extraction_run_id: number | null;
  raw_wording: string;
  aliases_in_job: string[];
  source_section: string;
  extraction_confidence: string;
  evidence_classification: string | null;
  matched_via: string;
}

export interface SkillGapPriorityFactors {
  formula_version: string;
  is_ats_score: boolean;
  disclaimer: string;
  frequency_pts: number;
  criticality_pts: number;
  severity_pts: number;
  boost_pts: number;
  total_score: number;
}

export interface IncompleteJobNotice {
  job_id: number;
  title: string;
  company_name: string;
  reason: string;
  jd_stale: boolean;
}

export interface SkillGapItem {
  id: number;
  gap_run_id: number;
  canonical_key: string;
  display_name: string;
  category: string;
  matched_skill_id: number | null;
  candidate_proficiency: string | null;
  evidence_status:
    | "none"
    | "unverified"
    | "user_declared"
    | "verified"
    | "transferable_only";
  gap_classification: GapClassification;
  matching_jobs_count: number;
  job_share_pct: number;
  mandatory_jobs_count: number;
  preferred_jobs_count: number;
  optional_jobs_count: number;
  needs_review_jobs_count: number;
  expected_level: string | null;
  priority_score: number;
  priority_tier: GapPriorityTier;
  priority_explanation: string;
  factor_breakdown: SkillGapPriorityFactors;
  aliases_found: string[];
  contributing_jobs: ContributingJobRef[];
  evidence_refs: Array<Record<string, unknown>>;
}

export interface SkillAliasMapping {
  id: number;
  raw_phrase: string;
  normalized_raw_phrase: string;
  canonical_key: string;
  canonical_display: string;
  linked_skill_id: number | null;
  category: string;
  review_status: "confirmed" | "needs_review" | "rejected";
  mapping_confidence: string;
  source: string;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface SkillGapRun {
  id: number;
  agent_run_id: number | null;
  job_scope: JobGapScope;
  selected_job_ids: number[];
  excluded_statuses: string[];
  formula_version: string;
  total_jobs_considered: number;
  eligible_jobs_count: number;
  incomplete_jobs_count: number;
  incomplete_jobs: IncompleteJobNotice[];
  source_fingerprint: string;
  is_stale: boolean;
  stale_reasons: string[];
  summary: {
    total_skills: number;
    critical_or_high: number;
    missing_skills: number;
    insufficient_proficiency: number;
    insufficient_evidence: number;
    already_demonstrated: number;
    needs_review: number;
  };
  items: SkillGapItem[];
  aliases_needing_review: SkillAliasMapping[];
  created_at: string;
}

export function aggregateSkillGaps(
  payload: {
    job_scope: JobGapScope;
    selected_job_ids?: number[];
    exclude_statuses?: string[];
  },
): Promise<SkillGapRun> {
  return apiFetch<SkillGapRun>("/skills/gaps/aggregate", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchLatestSkillGapRun(
  scope?: JobGapScope,
): Promise<SkillGapRun | null> {
  const qs = scope ? `?job_scope=${scope}` : "";
  return apiFetch<SkillGapRun | null>(`/skills/gaps/latest${qs}`);
}

export function fetchSkillGapDetail(gapItemId: number): Promise<SkillGapItem> {
  return apiFetch<SkillGapItem>(`/skills/gaps/${gapItemId}`);
}

export function fetchSkillAliases(
  reviewStatus?: string,
): Promise<SkillAliasMapping[]> {
  const qs = reviewStatus ? `?review_status=${encodeURIComponent(reviewStatus)}` : "";
  return apiFetch<SkillAliasMapping[]>(`/skills/gaps/aliases${qs}`);
}

export function reviewSkillAlias(payload: {
  raw_phrase: string;
  review_status: "confirmed" | "needs_review" | "rejected";
  canonical_key: string;
  canonical_display: string;
  category?: string;
  linked_skill_id?: number | null;
  notes?: string;
}): Promise<SkillAliasMapping> {
  return apiFetch<SkillAliasMapping>("/skills/gaps/aliases/review", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
