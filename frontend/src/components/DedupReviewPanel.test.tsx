import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DedupReviewPanel } from "./DedupReviewPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

const SAMPLE_CANDIDATE = {
  id: 11,
  job_a_id: 4,
  job_b_id: 9,
  recommended_survivor_job_id: 4,
  confidence_tier: "high_confidence_duplicate",
  confidence_score: 88,
  matched_signals: ["Same company (ForestCraft)", "Exact normalized role title"],
  mismatch_blockers: [],
  differences: {},
  signal_breakdown: {
    company_score: 20,
    url_score: 0,
    requisition_score: 0,
    title_score: 28,
    description_score: 32,
    location_work_mode_score: 8,
    skills_score: 0,
    salary_score: 0,
    window_score: 0,
    mismatch_penalty: 0,
    raw_total: 88,
    final_score: 88,
  },
  status: "pending_review",
  decision_note: null,
  detected_at: "2026-12-02T00:00:00Z",
  updated_at: "2026-12-02T00:00:00Z",
  resolved_at: null,
  job_a: {
    id: 4,
    title: "Backend Software Engineer",
    company_name: "ForestCraft",
    canonical_url: "https://boards.greenhouse.io/forestcraft/jobs/101",
    primary_apply_url: "https://boards.greenhouse.io/forestcraft/jobs/101",
    location: "Bengaluru, India",
    work_mode: "hybrid",
    employment_type: "full_time",
    salary_disclosed: true,
    salary_min: 1800000,
    salary_max: 2400000,
    salary_currency: "INR",
    salary_period: "annual",
    posted_at: "2026-12-01",
    deadline_at: null,
    is_active: true,
    extracted_skills: ["Python", "FastAPI"],
    requisition_ids: ["REQ-101"],
    source_providers: ["greenhouse"],
    source_links_count: 1,
    applications_count: 1,
    user_edited_fields: [],
    jd_excerpt: "Build distributed Python APIs cleanly.",
    created_at: "2026-12-01T00:00:00Z",
  },
  job_b: {
    id: 9,
    title: "Backend Software Engineer",
    company_name: "ForestCraft",
    canonical_url: "https://himalayas.app/jobs/999",
    primary_apply_url: "https://himalayas.app/jobs/999",
    location: "Bangalore",
    work_mode: "hybrid",
    employment_type: "full_time",
    salary_disclosed: false,
    salary_min: null,
    salary_max: null,
    salary_currency: null,
    salary_period: null,
    posted_at: "2026-12-02",
    deadline_at: null,
    is_active: true,
    extracted_skills: ["Python"],
    requisition_ids: ["REQ-101"],
    source_providers: ["himalayas"],
    source_links_count: 1,
    applications_count: 0,
    user_edited_fields: [],
    jd_excerpt: "Build distributed Python APIs cleanly.",
    created_at: "2026-12-02T00:00:00Z",
  },
};

describe("DedupReviewPanel", () => {
  it("runs scan, displays side-by-side cards, confirms merge, and loads decision log", async () => {
    let queue = [SAMPLE_CANDIDATE];
    let logs: Array<Record<string, unknown>> = [];
    const onResolved = vi.fn();

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.startsWith("/api/v1/dedup/candidates") && method === "GET") {
        return new Response(JSON.stringify(queue), { status: 200 });
      }
      if (url.startsWith("/api/v1/dedup/decisions") && method === "GET") {
        return new Response(JSON.stringify(logs), { status: 200 });
      }
      if (url === "/api/v1/dedup/scan" && method === "POST") {
        return new Response(
          JSON.stringify({
            scanned_jobs: 2,
            pairs_evaluated: 1,
            new_candidates: 1,
            updated_candidates: 0,
            unchanged_candidates: 0,
            pending_count: queue.length,
            candidates: queue,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/dedup/candidates/11/resolve" && method === "POST") {
        queue = [];
        logs = [
          {
            id: 1,
            candidate_id: 11,
            survivor_job_id: 4,
            merged_job_id: 9,
            action: "merged",
            confidence_tier: "high_confidence_duplicate",
            confidence_score: 88,
            matched_signals: ["Same company (ForestCraft)"],
            mismatch_blockers: [],
            moved_records: { job_source_links: 1, job_sources: 1 },
            merged_job_snapshot: {},
            note: "Confirmed duplicate",
            created_at: "2026-12-02T01:00:00Z",
          },
        ];
        return new Response(
          JSON.stringify({
            action: "merged",
            candidate_id: 11,
            survivor_job_id: 4,
            merged_job_id: 9,
            swapped_survivor: false,
            moved_records: { job_source_links: 1, job_sources: 1 },
            decision_log_id: 1,
            message: "Merged Job #9 into Job #4 with all sources preserved.",
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });

    render(<DedupReviewPanel onResolved={onResolved} />);

    await waitFor(() => {
      expect(screen.getByText(/Pair #11: Job #4 vs Job #9/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Has 1 active application record/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Scan Saved Jobs for Duplicates/i }));
    await waitFor(() => {
      expect(screen.getByText(/Scanned 2 saved jobs/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Confirm Merge into #4/i }));
    await waitFor(() => {
      expect(
        screen.getByText(/Merged Job #9 into Job #4 with all sources preserved/i),
      ).toBeInTheDocument();
    });
    expect(onResolved).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /Decision Log/i }));
    await waitFor(() => {
      expect(screen.getByText(/job_source_links: 1/i)).toBeInTheDocument();
    });
  });
});
