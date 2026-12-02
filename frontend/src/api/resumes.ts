import { apiFetch } from "./client";

export type ResumeFileKind = "pdf" | "tex";
export type ResumeExtractionStatus = "pending" | "completed" | "scanned_manual_review" | "failed";
export type ResumeConsistencyStatus =
  | "single_file_only"
  | "consistent"
  | "minor_differences"
  | "discrepancies_found";
export type ResumeFactStatus = "pending_review" | "approved" | "edited_approved" | "rejected";

export interface ResumeDocument {
  id: number;
  version_number: number;
  version_label: string;
  file_kind: ResumeFileKind;
  original_filename: string;
  stored_rel_path: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_checksum: string;
  extraction_status: ResumeExtractionStatus;
  extraction_error: string | null;
  extracted_text_rel_path: string | null;
  extracted_meta_rel_path: string | null;
  preview_rel_paths: string[];
  preview_urls: string[];
  download_url: string;
  page_count: number | null;
  is_scanned_suspect: boolean;
  parsed_metadata: Record<string, unknown>;
  security_warnings: string[];
  extracted_text_preview: string;
  uploaded_at: string;
  created_at: string;
}

export interface ResumeExtractedFact {
  id: number;
  pair_id: number;
  document_id: number;
  fact_type: string;
  source_kind: ResumeFileKind;
  page_number: number | null;
  section_name: string | null;
  label: string;
  fact_payload: Record<string, unknown>;
  source_excerpt: string | null;
  confidence: "high" | "medium" | "low";
  review_status: ResumeFactStatus;
  promoted_entity_type: string | null;
  promoted_entity_id: number | null;
  reviewer_notes: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ResumePairSummary {
  id: number;
  version_number: number;
  version_label: string;
  title: string;
  is_active: boolean;
  consistency_status: ResumeConsistencyStatus;
  consistency_report: Record<string, unknown>;
  notes: string | null;
  pdf_document: ResumeDocument | null;
  tex_document: ResumeDocument | null;
  facts_summary: Record<string, number>;
  created_at: string;
  updated_at: string;
}

export interface ResumePairDetail extends ResumePairSummary {
  extracted_facts: ResumeExtractedFact[];
  profile_comparison: Record<string, unknown>;
}

export function listResumePairs(): Promise<ResumePairSummary[]> {
  return apiFetch<ResumePairSummary[]>("/resumes/pairs");
}

export function fetchResumePairDetail(pairId: number): Promise<ResumePairDetail> {
  return apiFetch<ResumePairDetail>(`/resumes/pairs/${pairId}`);
}

export function uploadOriginalResume(payload: {
  filename: string;
  content_base64: string;
  file_kind?: ResumeFileKind;
  pair_id?: number;
  title?: string;
  notes?: string;
}): Promise<ResumePairDetail> {
  return apiFetch<ResumePairDetail>("/resumes/upload", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function associateResumePair(payload: {
  pdf_doc_id?: number;
  tex_doc_id?: number;
  title?: string;
  notes?: string;
}): Promise<ResumePairDetail> {
  return apiFetch<ResumePairDetail>("/resumes/pairs/associate", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function reviewExtractedFact(
  factId: number,
  payload: {
    decision: "approve" | "reject";
    edited_label?: string;
    reviewer_notes?: string;
  },
): Promise<ResumeExtractedFact> {
  return apiFetch<ResumeExtractedFact>(`/resumes/facts/${factId}/review`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result ?? "");
      resolve(result.includes(",") ? result.split(",")[1] : result);
    };
    reader.onerror = () => reject(new Error("Failed to read file bytes."));
    reader.readAsDataURL(file);
  });
}
