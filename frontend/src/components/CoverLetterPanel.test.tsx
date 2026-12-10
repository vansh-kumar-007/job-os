import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CoverLetterPanel } from "./CoverLetterPanel";
import type { CoverLetterItem } from "../api/coverLetters";

const mockLetter: CoverLetterItem = {
  id: 3,
  job_id: 7,
  company_id: 2,
  tailored_version_id: 9,
  agent_run_id: 41,
  version_number: 1,
  tone: "professional_direct" as const,
  provider: "deterministic",
  model_name: null,
  candidate_name: "Vansh Kumar",
  user_motivation: "Excited to contribute to Meridian Labs' Python inference stack.",
  generated_content_md:
    "**Vansh Kumar**\n\nDear Hiring Team at Meridian Labs,\n\nI am applying for ML Engineer with verified FastAPI experience.\n",
  generated_content_txt:
    "Vansh Kumar\n\nDear Hiring Team at Meridian Labs,\n\nI am applying for ML Engineer with verified FastAPI experience.\n",
  user_edited_content_md: null,
  active_content_md:
    "**Vansh Kumar**\n\nDear Hiring Team at Meridian Labs,\n\nI am applying for ML Engineer with verified FastAPI experience.\n",
  active_content_txt:
    "Vansh Kumar\n\nDear Hiring Team at Meridian Labs,\n\nI am applying for ML Engineer with verified FastAPI experience.\n",
  generated_sha256: "abc12345def",
  edited_sha256: null,
  evidence_manifest: [
    {
      evidence_key: "skill_1",
      source_type: "skill",
      source_ref_id: 1,
      source_title: "Python (L4)",
      supporting_excerpt: "FastAPI microservice backend validated with pytest.",
      jd_requirement_id: 101,
      verification_level: "verified" as const,
    },
  ],
  company_claims: [
    {
      claim_id: 10,
      claim_category: "tech_stack",
      claim_text: "Meridian Labs runs Python inference microservices.",
      confidence_level: "Verified" as const,
      verification_status: "user_verified",
      source_url: "https://meridianlabs.example/engineering",
      included_in_draft: true,
      exclusion_reason: null,
    },
    {
      claim_id: 11,
      claim_category: "hiring_signal",
      claim_text: "Speculated blog rumor about unverified office expansion.",
      confidence_level: "Unverified" as const,
      verification_status: "auto",
      source_url: "https://rumor.example/post",
      included_in_draft: false,
      exclusion_reason: "Excluded automatically: confidence_level='Unverified'.",
    },
  ],
  ungrounded_sentences: [],
  warnings: [],
  review_status: "draft" as const,
  approved_by_user: false,
  approved_at: null,
  linked_application_id: null,
  artifact_folder_rel_path: "Companies/Meridian_Labs/03_Cover_Letter/v1_job_7",
  markdown_rel_path: "Companies/Meridian_Labs/03_Cover_Letter/v1_job_7/cover_letter.md",
  text_rel_path: "Companies/Meridian_Labs/03_Cover_Letter/v1_job_7/cover_letter.txt",
  evidence_manifest_rel_path:
    "Companies/Meridian_Labs/03_Cover_Letter/v1_job_7/evidence_manifest.json",
  created_at: "2026-12-10T00:00:00Z",
  updated_at: "2026-12-10T00:00:00Z",
};

describe("CoverLetterPanel", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("generates evidence-backed cover letter, displays claim confidence/exclusion, saves manual edits without losing original, and approves", async () => {
    let letters: CoverLetterItem[] = [mockLetter];

    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (url.endsWith("/cover-letters") && method === "GET") {
        return new Response(
          JSON.stringify({
            job_id: 7,
            job_title: "ML Engineer",
            company_name: "Meridian Labs",
            company_id: 2,
            approved_tailored_versions_count: 1,
            latest_approved_version_id: 9,
            verified_claims_available: 1,
            likely_claims_available: 0,
            unverified_claims_excluded: 1,
            cover_letters: letters,
            audit_logs: [],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/cover-letters/3") && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          user_edited_content_md: string;
        };
        letters = [
          {
            ...mockLetter,
            user_edited_content_md: body.user_edited_content_md,
            active_content_md: body.user_edited_content_md,
            edited_sha256: "edited1234",
            review_status: "reviewed" as const,
            ungrounded_sentences: [
              "I boosted revenue 900% in 2 weeks. [Flagged: ungrounded metric/number 900%, 2]",
            ],
          },
        ];
        return new Response(JSON.stringify(letters[0]), { status: 200 });
      }
      if (url.endsWith("/cover-letters/3/approve") && method === "POST") {
        letters = [
          {
            ...letters[0],
            review_status: "approved" as const,
            approved_by_user: true,
          },
        ];
        return new Response(JSON.stringify(letters[0]), { status: 200 });
      }
      return new Response(JSON.stringify(mockLetter), { status: 201 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<CoverLetterPanel jobId={7} />);

    expect(await screen.findByText(/Evidence-Backed Cover Letter Generator/i)).toBeInTheDocument();
    expect(screen.getByText(/1 Approved Resume Version/i)).toBeInTheDocument();
    expect(screen.getByText(/1 Unverified Excluded/i)).toBeInTheDocument();
    expect(screen.getByText(/Excluded automatically: confidence_level='Unverified'/i)).toBeInTheDocument();
    expect(screen.getByText(/Python \(L4\)/i)).toBeInTheDocument();

    const editor = screen.getByLabelText(/Cover Letter Draft Editor/i);
    fireEvent.change(editor, {
      target: {
        value:
          "**Vansh Kumar**\n\nDear Hiring Team at Meridian Labs,\n\nI boosted revenue 900% in 2 weeks with verified Python.\n",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Manual Edit/i }));

    expect(await screen.findByText(/Ungrounded Claims Flagged \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/User Edited \(Original Preserved\)/i)).toBeInTheDocument();

    const ackCheckbox = screen.getByRole("checkbox", {
      name: /verified these statements manually despite ungrounded flags/i,
    });
    fireEvent.click(ackCheckbox);
    fireEvent.click(screen.getByRole("button", { name: /Approve Cover Letter/i }));

    await waitFor(() => {
      expect(screen.getByText(/APPROVED \(approved\)/i)).toBeInTheDocument();
    });
  });
});
