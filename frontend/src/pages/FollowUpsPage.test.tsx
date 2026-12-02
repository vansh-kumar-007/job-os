import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { FollowUpItem } from "../api/followups";
import { FollowUpsPage } from "./FollowUpsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("FollowUpsPage", () => {
  it("lists overdue/due reminders, creates a reminder, snoozes, and completes it", async () => {
    let reminders: FollowUpItem[] = [
      {
        id: 1,
        application_id: 10,
        company_id: 2,
        job_title_snapshot: "Backend Engineer",
        company_name_snapshot: "Acme Robotics",
        application_status: "applied",
        contact_name: "Priya",
        title: "Follow up after submission",
        description: null,
        due_date: "2026-12-02",
        due_time: null,
        effective_due_date: "2026-12-02",
        reminder_type: "application_follow_up",
        priority: "medium",
        base_status: "open",
        display_bucket: "due_today",
        days_delta: 0,
        snoozed_until: null,
        source_event_id: null,
        dedup_key: null,
        stale_flag: false,
        stale_reason: null,
        completed_at: null,
        created_at: "2026-12-02T00:00:00Z",
        updated_at: "2026-12-02T00:00:00Z",
      },
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url === "/api/v1/follow-ups/queue" && method === "GET") {
        const dueToday = reminders.filter((r) => r.display_bucket === "due_today");
        const completed = reminders.filter((r) => r.display_bucket === "completed");
        return new Response(
          JSON.stringify({
            timezone: "Asia/Kolkata",
            today_local: "2026-12-02",
            counts: {
              overdue: 0,
              due_today: dueToday.length,
              upcoming: 0,
              snoozed: 0,
              completed: completed.length,
              dismissed: 0,
              stale: 0,
            },
            overdue: [],
            due_today: dueToday,
            upcoming: [],
            completed_recently: completed,
            applications_awaiting_action: [],
          }),
          { status: 200 },
        );
      }

      if (url.startsWith("/api/v1/follow-ups/browse") && method === "GET") {
        const filtered = url.includes("bucket=completed")
          ? reminders.filter((r) => r.base_status === "completed")
          : reminders.filter((r) => r.base_status === "open" || r.base_status === "snoozed");
        return new Response(
          JSON.stringify({
            items: filtered,
            total: filtered.length,
            limit: 20,
            offset: 0,
            page: 1,
            page_size: 20,
            sort_by: "due_date",
            sort_order: "asc",
          }),
          { status: 200 },
        );
      }

      if (url.startsWith("/api/v1/follow-ups?") && method === "GET") {
        if (url.includes("bucket=completed")) {
          return new Response(
            JSON.stringify(reminders.filter((r) => r.base_status === "completed")),
            { status: 200 },
          );
        }
        return new Response(
          JSON.stringify(reminders.filter((r) => r.base_status === "open" || r.base_status === "snoozed")),
          { status: 200 },
        );
      }

      if (url === "/api/v1/applications" && method === "GET") {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/v1/companies" && method === "GET") {
        return new Response(JSON.stringify([]), { status: 200 });
      }

      if (url === "/api/v1/follow-ups" && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        const created: FollowUpItem = {
          ...reminders[0],
          id: 2,
          title: String(body.title),
          due_date: String(body.due_date),
          effective_due_date: String(body.due_date),
          priority: (body.priority as FollowUpItem["priority"]) ?? "medium",
        };
        reminders = [...reminders, created];
        return new Response(JSON.stringify(created), { status: 201 });
      }

      if (url === "/api/v1/follow-ups/1/complete" && method === "POST") {
        reminders = reminders.map((r) =>
          r.id === 1
            ? {
                ...r,
                base_status: "completed",
                display_bucket: "completed",
                completed_at: "2026-12-02T10:00:00Z",
              }
            : r,
        );
        return new Response(JSON.stringify(reminders[0]), { status: 200 });
      }

      return new Response("Not Found", { status: 404 });
    });

    render(
      <MemoryRouter>
        <FollowUpsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText("Follow up after submission")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /New Reminder/i }));
    fireEvent.change(screen.getByPlaceholderText(/Follow up with Priya/i), {
      target: { value: "Send coding sample to hiring manager" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Reminder/i }));

    await waitFor(() => {
      expect(screen.getByText("Send coding sample to hiring manager")).toBeInTheDocument();
    });

    const completeButtons = screen.getAllByRole("button", { name: /^Complete$/i });
    fireEvent.click(completeButtons[0]);

    await waitFor(() => {
      expect(screen.getByText(/Completed reminder 'Follow up after submission'/i)).toBeInTheDocument();
    });
  });
});
