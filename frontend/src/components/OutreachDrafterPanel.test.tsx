import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { OutreachDrafterPanel } from "./OutreachDrafterPanel";
import type { ContactDetail } from "../api/contacts";
import type { JobItem } from "../api/jobs";

const mockContact: ContactDetail = {
  id: 1,
  full_name: "Ananya Iyer",
  current_title: "Technical Recruiter",
  organization_name: "Nimbus Systems",
  primary_company_id: 2,
  primary_company_name: "Nimbus Systems",
  category: "recruiter",
  email: "ananya@nimbus.example",
  linkedin_url: "https://www.linkedin.com/in/ananya-iyer",
  other_url: null,
  phone: null,
  location_or_timezone: "Bengaluru",
  discovery_source: "Careers page",
  relationship_context: "Hiring for Backend Engineer Intern",
  private_notes: null,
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
  duplicate_candidates_count: 0,
  is_archived: false,
  merged_into_contact_id: null,
  recent_contact_warning: null,
  opportunity_links: [],
  interactions: [],
  status_history: [],
  follow_ups: [],
  duplicate_candidates: [],
  created_at: "2026-12-10T10:00:00Z",
  updated_at: "2026-12-10T10:00:00Z",
};

const mockJobs: JobItem[] = [
  {
    id: 7,
    company_id: 2,
    dedup_fingerprint: "nimbus-backend-intern",
    title: "Backend Engineer Intern",
    company_name: "Nimbus Systems",
    canonical_url: null,
    location: "Bengaluru",
    work_mode: "hybrid",
    employment_type: "internship",
    yoe_min: 0,
    yoe_max: 1,
    salary_disclosed: false,
    salary_min: null,
    salary_max: null,
    salary_currency: null,
    salary_period: null,
    min_cgpa: null,
    eligible_grad_years: [],
    allowed_degrees: [],
    extracted_skills: [],
    import_method: "manual_entry",
    posted_at: null,
    deadline_at: null,
    workspace_jd_path: null,
    is_active: true,
    latest_eligibility_status: null,
    latest_fit_score: null,
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  },
];

const jsonResp = (payload: unknown, status = 200) =>
  Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ "content-type": "application/json" }),
    text: async () => JSON.stringify(payload),
    json: async () => payload,
  });

const baseDraft = {
  id: 11,
  contact_id: 1,
  contact_name: "Ananya Iyer",
  company_id: 2,
  company_name: "Nimbus Systems",
  job_id: 7,
  job_title: "Backend Engineer Intern",
  application_id: null,
  purpose: "cold_recruiter_intro",
  purpose_label: "Cold Recruiter Introduction",
  channel: "email",
  tone: "professional_direct",
  length_preference: "medium",
  provider: "deterministic",
  model_name: null,
  agent_run_id: null,
  status: "draft",
  effective_subject: "Vansh Kumar — Interest in Backend Engineer Intern at Nimbus Systems",
  effective_body: "Hi Ananya,\n\nI'm Vansh Kumar, interested in Backend Engineer Intern at Nimbus Systems.",
  char_count: 85,
  current_version_number: 1,
  has_manual_edits: false,
  confirmed_sent_at: null,
  confirmed_interaction_id: null,
  missing_context_warning_count: 1,
  ungrounded_warning_count: 0,
  created_at: "2026-12-10T10:00:00Z",
  updated_at: "2026-12-10T10:00:00Z",
  user_talking_points: null,
  generated_subject: "Vansh Kumar — Interest in Backend Engineer Intern at Nimbus Systems",
  generated_body: "Hi Ananya,\n\nI'm Vansh Kumar, interested in Backend Engineer Intern at Nimbus Systems.",
  edited_subject: "Vansh Kumar — Interest in Backend Engineer Intern at Nimbus Systems",
  edited_body: "Hi Ananya,\n\nI'm Vansh Kumar, interested in Backend Engineer Intern at Nimbus Systems.",
  generated_sha256: "abc",
  edited_sha256: "abc",
  evidence_refs: [
    {
      evidence_key: "skill_1",
      source_type: "skill",
      source_id: 1,
      source_title: "Python (L4)",
      supporting_excerpt: "JobOS FastAPI Engine",
      confidence_or_level: "L4",
      source_url: null,
    },
  ],
  missing_context_warnings: ["No prior confirmed interaction exists; drafted initial outreach cleanly."],
  ungrounded_warnings: [],
  excluded_claims: [
    {
      source_type: "company_research",
      excerpt: "Unverified fast-track rumor",
      reason: "Excluded Unverified claim",
    },
  ],
  safety_notices: [],
  versions: [
    {
      id: 1,
      draft_id: 11,
      version_number: 1,
      subject_snapshot: "Vansh Kumar — Interest in Backend Engineer Intern at Nimbus Systems",
      body_snapshot: "Hi Ananya,\n\nI'm Vansh Kumar, interested in Backend Engineer Intern at Nimbus Systems.",
      provider: "deterministic",
      edit_kind: "generated",
      change_note: "Initial draft",
      created_at: "2026-12-10T10:00:00Z",
    },
  ],
  audit_logs: [],
  manual_send_notice: "Copy or export and send manually.",
};

