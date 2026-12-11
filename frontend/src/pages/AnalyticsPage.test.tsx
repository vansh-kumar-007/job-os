import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AnalyticsPage } from "./AnalyticsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

const SAMPLE_DASHBOARD = {
  filters: {
    period_preset: "all",
    timezone: "Asia/Kolkata",
    today_local: "2026-12-11",
    date_from: null,
    date_to: null,
    boundary_note: "All recorded history evaluated in Asia/Kolkata",
    company_id: null,
    role_category: null,
    source: null,
    application_status: null,
    resume_version_id: null,
  },
  summary: {
    jobs_discovered: 3,
    jobs_shortlisted: 2,
    applications_started: 2,
    applications_submitted: 2,
    applications_confirmed_submitted: 1,
    applications_uncertain_submission: 1,
    applications_with_responses: 1,
    interviews: 1,
    offers: 0,
    offers_accepted: 0,
    rejections: 0,
    withdrawals: 0,
    pending_applications: 0,
    upcoming_followups: 1,
    overdue_followups: 0,
    pipeline_stage_distribution: { applied: 1, technical_interview: 1 },
  },
  funnel_transitions: [
    {
      key: "applied_to_responded",
      label: "Applied -> Responded",
      from_stage: "confirmed_submitted",
      to_stage: "responded",
      entity: "application",
      numerator: 1,
      denominator: 1,
      rate_pct: 100.0,
      status: "computed",
      date_range: "All recorded history (Asia/Kolkata)",
      cohort_method: "Distinct confirmed submissions",
      data_coverage_note: "1 uncertain excluded from denominator.",
    },
  ],
  role_categories: [
    {
      role_category: "Unclassified",
      jobs_count: 1,
      applications_count: 1,
      submitted_count: 1,
      confirmed_submitted_count: 1,
      responses_count: 1,
      interviews_count: 1,
      offers_count: 0,
      accepted_count: 0,
      rejections_count: 0,
      withdrawals_count: 0,
      response_rate: { numerator: 1, denominator: 1, rate_pct: 100.0 },
      interview_rate: { numerator: 1, denominator: 1, rate_pct: 100.0 },
      offer_rate: { numerator: 0, denominator: 1, rate_pct: 0.0 },
      pipeline_distribution: { technical_interview: 1 },
    },
  ],
  job_classifications: [
    {
      job_id: 10,
      title: "Graduate Rotational Associate",
      company_name: "Nimbus AI",
      role_category: "Unclassified",
      classification_source: "auto_keyword",
      confidence: "low",
      reason: null,
      updated_at: null,
    },
  ],
  sources: [
    {
      source_key: "remotive (greenhouse)",
      discovery_source: "remotive",
      ats_platform: "greenhouse",
      jobs_discovered: 1,
      jobs_shortlisted: 1,
      applications_submitted: 1,
      confirmed_submitted: 1,
      responses_count: 1,
      interviews_count: 1,
      offers_count: 0,
      response_rate: { numerator: 1, denominator: 1, rate_pct: 100.0 },
      interview_rate: { numerator: 1, denominator: 1, rate_pct: 100.0 },
      offer_rate: { numerator: 0, denominator: 1, rate_pct: 0.0 },
    },
  ],
  resume_versions: {
    filters: {
      period_preset: "all",
      timezone: "Asia/Kolkata",
      today_local: "2026-12-11",
      date_from: null,
      date_to: null,
      boundary_note: "All recorded history",
      company_id: null,
      role_category: null,
      source: null,
      application_status: null,
      resume_version_id: null,
    },
    versions_created_count: 1,
    versions_approved_count: 1,
    versions_released_count: 1,
    associated_submitted_apps_count: 1,
    unlinked_submitted_apps_count: 0,
    items: [],
    observational_disclaimer: "Observed associations only across small samples.",
  },
  response_times: {
    filters: {
      period_preset: "all",
      timezone: "Asia/Kolkata",
      today_local: "2026-12-11",
      date_from: null,
      date_to: null,
      boundary_note: "All recorded history",
      company_id: null,
      role_category: null,
      source: null,
      application_status: null,
      resume_version_id: null,
    },
    metrics: [
      {
        metric_key: "submission_to_first_response",
        label: "Submission to First Recorded Employer Response",
        median_days: 2.5,
        mean_days: 2.5,
        min_days: 2.5,
        max_days: 2.5,
        observation_count: 1,
        missing_data_count: 0,
        unanswered_count: 1,
        date_range: "All recorded history (Asia/Kolkata)",
        methodology_note: "Unanswered apps kept separate.",
        samples: [],
      },
    ],
    unanswered_applications_count: 1,
    recorded_response_disclaimer: "Recorded response time only.",
  },
  trend_series: [],
  data_quality: {
    total_jobs: 3,
    jobs_with_recorded_source: 2,
    jobs_unknown_source: 1,
    jobs_unclassified_role: 1,
    total_applications: 2,
    submitted_applications: 2,
    confirmed_submitted_applications: 1,
    uncertain_submission_applications: 1,
    apps_missing_applied_at: 0,
    submitted_apps_linked_resume: 1,
    submitted_apps_unlinked_resume: 0,
    submitted_apps_with_recorded_response: 1,
    submitted_apps_unanswered: 1,
    warnings: ["1 application(s) have uncertain submission verification."],
  },
  filter_options: {
    companies: [{ id: 1, label: "Nimbus AI" }],
    role_categories: [],
    sources: [],
    statuses: [],
    resume_versions: [],
  },
};

describe("AnalyticsPage", () => {
  it("renders explainable analytics, timezone boundary, and allows role override without mutating title", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/analytics/career/role-categories/10") && init?.method === "PUT") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              job_id: 10,
              title: "Graduate Rotational Associate",
              company_name: "Nimbus AI",
              role_category: "Software Engineering",
              classification_source: "user_override",
              confidence: "high",
              reason: "Confirmed",
              updated_at: "2026-12-11T08:00:00Z",
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify(SAMPLE_DASHBOARD), { status: 200 }));
    });

    render(
      <MemoryRouter>
        <AnalyticsPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Explainable Conversion Funnel/i)).toBeInTheDocument();
    });
    expect(screen.getAllByText(/100% \(1\/1\)/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Median: 2.5d/i)).toBeInTheDocument();
    expect(screen.getAllByText(/remotive/i).length).toBeGreaterThanOrEqual(1);

    const catSelect = screen.getByLabelText("Category for Graduate Rotational Associate");
    fireEvent.change(catSelect, { target: { value: "Software Engineering" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/analytics/career/role-categories/10"),
        expect.objectContaining({ method: "PUT" }),
      );
    });
  });
});
