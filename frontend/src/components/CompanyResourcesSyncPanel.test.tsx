import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CompanyResourcesSyncPanel } from "./CompanyResourcesSyncPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CompanyResourcesSyncPanel", () => {
  it("approves suggested resources, previews conflicts, and imports untracked workspace files", async () => {
    let resources: Array<Record<string, unknown>> = [];
    let suggestions = [
      {
        id: 5,
        company_id: 3,
        title: "Acme Official Docs",
        url: "https://acme.example/docs",
        canonical_url: "https://acme.example/docs",
        suggested_type: "docs",
        cost_classification: "free",
        reason: "Discovered during research.",
        status: "pending",
        approved_resource_id: null as number | null,
        created_at: "2026-12-03T00:00:00Z",
      },
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.startsWith("/api/v1/resources?company_id=3") && method === "GET") {
        return new Response(JSON.stringify(resources), { status: 200 });
      }
      if (url === "/api/v1/companies/3/resources/suggestions" && method === "GET") {
        return new Response(JSON.stringify(suggestions), { status: 200 });
      }
      if (url === "/api/v1/resources/suggestions/5/review" && method === "POST") {
        suggestions = [{ ...suggestions[0], status: "approved", approved_resource_id: 11 }];
        resources = [
          {
            id: 11,
            title: "Acme Official Docs",
            resource_type: "docs",
            url: "https://acme.example/docs",
            canonical_url: "https://acme.example/docs",
            local_rel_path: null,
            cost_classification: "free",
            source_origin: "company_research",
            summary: null,
            notes: null,
            tags: [],
            status: "active",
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
          },
        ];
        return new Response(JSON.stringify({ status: "approved" }), { status: 200 });
      }
      if (url === "/api/v1/companies/3/workspace-sync" && method === "POST") {
        return new Response(
          JSON.stringify({
            id: 1,
            company_id: 3,
            company_name: "Acme",
            company_slug: "Acme",
            agent_run_id: 21,
            sync_mode: "apply",
            status: "partial_conflict",
            manifest_rel_path: "Companies/Acme/06_Resources/resource_manifest.json",
            index_rel_path: "Companies/Acme/06_Resources/Resources_Index.md",
            files_created: 1,
            files_updated: 0,
            conflicts_detected: 1,
            orphaned_files_detected: 1,
            errors_count: 0,
            actions: [],
            discovered_files: [
              {
                relative_path: "Companies/Acme/06_Resources/Notes/my_notes.md",
                origin_kind: "user_local_file",
                item_status: "discovered_untracked",
                disk_sha256: "deadbeef",
              },
            ],
            conflicts: [
              {
                relative_path: "Companies/Acme/06_Resources/Resources_Index.md",
                item_status: "conflict_local_modified",
                written_sha256: "111",
                disk_sha256: "222",
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/companies/3/workspace-sync/import-file" && method === "POST") {
        resources = [
          ...resources,
          {
            id: 12,
            title: "my_notes.md",
            resource_type: "note",
            url: null,
            canonical_url: null,
            local_rel_path: "Companies/Acme/06_Resources/Notes/my_notes.md",
            cost_classification: "free",
            source_origin: "workspace_import",
            summary: null,
            notes: null,
            tags: [],
            status: "active",
            is_archived: false,
            content_sha256: "deadbeef",
            deduplicated_existing: false,
            linked_companies: [],
            linked_job_ids: [],
            linked_skill_ids: [],
            linked_certification_ids: [],
            files: [],
            created_at: "2026-12-03T00:00:00Z",
            updated_at: "2026-12-03T00:00:00Z",
          },
        ];
        return new Response(JSON.stringify(resources[1]), { status: 200 });
      }
      return new Response(JSON.stringify({}), { status: 404 });
    });

    render(<CompanyResourcesSyncPanel companyId={3} companyName="Acme" />);
    await screen.findByText(/Pending Research Resource Suggestions/i);

    fireEvent.click(screen.getByRole("button", { name: /^Approve$/i }));
    await screen.findByText("Acme Official Docs");

    fireEvent.click(screen.getByRole("button", { name: /Sync Workspace Now/i }));
    await screen.findByText(/Manual Disk Edits Preserved/i);
    expect(screen.getByText(/my_notes\.md/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Import into DB/i }));
    await waitFor(() => expect(screen.getAllByText(/my_notes\.md/).length).toBeGreaterThanOrEqual(1));
  });
});
