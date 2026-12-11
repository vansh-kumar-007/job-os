import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReadinessIndicatorsPanel } from "./ReadinessIndicatorsPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

const SAMPLE_OVERVIEW = {
  calculated_at: "2026-12-11T08:00:00Z",
  non_combining_notice:
    "Readiness, Competitiveness, and Pipeline Health are THREE SEPARATE indicators and NEVER merged into one score.",
  readiness: {
    indicator_kind: "readiness",
    title: "Candidate Preparation Readiness",
    status_label: "In Progress / Needs Attention",
    score_pct: 64.5,
    completeness_coverage_pct: 83.3,
    evaluated_components_count: 5,
    not_assessed_components_count: 1,
    stale_components_count: 1,
    components: [
      {
        component_key: "resume_pdf_qa",
        label: "Resume PDF QA Integrity",
        status: "stale",
        weight: 0.15,
        earned_points: 5.0,
        max_points: 15.0,
        summary: "Stale PDF QA detected.",
        contributing_records: [],
        missing_items: ["Re-run PDF QA"],
        freshness_at: "2026-12-01T00:00:00Z",
        limitation_note: "Checksum mismatch invalidates prior pass.",
      },
    ],
    transparency: {
      formula_version: "readiness_v1.0",
      formula_expression: "(sum_evaluated_earned / sum_evaluated_max) * 100",
      weights: { resume_pdf_qa: 0.15 },
      numerator: 5.0,
      denominator: 15.0,
      required_data: ["pdf_qa_runs"],
      contributing_records: { evaluated_components: 5 },
      missing_data_treatment: "Not assessed stays excluded cleanly.",
      exclusions: ["Unverified skills excluded."],
      limitations: ["Not a hiring probability."],
      data_freshness: "2026-12-01T00:00:00Z",
      calculated_at: "2026-12-11T08:00:00Z",
    },
    disclaimer: "NOT a probability of interviews or offers.",
  },
  competitiveness: {
    indicator_kind: "competitiveness",
    title: "Role & Requirement Evidence Alignment",
    status_label: "Strong Role Evidence Alignment",
    score_pct: 78.0,
    is_ats_score: false,
    target_jobs_selected: 2,
    jobs_with_extracted_requirements: 2,
    jobs_unextracted_or_stale: 0,
    mandatory_coverage_pct: 85.0,
    preferred_coverage_pct: 60.0,
    proficiency_alignment_pct: 80.0,
    resume_keyword_coverage_pct: null,
    breakdown: {
      demonstrated_verified: 3,
      user_confirmed: 1,
      transferable_only: 1,
      insufficient_evidence: 1,
      missing_skill: 0,
      unmapped_requirement: 0,
      unextracted_or_stale_jobs: 0,
    },
    role_comparisons: [
      {
        role_category: "Python Development",
        target_jobs_count: 1,
        extracted_jobs_count: 1,
        mandatory_coverage_pct: 100.0,
        preferred_coverage_pct: 50.0,
        competitiveness_pct: 88.0,
        status_label: "Strong Evidence Alignment",
        breakdown: {
          demonstrated_verified: 2,
          user_confirmed: 0,
          transferable_only: 1,
          insufficient_evidence: 0,
          missing_skill: 0,
          unmapped_requirement: 0,
          unextracted_or_stale_jobs: 0,
        },
        gap_skills: [],
      },
    ],
    transparency: {
      formula_version: "competitiveness_v1.0",
      formula_expression: "Normalized weighted coverage",
      weights: { mandatory_coverage: 0.5 },
      numerator: 78.0,
      denominator: 100.0,
      required_data: ["job_requirements"],
      contributing_records: { target_jobs_selected: 2 },
      missing_data_treatment: "Unmapped kept unknown.",
      exclusions: ["NOT an ATS score."],
      limitations: ["Not an interview prediction."],
      data_freshness: "2026-12-01T00:00:00Z",
      calculated_at: "2026-12-11T08:00:00Z",
    },
    disclaimer: "NOT an ATS score or hiring probability.",
  },
  pipeline_health: {
    indicator_kind: "pipeline_health",
    title: "Application Pipeline Health",
    status_label: "Paused / Idle (No Penalty)",
    is_neutral_idle_or_paused: true,
    neutral_reason: "Zero tracked applications in pipeline.",
    score_pct: null,
    config: {
      stale_stage_days: 14,
      overdue_followup_warning_threshold: 1,
      target_active_min: 3,
      target_active_max: 25,
      intentionally_paused: false,
    },
    active_opportunities_count: 1,
    total_applications_count: 0,
    active_applications_count: 0,
    awaiting_response_count: 0,
    pending_followups_count: 0,
    overdue_followups_count: 0,
    stale_stage_count: 0,
    uncertain_submissions_count: 0,
    contact_interactions_30d: 0,
    missing_tracking_metadata_count: 0,
    recent_movement_14d: 0,
    response_distinction: {
      no_response_recorded: 0,
      no_response_received: 0,
      response_unknown: 0,
      explanation: "Missing logs do not imply employer rejection.",
    },
    attention_items: [],
    transparency: {
      formula_version: "pipeline_health_v1.0",
      formula_expression: "Neutral when idle",
      weights: { followup_hygiene: 0.25 },
      numerator: null,
      denominator: null,
      required_data: ["applications"],
      contributing_records: { total_applications: 0 },
      missing_data_treatment: "Idle stays neutral.",
      exclusions: [],
      limitations: [],
      data_freshness: null,
      calculated_at: "2026-12-11T08:00:00Z",
    },
    disclaimer: "Measures pipeline hygiene only.",
  },
  recommendations: [
    {
      recommendation_key: "readiness_rerun_stale_qa",
      indicator_kind: "readiness",
      priority: "high",
      title: "Re-run Stale PDF QA Verification",
      rationale: "PDF checksum mismatch detected.",
      target_route: "/resumes",
      target_entity_type: "pdf_qa",
      target_entity_id: null,
      status: "open",
      user_note: null,
      updated_at: null,
    },
  ],
  recent_snapshots: [],
};

describe("ReadinessIndicatorsPanel", () => {
  it("renders 3 separate transparent indicators and dismisses recommendations cleanly", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/recommendations/") && init?.method === "PATCH") {
        return Promise.resolve(
          new Response(
            JSON.stringify({ ...SAMPLE_OVERVIEW.recommendations[0], status: "dismissed" }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify(SAMPLE_OVERVIEW), { status: 200 }));
    });

    render(
      <MemoryRouter>
        <ReadinessIndicatorsPanel />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Three Separate Transparent Indicators/i)).toBeInTheDocument();
    });
    expect(screen.getByText("64.5%")).toBeInTheDocument();
    expect(screen.getByText("78%")).toBeInTheDocument();
    expect(screen.getByText("NOT an ATS Score")).toBeInTheDocument();
    expect(screen.getByText("Re-run Stale PDF QA Verification")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/readiness/recommendations/readiness_rerun_stale_qa"),
        expect.objectContaining({ method: "PATCH" }),
      );
    });
  });
});
