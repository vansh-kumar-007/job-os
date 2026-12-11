import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AutofillRunnerPanel } from "./AutofillRunnerPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

const baseSession = {
  id: 91,
  application_id: 1,
  job_id: 1,
  snapshot_id: 12,
  platform: "greenhouse",
  target_origin: "https://boards.greenhouse.io",
  target_url_redacted: "https://boards.greenhouse.io/nimbus/jobs/101",
  schema_sha256: "abcdef1234567890",
  candidate_data_fingerprint: "cand1234567890",
  status: "ready_for_review",
  pause_reason_code: null,
  pause_reason_detail: null,
  visible_browser: true,
  has_active_token: false,
  token_consumed: false,
  approved_at: null,
  approval_expires_at: null,
  token_consumed_at: null,
  populated_fields_count: 0,
  manual_required_count: 1,
  skipped_fields_count: 0,
  failed_fields_count: 0,
  warnings: [],
  last_step_label: null,
  browser_engine: "chrome",
  playwright_version: "1.65.3",
  recovery_note: null,
  browser_live: false,
  can_submit_manually_in_browser: false,
  created_at: "2026-12-11T07:00:00Z",
  updated_at: "2026-12-11T07:00:00Z",
  fields: [
    {
      id: 1001,
      session_id: 91,
      snapshot_field_id: 1,
      field_order: 1,
      stable_field_key: "email",
      label: "Email",
      canonical_field_type: "email",
      control_type: "email",
      required_status: "required",
      source_entity: "candidate_profile",
      source_field: "email",
      source_record_id: 1,
      source_label: "Candidate Profile -> email",
      mapping_confidence: "high_confidence",
      is_sensitive_or_legal: false,
      is_upload_field: false,
      always_manual_only: false,
      proposed_value: "vansh@dtu.example",
      proposed_value_masked: "va***@dtu.example",
      approved_value: null,
      approved_value_masked: null,
      user_edited: false,
      approval_status: "pending",
      execution_status: "pending",
      execution_message: null,
      warnings: [],
      option_labels: [],
      accepted_file_types: [],
      document_approval: null,
      updated_at: "2026-12-11T07:00:00Z",
    },
    {
      id: 1002,
      session_id: 91,
      snapshot_field_id: 2,
      field_order: 2,
      stable_field_key: "resume_file",
      label: "Resume PDF",
      canonical_field_type: "resume_upload",
      control_type: "file",
      required_status: "required",
      source_entity: "resume_tailored_versions",
      source_field: "compiled_pdf_rel_path",
      source_record_id: 5,
      source_label: "Tailored v2",
      mapping_confidence: "requires_user_confirmation",
      is_sensitive_or_legal: false,
      is_upload_field: true,
      always_manual_only: false,
      proposed_value: null,
      proposed_value_masked: null,
      approved_value: null,
      approved_value_masked: null,
      user_edited: false,
      approval_status: "manual_required",
      execution_status: "pending",
      execution_message: null,
      warnings: [],
      option_labels: [],
      accepted_file_types: [".pdf"],
      document_approval: null,
      updated_at: "2026-12-11T07:00:00Z",
    },
  ],
  events: [],
};

const baseWorkspace = {
  application_id: 1,
  job_id: 1,
  job_title: "Backend Intern",
  company_name: "Nimbus AI",
  browser_availability: {
    playwright_installed: true,
    playwright_version: "1.65.3",
    playwright_browsers_path: "E:\\JobOS_Cache\\playwright",
    cached_chromium_available: false,
    chrome_path: "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    edge_path: null,
    preferred_engine: "chrome",
    is_ready: true,
    missing_prerequisite: null,
    manual_setup_hint: null,
  },
  eligible_documents: [
    {
      document_kind: "resume_tailored_version",
      source_record_id: 5,
      display_label: "Tailored Resume v2 (released)",
      original_filename: "tailored_resume.pdf",
      version_label: "v2",
      stored_rel_path: "Companies/Nimbus_AI/02_Resume/job_1_v2/tailored_resume.pdf",
      live_sha256: "deadbeef12345678",
      expected_sha256: "deadbeef12345678",
      file_exists: true,
      file_size_bytes: 10240,
      file_extension: ".pdf",
      p705_status: "released",
      p704_qa_run_id: 7,
      p704_qa_status: "passed",
      qa_verified: true,
      hash_verified: true,
      is_stale: false,
      is_eligible_for_autofill: true,
      preferred_resume: true,
      block_reason: null,
      warnings: [],
    },
  ],
  sessions: [baseSession],
  active_session: baseSession,
};