describe("OutreachDrafterPanel P10.02", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("generates deterministic draft, preserves original vs edit, displays evidence, and confirms manual send", async () => {
    let created = false;
    const updatedContactCb = vi.fn();

    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/api/v1/outreach/recommendations/1")) {
        return jsonResp({
          contact_id: 1,
          contact_name: "Ananya Iyer",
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
            { purpose: "post_conversation_follow_up", label: "Post-Conversation Follow-Up", description: "" },
          ],
        });
      }
      if (url.includes("/api/v1/outreach/drafts?contact_id=1")) {
        return jsonResp({
          items: created ? [baseDraft] : [],
          total: created ? 1 : 0,
          limit: 20,
          offset: 0,
          page: 1,
          page_size: 20,
          sort_by: "updated_at",
          sort_order: "desc",
        });
      }
      if (url.endsWith("/api/v1/outreach/drafts") && init?.method === "POST") {
        created = true;
        return jsonResp({
          status: "created",
          draft: baseDraft,
          pending_cloud_approval: null,
          provider_notice: "Drafted offline deterministically at Rs. 0.",
        });
      }
      if (url.endsWith("/api/v1/outreach/drafts/11") && (!init?.method || init.method === "GET")) {
        return jsonResp(baseDraft);
      }
      if (url.endsWith("/api/v1/outreach/drafts/11") && init?.method === "PATCH") {
        return jsonResp({
          ...baseDraft,
          status: "ready_to_send",
          has_manual_edits: true,
          current_version_number: 2,
          effective_body: "Hi Ananya,\n\nEdited manual note.",
          edited_body: "Hi Ananya,\n\nEdited manual note.",
        });
      }
      if (url.endsWith("/api/v1/outreach/drafts/11/confirm-sent") && init?.method === "POST") {
        return jsonResp({
          draft: {
            ...baseDraft,
            status: "confirmed_sent",
            confirmed_sent_at: "2026-12-10T12:00:00Z",
            confirmed_interaction_id: 99,
          },
          contact: { ...mockContact, relationship_status: "contacted", interactions_count: 1 },
        });
      }
      return jsonResp({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <OutreachDrafterPanel
        contact={mockContact}
        jobs={mockJobs}
        onContactUpdated={updatedContactCb}
      />,
    );

    await screen.findByText(/Manual Copy \/ Export Only/i);
    fireEvent.click(screen.getByRole("button", { name: /Generate Outreach Draft/i }));

    await screen.findByDisplayValue(/Vansh Kumar — Interest in Backend Engineer Intern/i);
    expect(screen.getByText(/Missing Context:/i)).toBeInTheDocument();

    // Open Evidence drawer -> verifies grounded evidence + excluded claims rendered
    fireEvent.click(screen.getByRole("button", { name: /Evidence Citations/i }));
    expect(screen.getByText(/Python \(L4\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Unverified fast-track rumor/i)).toBeInTheDocument();

    // Edit & mark ready to send
    fireEvent.change(screen.getByLabelText("Draft Body"), {
      target: { value: "Hi Ananya,\n\nEdited manual note." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Mark Ready to Send/i }));
    await waitFor(() => expect(screen.getByText(/Saved draft v2/i)).toBeInTheDocument());

    // Explicitly confirm manual send -> triggers onContactUpdated!
    fireEvent.click(screen.getByRole("button", { name: /Confirm Sent & Log Interaction/i }));
    await waitFor(() => expect(updatedContactCb).toHaveBeenCalledTimes(1));
  });
});

