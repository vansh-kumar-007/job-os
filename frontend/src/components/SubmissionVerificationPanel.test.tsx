import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SubmissionVerificationPanel } from "./SubmissionVerificationPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

const mockPreSummary = {
  application_id: 1,
  job_id: 1,
  job_title: "Backend Engineer",
  company_name: "Nimbus AI",
  platform: "greenhouse",
  target_url_redacted: "https://boards.greenhouse.io/nimbus/jobs/101",
  autofill_session_id: 91,
  approved_documents: [
    {
      filename: "tailored_resume.pdf",
      version: "v1",
      sha256_prefix: "deadbeef1234",
      p704_qa_status: "passed",
      upload_status: "uploaded",
    },
  ],
  populated_fields: [{ label: "Email", required_status: "required", execution_status: "filled" }],
  manual_or_left_fields: [],
  legal_or_sensitive_fields: [{ label: "I certify", required_status: "required", execution_status: "manual_required" }],
  warnings: [],
  duplicate_detected: false,
  existing_verification_state: null,
  existing_application_status: "shortlisted",
  duplicate_warning: null,
};

const baseVer = {
  id: 301,
  application_id: 1,
  job_id: 1,
  autofill_session_id: 91,
  snapshot_id: 12,
  platform: "greenhouse",
  target_origin: "https://boards.greenhouse.io",
  confirmation_url_redacted: null,
  verification_state: "not_submitted",
  user_confirmed_submitted: false,
  submission_observed_flag: false,
  submission_http_status: null,
  employer_confirmation_detected: false,
  user_manually_verified: false,
  pre_submit_review_confirmed: true,
  pre_submit_summary: mockPreSummary,
  confirmation_id: null,
  confirmation_id_status: "not_detected",
  confirmation_id_source: null,
  confirmation_id_confidence: "none",
  evidence_signals: [],
  warnings: [],
  failure_or_unknown_reason: null,
  duplicate_override_confirmed: false,
  duplicate_override_reason: null,
  application_updated: false,
  created_at: "2026-12-11T07:10:00Z",
  updated_at: "2026-12-11T07:10:00Z",
  proofs: [],
  events: [],
};

describe("SubmissionVerificationPanel P11.03", () => {
  it("runs pre-submit checklist, handoff, confirmation ID verify, and proof preview approval", async () => {
    let verState: Record<string, unknown> | null = null;
    const appUpdatedCb = vi.fn();

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.includes("/api/v1/automation/submissions/workspace?application_id=1")) {
        return new Response(
          JSON.stringify({
            application_id: 1,
            job_id: 1,
            current_application_status: "shortlisted",
            browser_live_for_active_session: true,
            duplicate_submitted_exists: false,
            unknown_submission_exists: false,
            retry_block_warning: null,
            verifications: verState ? [verState] : [],
            latest_verification: verState,
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/automation/submissions/pre-submit-review") && method === "POST") {
        return new Response(JSON.stringify(mockPreSummary), { status: 200 });
      }
      if (url.endsWith("/api/v1/automation/submissions/handoff") && method === "POST") {
        verState = structuredClone(baseVer);
        return new Response(JSON.stringify(verState), { status: 200 });
      }
      if (url.endsWith("/api/v1/automation/submissions/301/verify-browser") && method === "POST") {
        verState = {
          ...structuredClone(baseVer),
          verification_state: "verified_submitted",
          user_confirmed_submitted: true,
          submission_observed_flag: true,
          submission_http_status: 200,
          employer_confirmation_detected: true,
          confirmation_id: "GH-CONF-94821",
          confirmation_id_status: "detected",
          application_updated: true,
          proofs: [
            {
              id: 501,
              application_id: 1,
              verification_id: 301,
              platform: "greenhouse",
              capture_mode: "targeted_region",
              preview_rel_path: "Applications/Application_History/app_1_proofs/prev.png",
              saved_rel_path: null,
              image_url: "/api/v1/automation/submissions/proofs/501/image",
              screenshot_sha256: "deadbeef12345678",
              file_size_bytes: 20480,
              redaction_status: "cropped_confirmation_only",
              user_approved: false,
              user_rejected: false,
              approved_at: null,
              capture_notes: null,
              captured_at: "2026-12-11T07:12:00Z",
              created_at: "2026-12-11T07:12:00Z",
            },
          ],
        };
        return new Response(JSON.stringify(verState), { status: 200 });
      }
      if (url.endsWith("/api/v1/automation/submissions/proofs/501/approve") && method === "POST") {
        const proofs = verState!.proofs as Array<Record<string, unknown>>;
        proofs[0].user_approved = true;
        proofs[0].saved_rel_path = "Companies/Nimbus_AI/07_Application/proof_app1_v301_p501.png";
        return new Response(JSON.stringify(verState), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    render(<SubmissionVerificationPanel applicationId={1} onApplicationUpdated={appUpdatedCb} />);

    // Step 6: Load pre-submit checklist & confirm handoff
    fireEvent.click(await screen.findByRole("button", { name: /Load Pre-Submission Checklist/i }));
    await waitFor(() => expect(screen.getByText(/Pre-Submission Review: Backend Engineer/i)).toBeInTheDocument());

    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[0]);
    fireEvent.click(screen.getByRole("button", { name: /Confirm Review & Hand Off for Manual Submit/i }));

    await waitFor(() => expect(screen.getByText(/Verification #301/i)).toBeInTheDocument());

    // Step 7: Verify post-submit browser confirmation
    const allCheckboxes2 = screen.getAllByRole("checkbox");
    fireEvent.click(allCheckboxes2[2]); // I clicked Submit manually
    fireEvent.click(allCheckboxes2[3]); // Move Application lifecycle to 'Applied'
    fireEvent.click(screen.getByRole("button", { name: /Verify Browser Confirmation & Capture Preview/i }));

    await waitFor(() => expect(screen.getByText("VERIFIED_SUBMITTED")).toBeInTheDocument());
    expect(screen.getByText(/GH-CONF-94821/i)).toBeInTheDocument();
    expect(appUpdatedCb).toHaveBeenCalled();

    // Step 8: Approve targeted screenshot proof permanently
    fireEvent.click(screen.getByRole("button", { name: /Approve & Save Proof Permanently/i }));
    await waitFor(() => expect(screen.getByText(/APPROVED & SAVED/i)).toBeInTheDocument());
  });
});
