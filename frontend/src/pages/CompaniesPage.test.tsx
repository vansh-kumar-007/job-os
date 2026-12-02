import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CompaniesPage } from "./CompaniesPage";

afterEach(() => {
  vi.restoreAllMocks();
});

const SUBDIRS = [
  "00_Company_Intelligence",
  "01_Job_Description",
  "02_Resume",
  "03_Cover_Letter",
  "04_Requirements",
  "05_Preparation",
  "06_Resources",
  "07_Application",
  "08_Interview",
  "09_Contacts",
  "10_Notes",
].map((name) => ({
  name,
  relative_path: `Companies/Acme_Robotics/${name}`,
  exists: true,
  file_count: 0,
  files: [],
}));

describe("CompaniesPage", () => {
  it("creates a company and inspects auto-generated workspace folder tree", async () => {
    let companies: Array<Record<string, unknown>> = [];
    let detailById: Record<number, Record<string, unknown>> = {};

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.startsWith("/api/v1/companies/match")) {
        return new Response(
          JSON.stringify({
            query_name: "Acme Robotics",
            normalized_name: "acme robotics",
            exact_match: null,
            similar_matches: [],
          }),
          { status: 200 },
        );
      }

      if (url.startsWith("/api/v1/companies/browse") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: companies,
            total: companies.length,
            limit: 20,
            offset: 0,
            page: 1,
            page_size: 20,
            sort_by: "priority",
            sort_order: "asc",
          }),
          { status: 200 },
        );
      }

      if (url === "/api/v1/companies" || url.startsWith("/api/v1/companies?")) {
        if (method === "GET") {
          return new Response(JSON.stringify(companies), { status: 200 });
        }
        if (method === "POST") {
          const payload = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
          const created = {
            id: 1,
            slug: "Acme_Robotics",
            normalized_name: "acme robotics",
            name: payload.name,
            website_url: payload.website_url ?? null,
            careers_url: payload.careers_url ?? null,
            industry: payload.industry ?? null,
            company_size: payload.company_size ?? null,
            hq_location: payload.hq_location ?? null,
            india_locations: payload.india_locations ?? [],
            priority: payload.priority ?? "medium",
            workspace_rel_path: "Companies/Acme_Robotics",
            workspace_status: "initialized",
            workspace_error: null,
            notes: payload.notes ?? null,
            linked_job_count: 0,
            created_at: "2026-12-02T00:00:00Z",
            updated_at: "2026-12-02T00:00:00Z",
            company_json_exists: true,
            workspace_subdirs: SUBDIRS,
            linked_jobs: [],
          };
          companies = [created];
          detailById[1] = created;
          return new Response(JSON.stringify(created), { status: 201 });
        }
      }

      if (url === "/api/v1/companies/1" && method === "GET") {
        return new Response(JSON.stringify(detailById[1]), { status: 200 });
      }

      return new Response("Not Found", { status: 404 });
    });

    render(
      <MemoryRouter>
        <CompaniesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/No companies tracked yet/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Add First Company/i }));
    fireEvent.change(screen.getByLabelText(/Company Name/i), {
      target: { value: "Acme Robotics" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Create Company & Workspace/i }));

    await waitFor(() => {
      expect(screen.getAllByText("Acme Robotics").length).toBeGreaterThan(0);
    });
    expect(screen.getByText(/11\/11 folders ready/i)).toBeInTheDocument();
    expect(screen.getByText("01_Job_Description")).toBeInTheDocument();
  });
});
