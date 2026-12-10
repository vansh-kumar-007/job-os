import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ResumePdfQaPanel } from "./ResumePdfQaPanel";

const mockQaRun = {
  id: 14,
  target_kind: "tailored_version" as const,
  tailored_version_id: 9,
  resume_document_id: null,
  job_id: 7,
  agent_run_id: 33,
  pdf_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/tailored_resume.pdf",
  pdf_sha256: "abc123deadbeef",
  is_stale_hash: false,
  qa_policy_version: "pdf_qa_v1.0",
  page_limit_policy: "max_one_page" as const,
  strict_page_limit: false,
  check_external_links: false,
  overall_status: "passed_with_warnings" as const,
  page_count: 1,
  text_char_count: 1450,
  extracted_text_preview: "Vansh Kumar Python FastAPI",
  extracted_text_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/qa/qa_14_extracted.txt",
  json_report_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/qa/qa_14_report.json",
  markdown_report_rel_path: "Companies/Meridian_Labs/02_Resume/v1_job_7/qa/qa_14_report.md",
  checks: [
    {
      check_key: "text_extraction",
      title: "PDF Integrity & Text Extraction",
      status: "passed" as const,
      blocking: false,
      summary: "Extracted 1200 chars across 1 page.",
      details: [],
    },
  ],
  hyperlinks: [
    {
      page_number: 1,
      display_text: "github",
      destination_url: "https://github.com/vansh-kumar-007",
      link_type: "github",
      validation_status: "valid_syntax",
      failure_reason: null,
      external_http_status: null,
    },
  ],
  spelling_findings: [
    {
      word: "recieve",
      page_number: 1,
      kind: "likely_spelling_error" as const,
      context_excerpt: "handlers that recieve events",
      suggestions: ["receive"],
    },
  ],
  coverage_report: {
    job_id: 7,
    job_title: "ML Backend Intern",
    is_ats_score: false as const,
    disclaimer: "This is NOT an employer ATS score.",
    formula_description: "Matched / Total",
    total_requirements: 4,
    matched_count: 3,
    missing_count: 1,
    coverage_pct: 75.0,
    items: [],
    missing_keywords: ["Docker"],
    evidenced_but_missing_from_pdf: ["Scikit-learn"],
    in_pdf_without_verified_evidence: ["GraphQL"],
    limitations: [],
  },
  warnings: ["Spelling suggestion"],
  blocking_errors: [],
  summary_text: "PDF QA PASSED_WITH_WARNINGS",
  created_at: "2026-12-10T00:00:00Z",
};

describe("ResumePdfQaPanel", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders checks, hyperlinks, spelling custom dict & non-ATS keyword coverage and triggers Run PDF QA", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/resumes/qa/history")) {
        return new Response(
          JSON.stringify({
            target_kind: "tailored_version",
            target_id: 9,
            current_pdf_sha256: "abc123deadbeef",
            latest_run: mockQaRun,
            latest_passed_run: mockQaRun,
            history: [mockQaRun],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/resumes/qa/dictionary") && (!init || init.method !== "POST")) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/resumes/qa/dictionary") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            id: 1,
            term: "recieve",
            normalized_term: "recieve",
            category: "user_custom",
            notes: null,
            created_at: "2026-12-10T00:00:00Z",
          }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/resumes/qa/run")) {
        return new Response(JSON.stringify(mockQaRun), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response("Not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <ResumePdfQaPanel
        targetKind="tailored_version"
        targetId={9}
        jobId={7}
        targetLabel="Version v1"
      />,
    );

    expect(await screen.findByText(/NOT an employer ATS score/i)).toBeInTheDocument();
    expect(screen.getByText(/github\.com\/vansh-kumar-007/i)).toBeInTheDocument();
    expect(screen.getByText("recieve")).toBeInTheDocument();
    expect(screen.getByText(/In PDF Without Verified Evidence:/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Accept to Dictionary/i }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          (c) => String(c[0]).includes("/resumes/qa/dictionary") && c[1]?.method === "POST",
        ),
      ).toBe(true);
    });

    fireEvent.click(screen.getByRole("button", { name: /Run PDF QA/i }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("/resumes/qa/run"))).toBe(true);
    });
  });
});