describe("AutofillRunnerPanel P11.02", () => {
  it("requires per-field and document approval plus one-time token before autofill execution", async () => {
    const sessState = JSON.parse(JSON.stringify(baseSession)) as {
      status: string;
      has_active_token: boolean;
      token_consumed: boolean;
      populated_fields_count: number;
      fields: Array<Record<string, unknown>>;
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.includes("/api/v1/automation/autofill/workspace?application_id=1")) {
        return new Response(
          JSON.stringify({ ...baseWorkspace, sessions: [sessState], active_session: sessState }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/automation/autofill/sessions/91/fields") && method === "PATCH") {
        sessState.fields[0].approval_status = "approved";
        sessState.fields[0].approved_value = "vansh@dtu.example";
        return new Response(JSON.stringify(sessState), { status: 200 });
      }
      if (url.endsWith("/api/v1/automation/autofill/sessions/91/documents") && method === "PATCH") {
        sessState.fields[1].approval_status = "approved";
        sessState.fields[1].document_approval = {
          id: 3,
          session_id: 91,
          session_field_id: 1002,
          document_kind: "resume_tailored_version",
          source_record_id: 5,
          display_label: "Tailored Resume v2 (released)",
          original_filename: "tailored_resume.pdf",
          version_label: "v2",
          stored_rel_path: "Companies/Nimbus_AI/02_Resume/job_1_v2/tailored_resume.pdf",
          expected_sha256: "deadbeef12345678",
          verified_file_size_bytes: 10240,
          p705_status: "released",
          p704_qa_run_id: 7,
          p704_qa_status: "passed",
          qa_verified: true,
          is_stale: false,
          validation_warnings: [],
          approval_status: "approved",
          approved_at: "2026-12-11T07:05:00Z",
          upload_status: "pending",
          created_at: "2026-12-11T07:05:00Z",
          updated_at: "2026-12-11T07:05:00Z",
        };
        return new Response(JSON.stringify(sessState), { status: 200 });
      }
      if (url.endsWith("/api/v1/automation/autofill/sessions/91/approve") && method === "POST") {
        sessState.status = "approved";
        sessState.has_active_token = true;
        return new Response(
          JSON.stringify({
            session: sessState,
            approval_token: "onetime-token-1234567890",
            expires_at: "2026-12-11T07:20:00Z",
            binding_summary: {},
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/automation/autofill/sessions/91/execute") && method === "POST") {
        sessState.status = "filled_pending_review";
        sessState.token_consumed = true;
        sessState.populated_fields_count = 2;
        return new Response(JSON.stringify(sessState), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    render(<AutofillRunnerPanel applicationId={1} />);

    expect(await screen.findByText(/Human-Controlled Submission Boundary/i)).toBeInTheDocument();

    // Approve Email & Resume Document
    fireEvent.click(screen.getByRole("button", { name: /Approve Value/i }));
    await waitFor(() => expect(screen.getByText(/Approval: approved/i)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /Approve Verified Upload/i }));
    await waitFor(() => expect(screen.getByText(/Approved File:/i)).toBeInTheDocument());

    // Bind one-time token & run visible autofill
    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[0]);
    fireEvent.click(checkboxes[1]);
    fireEvent.click(screen.getByRole("button", { name: /Generate One-Time Approval Token/i }));

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Launch Visible Autofill/i })).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: /Launch Visible Autofill/i }));

    await waitFor(() => expect(screen.getByText(/FILLED_PENDING_REVIEW/i)).toBeInTheDocument());
  });
});
