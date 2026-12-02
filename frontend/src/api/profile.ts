import { apiFetch } from "./client";

export type RelocationPreference = "open" | "flexible" | "no" | "unspecified";
export type EducationStatus = "current" | "completed" | "dropped";
export type ScoreType = "cgpa" | "percentage" | "none";

export interface CandidateProfile {
  is_initialized: boolean;
  full_name: string;
  email: string | null;
  phone: string | null;
  linkedin_url: string | null;
  github_url: string | null;
  portfolio_url: string | null;
  current_city: string | null;
  preferred_locations: string[];
  relocation_preference: RelocationPreference;
  target_roles: string[];
  career_interests: string[];
  preferred_employment_types: string[];
  availability: string | null;
  career_summary: string | null;
  preferred_industries: string[];
  graduation_year: number | null;
  degree: string | null;
  branch: string | null;
  university: string | null;
  cgpa: number | null;
  cgpa_scale: number;
  active_backlogs: number | null;
  work_authorization: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface CandidateProfileUpsertPayload {
  full_name: string;
  email: string | null;
  phone: string | null;
  linkedin_url: string | null;
  github_url: string | null;
  portfolio_url: string | null;
  current_city: string | null;
  preferred_locations: string[];
  relocation_preference: RelocationPreference;
  target_roles: string[];
  career_interests: string[];
  preferred_employment_types: string[];
  availability: string | null;
  career_summary: string | null;
  preferred_industries: string[];
  graduation_year: number | null;
  degree: string | null;
  branch: string | null;
  university: string | null;
  cgpa: number | null;
  cgpa_scale: number;
  active_backlogs: number | null;
  work_authorization: string | null;
}

export interface EducationRecord {
  id: number;
  profile_id: number;
  institution: string;
  degree: string;
  branch: string | null;
  start_year: number;
  end_year: number | null;
  status: EducationStatus;
  score_type: ScoreType;
  score_value: number | null;
  score_scale: number | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface EducationPayload {
  institution: string;
  degree: string;
  branch: string | null;
  start_year: number;
  end_year: number | null;
  status: EducationStatus;
  score_type: ScoreType;
  score_value: number | null;
  score_scale: number | null;
  notes: string | null;
}

export interface ProfileBundle {
  profile: CandidateProfile;
  education: EducationRecord[];
}

export function fetchProfile(): Promise<ProfileBundle> {
  return apiFetch<ProfileBundle>("/profile");
}

export function saveProfile(payload: CandidateProfileUpsertPayload): Promise<ProfileBundle> {
  return apiFetch<ProfileBundle>("/profile", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function createEducation(payload: EducationPayload): Promise<EducationRecord> {
  return apiFetch<EducationRecord>("/profile/education", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateEducation(
  educationId: number,
  payload: EducationPayload,
): Promise<EducationRecord> {
  return apiFetch<EducationRecord>(`/profile/education/${educationId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function deleteEducation(educationId: number): Promise<void> {
  return apiFetch<void>(`/profile/education/${educationId}`, {
    method: "DELETE",
  });
}
