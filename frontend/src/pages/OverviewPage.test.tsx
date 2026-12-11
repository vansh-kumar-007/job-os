import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OverviewPage } from "./OverviewPage";

afterEach(() => {
  vi.restoreAllMocks();
});

const MOCK_HEALTH = {
  status: "ok",
  version: "0.1.0",
  environment: "test",
  python_version: "3.13.13",
  data_dir: { path: "D:\\JobOS_Data", exists: true, writable: true },
  database: {
    connected: true,
    db_path: "D:\\JobOS_Data\\System\\job_os.db",
    journal_mode: "wal",
    foreign_keys_enabled: true,
    migrations_applied: 11,
    error: null,
  },
  disk_headroom: [{ drive: "D:", total_gb: 158, free_gb: 75 }],
  timestamp: "2026-12-02T12:00:00Z",
};

const MOCK_EMPTY_ONBOARDING = {
  completed_count: 0,
  total_steps: 17,
  essential_completed_count: 0,
  essential_total_count: 7,
  p701_bundle_cached: false,
  p701_tex_uploaded: false,
  p701_baseline_verified: false,
  empty_career_vault: true,
  items: [
    {
      step_number: 1,
      key: "profile",
      title: "Complete Candidate Profile",
      description: "Set batch, degree, CGPA, targets.",
      importance: "essential" as const,
      status: "not_started" as const,
      status_detail: "Candidate profile not saved yet.",
      route_path: "/profile",
      action_label: "Open Profile",
    },
    {
      step_number: 9,
      key: "tailor_resume",
      title: "Tailor and Approve Job-Specific Resumes",
      description: "Preserve original LaTeX layout.",
      importance: "essential_when_applying" as const,
      status: "blocked_manual" as const,
      status_detail: "Tectonic bundle warm-up pending on E:.",
      route_path: "/resumes",
      action_label: "Check LaTeX Setup",
    },
  ],
};

const MOCK_KPIS = {
  timezone: "Asia/Kolkata",
  today_local: "2026-12-02",
  computed_at: "2026-12-02T12:00:00Z",
  date_from: null,
  date_to: null,
  jobs: {
    total_jobs: 8,
    active_jobs: 7,
    eligible_jobs: 5,
    ineligible_jobs: 1,
    needs_review_jobs: 1,
    unassessed_jobs: 1,
    jobs_awaiting_application: 3,
    expired_or_closed_jobs: 1,
  },
  applications: {
    total_applications: 4,
    pre_apply_count: 1,
    submitted_count: 3,
    active_applications: 2,
    recruiter_responses: 2,
    assessments_current: 0,
    assessments_reached: 1,
    interviews_current: 1,
    interviews_reached: 1,
    final_rounds_current: 0,
    final_rounds_reached: 0,
    offers_current: 0,
    offers_reached: 0,
    rejections: 1,
    withdrawn: 0,
    ghosted: 0,
    job_closed: 0,
    on_hold: 0,
    by_status: {},
  },
  follow_ups: {
    due_today: 1,
    overdue: 0,
    upcoming: 2,
    completed: 1,
    snoozed: 0,
    dismissed: 0,
    stale: 0,
  },
  career_activity: {
    period_label: "Lifetime",
    date_from: null,
    date_to: null,
    new_jobs_imported: 8,
    companies_added: 5,
    applications_created: 4,
    applications_submitted: 3,
    application_transitions: 5,
    interviews_scheduled: 1,
    followups_completed: 1,
  },
  comparisons: {
    jobs_imported: {
      current: 5,
      previous: 3,
      delta: 2,
      change_pct: 66.7,
      trend: "up" as const,
      note: "5 vs 3",
    },
    applications_submitted: {
      current: 3,
      previous: null,
      delta: null,
      change_pct: null,
      trend: "insufficient_history" as const,
      note: "Baseline building",
    },
    interviews_scheduled: {
      current: 1,
      previous: null,
      delta: null,
      change_pct: null,
      trend: "insufficient_history" as const,
      note: null,
    },
    followups_completed: {
      current: 1,
      previous: null,
      delta: null,
      change_pct: null,
      trend: "insufficient_history" as const,
      note: null,
    },
  },
  unavailable_modules: [
    {
      key: "tailored_resumes",
      label: "Tailored Resume Versions",
      status: "unavailable_module" as const,
      planned_phase: "Phase 7",
      reason: "Resume Intelligence is Phase 7",
    },
  ],
};

const MOCK_FUNNEL = {
  timezone: "Asia/Kolkata",
  computed_at: "2026-12-02T12:00:00Z",
  date_from: null,
  date_to: null,
  entity_note: "Distinct jobs and applications",
  stages: [
    {
      stage_key: "jobs_discovered",
      label: "Jobs Discovered",
      entity: "job" as const,
      count: 8,
      step_conversion_pct: 100.0,
      cumulative_pct: 100.0,
      filter_href: "/jobs",
      definition: "Total imported",
    },
    {
      stage_key: "applications_submitted",
      label: "Applications Submitted",
      entity: "application" as const,
      count: 3,
      step_conversion_pct: 75.0,
      cumulative_pct: 75.0,
      filter_href: "/applications?status=applied",
      definition: "Submitted",
    },
  ],
  conversions: [
    {
      key: "application_to_response",
      label: "Application-to-Response Rate",
      numerator: 2,
      denominator: 3,
      numerator_label: "Responses",
      denominator_label: "Submitted",
      rate_pct: 66.7,
      status: "computed" as const,
      formula_note: "Real",
    },
  ],
};

