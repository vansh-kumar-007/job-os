import { apiFetch } from "./client";

export type SemanticRole =
  | "required_skill"
  | "preferred_skill"
  | "multi_word_concept"
  | "responsibility"
  | "domain_knowledge"
  | "education"
  | "experience"
  | "certification"
  | "soft_skill"
  | "logistics";

export type EvidenceSourceType =
  | "skill"
  | "skill_evidence"
  | "certification"
  | "github_repo"
  | "project_snapshot"
  | "project_skill_link"
  | "project_code_evidence"
  | "project_dependency"
  | "project_test_evidence"
  | "resume_fact"
  | "candidate_profile"
  | "education_record"
  | "application"
  | "none";

export type EvidenceClassification =
  | "direct_evidence"
  | "partial_evidence"
  | "transferable_evidence"
  | "unsupported"
  | "needs_review";

export type HumanReviewStatus = "auto" | "confirmed" | "edited" | "rejected";

export interface JDExtractionRun {
  id: number;
  job_id: number;
  agent_run_id: number | null;
  jd_sha256: string;
  extraction_method: string;
  status: "succeeded" | "partial" | "empty_jd";
  requirements_count: number;
  injection_signals_detected: number;
  injection_warnings: string[];
  warnings: string[];
  summary_text: string | null;
  created_at: string;
}

export interface RequirementAnnotation {
  id: number;
  job_id: number;
  requirement_id: number;
  semantic_role: SemanticRole;
  canonical_concept: string;
  is_multi_word_phrase: boolean;
  aliases_matched: string[];
  original_jd_phrases: string[];
  prompt_injection_sanitized: boolean;
  created_at: string;
  updated_at: string;
}

export interface EvidenceMapItem {
  id: number;
  job_id: number;
  requirement_id: number | null;
  requirement_signature: string;
  source_type: EvidenceSourceType;
  source_ref_id: number | null;
  source_title: string;
  supporting_excerpt: string | null;
  source_url_or_path: string | null;
  match_classification: EvidenceClassification;
  confidence: number;
  proficiency_note: string | null;
  reason: string;
  is_primary: boolean;
  human_review_status: HumanReviewStatus;
  reviewer_note: string | null;
  agent_run_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface AnnotatedRequirementEvidenceItem {
  requirement_id: number;
  category_group: string;
  subcategory: string;
  classification: string;
  normalized_key: string;
  display_label: string;
  value_text: string | null;
  source_excerpt: string | null;
  source_section: string;
  extraction_confidence: string;
  user_confirmed: boolean;
  matched_skill_id: number | null;
  matched_skill_name: string | null;
  matched_skill_level: string | null;
  annotation: RequirementAnnotation | null;
  primary_mapping: EvidenceMapItem | null;
  alternate_mappings: EvidenceMapItem[];
}

export interface CoverageBreakdownFormula {
  formula_version: string;
  is_ats_score: false;
  disclaimer: string;
  classification_weights: Record<string, number>;
  priority_weights: Record<string, number>;
  coverage_estimate_pct: number;
  mandatory_coverage_pct: number;
  direct_count: number;
  partial_count: number;
  transferable_count: number;
  needs_review_count: number;
  unsupported_count: number;
  total_requirements: number;
  by_semantic_role: Record<string, Record<string, number>>;
}

export interface GapSummaryItem {
  requirement_id: number;
  display_label: string;
  classification: string;
  semantic_role: SemanticRole | null;
  match_classification: EvidenceClassification;
  reason: string;
  suggested_action: string;
}

export interface MappingAuditLogItem {
  id: number;
  job_id: number;
  mapping_id: number | null;
  action: string;
  previous_classification: string | null;
  new_classification: string | null;
  actor: string;
  note: string | null;
  created_at: string;
}

export interface ResumeEvidenceDossier {
  job_id: number;
  job_title: string;
  company_name: string;
  jd_present: boolean;
  latest_extraction: JDExtractionRun | null;
  coverage: CoverageBreakdownFormula;
  items: AnnotatedRequirementEvidenceItem[];
  unsupported_gaps: GapSummaryItem[];
  warnings: string[];
  audit_logs: MappingAuditLogItem[];
}

export function fetchResumeIntelligenceDossier(
  jobId: number,
): Promise<ResumeEvidenceDossier> {
  return apiFetch<ResumeEvidenceDossier>(`/jobs/${jobId}/resume-intelligence`);
}

export function analyzeResumeIntelligence(
  jobId: number,
  replaceUnconfirmed = true,
): Promise<ResumeEvidenceDossier> {
  return apiFetch<ResumeEvidenceDossier>(
    `/jobs/${jobId}/resume-intelligence/analyze`,
    {
      method: "POST",
      body: JSON.stringify({ replace_unconfirmed: replaceUnconfirmed }),
    },
  );
}

export function updateEvidenceMapping(
  jobId: number,
  mappingId: number,
  payload: {
    match_classification?: EvidenceClassification;
    human_review_status?: HumanReviewStatus;
    reviewer_note?: string | null;
  },
): Promise<EvidenceMapItem> {
  return apiFetch<EvidenceMapItem>(
    `/jobs/${jobId}/resume-intelligence/mappings/${mappingId}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}
