import { apiFetch } from "./client";
import type { RoleCategoryChoice } from "./careerAnalytics";
import type { GapClassification, IncompleteJobNotice, JobGapScope } from "./skillGaps";

export type RequirementClassificationFilter = "all" | "mandatory" | "preferred";

export interface InsightsContributingJobRef {
  job_id: number;
  title: string;
  company_name: string;
  classification: string;
  raw_wording: string;
  role_category: RoleCategoryChoice;
  discovery_source: string;
}

export interface RequestedSkillInsight {
  canonical_key: string;
  display_name: string;
  category: string;
  jobs_mentioning: number;
  demand_pct: number | null;
  mandatory_job_count: number;
  preferred_job_count: number;
  optional_job_count: number;
  needs_review_job_count: number;
  aliases_found: string[];
  alias_review_needed: boolean;
  candidate_proficiency: string | null;
  evidence_status: string;
  gap_classification: GapClassification;
  linked_track_id: number | null;
  linked_track_title: string | null;
  contributing_jobs: InsightsContributingJobRef[];
}

export interface RoleSkillCountItem {
  canonical_key: string;
  display_name: string;
  jobs_mentioning: number;
  demand_pct: number | null;
  mandatory_job_count: number;
  preferred_job_count: number;
}

export interface RoleDemandInsight {
  role_category: RoleCategoryChoice;
  total_jobs_in_role: number;
  analyzed_jobs_count: number;
  unextracted_jobs_count: number;
  requirement_coverage_pct: number | null;
  top_skills: RoleSkillCountItem[];
}

export interface RequirementPatternValueCount {
  value_label: string;
  jobs_count: number;
  classification_breakdown: Record<string, number>;
}

export interface RequirementPatternGroup {
  pattern_group:
    | "experience"
    | "educational"
    | "graduation_batch"
    | "cgpa"
    | "certifications"
    | "other_conditions";
  subcategory: string;
  label: string;
  jobs_mentioning: number;
  values: RequirementPatternValueCount[];
}

export interface MarketInsightsResponse {
  scope_disclaimer: string;
  has_data: boolean;
  total_jobs_tracked: number;
  filtered_jobs_count: number;
  analyzed_jobs_count: number;
  excluded_unextracted_jobs_count: number;
  stale_extraction_jobs_count: number;
  excluded_jobs: IncompleteJobNotice[];
  applied_filters: {
    job_scope: JobGapScope;
    role_category: RoleCategoryChoice | null;
    source: string | null;
    classification_filter: RequirementClassificationFilter;
    date_from: string | null;
    date_to: string | null;
    timezone: string;
  };
  available_roles: RoleCategoryChoice[];
  available_sources: string[];
  top_skills: RequestedSkillInsight[];
  role_demands: RoleDemandInsight[];
  recurring_gaps: RequestedSkillInsight[];
  requirement_patterns: RequirementPatternGroup[];
}

export type OnboardingImportance =
  | "essential"
  | "recommended"
  | "optional"
  | "essential_when_applying"
  | "ongoing_maintenance";

export type OnboardingStatus =
  | "not_started"
  | "in_progress"
  | "complete"
  | "blocked_manual"
  | "not_applicable";

export interface OnboardingChecklistItem {
  step_number: number;
  key: string;
  title: string;
  description: string;
  importance: OnboardingImportance;
  status: OnboardingStatus;
  status_detail: string;
  route_path: string;
  action_label: string;
}

export interface DashboardOnboardingChecklistResponse {
  completed_count: number;
  total_steps: number;
  essential_completed_count: number;
  essential_total_count: number;
  p701_bundle_cached: boolean;
  p701_tex_uploaded: boolean;
  p701_baseline_verified: boolean;
  empty_career_vault: boolean;
  items: OnboardingChecklistItem[];
}

export function fetchMarketInsights(params: {
  job_scope?: JobGapScope;
  role_category?: string;
  source?: string;
  classification_filter?: RequirementClassificationFilter;
  date_from?: string;
  date_to?: string;
}): Promise<MarketInsightsResponse> {
  const qs = new URLSearchParams();
  if (params.job_scope) qs.set("job_scope", params.job_scope);
  if (params.role_category) qs.set("role_category", params.role_category);
  if (params.source) qs.set("source", params.source);
  if (params.classification_filter) qs.set("classification_filter", params.classification_filter);
  if (params.date_from) qs.set("date_from", params.date_from);
  if (params.date_to) qs.set("date_to", params.date_to);
  const tail = qs.toString();
  return apiFetch<MarketInsightsResponse>(`/insights/market${tail ? `?${tail}` : ""}`);
}

export function fetchOnboardingChecklist(): Promise<DashboardOnboardingChecklistResponse> {
  return apiFetch<DashboardOnboardingChecklistResponse>("/analytics/onboarding");
}
