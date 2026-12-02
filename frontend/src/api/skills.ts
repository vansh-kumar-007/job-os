import { apiFetch } from "./client";

export type ProficiencyLevel = "L0" | "L1" | "L2" | "L3" | "L4" | "L5";
export type VerificationStatus = "verified" | "user_declared" | "unverified";
export type EvidenceType =
  | "project"
  | "certification"
  | "coursework"
  | "internship"
  | "assessment"
  | "coding_practice"
  | "resume_claim"
  | "other";

export const BUILTIN_SKILL_CATEGORIES: { value: string; label: string }[] = [
  { value: "language", label: "Programming Language" },
  { value: "framework", label: "Framework / Library" },
  { value: "ml_ai", label: "ML / Applied AI" },
  { value: "database", label: "Database / Storage" },
  { value: "cloud_devops", label: "Cloud / DevOps" },
  { value: "tool", label: "Developer Tool" },
  { value: "cs_fundamental", label: "CS Fundamentals" },
  { value: "soft_skill", label: "Communication / Soft Skill" },
];

export const PROFICIENCY_META: Record<
  ProficiencyLevel,
  { short: string; title: string; description: string }
> = {
  L0: { short: "L0", title: "Aware", description: "Unassessed or conceptual familiarity only" },
  L1: { short: "L1", title: "Beginner", description: "Basic syntax and introductory tutorials" },
  L2: { short: "L2", title: "Developing", description: "Can build guided features with docs" },
  L3: { short: "L3", title: "Working", description: "Independent implementation in real projects" },
  L4: { short: "L4", title: "Strong", description: "Production patterns, debugging, interview-ready" },
  L5: { short: "L5", title: "Mastery", description: "Deep internals, architecture, proven track record" },
};

export const EVIDENCE_TYPE_LABELS: Record<EvidenceType, string> = {
  project: "GitHub / Personal Project",
  certification: "Certification / Credential",
  coursework: "Academic Coursework",
  internship: "Internship / Work",
  assessment: "Quiz / Coding Assessment",
  coding_practice: "Coding Practice (DSA/SQL)",
  resume_claim: "Master Resume Claim",
  other: "Other Artifact",
};

export interface SkillEvidence {
  id: number;
  skill_id: number;
  evidence_type: EvidenceType;
  title: string;
  reference_url_or_path: string | null;
  source_excerpt: string | null;
  verification_status: VerificationStatus;
  evidence_date: string | null;
  verified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SkillProficiencyHistory {
  id: number;
  skill_id: number;
  previous_level: ProficiencyLevel | null;
  new_level: ProficiencyLevel;
  change_reason: string | null;
  changed_at: string;
}

export interface SkillItem {
  id: number;
  canonical_name: string;
  display_name: string;
  category: string;
  proficiency_level: ProficiencyLevel;
  experience_months: number | null;
  last_practiced_at: string | null;
  is_core_target_skill: boolean;
  notes: string | null;
  verification_state: VerificationStatus;
  evidence_count: number;
  verified_evidence_count: number;
  user_declared_count: number;
  unverified_count: number;
  created_at: string;
  updated_at: string;
}

export interface SkillDetail extends SkillItem {
  evidence: SkillEvidence[];
  history: SkillProficiencyHistory[];
}

export interface SkillsSummary {
  total_skills: number;
  verified_skills: number;
  user_declared_skills: number;
  unverified_skills: number;
  core_skills: number;
  categories: string[];
  level_counts: Record<string, number>;
}

export interface SkillsMatrixResponse {
  skills: SkillItem[];
  summary: SkillsSummary;
}

export interface SkillCreatePayload {
  display_name: string;
  category: string;
  proficiency_level: ProficiencyLevel;
  experience_months: number | null;
  last_practiced_at: string | null;
  is_core_target_skill: boolean;
  notes: string | null;
  initial_reason?: string | null;
}

export interface SkillUpdatePayload {
  display_name?: string;
  category?: string;
  proficiency_level?: ProficiencyLevel;
  experience_months?: number | null;
  last_practiced_at?: string | null;
  is_core_target_skill?: boolean;
  notes?: string | null;
  change_reason?: string | null;
}

export interface SkillEvidencePayload {
  evidence_type: EvidenceType;
  title: string;
  reference_url_or_path: string | null;
  source_excerpt: string | null;
  verification_status: VerificationStatus;
  evidence_date: string | null;
}

export interface SkillsFilterParams {
  category?: string;
  proficiency_level?: ProficiencyLevel | "";
  verification_state?: VerificationStatus | "";
  core_only?: boolean;
  q?: string;
}

export function fetchSkills(filters: SkillsFilterParams = {}): Promise<SkillsMatrixResponse> {
  const qs = new URLSearchParams();
  if (filters.category) qs.set("category", filters.category);
  if (filters.proficiency_level) qs.set("proficiency_level", filters.proficiency_level);
  if (filters.verification_state) qs.set("verification_state", filters.verification_state);
  if (filters.core_only) qs.set("core_only", "true");
  if (filters.q && filters.q.trim()) qs.set("q", filters.q.trim());
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<SkillsMatrixResponse>(`/skills${suffix}`);
}

export function fetchSkillDetail(skillId: number): Promise<SkillDetail> {
  return apiFetch<SkillDetail>(`/skills/${skillId}`);
}

export function createSkill(payload: SkillCreatePayload): Promise<SkillDetail> {
  return apiFetch<SkillDetail>("/skills", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateSkill(skillId: number, payload: SkillUpdatePayload): Promise<SkillDetail> {
  return apiFetch<SkillDetail>(`/skills/${skillId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteSkill(skillId: number): Promise<void> {
  return apiFetch<void>(`/skills/${skillId}`, { method: "DELETE" });
}

export function addSkillEvidence(
  skillId: number,
  payload: SkillEvidencePayload,
): Promise<SkillDetail> {
  return apiFetch<SkillDetail>(`/skills/${skillId}/evidence`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateSkillEvidence(
  skillId: number,
  evidenceId: number,
  payload: Partial<SkillEvidencePayload>,
): Promise<SkillDetail> {
  return apiFetch<SkillDetail>(`/skills/${skillId}/evidence/${evidenceId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteSkillEvidence(
  skillId: number,
  evidenceId: number,
): Promise<SkillDetail> {
  return apiFetch<SkillDetail>(`/skills/${skillId}/evidence/${evidenceId}`, {
    method: "DELETE",
  });
}