describe("OutreachDrafterPanel Gemini Privacy Consent", () => {
  it("pauses on awaiting_approval, renders redacted payload, and executes only after user checkbox consent", async () => {
    const updatedContactCb = vi.fn();
    let approved = false;

    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/api/v1/outreach/recommendations/1")) {
        return jsonResp({
          contact_id: 1,
          contact_name: "Ananya Iyer",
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
      if (url.includes("/api/v1/outreach/drafts?contact_id=1")) {
        return jsonResp({
          items: approved ? [{ ...baseDraft, provider: "cloud_llm_with_consent" }] : [],
          total: approved ? 1 : 0,
          limit: 20,
          offset: 0,
          page: 1,
          page_size: 20,
          sort_by: "updated_at",
          sort_order: "desc",
        });
      }
      if (url.endsWith("/api/v1/outreach/drafts") && init?.method === "POST") {
        return jsonResp({
          status: "awaiting_approval",
          draft: null,
          pending_cloud_approval: {
            run_id: 404,
            approval_token: "tok-12345678",
            provider: "gemini_free",
            model_name: "gemini-2.5-flash",
            privacy_gate_status: "redacted_awaiting_approval",
            sanitized_payload: {
              candidate_name: "Candidate A",
              contact_name: "Recipient A",
              email: "[REDACTED]",
            },
            redacted_fields: ["candidate_name", "contact_name", "email"],
            excluded_fields: [],
            provider_terms_notice: "Google AI Studio Free Tier Notice.",
            block_reason: null,
          },
          provider_notice: "Paused at Privacy Gate for user consent.",
        });
      }
      if (url.endsWith("/api/v1/outreach/drafts/approve-cloud/404") && init?.method === "POST") {
        approved = true;
        return jsonResp({
          status: "created",
          draft: { ...baseDraft, provider: "cloud_llm_with_consent" },
          pending_cloud_approval: null,
          provider_notice: "Cloud draft saved with user consent.",
        });
      }
      if (url.endsWith("/api/v1/outreach/drafts/11")) {
        return jsonResp({ ...baseDraft, provider: "cloud_llm_with_consent" });
      }
      return jsonResp({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <OutreachDrafterPanel
        contact={mockContact}
        jobs={mockJobs}
        onContactUpdated={updatedContactCb}
      />,
    );

    await screen.findByLabelText("Outreach AI Provider");
    fireEvent.change(screen.getByLabelText("Outreach AI Provider"), {
      target: { value: "gemini_free" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Generate Outreach Draft/i }));

    await screen.findByText(/Privacy Gate Review Before External Gemini Dispatch/i);
    expect(screen.getByText(/candidate_name, contact_name, email/i)).toBeInTheDocument();

    const approveBtn = screen.getByRole("button", { name: /Approve & Generate/i });
    expect(approveBtn).toBeDisabled();

    fireEvent.click(screen.getByRole("checkbox"));
    expect(approveBtn).toBeEnabled();
    fireEvent.click(approveBtn);

    await screen.findByDisplayValue(/Vansh Kumar — Interest in Backend Engineer Intern/i);
    expect(screen.getByText(/cloud_llm_with_consent/i)).toBeInTheDocument();
  });
});
