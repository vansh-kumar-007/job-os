import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FeedSourcesPanel } from "./FeedSourcesPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("FeedSourcesPanel", () => {
  it("lists sources, shows blocked/optional states, searches with attribution, and imports selected jobs", async () => {
    let importedCalls = 0;

    const sources = [
      {
        id: 1,
        provider: "remotive",
        display_name: "Remotive Public Remote Feed",
        enabled: true,
        availability_status: "available",
        availability_reason: "Keyless public JSON feed (max 4 syncs/day).",
        base_url: "https://remotive.com/api/remote-jobs",
        docs_url: "https://remotive.com/remote-jobs/api",
        attribution_text: "Remotive",
        attribution_url: "https://remotive.com/",
        requires_key: false,
        optional_key_supported: false,
        credentials_configured: true,
        rate_limit_rule: { max_syncs_per_day: 4 },
        default_query: {},
        last_sync_attempt_at: null,
        last_successful_sync_at: null,
        last_error: null,
        last_rate_limit_reset_at: null,
        last_available_count: null,
        syncs_today_count: 0,
        syncs_today_date: null,
        rate_limit_status: "ready (0 syncs today)",
        linked_jobs_count: 0,
        active_jobs_count: 0,
        latest_run: null,
        created_at: "2026-12-02T00:00:00Z",
        updated_at: "2026-12-02T00:00:00Z",
      },
      {
        id: 4,
        provider: "the_muse",
        display_name: "The Muse API v2",
        enabled: false,
        availability_status: "blocked",
        availability_reason: "HTTP 403 Cloudflare anti-bot challenge",
        base_url: "https://www.themuse.com/api/public/jobs",
        docs_url: "https://www.themuse.com/developers/api/v2",
        attribution_text: "The Muse",
        attribution_url: "https://www.themuse.com/",
        requires_key: false,
        optional_key_supported: true,
        credentials_configured: false,
        rate_limit_rule: {},
        default_query: {},
        last_sync_attempt_at: null,
        last_successful_sync_at: null,
        last_error: null,
        last_rate_limit_reset_at: null,
        last_available_count: null,
        syncs_today_count: 0,
        syncs_today_date: null,
        rate_limit_status: "blocked_by_provider_gate",
        linked_jobs_count: 0,
        active_jobs_count: 0,
        latest_run: null,
        created_at: "2026-12-02T00:00:00Z",
        updated_at: "2026-12-02T00:00:00Z",
      },
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url === "/api/v1/feeds/sources" && method === "GET") {
        return new Response(JSON.stringify(sources), { status: 200 });
      }
      if (url === "/api/v1/feeds/presets" && method === "GET") {
        return new Response(
          JSON.stringify({
            target_roles: ["AI Engineer", "Python Developer"],
            target_locations: ["India", "Bengaluru"],
            india_cities: ["Bengaluru"],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/feeds/sources/1/preview" && method === "POST") {
        return new Response(
          JSON.stringify({
            source: sources[0],
            run_id: 1,
            endpoint_url: "https://remotive.com/api/remote-jobs",
            fetched_at: "2026-12-02T01:00:00Z",
            total_retrieved: 1,
            after_local_filter_count: 1,
            applied_upstream_filters: { search: "AI Engineer" },
            local_filters_applied: [],
            new_count: 1,
            updated_count: 0,
            unchanged_count: 0,
            potential_duplicate_count: 0,
            warnings: [],
            postings: [
              {
                external_job_id: "9001",
                title: "Applied AI Engineer",
                company_name: "GlobalMind Labs",
                source_provider: "remotive",
                source_job_url: "https://remotive.com/remote-jobs/ai-9001",
                apply_url: "https://remotive.com/remote-jobs/ai-9001",
                attribution_text: "Remotive",
                attribution_url: "https://remotive.com/",
                location: "Worldwide",
                geo_restrictions: ["Worldwide"],
                india_eligible: true,
                india_eligibility_reason: "Worldwide / Anywhere remote (Worldwide)",
                work_mode: "remote",
                employment_type: "full_time",
                seniority: "unspecified",
                categories: ["Software Development"],
                salary_disclosed: false,
                salary_min: null,
                salary_max: null,
                salary_currency: null,
                salary_period: "unspecified",
                salary_is_estimated: false,
                salary_raw_text: null,
                extracted_skills: ["Python"],
                source_publication_date: "2026-11-28",
                source_expiry_date: null,
                status: "new",
                existing_job_id: null,
                changed_fields: [],
                preserved_user_fields: [],
                duplicate_candidates: [],
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/feeds/sources/1/sync" && method === "POST") {
        return new Response(
          JSON.stringify({
            source: sources[0],
            run: {
              id: 2,
              source_id: 1,
              provider: "remotive",
              mode: "sync",
              status: "completed",
              query_params: {},
              started_at: "2026-12-02T01:05:00Z",
              finished_at: "2026-12-02T01:05:01Z",
              total_retrieved: 1,
              after_local_filter_count: 1,
              new_count: 1,
              updated_count: 0,
              unchanged_count: 0,
              duplicate_count: 0,
              expired_count: 0,
              failed_count: 0,
              error_summary: null,
              details: {},
            },
            applied_upstream_filters: {},
            local_filters_applied: [],
            warnings: [],
            items: [
              {
                external_job_id: "9001",
                title: "Applied AI Engineer",
                outcome: "imported",
                job_id: 42,
                reason: null,
              },
            ],
          }),
          { status: 200 },
        );
      }

      throw new Error(`Unexpected fetch: ${method} ${url}`);
    });

    render(
      <FeedSourcesPanel
        onJobsImported={() => {
          importedCalls += 1;
        }}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Remotive Public Remote Feed")).toBeInTheDocument();
    });
    expect(screen.getByText(/Cloudflare anti-bot challenge/i)).toBeInTheDocument();

    const searchBtn = screen.getAllByRole("button", { name: /Search & Sync/i })[0];
    fireEvent.click(searchBtn);

    await waitFor(() => {
      expect(screen.getByText(/Applied AI Engineer/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Source: Remotive/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Import Selected \(1\)/i }));
    await waitFor(() => {
      expect(screen.getByText(/1 imported/i)).toBeInTheDocument();
    });
    expect(importedCalls).toBe(1);
  });
});
