import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { JobDiscoveryPage } from "./JobDiscoveryPage";

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
  window.history.pushState({}, "", "/");
});

describe("P3.03 Global Search, Keyboard Navigation & URL Filter/Sort Sync", () => {
  it("runs debounced global search in Ctrl+K modal, supports keyboard Enter navigation, empty search & clear", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/health")) {
        return new Response(
          JSON.stringify({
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
              migrations_applied: 12,
              error: null,
            },
            disk_headroom: [],
            timestamp: "2026-12-02T00:00:00Z",
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/search")) {
        if (url.includes("q=nomatch")) {
          return new Response(
            JSON.stringify({
              query: "nomatch",
              tokens: ["nomatch"],
              total_count: 0,
              groups: [],
              indexed_entities: ["jobs", "companies", "applications", "skills", "follow_ups"],
            }),
            { status: 200 },
          );
        }
        return new Response(
          JSON.stringify({
            query: "Nebula",
            tokens: ["nebula"],
            total_count: 2,
            indexed_entities: ["jobs", "companies", "applications", "skills", "follow_ups"],
            groups: [
              {
                entity_type: "jobs",
                label: "Jobs",
                total_matches: 1,
                results: [
                  {
                    entity_type: "jobs",
                    id: 77,
                    title: "Nebula Systems Engineer",
                    subtitle: "Nebula Robotics · Bengaluru · hybrid",
                    snippet: "Requires Python and distributed systems",
                    matched_field: "job",
                    badge_label: "Active",
                    route_path: "/jobs/77",
                    metadata: {},
                  },
                ],
              },
              {
                entity_type: "companies",
                label: "Companies",
                total_matches: 1,
                results: [
                  {
                    entity_type: "companies",
                    id: 9,
                    title: "Nebula Robotics",
                    subtitle: "Autonomous Systems · Bengaluru",
                    snippet: null,
                    matched_field: "company",
                    badge_label: "initialized",
                    route_path: "/companies?q=Nebula%20Robotics&highlight=9",
                    metadata: {},
                  },
                ],
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/jobs/77/requirements")) {
        return new Response(
          JSON.stringify({
            job_id: 77,
            requirements: [],
            summary: {
              total: 0,
              mandatory: 0,
              preferred: 0,
              optional: 0,
              needs_review: 0,
              confirmed: 0,
              by_group: { technical: 0, educational: 0, experience: 0, other: 0 },
            },
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/jobs/77/eligibility")) {
        return new Response(JSON.stringify({ job_id: 77, latest: null, history: [] }), { status: 200 });
      }
      if (url.startsWith("/api/v1/jobs/77/fit")) {
        return new Response(JSON.stringify({ job_id: 77, latest: null, history: [] }), { status: 200 });
      }
      if (url.startsWith("/api/v1/applications?job_id=77")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/v1/jobs/77") {
        return new Response(
          JSON.stringify({
            id: 77,
            company_id: 9,
            dedup_fingerprint: "fp77",
            title: "Nebula Systems Engineer",
            company_name: "Nebula Robotics",
            canonical_url: null,
            location: "Bengaluru",
            work_mode: "hybrid",
            employment_type: "full_time",
            yoe_min: null,
            yoe_max: null,
            salary_disclosed: false,
            salary_min: null,
            salary_max: null,
            salary_currency: null,
            salary_period: "unspecified",
            min_cgpa: null,
            eligible_grad_years: [],
            allowed_degrees: [],
            extracted_skills: ["Python"],
            import_method: "manual_paste",
            posted_at: null,
            deadline_at: null,
            workspace_jd_path: null,
            is_active: true,
            jd_raw_text: "Nebula systems job text",
            jd_parsed: {},
            sources: [],
            created_at: "2026-12-02T00:00:00Z",
            updated_at: "2026-12-02T00:00:00Z",
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("API: Connected")).toBeInTheDocument();
    });

    // Open Ctrl+K modal
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const searchInput = screen.getByPlaceholderText(/Jump to module/i);

    // Search returning empty state + Clear button
    fireEvent.change(searchInput, { target: { value: "nomatch" } });
    expect(await screen.findByText(/No matching records or modules found/i)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /^Clear Search$/i })[0]);
    expect((searchInput as HTMLInputElement).value).toBe("");

    // Search "Nebula" -> highlighted grouped DB results + Enter keyboard navigation
    fireEvent.change(searchInput, { target: { value: "Nebula" } });
    expect(await screen.findByText(/Database Search Matches \(2\)/i)).toBeInTheDocument();
    fireEvent.keyDown(searchInput, { key: "Enter" });

    // Navigates straight into JobDetailPage (/jobs/77)
    expect(await screen.findByText("Nebula Systems Engineer")).toBeInTheDocument();
  });

  it("initializes JobDiscoveryPage filters & sort from URL parameters and supports Clear Filters", async () => {
    const requestedUrls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      requestedUrls.push(url);
      return new Response(
        JSON.stringify({
          items: [],
          total: 0,
          limit: 20,
          offset: 0,
          page: 1,
          page_size: 20,
          sort_by: "fit_score",
          sort_order: "desc",
        }),
        { status: 200 },
      );
    });

    render(
      <MemoryRouter initialEntries={["/jobs?eligibility=eligible&sort_by=fit_score"]}>
        <Routes>
          <Route path="/jobs" element={<JobDiscoveryPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByText(/No jobs match your active filters/i)).toBeInTheDocument();
    expect(
      requestedUrls.some(
        (u) => u.includes("/api/v1/jobs/browse") && u.includes("eligibility=eligible") && u.includes("sort_by=fit_score"),
      ),
    ).toBe(true);

    fireEvent.click(screen.getAllByRole("button", { name: /Clear Filters/i })[0]);
    await waitFor(() => {
      expect(screen.getByText(/No jobs imported yet/i)).toBeInTheDocument();
    });
  });
});
