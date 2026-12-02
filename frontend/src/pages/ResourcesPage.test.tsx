import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, it, vi } from "vitest";
import { ResourcesPage } from "./ResourcesPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ResourcesPage", () => {
  it("lists global resources, saves new free resource, and runs Sync All Company Workspaces", async () => {
    let items: Array<Record<string, unknown>> = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url.startsWith("/api/v1/resources") && method === "GET") {
        return new Response(JSON.stringify(items), { status: 200 });
      }
      if (url === "/api/v1/resources" && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        const created = {
          id: 1,
          title: body.title,
          resource_type: body.resource_type,
          url: body.url ?? null,
          canonical_url: body.url ?? null,
          local_rel_path: null,
          cost_classification: body.cost_classification,
          source_origin: "manual",
          summary: null,
          notes: body.notes ?? null,
          tags: [],
          status: "to_review",
          is_archived: false,
          content_sha256: null,
          deduplicated_existing: false,
          linked_companies: [],
          linked_job_ids: [],
          linked_skill_ids: [],
          linked_certification_ids: [],
          files: [],
          created_at: "2026-12-03T00:00:00Z",
          updated_at: "2026-12-03T00:00:00Z",
        };
        items = [created];
        return new Response(JSON.stringify(created), { status: 201 });
      }
      if (url === "/api/v1/companies/sync-all" && method === "POST") {
        return new Response(
          JSON.stringify({
            total_companies: 2,
            succeeded: 2,
            conflicts_total: 0,
            reports: [],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 404 });
    });

    render(<ResourcesPage />);
    await screen.findByText(/No Saved Resources Yet/i);

    fireEvent.change(screen.getByLabelText("Global Resource Title"), {
      target: { value: "SQLite WAL Spec" },
    });
    fireEvent.change(screen.getByLabelText("Global Resource URL"), {
      target: { value: "https://sqlite.org/wal.html" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Resource/i }));
    await screen.findByText("SQLite WAL Spec");

    fireEvent.click(screen.getByRole("button", { name: /Sync All Company Workspaces/i }));
    await screen.findByText(/Synchronized 2 company workspace/i);
  });
});
