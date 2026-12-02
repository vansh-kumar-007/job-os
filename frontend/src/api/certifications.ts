import { apiFetch } from "./client";

export type CertificationCategory =
  | "professional_certification"
  | "course_completion"
  | "participation"
  | "micro_credential";
export type CertificationCostType = "free" | "free_course_paid_exam" | "paid";
export type CertificationStatus =
  | "planned"
  | "in_progress"
  | "completed"
  | "verified"
  | "expired"
  | "inactive";
export type CertificationVerificationStatus = "unverified" | "user_declared" | "verified";

export interface CertificationLinkedSkill {
  id: number;
  skill_id: number;
  skill_name: string;
  proficiency_level: string;
  skill_evidence_id: number | null;
  verification_status: CertificationVerificationStatus;
  created_at: string;
}

export interface CertificationItem {
  id: number;
  name: string;
  issuing_organization: string;
  category: CertificationCategory;
  credential_id: string | null;
  credential_url: string | null;
  issue_date: string | null;
  expiry_date: string | null;
  description: string | null;
  cost_type: CertificationCostType;
  cost_inr: number;
  is_free: boolean;
  status: CertificationStatus;
  verification_status: CertificationVerificationStatus;
  verified_at: string | null;
  certificate_rel_path: string | null;
  certificate_original_filename: string | null;
  certificate_mime_type: string | null;
  certificate_size_bytes: number | null;
  certificate_sha256: string | null;
  certificate_download_url: string | null;
  notes: string | null;
  linked_skills: CertificationLinkedSkill[];
  created_at: string;
  updated_at: string;
}

export function listCertifications(status?: string): Promise<CertificationItem[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiFetch<CertificationItem[]>(`/certifications${qs}`);
}

export function createCertification(payload: {
  name: string;
  issuing_organization: string;
  category?: CertificationCategory;
  credential_id?: string;
  credential_url?: string;
  issue_date?: string;
  expiry_date?: string;
  description?: string;
  cost_type?: CertificationCostType;
  cost_inr?: number;
  status?: CertificationStatus;
  notes?: string;
  skill_names?: string[];
}): Promise<CertificationItem> {
  return apiFetch<CertificationItem>("/certifications", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateCertification(
  certId: number,
  payload: Record<string, unknown>,
): Promise<CertificationItem> {
  return apiFetch<CertificationItem>(`/certifications/${certId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function uploadCertificationDocument(
  certId: number,
  payload: { filename: string; content_base64: string },
): Promise<CertificationItem> {
  return apiFetch<CertificationItem>(`/certifications/${certId}/document`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function linkCertificationSkill(
  certId: number,
  payload: { skill_id?: number; skill_name?: string },
): Promise<CertificationItem> {
  return apiFetch<CertificationItem>(`/certifications/${certId}/skills`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function unlinkCertificationSkill(certId: number, skillId: number): Promise<CertificationItem> {
  return apiFetch<CertificationItem>(`/certifications/${certId}/skills/${skillId}`, {
    method: "DELETE",
  });
}

export function deleteCertification(certId: number): Promise<void> {
  return apiFetch<void>(`/certifications/${certId}`, { method: "DELETE" });
}
