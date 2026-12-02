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
    let applicationsList: Array<Record<string, unknown>> = [];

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
      if (url === "/api/v1/jobs/1/fit" && method === "GET") {
        return new Response(JSON.stringify({ job_id: 1, latest: null, history: [] }), {
          status: 200,
        });
      }
      if (url === "/api/v1/jobs/1/fit/evaluate" && method === "POST") {
        return new Response(
          JSON.stringify({
            id: 60,
            job_id: 1,
            eligibility_assessment_id: 50,
            formula_version: "fit_v1.0",
            fit_score: 82.5,
            raw_earned_points: 66.0,
            evaluated_max_points: 80.0,
            data_confidence_pct: 80.0,
            eligibility_status_snapshot: "eligible",
            priority_recommendation: "high_priority",
            priority_reason: "Eligible candidate with high fit score (82.5/100, coverage 80.0%).",
            disclaimer_note: "Does not guarantee an interview.",
            evaluated_at: "2026-12-02T00:06:00Z",
            factors: [
              {
                id: 1,
                fit_assessment_id: 60,
                factor_key: "mandatory_skills",
                factor_label: "Mandatory Technical Skills",
                max_weight: 35,
                actual_match_ratio: 1,
                earned_points: 35,
                normalized_contribution: 43.75,
                missed_points: 0,
                polarity: "positive",
                explanation: "Matched 1/1 mandatory technical skills.",
                supporting_evidence: ["Python (L4, verified)"],
                is_unknown: false,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/applications?job_id=1" && method === "GET") {
        return new Response(JSON.stringify(applicationsList), { status: 200 });
      }
      if (url === "/api/v1/applications" && method === "POST") {
        const created = {
          id: 90,
          job_id: 1,
          company_id: 2,
          attempt_number: 1,
          job_title_snapshot: "Junior ML Engineer",
          company_name_snapshot: "Aurora Neural Labs",
          application_date: null,
          applied_at: null,
          application_url: null,
          current_status: "shortlisted",
          status_label: "Shortlisted",
          is_terminal: false,
          allowed_transitions: ["preparing", "ready_to_apply", "applied", "withdrawn", "on_hold"],
          outcome_disposition: "none",
          attention_flag: "none",
          resume_version_ref: null,
          cover_letter_ref: null,
          application_source: "Manual",
          referral_details: null,
          recruiter_contact: null,
          assessment_deadline_at: null,
          interview_date_at: null,
          last_activity_at: "2026-12-02T00:07:00Z",
          next_action: null,
          notes: null,
          created_at: "2026-12-02T00:07:00Z",
          updated_at: "2026-12-02T00:07:00Z",
          events: [],
          history_consistent: true,
        };
        applicationsList = [created];
        return new Response(JSON.stringify(created), { status: 201 });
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
    expect(screen.getByText(/Saved Job — Not Yet Tracked as an Application/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Confirm Docker/i }));
    await waitFor(() => {
      expect(screen.getByText("1 user-confirmed")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Run Eligibility Check/i }));
    await waitFor(() => {
      expect(screen.getByText(/Deterministic eligibility check completed: ELIGIBLE/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Calculate Fit Score/i }));
    await waitFor(() => {
      expect(screen.getByText(/Job Fit Score calculated: 82.5\/100/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Start Application/i }));
    await waitFor(() => {
      expect(screen.getByText(/Application #1 created in Shortlisted state/i)).toBeInTheDocument();
    });
  });
});
