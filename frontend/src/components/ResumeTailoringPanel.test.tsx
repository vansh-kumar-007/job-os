import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ResumeTailoringPanel } from "./ResumeTailoringPanel";

const mockRun = {
  id: 5,
  job_id: 7,
  company_id: 2,
  baseline_pair_id: 1,
  baseline_tex_doc_id: 11,
  baseline_pdf_doc_id: 10,
  baseline_tex_sha256: "deadbeef1234567890",
  agent_run_id: 21,
  provider: "deterministic",
  model_name: null,
  status: "draft_review" as const,
  preamble_sha256: "abcd1234",
  unparseable_blocks_count: 1,
  warnings: ["1 complex/layout LaTeX block(s) left completely untouched to protect formatting."],
  parsed_structure: {},
  unified_diff_preview: "--- a/resume.tex\n+++ b/resume.tex\n-Java, Python\n+Python, Java",
  created_at: "2026-12-03T00:00:00Z",
  updated_at: "2026-12-03T00:00:00Z",
  changes: [
    {
      id: 41,
      tailor_run_id: 5,
      job_id: 7,
      change_order: 1,
      span_id: "skills:cat_0",
      section_name: "Technical Skills",
      span_kind: "skill_list",
      start_offset: 300,
      end_offset: 320,
      original_text: "Java, Python",
      proposed_text: "Python, Java",
      user_edited_text: null,
      effective_text: "Python, Java",
      jd_requirement_id: 101,
      evidence_map_id: 201,
      evidence_source_type: "skill",
      evidence_source_ref_id: 1,
      evidence_summary: "Skill: Python (L4)",
      rationale: "Prioritized JD-matched verified Python skill.",
      change_status: "approved" as const,
      reviewer_note: null,
      created_at: "2026-12-03T00:00:00Z",
      updated_at: "2026-12-03T00:00:00Z",
    },
  ],
};

const mockWorkspace = {
  job_id: 7,
  job_title: "Backend ML Intern",
  company_name: "Meridian Labs",
  baseline_found: true,
  baseline_tex_doc_id: 11,
  baseline_pdf_doc_id: 10,
  baseline_tex_sha256: "deadbeef1234567890",
  baseline_pdf_page_count: 1,
  baseline_preview_count: 1,
  latest_run: mockRun,
  versions: [
    {
      id: 9,
      job_id: 7,
      tailor_run_id: 5,
      company_id: 2,
      version_number: 1,
      version_folder_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7",
      tailored_tex_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/tailored_resume.tex",
      tailored_tex_sha256: "feed1234",
      baseline_tex_sha256: "deadbeef1234567890",
      baseline_tex_unmodified: true,
      preamble_preserved: true,
      compiled_pdf_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/tailored_resume.pdf",
      compiled_pdf_sha256: "pdfhash1",
      compiler_run_id: 3,
      compile_status: "succeeded" as const,
      baseline_page_count: 1,
      tailored_page_count: 2,
      page_overflow_warning: true,
      paper_size: "Letter",
      page_dimensions: "612x792",
      preview_rel_paths: ["Companies/Meridian_Labs/02_Resume/v1_job_7/previews/page_1.png"],
      diff_patch_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/diff.patch",
      change_plan_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/change_plan.json",
      evidence_manifest_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/evidence_manifest.json",
      build_metadata_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/build_metadata.json",
      qa_warnings: ["Page overflow warning: tailored PDF has 2 page(s) vs baseline 1 page(s)."],
      approved_by_user: true,
      created_at: "2026-12-03T00:00:00Z",
    },
  ],
};

describe("ResumeTailoringPanel", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("displays preamble lock, change review controls, unified diff, overflow warning & side-by-side preview", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string) => {
      if (url.endsWith("/resume-tailoring")) {
        return new Response(JSON.stringify(mockWorkspace), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/compile")) {
        return new Response(JSON.stringify(mockWorkspace.versions[0]), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/review")) {
        return new Response(JSON.stringify(mockRun), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify(mockRun), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <ResumeTailoringPanel jobId={7} />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Preamble Locked/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Page overflow warning/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/tailored PDF has 2 page/i)).toBeInTheDocument();
    expect(screen.getByAltText("Original Baseline Resume Page 1")).toBeInTheDocument();
    expect(screen.getByAltText("Tailored Resume Page 1")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /View Unified Diff/i }));
    expect(await screen.findByText(/\+\+\+ b\/resume\.tex/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Approve & Compile PDF Version/i }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("/compile"))).toBe(true);
    });
  });
});
