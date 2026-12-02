import { apiFetch } from "./client";

export type EligibilityOverallStatus = "eligible" | "ineligible" | "needs_review" | "unknown";
export type EligibilityItemStatus = "pass" | "fail" | "unknown" | "not_applicable";
export type EligibilityCategory =
  | "education"
  | "graduation"
  | "academic"
  | "experience"
  | "other"
  | "technical";

export interface EligibilityItem {
  id: number;
  assessment_id: number;
  requirement_id: number | null;
  category: EligibilityCategory;
  criterion_label: string;
  classification: string;
  item_status: EligibilityItemStatus;
  expected_value: string | null;
  candidate_value: string | null;
  reason: string;
  action_required: string | null;
}

export interface EligibilityAssessment {
  id: number;
  job_id: number;
  rule_version: string;
  overall_status: EligibilityOverallStatus;
  passed_count: number;
  failed_count: number;
  unknown_count: number;
  not_applicable_count: number;
  reasons: string[];
  missing_profile_fields: string[];
  suggested_actions: string[];
  profile_updated_at: string | null;
  requirements_count: number;
  evaluated_at: string;
  is_stale: boolean;
  items: EligibilityItem[];
}

export interface EligibilityBundle {
  job_id: number;
  latest: EligibilityAssessment | null;
  history: EligibilityAssessment[];
}

export function fetchJobEligibility(jobId: number): Promise<EligibilityBundle> {
  return apiFetch<EligibilityBundle>(`/jobs/${jobId}/eligibility`);
}

export function evaluateJobEligibility(jobId: number): Promise<EligibilityAssessment> {
  return apiFetch<EligibilityAssessment>(`/jobs/${jobId}/eligibility/evaluate`, {
    method: "POST",
  });
}
