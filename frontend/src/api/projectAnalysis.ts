import { apiFetch } from "./client";

export type ClaimVerificationStatus =
  | "supported_by_code"
  | "partially_supported"
  | "no_evidence_found"
  | "potentially_inconsistent"
  | "requires_manual_review";

export type OwnershipType =
  | "sole_author"
  | "primary_maintainer"
  | "contributor"
  | "team_project"
  | "unconfirmed";

export type CompletionStatus =
  | "completed"
  | "in_progress"
  | "prototype"
  | "archived"
  | "unknown";

export interface ProjectLanguageStats {
  language: string;
  file_count: number;
  byte_count: number;
  loc_count: number;
  pct: number;
}

export interface ProjectDependency {
  id: number;
  name: string;
  canonical_name: string;
  version_spec: string | null;
  scope: "runtime" | "dev" | "optional";
  package_manager: string;
  manifest_rel_path: string;
  used_in_code: boolean;
  import_evidence: string[];
}

export interface ProjectTestEvidence {
  id: number;
  framework: string;
  category: string;
  file_rel_path: string;
  execution_status: string;
}

export interface ProjectReadmeClaim {
  id: number;
  claim_type: "technology" | "feature" | "architecture" | "deployment" | "performance" | "testing";
  section_name: string | null;
  claim_text: string;
  extracted_keywords: string[];
  verification_status: ClaimVerificationStatus;
  confidence: "high" | "medium" | "low";
  evidence_summary: string;
  evidence_refs: Array<{ file?: string; line?: number | null; symbol?: string | null }>;
}

export interface ProjectCodeEvidence {
  id: number;
  evidence_type: string;
  symbol_or_topic: string;
  file_rel_path: string;
  symbol_name: string | null;
  line_start: number | null;
  line_end: number | null;
  explanation: string;
  confidence: "high" | "medium" | "low";
}

export interface ProjectCommitItem {
  commit_sha: string;
  commit_date: string | null;
  author_name: string | null;
  author_login: string | null;
  message: string;
  source: string;
  is_shallow_history_only: boolean;
}

export interface ProjectSkillSuggestion {
  id: number;
  repository_id: number;
  skill_id: number | null;
  skill_name: string;
  canonical_name: string;
  detected_from: string;
  evidence_excerpt: string | null;
  evidence_file_path: string | null;
  user_confirmed: boolean;
  skill_evidence_id: number | null;
  confirmed_at: string | null;
}

export interface ProjectContribution {
  id?: number | null;
  repository_id: number;
  ownership_type: OwnershipType;
  user_role: string | null;
  personal_responsibilities: string[];
  implemented_features: string[];
  completion_status: CompletionStatus;
  verified_metrics_notes: string | null;
  confirmed_at?: string | null;
}

export interface ProjectAnalysisSnapshotSummary {
  id: number;
  repository_id: number;
  snapshot_version: number;
  commit_sha: string | null;
  commit_date: string | null;
  commit_message: string | null;
  analyzer_version: string;
  total_files: number;
  total_loc: number;
  primary_architecture: string | null;
  detected_frameworks: string[];
  detected_databases: string[];
  entry_points: string[];
  api_endpoints_count: number;
  has_frontend: boolean;
  has_backend: boolean;
  has_docker: boolean;
  has_ci: boolean;
  test_status_note: string;
  diff_from_previous: Record<string, unknown>;
  readme_present: boolean;
  readme_sha256: string | null;
  overall_evidence_confidence: "high" | "medium" | "low";
  summary_text: string;
  analyzed_at: string;
}

export interface ProjectAnalysisReport {
  repository_id: number;
  full_name: string;
  snapshot: ProjectAnalysisSnapshotSummary | null;
  history: ProjectAnalysisSnapshotSummary[];
  languages: ProjectLanguageStats[];
  dependencies: ProjectDependency[];
  test_evidence: ProjectTestEvidence[];
  readme_claims: ProjectReadmeClaim[];
  code_evidence: ProjectCodeEvidence[];
  commits: ProjectCommitItem[];
  skill_suggestions: ProjectSkillSuggestion[];
  contribution: ProjectContribution;
}

export function analyzeGitHubRepository(repoId: number): Promise<ProjectAnalysisReport> {
  return apiFetch<ProjectAnalysisReport>(`/github/repositories/${repoId}/analyze`, {
    method: "POST",
  });
}

export function fetchProjectAnalysis(
  repoId: number,
  snapshotId?: number,
): Promise<ProjectAnalysisReport> {
  const qs = snapshotId ? `?snapshot_id=${snapshotId}` : "";
  return apiFetch<ProjectAnalysisReport>(`/github/repositories/${repoId}/analysis${qs}`);
}

export function confirmProjectSkillLink(
  repoId: number,
  linkId: number,
  confirm: boolean,
): Promise<ProjectSkillSuggestion> {
  return apiFetch<ProjectSkillSuggestion>(
    `/github/repositories/${repoId}/skills/${linkId}/confirm`,
    {
      method: "POST",
      body: JSON.stringify({ confirm }),
    },
  );
}

export function upsertProjectContribution(
  repoId: number,
  payload: Omit<ProjectContribution, "id" | "repository_id" | "confirmed_at">,
): Promise<ProjectContribution> {
  return apiFetch<ProjectContribution>(`/github/repositories/${repoId}/contribution`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}
