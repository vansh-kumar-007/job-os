import { apiFetch } from "./client";
import type { RoleCategoryChoice } from "./careerAnalytics";

export type IndicatorKind = "readiness" | "competitiveness" | "pipeline_health";
export type ComponentStatusChoice =
  | "complete"
  | "needs_attention"
  | "incomplete"
  | "not_assessed"
  | "stale";
export type RecommendationStatusChoice = "open" | "completed" | "dismissed";

export interface FormulaTransparency {
  formula_version: string;
  formula_expression: string;
  weights: Record<string, number>;
  numerator: number | null;
  denominator: number | null;
  required_data: string[];
  contributing_records: Record<string, number>;
  missing_data_treatment: string;
  exclusions: string[];
  limitations: string[];
  data_freshness: string | null;
  calculated_at: string;
}

export interface ReadinessComponentItem {
  component_key: string;
  label: string;
  status: ComponentStatusChoice;
  weight: number;
  earned_points: number | null;
  max_points: number;
  summary: string;
  contributing_records: string[];
  missing_items: string[];
  freshness_at: string | null;
  limitation_note: string;
}

export interface ReadinessIndicatorReport {
  indicator_kind: "readiness";
  title: string;
  status_label: string;
  score_pct: number | null;
  completeness_coverage_pct: number;
  evaluated_components_count: number;
  not_assessed_components_count: number;
  stale_components_count: number;
  components: ReadinessComponentItem[];
  transparency: FormulaTransparency;
  disclaimer: string;
}

export interface RequirementCoverageBreakdown {
  demonstrated_verified: number;
  user_confirmed: number;
  transferable_only: number;
  insufficient_evidence: number;
  missing_skill: number;
  unmapped_requirement: number;
  unextracted_or_stale_jobs: number;
}

export interface RoleCompetitivenessComparison {
  role_category: RoleCategoryChoice;
  target_jobs_count: number;
  extracted_jobs_count: number;
  mandatory_coverage_pct: number | null;
  preferred_coverage_pct: number | null;
  competitiveness_pct: number | null;
  status_label: string;
  breakdown: RequirementCoverageBreakdown;
  gap_skills: string[];
}

export interface CompetitivenessIndicatorReport {
  indicator_kind: "competitiveness";
  title: string;
  status_label: string;
  score_pct: number | null;
  is_ats_score: boolean;
  target_jobs_selected: number;
  jobs_with_extracted_requirements: number;
  jobs_unextracted_or_stale: number;
  mandatory_coverage_pct: number | null;
  preferred_coverage_pct: number | null;
  proficiency_alignment_pct: number | null;
  resume_keyword_coverage_pct: number | null;
  breakdown: RequirementCoverageBreakdown;
  role_comparisons: RoleCompetitivenessComparison[];
  transparency: FormulaTransparency;
  disclaimer: string;
}

export interface PipelineHealthConfig {
  stale_stage_days: number;
  overdue_followup_warning_threshold: number;
  target_active_min: number;
  target_active_max: number;
  intentionally_paused: boolean;
}

export interface PipelineHealthIndicatorReport {
  indicator_kind: "pipeline_health";
  title: string;
  status_label: string;
  is_neutral_idle_or_paused: boolean;
  neutral_reason: string | null;
  score_pct: number | null;
  config: PipelineHealthConfig;
  active_opportunities_count: number;
  total_applications_count: number;
  active_applications_count: number;
  awaiting_response_count: number;
  pending_followups_count: number;
  overdue_followups_count: number;
  stale_stage_count: number;
  uncertain_submissions_count: number;
  contact_interactions_30d: number;
  missing_tracking_metadata_count: number;
  recent_movement_14d: number;
  response_distinction: {
    no_response_recorded: number;
    no_response_received: number;
    response_unknown: number;
    explanation: string;
  };
  attention_items: string[];
  transparency: FormulaTransparency;
  disclaimer: string;
}

export interface ReadinessRecommendationItem {
  recommendation_key: string;
  indicator_kind: IndicatorKind;
  priority: "high" | "medium" | "low";
  title: string;
  rationale: string;
  target_route: string;
  target_entity_type: string | null;
  target_entity_id: number | null;
  status: RecommendationStatusChoice;
  user_note: string | null;
  updated_at: string | null;
}

export interface ReadinessSnapshotItem {
  id: number;
  indicator_kind: IndicatorKind;
  formula_version: string;
  status_label: string;
  score_pct: number | null;
  numerator: number | null;
  denominator: number | null;
  data_freshness: string | null;
  missing_components_count: number;
  calculated_at: string;
}

export interface ReadinessOverviewResponse {
  calculated_at: string;
  non_combining_notice: string;
  readiness: ReadinessIndicatorReport;
  competitiveness: CompetitivenessIndicatorReport;
  pipeline_health: PipelineHealthIndicatorReport;
  recommendations: ReadinessRecommendationItem[];
  recent_snapshots: ReadinessSnapshotItem[];
}

export function fetchReadinessOverview(
  roleCategory?: RoleCategoryChoice,
): Promise<ReadinessOverviewResponse> {
  const sp = new URLSearchParams();
  if (roleCategory) sp.set("role_category", roleCategory);
  const q = sp.toString();
  return apiFetch<ReadinessOverviewResponse>(`/readiness/overview${q ? `?${q}` : ""}`);
}

export function captureReadinessSnapshots(
  roleCategory?: RoleCategoryChoice,
): Promise<ReadinessOverviewResponse> {
  const sp = new URLSearchParams();
  if (roleCategory) sp.set("role_category", roleCategory);
  const q = sp.toString();
  return apiFetch<ReadinessOverviewResponse>(`/readiness/snapshots/capture${q ? `?${q}` : ""}`, {
    method: "POST",
  });
}

export function updatePipelineConfig(
  patch: Partial<PipelineHealthConfig>,
): Promise<PipelineHealthConfig> {
  return apiFetch<PipelineHealthConfig>("/readiness/pipeline-config", {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function updateRecommendationStatus(
  key: string,
  status: RecommendationStatusChoice,
  indicatorKind: IndicatorKind,
  title: string,
): Promise<ReadinessRecommendationItem> {
  const sp = new URLSearchParams({
    indicator_kind: indicatorKind,
    title,
  });
  return apiFetch<ReadinessRecommendationItem>(
    `/readiness/recommendations/${encodeURIComponent(key)}?${sp.toString()}`,
    {
      method: "PATCH",
      body: JSON.stringify({ status }),
    },
  );
}
