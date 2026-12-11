import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NAV_ITEMS } from "../navigation";
import { MarketInsightsPage } from "./MarketInsightsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("MarketInsightsPage (/insights)", () => {
  it("marks Market Insights nav item active and renders empty state with /jobs CTA", async () => {
    const navItem = NAV_ITEMS.find((it) => it.path === "/insights");
    expect(navItem?.status).toBe("active");

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          scope_disclaimer: "Tracked jobs only",
          has_data: false,
          total_jobs_tracked: 0,
          filtered_jobs_count: 0,
          analyzed_jobs_count: 0,
          excluded_unextracted_jobs_count: 0,
          stale_extraction_jobs_count: 0,
          excluded_jobs: [],
          applied_filters: {
            job_scope: "all",
            role_category: null,
            source: null,
            classification_filter: "all",
            date_from: null,
            date_to: null,
            timezone: "Asia/Kolkata",
          },
          available_roles: [],
          available_sources: [],
          top_skills: [],
          role_demands: [],
          recurring_gaps: [],
          requirement_patterns: [],
        }),
        { status: 200 },
      ),
    );

    render(
      <MemoryRouter>
        <MarketInsightsPage />
      </MemoryRouter>,
    );

    expect(
      await screen.findByText("Market Insights needs tracked jobs with extracted requirements."),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Import or Add Jobs/i })).toHaveAttribute(
      "href",
      "/jobs",
    );
  });

  it("renders requested skills, mandatory vs preferred breakdown, Unclassified role, gaps, patterns & excluded jobs", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      const mandOnly = url.includes("classification_filter=mandatory");
      return new Response(
        JSON.stringify({
          scope_disclaimer: "Tracked jobs only (NOT global labor report)",
          has_data: true,
          total_jobs_tracked: 3,
          filtered_jobs_count: 3,
          analyzed_jobs_count: 2,
          excluded_unextracted_jobs_count: 1,
          stale_extraction_jobs_count: 0,
          excluded_jobs: [
            {
              job_id: 99,
              title: "Unextracted Role",
              company_name: "GammaSys",
              reason: "No extracted requirements yet.",
              jd_stale: false,
            },
          ],
          applied_filters: {
            job_scope: "all",
            role_category: null,
            source: null,
            classification_filter: mandOnly ? "mandatory" : "all",
            date_from: null,
            date_to: null,
            timezone: "Asia/Kolkata",
          },
          available_roles: ["Python Development", "Unclassified"],
          available_sources: ["manual_paste"],
          top_skills: [
            {
              canonical_key: "python",
              display_name: "Python",
              category: "language",
              jobs_mentioning: 2,
              demand_pct: 100.0,
              mandatory_job_count: 2,
              preferred_job_count: 0,
              optional_job_count: 0,
              needs_review_job_count: 0,
              aliases_found: ["Python", "python3"],
              alias_review_needed: false,
              candidate_proficiency: "L2",
              evidence_status: "none",
              gap_classification: "insufficient_proficiency",
              linked_track_id: 7,
              linked_track_title: "Python Track",
              contributing_jobs: [
                {
                  job_id: 1,
                  title: "Python Backend Dev",
                  company_name: "AlphaLabs",
                  classification: "mandatory",
                  raw_wording: "Python",
                  role_category: "Python Development",
                  discovery_source: "manual_paste",
                },
              ],
            },
            ...(mandOnly
              ? []
              : [
                  {
                    canonical_key: "react",
                    display_name: "React",
                    category: "framework",
                    jobs_mentioning: 1,
                    demand_pct: 50.0,
                    mandatory_job_count: 0,
                    preferred_job_count: 1,
                    optional_job_count: 0,
                    needs_review_job_count: 0,
                    aliases_found: ["React"],
                    alias_review_needed: false,
                    candidate_proficiency: null,
                    evidence_status: "none",
                    gap_classification: "missing_skill",
                    linked_track_id: null,
                    linked_track_title: null,
                    contributing_jobs: [],
                  },
                ]),
          ],
          role_demands: [
            {
              role_category: "Python Development",
              total_jobs_in_role: 1,
              analyzed_jobs_count: 1,
              unextracted_jobs_count: 0,
              requirement_coverage_pct: 100.0,
              top_skills: [
                {
                  canonical_key: "python",
                  display_name: "Python",
                  jobs_mentioning: 1,
                  demand_pct: 100.0,
                  mandatory_job_count: 1,
                  preferred_job_count: 0,
                },
              ],
            },
            {
              role_category: "Unclassified",
              total_jobs_in_role: 2,
              analyzed_jobs_count: 1,
              unextracted_jobs_count: 1,
              requirement_coverage_pct: 50.0,
              top_skills: [],
            },
          ],
          recurring_gaps: [
            {
              canonical_key: "python",
              display_name: "Python",
              category: "language",
              jobs_mentioning: 2,
              demand_pct: 100.0,
              mandatory_job_count: 2,
              preferred_job_count: 0,
              optional_job_count: 0,
              needs_review_job_count: 0,
              aliases_found: ["Python"],
              alias_review_needed: false,
              candidate_proficiency: "L2",
              evidence_status: "none",
              gap_classification: "insufficient_proficiency",
              linked_track_id: 7,
              linked_track_title: "Python Track",
              contributing_jobs: [],
            },
          ],
          requirement_patterns: [
            {
              pattern_group: "cgpa",
              subcategory: "min_cgpa",
              label: "Minimum CGPA / Percentage",
              jobs_mentioning: 1,
              values: [{ value_label: "7.5 / 10", jobs_count: 1, classification_breakdown: { mandatory: 1 } }],
            },
          ],
        }),
        { status: 200 },
      );
    });

    render(
      <MemoryRouter>
        <MarketInsightsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/A. Most Requested Skills Across Analyzed Jobs/i)).toBeInTheDocument();
    expect(screen.getAllByText("Python").length).toBeGreaterThan(0);
    expect(screen.getByText(/Python, python3/)).toBeInTheDocument();
    expect(screen.getAllByText("Unclassified").length).toBeGreaterThan(0);
    expect(screen.getByText("Minimum CGPA / Percentage")).toBeInTheDocument();
    expect(screen.getByText(/Unextracted Role/)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Python Track/i })[0]).toHaveAttribute(
      "href",
      "/learning?tab=tracks&track=7",
    );

    fireEvent.change(screen.getByLabelText("Requirement classification filter"), {
      target: { value: "mandatory" },
    });
    expect(await screen.findByText(/A. Most Requested Skills Across Analyzed Jobs/i)).toBeInTheDocument();
    expect(screen.queryByText("React")).not.toBeInTheDocument();
  });
});
