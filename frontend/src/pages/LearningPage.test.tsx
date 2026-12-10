import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LearningPage } from "./LearningPage";

const mockGapRun = {
  id: 1,
  agent_run_id: 15,
  job_scope: "active" as const,
  selected_job_ids: [],
  excluded_statuses: ["rejected", "withdrawn", "job_closed"],
  formula_version: "gap_priority_v1.0",
  total_jobs_considered: 3,
  eligible_jobs_count: 2,
  incomplete_jobs_count: 1,
  incomplete_jobs: [
    {
      job_id: 9,
      title: "Unparsed Role",
      company_name: "Sparse Corp",
      reason: "No extracted technical requirements available yet; run Requirement Extraction first.",
      jd_stale: false,
    },
  ],
  source_fingerprint: "fp_ok",
  is_stale: true,
  stale_reasons: ["Underlying JD requirements changed after snapshot."],
  summary: {
    total_skills: 2,
    critical_or_high: 1,
    missing_skills: 1,
    insufficient_proficiency: 0,
    insufficient_evidence: 0,
    already_demonstrated: 1,
    needs_review: 0,
  },
  items: [
    {
      id: 101,
      gap_run_id: 1,
      canonical_key: "postgresql",
      display_name: "PostgreSQL",
      category: "database",
      matched_skill_id: null,
      candidate_proficiency: null,
      evidence_status: "transferable_only" as const,
      gap_classification: "missing_skill" as const,
      matching_jobs_count: 2,
      job_share_pct: 100.0,
      mandatory_jobs_count: 2,
      preferred_jobs_count: 0,
      optional_jobs_count: 0,
      needs_review_jobs_count: 0,
      expected_level: "L3",
      priority_score: 95.0,
      priority_tier: "critical" as const,
      priority_explanation: "Appears in 2/2 eligible jobs (100.0%): 2 mandatory.",
      factor_breakdown: {
        formula_version: "gap_priority_v1.0",
        is_ats_score: false,
        disclaimer: "NOT an employer ATS score.",
        frequency_pts: 40.0,
        criticality_pts: 30.0,
        severity_pts: 25.0,
        boost_pts: 0.0,
        total_score: 95.0,
      },
      aliases_found: ["Postgres", "PostgreSQL"],
      contributing_jobs: [
        {
          job_id: 1,
          title: "Backend Intern",
          company_name: "Aurora Labs",
          company_id: 2,
          application_status: "shortlisted",
          classification: "mandatory",
          requirement_id: 11,
          jd_extraction_run_id: 3,
          raw_wording: "Postgres",
          aliases_in_job: ["Postgres"],
          source_section: "requirements",
          extraction_confidence: "high",
          evidence_classification: "transferable_evidence",
          matched_via: "canonical_rule",
        },
      ],
      evidence_refs: [
        {
          ref_type: "transferable_sibling_only",
          title: "Transferable sibling only: SQLite (L3)",
          verification_status: "transferable",
        },
      ],
    },
    {
      id: 102,
      gap_run_id: 1,
      canonical_key: "python",
      display_name: "Python",
      category: "language",
      matched_skill_id: 1,
      candidate_proficiency: "L4",
      evidence_status: "verified" as const,
      gap_classification: "already_demonstrated" as const,
      matching_jobs_count: 2,
      job_share_pct: 100.0,
      mandatory_jobs_count: 2,
      preferred_jobs_count: 0,
      optional_jobs_count: 0,
      needs_review_jobs_count: 0,
      expected_level: "L3",
      priority_score: 0.0,
      priority_tier: "none" as const,
      priority_explanation: "Verified L4 meets target >= L3.",
      factor_breakdown: {
        formula_version: "gap_priority_v1.0",
        is_ats_score: false,
        disclaimer: "NOT an employer ATS score.",
        frequency_pts: 0.0,
        criticality_pts: 0.0,
        severity_pts: 0.0,
        boost_pts: 0.0,
        total_score: 0.0,
      },
      aliases_found: ["Python"],
      contributing_jobs: [],
      evidence_refs: [],
    },
  ],
  aliases_needing_review: [
    {
      id: 5,
      raw_phrase: "PyTorch/TensorFlow",
      normalized_raw_phrase: "pytorch/tensorflow",
      canonical_key: "ambiguous_pytorch_tensorflow",
      canonical_display: "PyTorch/TensorFlow",
      linked_skill_id: null,
      category: "ml_ai",
      review_status: "needs_review" as const,
      mapping_confidence: "low",
      source: "ambiguous_flagged",
      notes: "Flagged ambiguous slash phrase.",
      created_at: "2026-12-10T00:00:00Z",
      updated_at: "2026-12-10T00:00:00Z",
    },
  ],
  created_at: "2026-12-10T00:00:00Z",
};

describe("LearningPage Skill Gap Aggregator (P8.01)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("displays stale banner, incomplete job warning, priority factor breakdown, filters, and resolves ambiguous alias", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (url.endsWith("/skills/gaps/latest") && method === "GET") {
        return new Response(JSON.stringify(mockGapRun), { status: 200 });
      }
      if (url.includes("/api/v1/jobs") && method === "GET") {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.endsWith("/skills/gaps/aliases/review") && method === "POST") {
        return new Response(
          JSON.stringify({ ...mockGapRun.aliases_needing_review[0], review_status: "confirmed" }),
          { status: 200 },
        );
      }
      if (url.endsWith("/skills/gaps/aggregate") && method === "POST") {
        return new Response(
          JSON.stringify({ ...mockGapRun, is_stale: false, stale_reasons: [], aliases_needing_review: [] }),
          { status: 201 },
        );
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <LearningPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Cross-Job Recurring Skill Gap Aggregator/i)).toBeInTheDocument();
    expect(screen.getByText(/Snapshot Stale:/i)).toBeInTheDocument();
    expect(screen.getByText(/Unparsed Role \(Sparse Corp\)/i)).toBeInTheDocument();
    expect(screen.getAllByText(/PostgreSQL/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/JD Wording Seen: Postgres · PostgreSQL/i)).toBeInTheDocument();
    expect(screen.getByText(/95\.0 \/ 100/i)).toBeInTheDocument();

    // Filter to Missing Skills -> Python disappears, PostgreSQL remains
    fireEvent.change(screen.getByLabelText("Gap Classification Filter"), {
      target: { value: "missing_skill" },
    });
    expect(screen.queryByText(/^Python$/)).not.toBeInTheDocument();
    expect(screen.getByText("PostgreSQL")).toBeInTheDocument();

    // Confirm ambiguous alias -> triggers alias review + recalculation
    fireEvent.click(screen.getByRole("button", { name: /^Confirm$/i }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((c) => String(c[0]).includes("/skills/gaps/aliases/review")),
      ).toBe(true);
    });
  });
});
