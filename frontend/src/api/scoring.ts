import { apiFetch } from "./client";
import type { EligibilityOverallStatus } from "./eligibility";

export type FactorPolarity = "positive" | "negative" | "unknown";
export type PriorityRecommendation =
  | "high_priority"
  | "medium_priority"
  | "low_priority"
  | "review_required";

export interface FitFactor {
  id: number;
  fit_assessment_id: number;
  factor_key: string;
  factor_label: string;
  max_weight: number;
  actual_match_ratio: number | null;
  earned_points: number;
  normalized_contribution: number;
  missed_points: number;
  polarity: FactorPolarity;
  explanation: string;
  supporting_evidence: string[];
  is_unknown: boolean;
}

export interface FitAssessment {
  id: number;
  job_id: number;
  eligibility_assessment_id: number | null;
  formula_version: string;
  fit_score: number;
  raw_earned_points: number;
  evaluated_max_points: number;
  data_confidence_pct: number;
  eligibility_status_snapshot: EligibilityOverallStatus;
  priority_recommendation: PriorityRecommendation;
  priority_reason: string;
  disclaimer_note: string;
  evaluated_at: string;
  factors: FitFactor[];
}

export interface FitBundle {
  job_id: number;
  latest: FitAssessment | null;
  history: FitAssessment[];
}

export function fetchJobFit(jobId: number): Promise<FitBundle> {
  return apiFetch<FitBundle>(`/jobs/${jobId}/fit`);
}

export function evaluateJobFit(jobId: number): Promise<FitAssessment> {
  return apiFetch<FitAssessment>(`/jobs/${jobId}/fit/evaluate`, {
    method: "POST",
  });
}
