import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NetworkingPage } from "./NetworkingPage";

const sampleContactSummary = {
  id: 1,
  full_name: "Priya Sharma",
  current_title: "Technical Recruiter",
  organization_name: "Nimbus Data",
  primary_company_id: 2,
  primary_company_name: "Nimbus Data",
  category: "recruiter",
  email: "priya@nimbus.example",
  linkedin_url: "https://www.linkedin.com/in/priya-sharma",
  phone: null,
  preferred_channel: "email",
  relationship_status: "new",
  do_not_contact: false,
  do_not_contact_reason: null,
  last_interaction_at: null,
  last_interaction_channel: null,
  next_follow_up_date: null,
  linked_jobs_count: 1,
  interactions_count: 0,
  open_follow_ups_count: 0,
  duplicate_candidates_count: 1,
  is_archived: false,
  created_at: "2026-12-10T10:00:00Z",
  updated_at: "2026-12-10T10:00:00Z",
};

const sampleDetail = {
  ...sampleContactSummary,
  other_url: null,
  location_or_timezone: "Bengaluru / IST",
  discovery_source: "Company careers post",
  relationship_context: "Recruiting for Backend role.",
  private_notes: null,
  merged_into_contact_id: null,
  recent_contact_warning: null,
  opportunity_links: [
    {
      id: 10,
      contact_id: 1,
      company_id: 2,
      company_name: "Nimbus Data",
      job_id: 7,
      job_title: "Backend Intern",
      application_id: null,
      application_status: null,
      relationship_role: "recruiter",
      context_note: null,
      is_active: true,
      created_at: "2026-12-10T10:00:00Z",
      updated_at: "2026-12-10T10:00:00Z",
    },
  ],
  interactions: [],
  status_history: [],
  follow_ups: [],
  duplicate_candidates: [
    {
      contact_id: 9,
      full_name: "Priya Sharma",
      organization_name: "Nimbus Data",
      current_title: "Recruiter",
      email: "priya@nimbus.example",
      linkedin_url: null,
      relationship_status: "new",
      match_reasons: ["Exact normalized email match"],
      confidence: "high",
    },
  ],
};

const detailAfterInteraction = {
  ...sampleDetail,
  relationship_status: "contacted",
  interactions_count: 1,
  recent_contact_warning: "Recent outgoing interaction logged on 2026-12-10.",
  interactions: [
    {
      id: 50,
      contact_id: 1,
      company_id: 2,
      company_name: "Nimbus Data",
      job_id: 7,
      job_title: "Backend Intern",
      application_id: null,
      outreach_draft_id: null,
      interaction_at: "2026-12-10T11:00:00Z",
      channel: "email",
      direction: "outgoing",
      interaction_type: "email_sent",
      summary: "Sent concise intro email for Backend Intern.",
      private_notes: "Mentioned FastAPI + SQLite.",
      outcome: null,
      follow_up_required: false,
      follow_up_id: null,
      is_edited: false,
      audit_logs: [],
      created_at: "2026-12-10T11:00:00Z",
      updated_at: "2026-12-10T11:00:00Z",
    },
  ],
};

describe("NetworkingPage P10.01 Contact Manager", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders contact list, duplicate warning, opportunity links, and logs a confirmed interaction", async () => {
    const jsonResp = (payload: unknown, status = 200) =>
      Promise.resolve({
        ok: status >= 200 && status < 300,
        status,
        headers: new Headers({ "content-type": "application/json" }),
        text: async () => JSON.stringify(payload),
        json: async () => payload,
      });

    let logged = false;
    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/api/v1/contacts/1/interactions") && init?.method === "POST") {
        logged = true;
        return jsonResp(detailAfterInteraction, 201);
      }
      if (url.includes("/api/v1/contacts/1") && (!init?.method || init.method === "GET")) {
        return jsonResp(logged ? detailAfterInteraction : sampleDetail);
      }
      if (url.includes("/api/v1/contacts") && (!init?.method || init.method === "GET")) {
        return jsonResp({
          items: [sampleContactSummary],
          total: 1,
          limit: 15,
          offset: 0,
          page: 1,
          page_size: 15,
          sort_by: "updated_at",
          sort_order: "desc",
        });
      }
      if (url.includes("/api/v1/outreach/recommendations/")) {
        return jsonResp({
          contact_id: 1,
          contact_name: "Priya Sharma",
          contact_category: "recruiter",
          relationship_status: "new",
          do_not_contact: false,
          recommended_purpose: "cold_recruiter_intro",
          purpose_reason: "No prior interactions logged with this recruiter.",
          recommended_channel: "email",
          has_confirmed_interactions: false,
          confirmed_interaction_count: 0,
          last_interaction_at: null,
          last_interaction_channel: null,
          last_interaction_direction: null,
          last_interaction_summary: null,
          recent_contact_warning: null,
          due_follow_up_warning: null,
          available_purposes: [
            { purpose: "cold_recruiter_intro", label: "Cold Recruiter Introduction", description: "" },
          ],
        });
      }
      if (url.includes("/api/v1/outreach/drafts")) {
        return jsonResp({
          items: [],
          total: 0,
          limit: 20,
          offset: 0,
          page: 1,
          page_size: 20,
          sort_by: "updated_at",
          sort_order: "desc",
        });
      }
      if (url.includes("/api/v1/companies")) return jsonResp([]);
      if (url.includes("/api/v1/jobs")) return jsonResp([]);
      return jsonResp({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <NetworkingPage />
      </MemoryRouter>,
    );

    await screen.findByText(/Possible Duplicate Contact\(s\) Flagged/i);
    expect(screen.getByText(/Exact normalized email match/i)).toBeInTheDocument();
    expect(screen.getByText(/Backend Intern \(Nimbus Data\)/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Interaction Summary"), {
      target: { value: "Sent concise intro email for Backend Intern." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Record Interaction/i }));

    await waitFor(() =>
      expect(
        screen.getByText(/Sent concise intro email for Backend Intern\./i),
      ).toBeInTheDocument(),
    );
    expect(screen.getByText(/Recent outgoing interaction logged on 2026-12-10\./i)).toBeInTheDocument();
  });
});