const MOCK_ACTIVITY = {
  timezone: "Asia/Kolkata",
  today_local: "2026-12-02",
  computed_at: "2026-12-02T12:00:00Z",
  weeks_requested: 8,
  date_from: "2026-10-12",
  date_to: "2026-12-06",
  series: [
    {
      week_start: "2026-11-30",
      week_end: "2026-12-06",
      label: "Nov 30",
      jobs_discovered: 8,
      applications_created: 4,
      applications_submitted: 3,
      recruiter_responses: 2,
      interviews: 1,
      offers: 0,
      followups_completed: 1,
    },
  ],
};

describe("OverviewPage Command Center (P3.02)", () => {
  it("renders real SQL KPIs, funnel, weekly activity, queue, and keeps healthy sections alive on partial API error", async () => {
    let failFunnel = true;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();

      if (url.startsWith("/api/v1/analytics/kpis")) {
        return new Response(JSON.stringify(MOCK_KPIS), { status: 200 });
      }
      if (url.startsWith("/api/v1/analytics/funnel")) {
        if (failFunnel) {
          return new Response(
            JSON.stringify({ error: { code: "DB_ERR", message: "Simulated funnel timeout" } }),
            { status: 500 },
          );
        }
        return new Response(JSON.stringify(MOCK_FUNNEL), { status: 200 });
      }
      if (url.startsWith("/api/v1/analytics/activity")) {
        return new Response(JSON.stringify(MOCK_ACTIVITY), { status: 200 });
      }
      if (url.startsWith("/api/v1/analytics/eligible-queue")) {
        const isReview = url.includes("eligibility_filter=needs_review");
        return new Response(
          JSON.stringify({
            timezone: "Asia/Kolkata",
            today_local: "2026-12-02",
            computed_at: "2026-12-02T12:00:00Z",
            eligibility_filter: isReview ? "needs_review" : "eligible",
            fit_tier: null,
            closing_soon: false,
            total: 1,
            limit: 12,
            offset: 0,
            priority_rule: "Priority",
            items: [
              {
                job_id: isReview ? 22 : 11,
                company_id: 1,
                company_name: isReview ? "ReviewLabs" : "VertexAI",
                title: isReview ? "ML Ops Needs Review" : "Junior Backend Engineer",
                location: "Bengaluru",
                work_mode: "hybrid",
                employment_type: "full_time",
                canonical_url: null,
                eligibility_status: isReview ? "needs_review" : "eligible",
                fit_score: 84.5,
                data_confidence_pct: 90,
                priority_recommendation: "high_priority",
                has_draft_application: false,
                draft_application_id: null,
                draft_application_status: null,
                deadline_at: null,
                days_until_deadline: null,
                imported_at: "2026-12-02T00:00:00Z",
                suggested_next_action: "Start Application & Tailor Prep",
                priority_rank_score: 104,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/follow-ups/queue")) {
        return new Response(
          JSON.stringify({
            timezone: "Asia/Kolkata",
            today_local: "2026-12-02",
            counts: {
              overdue: 0,
              due_today: 1,
              upcoming: 2,
              snoozed: 0,
              completed: 1,
              dismissed: 0,
              stale: 0,
            },
            overdue: [],
            due_today: [
              {
                id: 9,
                application_id: 1,
                company_id: 1,
                job_title_snapshot: "Junior Backend Engineer",
                company_name_snapshot: "VertexAI",
                application_status: "applied",
                contact_name: "Priya",
                title: "Ping recruiter Priya",
                description: null,
                due_date: "2026-12-02",
                due_time: null,
                effective_due_date: "2026-12-02",
                reminder_type: "recruiter_ping",
                priority: "high",
                base_status: "open",
                display_bucket: "due_today",
                days_delta: 0,
                snoozed_until: null,
                source_event_id: null,
                dedup_key: null,
                stale_flag: false,
                stale_reason: null,
                completed_at: null,
                created_at: "2026-12-02T00:00:00Z",
                updated_at: "2026-12-02T00:00:00Z",
              },
            ],
            upcoming: [],
            completed_recently: [],
            applications_awaiting_action: [],
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/analytics/recent-activity")) {
        return new Response(
          JSON.stringify([
            {
              event_id: 101,
              application_id: 1,
              job_id: 11,
              job_title_snapshot: "Junior Backend Engineer",
              company_name_snapshot: "VertexAI",
              event_type: "state_transition",
              previous_state: "shortlisted",
              new_state: "applied",
              state_label: "Applied",
              notes: "Portal confirmed",
              occurred_at: "2026-12-02T10:00:00Z",
            },
          ]),
          { status: 200 },
        );
      }

      return new Response("Not Found", { status: 404 });
    });

    render(
      <MemoryRouter>
        <OverviewPage
          health={MOCK_HEALTH}
          loading={false}
          error={null}
          onRefresh={() => {}}
        />
      </MemoryRouter>,
    );

    // Partial failure on Funnel shows Funnel error WITHOUT hiding KPIs, Action Queue, or Eligible Queue!
    expect(await screen.findByText("Funnel Unavailable")).toBeInTheDocument();
    expect(screen.getByText("+66.7% vs prior")).toBeInTheDocument();
    expect(screen.getByText("Ping recruiter Priya")).toBeInTheDocument();
    expect(screen.getAllByText("Junior Backend Engineer").length).toBeGreaterThan(0);

    // Retry only Funnel once backend recovers
    failFunnel = false;
    fireEvent.click(screen.getByRole("button", { name: /^Retry$/i }));
    await waitFor(() => {
      expect(screen.getByText("Jobs Discovered")).toBeInTheDocument();
    });
    expect(screen.getByText("66.7%")).toBeInTheDocument();

    // Filter eligible queue to Needs Review
    fireEvent.change(screen.getByLabelText("Queue eligibility filter"), {
      target: { value: "needs_review" },
    });
    expect(await screen.findByText("ML Ops Needs Review")).toBeInTheDocument();
  });

  it("renders positive empty states when database has zero jobs, applications, or due follow-ups", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/analytics/kpis")) {
        return new Response(
          JSON.stringify({
            ...MOCK_KPIS,
            jobs: {
              total_jobs: 0,
              active_jobs: 0,
              eligible_jobs: 0,
              ineligible_jobs: 0,
              needs_review_jobs: 0,
              unassessed_jobs: 0,
              jobs_awaiting_application: 0,
              expired_or_closed_jobs: 0,
            },
            applications: {
              ...MOCK_KPIS.applications,
              total_applications: 0,
              submitted_count: 0,
              active_applications: 0,
              interviews_reached: 0,
              offers_reached: 0,
            },
            follow_ups: {
              due_today: 0,
              overdue: 0,
              upcoming: 0,
              completed: 0,
              snoozed: 0,
              dismissed: 0,
              stale: 0,
            },
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/analytics/funnel")) {
        return new Response(
          JSON.stringify({
            ...MOCK_FUNNEL,
            stages: MOCK_FUNNEL.stages.map((s) => ({ ...s, count: 0, step_conversion_pct: null })),
            conversions: MOCK_FUNNEL.conversions.map((c) => ({
              ...c,
              numerator: 0,
              denominator: 0,
              rate_pct: null,
              status: "zero_denominator",
            })),
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/analytics/activity")) {
        return new Response(
          JSON.stringify({
            ...MOCK_ACTIVITY,
            series: [
              {
                ...MOCK_ACTIVITY.series[0],
                jobs_discovered: 0,
                applications_created: 0,
                applications_submitted: 0,
                recruiter_responses: 0,
                interviews: 0,
                offers: 0,
                followups_completed: 0,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/analytics/eligible-queue")) {
        return new Response(
          JSON.stringify({
            timezone: "Asia/Kolkata",
            today_local: "2026-12-02",
            computed_at: "2026-12-02T12:00:00Z",
            eligibility_filter: "eligible",
            fit_tier: null,
            closing_soon: false,
            total: 0,
            limit: 12,
            offset: 0,
            priority_rule: "Priority",
            items: [],
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/follow-ups/queue")) {
        return new Response(
          JSON.stringify({
            timezone: "Asia/Kolkata",
            today_local: "2026-12-02",
            counts: {
              overdue: 0,
              due_today: 0,
              upcoming: 0,
              snoozed: 0,
              completed: 0,
              dismissed: 0,
              stale: 0,
            },
            overdue: [],
            due_today: [],
            upcoming: [],
            completed_recently: [],
            applications_awaiting_action: [],
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/analytics/recent-activity")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.startsWith("/api/v1/analytics/onboarding")) {
        return new Response(JSON.stringify(MOCK_EMPTY_ONBOARDING), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    render(
      <MemoryRouter>
        <OverviewPage health={MOCK_HEALTH} loading={false} error={null} onRefresh={() => {}} />
      </MemoryRouter>,
    );

    expect(await screen.findByText("No Pipeline Data in Selected Window")).toBeInTheDocument();
    expect(screen.getByText("Getting Started with JOB OS")).toBeInTheDocument();
    expect(screen.getByText("Manual Prerequisite")).toBeInTheDocument();
    expect(screen.getByText(/Fresh Vault Detected:/i)).toBeInTheDocument();
    expect(screen.getByLabelText("About Total Jobs")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Market Insights" })).toHaveAttribute("href", "/insights");
    expect(screen.getByText("No Recorded Activity in Selected Weeks")).toBeInTheDocument();
    expect(screen.getByText("All Caught Up — Zero Due Actions")).toBeInTheDocument();
    expect(screen.getByText("No Jobs Imported Yet")).toBeInTheDocument();
  });
});
