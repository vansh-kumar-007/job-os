import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { JobDiscoveryPage } from "./JobDiscoveryPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("JobDiscoveryPage", () => {
  it("parses raw JD for review without inventing salary and persists saved record", async () => {
    let savedJobs: Array<Record<string, unknown>> = [];
    let detailById: Record<number, Record<string, unknown>> = {};

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.startsWith("/api/v1/jobs/browse") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: savedJobs,
            total: savedJobs.length,
            limit: 20,
            offset: 0,
            page: 1,
            page_size: 20,
            sort_by: "created_at",
            sort_order: "desc",
          }),
          { status: 200 },
        );
      }

      if (url === "/api/v1/jobs" || url.startsWith("/api/v1/jobs?")) {
        if (method === "GET") {
          return new Response(JSON.stringify(savedJobs), { status: 200 });
        }
        if (method === "POST") {
          const payload = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
          const created = {
            id: 1,
            dedup_fingerprint: "fp123",
            ...payload,
            eligible_grad_years: payload.eligible_grad_years ?? [],
            allowed_degrees: payload.allowed_degrees ?? [],
            extracted_skills: payload.extracted_skills ?? [],
            posted_at: null,
            deadline_at: null,
            workspace_jd_path: null,
            is_active: true,
            created_at: "2026-12-02T00:00:00Z",
            updated_at: "2026-12-02T00:00:00Z",
            sources: [
              {
                id: 1,
                job_id: 1,
                source_name: "manual_jd",
                source_url: payload.canonical_url ?? null,
                fetch_status: "manual_paste",
                fetched_at: "2026-12-02T00:00:00Z",
              },
            ],
          };
          savedJobs = [created];
          detailById[1] = created;
          return new Response(JSON.stringify(created), { status: 201 });
        }
      }

      if (url === "/api/v1/jobs/import/parse" && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        return new Response(
          JSON.stringify({
            fetch_status: "manual_paste",
            import_method: "manual_paste",
            extraction_confidence: "high",
            missing_fields: ["salary (not disclosed)"],
            warnings: [],
            duplicate_candidates: [],
            draft: {
              title: "Applied AI Engineer Intern",
              company_name: "ForestCraft Systems",
              canonical_url: null,
              location: "Remote",
              work_mode: "remote",
              employment_type: "internship",
              yoe_min: null,
              yoe_max: null,
              salary_disclosed: false,
              salary_min: null,
              salary_max: null,
              salary_currency: null,
              salary_period: "unspecified",
              min_cgpa: null,
              eligible_grad_years: [2027],
              allowed_degrees: ["B.Tech"],
              extracted_skills: ["Python", "FastAPI"],
              sections: { responsibilities: ["Build APIs"] },
              jd_raw_text: body.jd_raw_text,
            },
          }),
          { status: 200 },
        );
      }

      if (url === "/api/v1/jobs/1" && method === "GET") {
        return new Response(JSON.stringify(detailById[1]), { status: 200 });
      }

      return new Response("Not Found", { status: 404 });
    });

    render(
      <MemoryRouter>
        <JobDiscoveryPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/No jobs imported yet/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Raw Job Description Text/i), {
      target: {
        value:
          "Role: Applied AI Engineer Intern\nCompany: ForestCraft Systems\nLocation: Remote\nBuild Python and FastAPI APIs.",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Parse JD for Review/i }));

    expect(
      await screen.findByText(/Review Parsed Job Draft Before Saving/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/salary \(not disclosed\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Confirm & Save Job/i }));

    await waitFor(() => {
      expect(screen.getAllByText("Applied AI Engineer Intern").length).toBeGreaterThan(0);
    });
    expect(screen.getByText(/Preserved Raw Job Description/i)).toBeInTheDocument();
  });
});
