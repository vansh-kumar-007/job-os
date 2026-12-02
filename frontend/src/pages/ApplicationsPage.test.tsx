import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApplicationsPage } from "./ApplicationsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

const CANONICAL_STATES = [
  { id: "discovered", label: "Discovered", description: "", is_terminal: false, stage_group: "pre_apply", allowed_transitions: ["shortlisted"] },
  { id: "shortlisted", label: "Shortlisted", description: "", is_terminal: false, stage_group: "pre_apply", allowed_transitions: ["applied"] },
  { id: "applied", label: "Applied", description: "", is_terminal: false, stage_group: "submitted", allowed_transitions: ["rejected"] },
];

describe("ApplicationsPage", () => {
  it("creates application from saved job and transitions state with immutable event history", async () => {
    let apps: Array<Record<string, unknown>> = [];
    let detail: Record<string, unknown> | null = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url === "/api/v1/applications/states") {
        return new Response(JSON.stringify(CANONICAL_STATES), { status: 200 });
      }
      if (url === "/api/v1/jobs" || url.startsWith("/api/v1/jobs?")) {
        return new Response(
          JSON.stringify([
            {
              id: 1,
              company_id: 1,
              dedup_fingerprint: "fp1",
              title: "Backend Python Engineer",
              company_name: "Verdant Stack",
              canonical_url: null,
              location: "Bengaluru",
              work_mode: "hybrid",
              employment_type: "full_time",
              yoe_min: 0,
              yoe_max: 2,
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
              created_at: "2026-12-02T00:00:00Z",
              updated_at: "2026-12-02T00:00:00Z",
            },
          ]),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/applications/browse") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: apps,
            total: apps.length,
            limit: 20,
            offset: 0,
            page: 1,
            page_size: 20,
            sort_by: "last_activity_at",
            sort_order: "desc",
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/applications" || url.startsWith("/api/v1/applications?")) {
        if (method === "GET") return new Response(JSON.stringify(apps), { status: 200 });
        if (method === "POST") {
          const payload = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
          detail = {
            id: 10,
            job_id: payload.job_id,
            company_id: 1,
            attempt_number: 1,
            job_title_snapshot: "Backend Python Engineer",
            company_name_snapshot: "Verdant Stack",
            application_date: null,
            applied_at: null,
            application_url: null,
            current_status: "shortlisted",
            status_label: "Shortlisted",
            is_terminal: false,
            allowed_transitions: ["applied"],
            outcome_disposition: "none",
            attention_flag: "none",
            resume_version_ref: null,
            cover_letter_ref: null,
            application_source: "manual_paste",
            referral_details: null,
            recruiter_contact: null,
            assessment_deadline_at: null,
            interview_date_at: null,
            last_activity_at: "2026-12-02T00:00:00Z",
            next_action: payload.next_action ?? null,
            notes: null,
            created_at: "2026-12-02T00:00:00Z",
            updated_at: "2026-12-02T00:00:00Z",
            history_consistent: true,
            events: [
              {
                id: 1,
                application_id: 10,
                previous_state: null,
                new_state: "shortlisted",
                event_type: "created",
                occurred_at: "2026-12-02T00:00:00Z",
                actor: "user",
                notes: "Application attempt #1 created.",
                metadata: {},
              },
            ],
          };
          apps = [detail];
          return new Response(JSON.stringify(detail), { status: 201 });
        }
      }
      if (url === "/api/v1/applications/10" && method === "GET") {
        return new Response(JSON.stringify(detail), { status: 200 });
      }
      if (url === "/api/v1/applications/10/transition" && method === "POST") {
        detail = {
          ...(detail as Record<string, unknown>),
          current_status: "applied",
          status_label: "Applied",
          allowed_transitions: ["rejected"],
          events: [
            {
              id: 2,
              application_id: 10,
              previous_state: "shortlisted",
              new_state: "applied",
              event_type: "state_transition",
              occurred_at: "2026-12-02T00:10:00Z",
              actor: "user",
              notes: "Submitted online",
              metadata: {},
            },
            ...((detail as { events: unknown[] }).events),
          ],
        };
        apps = [detail];
        return new Response(JSON.stringify(detail), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    render(
      <MemoryRouter>
        <ApplicationsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/No applications created yet/i)).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /Start Application/i })[0]);
    fireEvent.click(screen.getByRole("button", { name: /^Create Application$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Immutable Event History \(1\)/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Move to Applied/i }));
    await waitFor(() => {
      expect(screen.getByText(/Immutable Event History \(2\)/i)).toBeInTheDocument();
    });
  });
});
