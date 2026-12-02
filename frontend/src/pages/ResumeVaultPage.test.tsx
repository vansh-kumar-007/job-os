import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ResumeVaultPage } from "./ResumeVaultPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ResumeVaultPage", () => {
  it("renders uploaded PDF/TeX pair metadata, consistency status, and approves extracted fact", async () => {
    let pairDetail = {
      id: 1,
      version_number: 1,
      version_label: "v1",
      title: "Master 2026 Resume",
      is_active: true,
      consistency_status: "consistent",
      consistency_report: {
        token_jaccard: 0.84,
        tex_in_pdf_recall: 0.91,
        visual_comparison_note: "Textual comparison only; check PNG previews for typography.",
      },
      notes: null,
      pdf_document: {
        id: 10,
        version_number: 1,
        version_label: "v1",
        file_kind: "pdf",
        original_filename: "Master.pdf",
        stored_rel_path: "Career_Vault/Master_Resume/Original/v1/Original_Resume.pdf",
        mime_type: "application/pdf",
        file_size_bytes: 42000,
        sha256_checksum: "abc123def456",
        extraction_status: "completed",
        extraction_error: null,
        extracted_text_rel_path: "Career_Vault/Master_Resume/Extracted/v1/pdf_resume_text.txt",
        extracted_meta_rel_path: "Career_Vault/Master_Resume/Extracted/v1/pdf_extracted_metadata.json",
        preview_rel_paths: [],
        preview_urls: [],
        download_url: "/api/v1/resumes/documents/10/download",
        page_count: 1,
        is_scanned_suspect: false,
        parsed_metadata: { detected_sections: ["education", "skills"] },
        security_warnings: [],
        extracted_text_preview: "Education B.Tech Skills Python FastAPI",
        uploaded_at: "2026-12-02T00:00:00Z",
        created_at: "2026-12-02T00:00:00Z",
      },
      tex_document: {
        id: 11,
        version_number: 1,
        version_label: "v1",
        file_kind: "tex",
        original_filename: "Master.tex",
        stored_rel_path: "Career_Vault/Master_Resume/Original/v1/Original_Resume.tex",
        mime_type: "application/x-tex",
        file_size_bytes: 5400,
        sha256_checksum: "tex999sha",
        extraction_status: "completed",
        extraction_error: null,
        extracted_text_rel_path: null,
        extracted_meta_rel_path: null,
        preview_rel_paths: [],
        preview_urls: [],
        download_url: "/api/v1/resumes/documents/11/download",
        page_count: null,
        is_scanned_suspect: false,
        parsed_metadata: {
          document_class: "article",
          packages: [{ name: "geometry", options: "margin=0.7in" }],
        },
        security_warnings: [],
        extracted_text_preview: "Skills Python FastAPI",
        uploaded_at: "2026-12-02T00:00:00Z",
        created_at: "2026-12-02T00:00:00Z",
      },
      facts_summary: { pending_review: 1, approved: 0, edited_approved: 0, rejected: 0, total: 1 },
      extracted_facts: [
        {
          id: 50,
          pair_id: 1,
          document_id: 10,
          fact_type: "skill",
          source_kind: "pdf",
          page_number: 1,
          section_name: "skills",
          label: "FastAPI",
          fact_payload: { display_name: "FastAPI" },
          source_excerpt: "Python, FastAPI, SQLite",
          confidence: "high",
          review_status: "pending_review",
          promoted_entity_type: null,
          promoted_entity_id: null,
          reviewer_notes: null,
          reviewed_at: null,
          created_at: "2026-12-02T00:00:00Z",
          updated_at: "2026-12-02T00:00:00Z",
        },
      ],
      profile_comparison: {},
      created_at: "2026-12-02T00:00:00Z",
      updated_at: "2026-12-02T00:00:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url === "/api/v1/resumes/pairs" && method === "GET") {
        return new Response(JSON.stringify([pairDetail]), { status: 200 });
      }
      if (url === "/api/v1/resumes/pairs/1" && method === "GET") {
        return new Response(JSON.stringify(pairDetail), { status: 200 });
      }
      if (url === "/api/v1/resumes/facts/50/review" && method === "POST") {
        const updatedFact = { ...pairDetail.extracted_facts[0], review_status: "approved" as const };
        pairDetail = { ...pairDetail, extracted_facts: [updatedFact] };
        return new Response(JSON.stringify(updatedFact), { status: 200 });
      }
      return new Response("{}", { status: 404 });
    });

    render(<ResumeVaultPage />);

    await waitFor(() => {
      expect(screen.getByText("Master.pdf")).toBeInTheDocument();
      expect(screen.getByText("Master.tex")).toBeInTheDocument();
    });
    expect(screen.getByText(/Token Similarity \(Jaccard\):/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Approve/i }));
    await waitFor(() => {
      expect(screen.getByText(/marked approved/i)).toBeInTheDocument();
    });
  });
});
