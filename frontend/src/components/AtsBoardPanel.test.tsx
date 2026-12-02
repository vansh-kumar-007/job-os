import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AtsBoardPanel } from "./AtsBoardPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("AtsBoardPanel", () => {
  it("tests connection, registers board, previews postings, and imports selected roles", async () => {
    let sources: Array<Record<string, unknown>> = [];
    let importedCalls = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.startsWith("/api/v1/ats/sources") && method === "GET" && !url.includes("/runs")) {
        return new Response(JSON.stringify(sources), { status: 200 });
      }

      if (url === "/api/v1/ats/extract-identifier" && method === "POST") {
        return new Response(
          JSON.stringify({
            provider: "greenhouse",
            board_identifier: "acme-robotics",
            ats_region: "global",
            board_url: "https://boards.greenhouse.io/acme-robotics",
            inferred_company_name: "Acme Robotics",
            company_match: null,
            existing_source: null,
          }),
          { status: 200 },
        );
      }

      if (url === "/api/v1/ats/test-connection" && method === "POST") {
        return new Response(
          JSON.stringify({
            ok: true,
            provider: "greenhouse",
            board_identifier: "acme-robotics",
            ats_region: "global",
            endpoint_url: "https://boards-api.greenhouse.io/v1/boards/acme-robotics/jobs?content=true",
            status_kind: "valid",
            message: "Connected to Greenhouse board 'acme-robotics' (2 public jobs retrieved).",
            total_postings: 2,
            excluded_unlisted_count: 0,
            sample_titles: ["Backend Engineer", "ML Intern"],
            latency_ms: 42,
          }),
          { status: 200 },
        );
      }

      if (url === "/api/v1/ats/sources" && method === "POST") {
        const created = {
          id: 1,
          company_id: 10,
          company_name: "Acme Robotics",
          company_slug: "Acme_Robotics",
          workspace_rel_path: "Companies/Acme_Robotics",
          provider: "greenhouse",
          board_identifier: "acme-robotics",
          ats_region: "global",
          board_url: "https://boards.greenhouse.io/acme-robotics",
          enabled: true,
          validation_status: "valid",
          last_error: null,
          last_validated_at: "2026-12-02T10:00:00Z",
          last_sync_attempt_at: null,
          last_successful_sync_at: null,
          last_posting_count: 2,
          notes: null,
          linked_active_postings_count: 0,
          delisted_postings_count: 0,
          latest_run: null,
          created_at: "2026-12-02T10:00:00Z",
          updated_at: "2026-12-02T10:00:00Z",
        };
        sources = [created];
        return new Response(JSON.stringify(created), { status: 201 });
      }

      if (url === "/api/v1/ats/sources/1/preview" && method === "POST") {
        return new Response(
          JSON.stringify({
            source: sources[0],
            run_id: 5,
            endpoint_url: "https://boards-api.greenhouse.io/v1/boards/acme-robotics/jobs?content=true",
            fetched_at: "2026-12-02T10:01:00Z",
            total_retrieved: 2,
            excluded_unlisted_count: 0,
            new_count: 1,
            updated_count: 0,
            unchanged_count: 1,
            potential_duplicate_count: 0,
            would_delist_count: 0,
            warnings: [],
            postings: [
              {
                external_posting_id: "101",
                internal_job_id: null,
                title: "Backend Engineer",
                company_name: "Acme Robotics",
                canonical_url: "https://boards.greenhouse.io/acme-robotics/jobs/101",
                apply_url: null,
                location: "Bengaluru, India",
                secondary_locations: [],
                departments: ["Platform"],
                offices: ["Bengaluru"],
                work_mode: "hybrid",
                employment_type: "full_time",
                salary_disclosed: false,
                salary_min: null,
                salary_max: null,
                salary_currency: null,
                salary_period: "unspecified",
                extracted_skills: ["Python", "FastAPI"],
                posted_at: "2026-12-01",
                provider_updated_at: null,
                status: "new",
                existing_job_id: null,
                changed_fields: [],
                preserved_user_fields: [],
                duplicate_candidates: [],
              },
              {
                external_posting_id: "102",
                internal_job_id: null,
                title: "ML Intern",
                company_name: "Acme Robotics",
                canonical_url: "https://boards.greenhouse.io/acme-robotics/jobs/102",
                apply_url: null,
                location: "Remote",
                secondary_locations: [],
                departments: ["AI"],
                offices: [],
                work_mode: "remote",
                employment_type: "internship",
                salary_disclosed: false,
                salary_min: null,
                salary_max: null,
                salary_currency: null,
                salary_period: "unspecified",
                extracted_skills: ["Python"],
                posted_at: "2026-12-01",
                provider_updated_at: null,
                status: "unchanged",
                existing_job_id: 7,
                changed_fields: [],
                preserved_user_fields: [],
                duplicate_candidates: [],
              },
            ],
          }),
          { status: 200 },
        );
      }

      if (url === "/api/v1/ats/sources/1/sync" && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as { selected_external_ids?: string[] };
        expect(body.selected_external_ids).toEqual(["101"]);
        return new Response(
          JSON.stringify({
            source: { ...sources[0], linked_active_postings_count: 1 },
            run: {
              id: 6,
              source_id: 1,
              provider: "greenhouse",
              mode: "import",
              status: "completed",
              started_at: "2026-12-02T10:02:00Z",
              finished_at: "2026-12-02T10:02:01Z",
              total_retrieved: 2,
              new_count: 1,
              updated_count: 0,
              unchanged_count: 0,
              duplicate_count: 0,
              failed_count: 0,
              delisted_count: 0,
              error_summary: null,
              details: {},
            },
            excluded_unlisted_count: 0,
            warnings: [],
            items: [
              {
                external_posting_id: "101",
                title: "Backend Engineer",
                outcome: "imported",
                job_id: 99,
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
      <AtsBoardPanel
        companyId={10}
        companyName="Acme Robotics"
        onJobsImported={() => {
          importedCalls += 1;
        }}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/No public ATS boards connected yet/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Connect ATS Board/i }));
    const boardInput = screen.getByLabelText(/Public ATS Board URL or Token/i);
    fireEvent.change(boardInput, {
      target: { value: "https://boards.greenhouse.io/acme-robotics" },
    });
    fireEvent.blur(boardInput);

    await waitFor(() => {
      expect(screen.getByText(/acme-robotics/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Test Connection/i }));
    await waitFor(() => {
      expect(screen.getByText(/2 public jobs retrieved/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Save Board Connection/i }));
    await waitFor(() => {
      expect(screen.getByText(/Greenhouse \(acme-robotics\)/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Preview Jobs/i }));
    await waitFor(() => {
      expect(screen.getByText(/Live Board Preview/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Backend Engineer/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Already imported/i).length).toBeGreaterThanOrEqual(2);

    fireEvent.click(screen.getByRole("button", { name: /Import Selected \(1\)/i }));
    await waitFor(() => {
      expect(screen.getByText(/Sync completed: 1 imported/i)).toBeInTheDocument();
    });
    expect(importedCalls).toBe(1);
  });
});
