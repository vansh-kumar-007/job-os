import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { JobDetailPage } from "./JobDetailPage";

afterEach(() => {
  vi.restoreAllMocks();
});

const MOCK_JOB = {
  id: 1,
  company_id: 2,
  dedup_fingerprint: "fp1",
  title: "Junior ML Engineer",
  company_name: "Aurora Neural Labs",
  canonical_url: null,
  location: "Bengaluru",
  work_mode: "hybrid",
  employment_type: "full_time",
  yoe_min: 0,
  yoe_max: 2,
  salary_disclosed: false,
  salary_min: null,
  salary_max: null,
  salary_currency: null,
  salary_period: "unspecified",
  min_cgpa: 7.0,
  eligible_grad_years: [2027],
  allowed_degrees: ["B.Tech"],
  extracted_skills: ["Python"],
  import_method: "manual_paste",
  posted_at: null,
  deadline_at: null,
  workspace_jd_path: "Companies/Aurora_Neural_Labs/01_Job_Description/job_1_Junior_ML_Engineer.md",
  is_active: true,
  created_at: "2026-12-02T00:00:00Z",
  updated_at: "2026-12-02T00:00:00Z",
  jd_raw_text: "Requirements:\n- Python\nPreferred:\n- Docker",
  jd_parsed: {},
  sources: [],
};

describe("JobDetailPage Requirements Workbench", () => {
  it("displays extracted requirements, supports manual edits, and preserves original JD", async () => {
    let requirements = [
      {
        id: 11,
        job_id: 1,
        category_group: "technical",
        subcategory: "language",
        classification: "mandatory",
        normalized_key: "python",
        display_label: "Python",
        value_text: "Python",
        value_numeric: null,
        value_unit_or_scale: null,
        source_excerpt: "- Python",
        source_section: "requirements",
        extraction_confidence: "medium",
        user_confirmed: false,
        matched_skill_id: 1,
        matched_skill_name: "Python",
        matched_skill_level: "L4",
        notes: null,
        extracted_at: "2026-12-02T00:00:00Z",
        updated_at: "2026-12-02T00:00:00Z",
      },
      {
        id: 12,
        job_id: 1,
        category_group: "technical",
        subcategory: "tool",
        classification: "preferred",
        normalized_key: "docker",
        display_label: "Docker",
        value_text: "Docker",
        value_numeric: null,
        value_unit_or_scale: null,
        source_excerpt: "- Docker",
        source_section: "preferred",
        extraction_confidence: "high",
        user_confirmed: false,
        matched_skill_id: null,
        matched_skill_name: null,
        matched_skill_level: null,
        notes: null,
        extracted_at: "2026-12-02T00:00:00Z",
        updated_at: "2026-12-02T00:00:00Z",
      },
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url === "/api/v1/jobs/1" && method === "GET") {
        return new Response(JSON.stringify(MOCK_JOB), { status: 200 });
      }
      if (url.startsWith("/api/v1/jobs/1/requirements") && method === "GET") {
        return new Response(
          JSON.stringify({
            job_id: 1,
            requirements,
            summary: {
              total: requirements.length,
              mandatory: requirements.filter((r) => r.classification === "mandatory").length,
              preferred: requirements.filter((r) => r.classification === "preferred").length,
              optional: 0,
              needs_review: 0,
              confirmed: requirements.filter((r) => r.user_confirmed).length,
              by_group: { technical: requirements.length, educational: 0, experience: 0, other: 0 },
            },
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/jobs/1/requirements/12" && method === "PATCH") {
        const patch = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        requirements = requirements.map((r) => (r.id === 12 ? { ...r, ...patch } : r));
        return new Response(JSON.stringify(requirements[1]), { status: 200 });
      }
      if (url === "/api/v1/jobs/1/eligibility" && method === "GET") {
        return new Response(JSON.stringify({ job_id: 1, latest: null, history: [] }), {
          status: 200,
        });
      }
      if (url === "/api/v1/jobs/1/eligibility/evaluate" && method === "POST") {
        return new Response(
          JSON.stringify({
            id: 50,
            job_id: 1,
            rule_version: "elig_v1.0",
            overall_status: "eligible",
            passed_count: 1,
            failed_count: 0,
            unknown_count: 0,
            not_applicable_count: 1,
            reasons: ["All 1 evaluated mandatory requirements passed."],
            missing_profile_fields: [],
            suggested_actions: [],
            profile_updated_at: null,
            requirements_count: 2,
            evaluated_at: "2026-12-02T00:05:00Z",
            is_stale: false,
            items: [],
          }),
          { status: 200 },
        );
      }
      return new Response("Not Found", { status: 404 });
    });

    render(
      <MemoryRouter initialEntries={["/jobs/1"]}>
        <Routes>
          <Route path="/jobs/:jobId" element={<JobDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByText("Junior ML Engineer")).toBeInTheDocument();
    expect(screen.getAllByText("Python").length).toBeGreaterThan(0);
    expect(screen.getByText(/Original Job Description \(Verbatim\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Confirm Docker/i }));
    await waitFor(() => {
      expect(screen.getByText("1 user-confirmed")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Run Eligibility Check/i }));
    await waitFor(() => {
      expect(screen.getByText(/Deterministic eligibility check completed: ELIGIBLE/i)).toBeInTheDocument();
    });
  });
});
