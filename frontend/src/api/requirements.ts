import { apiFetch } from "./client";

export type CategoryGroup = "technical" | "educational" | "experience" | "other";
export type RequirementClassification =
  | "mandatory"
  | "preferred"
  | "optional"
  | "needs_review";
export type ExtractionConfidence = "high" | "medium" | "low" | "manual";

export const SUBCATEGORIES_BY_GROUP: Record<CategoryGroup, { value: string; label: string }[]> = {
  technical: [
    { value: "language", label: "Programming Language" },
    { value: "framework", label: "Framework" },
    { value: "library", label: "Library" },
    { value: "database", label: "Database" },
    { value: "ai_ml", label: "AI / ML Technology" },
    { value: "llm", label: "LLM Technology" },
    { value: "tool", label: "Developer Tool" },
    { value: "cloud", label: "Cloud Platform" },
    { value: "backend", label: "Backend Technology" },
    { value: "frontend", label: "Frontend Technology" },
    { value: "cs_fundamental", label: "CS Fundamental" },
    { value: "other_technical", label: "Other Technical" },
  ],
  educational: [
    { value: "degree", label: "Degree" },
    { value: "branch", label: "Branch / Discipline" },
    { value: "university", label: "University Restriction" },
    { value: "graduation_year", label: "Graduation Year / Batch" },
    { value: "min_cgpa", label: "Minimum CGPA" },
    { value: "cgpa_scale", label: "CGPA Scale" },
    { value: "backlog_policy", label: "Backlog Policy" },
    { value: "other_academic", label: "Other Academic" },
  ],
  experience: [
    { value: "min_yoe", label: "Minimum Experience" },
    { value: "max_yoe", label: "Maximum Experience" },
    { value: "internship", label: "Internship Requirement" },
    { value: "work_experience", label: "Previous Work Experience" },
    { value: "fresher_eligibility", label: "Fresher Eligibility" },
    { value: "project_experience", label: "Project Experience" },
  ],
  other: [
    { value: "location", label: "Location" },
    { value: "relocation", label: "Relocation" },
    { value: "work_authorization", label: "Work Authorization" },
    { value: "employment_type", label: "Employment Type" },
    { value: "communication", label: "Communication" },
    { value: "availability", label: "Availability" },
    { value: "other_condition", label: "Other Mandatory Condition" },
  ],
};

export interface JobRequirement {
  id: number;
  job_id: number;
  category_group: CategoryGroup;
  subcategory: string;
  classification: RequirementClassification;
  normalized_key: string;
  display_label: string;
  value_text: string | null;
  value_numeric: number | null;
  value_unit_or_scale: string | null;
  source_excerpt: string | null;
  source_section: string;
  extraction_confidence: ExtractionConfidence;
  user_confirmed: boolean;
  matched_skill_id: number | null;
  matched_skill_name: string | null;
  matched_skill_level: string | null;
  notes: string | null;
  extracted_at: string;
  updated_at: string;
}

export interface RequirementsSummary {
  total: number;
  mandatory: number;
  preferred: number;
  optional: number;
  needs_review: number;
  confirmed: number;
  by_group: Record<string, number>;
}

export interface JobRequirementsBundle {
  job_id: number;
  requirements: JobRequirement[];
  summary: RequirementsSummary;
}

export interface RequirementCreatePayload {
  category_group: CategoryGroup;
  subcategory: string;
  classification: RequirementClassification;
  display_label: string;
  value_text: string | null;
  value_numeric: number | null;
  value_unit_or_scale: string | null;
  source_excerpt: string | null;
  notes: string | null;
}

export interface RequirementUpdatePayload {
  category_group?: CategoryGroup;
  subcategory?: string;
  classification?: RequirementClassification;
  display_label?: string;
  value_text?: string | null;
  value_numeric?: number | null;
  value_unit_or_scale?: string | null;
  user_confirmed?: boolean;
  notes?: string | null;
}

export function fetchJobRequirements(
  jobId: number,
  filters: {
    classification?: RequirementClassification | "";
    category_group?: CategoryGroup | "";
  } = {},
): Promise<JobRequirementsBundle> {
  const qs = new URLSearchParams();
  if (filters.classification) qs.set("classification", filters.classification);
  if (filters.category_group) qs.set("category_group", filters.category_group);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<JobRequirementsBundle>(`/jobs/${jobId}/requirements${suffix}`);
}

export function extractJobRequirements(
  jobId: number,
  replaceUnconfirmed = true,
): Promise<JobRequirementsBundle> {
  return apiFetch<JobRequirementsBundle>(`/jobs/${jobId}/requirements/extract`, {
    method: "POST",
    body: JSON.stringify({ replace_unconfirmed: replaceUnconfirmed }),
  });
}

export function createRequirement(
  jobId: number,
  payload: RequirementCreatePayload,
): Promise<JobRequirement> {
  return apiFetch<JobRequirement>(`/jobs/${jobId}/requirements`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateRequirement(
  jobId: number,
  reqId: number,
  payload: RequirementUpdatePayload,
): Promise<JobRequirement> {
  return apiFetch<JobRequirement>(`/jobs/${jobId}/requirements/${reqId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteRequirement(jobId: number, reqId: number): Promise<void> {
  return apiFetch<void>(`/jobs/${jobId}/requirements/${reqId}`, { method: "DELETE" });
}
