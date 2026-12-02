import { apiFetch } from "./client";

export type RankingStatus =
  | "ranked"
  | "no_strong_match"
  | "unavailable_no_analyzed_projects";

export type RankingTier =
  | "strong_match"
  | "moderate_match"
  | "weak_match"
  | "low_relevance";

export interface ProjectRankingFactor {
  factor_key: string;
  factor_label: string;
  max_weight: number;
  earned_points: number;
  evidence_items: string[];
  missing_items: string[];
  explanation: string;
}

export interface RankedProjectItem {
  id: number | null;
  repository_id: number;
  snapshot_id: number;
  full_name: string;
  repo_name: string;
  html_url: string;
  category: string;
  primary_architecture: string | null;
  rank_position: number;
  relevance_score: number;
  tier: RankingTier;
  recommended_for_resume: boolean;
  matched_requirements: string[];
  partial_matches: string[];
  missing_requirements: string[];
  verified_talking_points: string[];
  caution_notes: string[];
  explanation_summary: string;
  factors: ProjectRankingFactor[];
}

export interface PortfolioSkillGapItem {
  canonical_name: string;
  display_label: string;
  classification: string;
}

export interface JobProjectRankingReport {
  run_id: number | null;
  job_id: number;
  job_title: string;
  company_name: string;
  formula_version: string;
  ranking_status: RankingStatus;
  status_message: string;
  analyzed_repos_considered: number;
  top_recommended_count: number;
  evaluated_at: string | null;
  rankings: RankedProjectItem[];
  portfolio_skill_gaps: PortfolioSkillGapItem[];
  tailoring_brief: Record<string, unknown>;
}

export function fetchJobProjectRanking(jobId: number): Promise<JobProjectRankingReport> {
  return apiFetch<JobProjectRankingReport>(`/jobs/${jobId}/projects/ranking`);
}

export function rankProjectsForJob(
  jobId: number,
  topN = 5,
): Promise<JobProjectRankingReport> {
  return apiFetch<JobProjectRankingReport>(`/jobs/${jobId}/projects/rank`, {
    method: "POST",
    body: JSON.stringify({ top_n: topN }),
  });
}
