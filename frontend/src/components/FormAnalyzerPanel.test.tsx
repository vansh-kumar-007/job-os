import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FormAnalyzerPanel } from "./FormAnalyzerPanel";

const jsonResp = (payload: unknown, status = 200) =>
  Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ "content-type": "application/json" }),
    text: async () => JSON.stringify(payload),
    json: async () => payload,
  });

const emptyWorkspace = {
  browser_availability: {
    playwright_installed: true,
    playwright_version: "1.65.3",
    playwright_browsers_path: "E:\\JobOS_Cache\\playwright",
    cached_chromium_available: false,
    chrome_path: "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    edge_path: "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    preferred_engine: "chrome",
    is_ready: true,
    missing_prerequisite: null,
    manual_setup_hint: null,
  },
  target_preview: {
    job_id: 5,
    application_id: null,
    job_title: "Backend Intern",
    company_name: "Acme AI",
    candidate_urls: [
      {
        url: "https://boards.greenhouse.io/acmeai/jobs/123",
        url_redacted: "https://boards.greenhouse.io/acmeai/jobs/123",
        source: "ats_posting_links (greenhouse)",
        provider_hint: "greenhouse",
      },
    ],
    recommended_url: "https://boards.greenhouse.io/acmeai/jobs/123",
    recommended_url_redacted: "https://boards.greenhouse.io/acmeai/jobs/123",
    hinted_platform: "greenhouse",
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
    read_only_notice: "Strictly READ-ONLY inspection.",
  },
  runs: [],
  snapshots: [],
  latest_snapshot: null,
  candidate_mapping_sources: [
    { entity: "candidate_profile", label: "Candidate Profile" },
    { entity: "sensitive_manual_only", label: "Sensitive / Manual Only" },
  ],
};

const sampleSnapshot = {
  id: 21,
  run_id: 31,
  job_id: 5,
  application_id: null,
  parent_snapshot_id: 20,
  snapshot_version: 2,
  platform: "greenhouse",
  platform_confidence: "high",
  is_supported: true,
  requires_manual_inspection: false,
  target_origin: "https://boards.greenhouse.io",
  target_url_redacted: "https://boards.greenhouse.io/acmeai/jobs/123",
  detected_step_label: null,
  has_uninspected_steps: false,
  schema_sha256: "deadbeef1234567890",
  analyzer_version: "p11_01_v1.0",
  review_status: "unreviewed",
  is_stale: false,
  stale_reason: null,
  total_fields: 2,
  required_fields_count: 1,
  optional_fields_count: 1,
  uncertain_required_count: 0,
  unmapped_fields_count: 0,
  requires_confirmation_count: 1,
  required_file_uploads_count: 0,
  unsupported_controls_count: 0,
  created_at: "2026-12-10T21:30:00Z",
  updated_at: "2026-12-10T21:30:00Z",
  detected_step_index: null,
  estimated_total_steps: null,
  uninspected_step_notes: [],
  warnings: ["Excluded 1 hidden form input(s) (e.g., CSRF/session tokens)."],
  detection_evidence: ["DOM contains Greenhouse form selectors (#application_form)."],
  summary_groups: { applicant_info: 1, work_authorization: 1 },
  diff_from_parent: {
    parent_snapshot_id: 20,
    parent_version: 1,
    schema_changed: true,
    added_fields: [{ stable_field_key: "visa", label: "Will you require sponsorship?" }],
    removed_fields: [],
    label_changes: [],
    required_changes: [],
    option_changes: [],
    validation_changes: [],
  },
  fields: [
    {
      id: 101,
      snapshot_id: 21,
      field_order: 1,
      stable_field_key: "first_name",
      canonical_field_type: "first_name",
      field_group: "applicant_info",
      label: "First Name",
      section_heading: "Personal",
      control_type: "text",
      required_status: "required",
      is_visible: true,
      is_multi_select: false,
      is_embedded_frame: false,
      conditional_visibility_hint: null,
      placeholder: null,
      aria_label: null,
      aria_description: null,
      min_length: null,
      max_length: 80,
      numeric_min: null,
      numeric_max: null,
      validation_pattern: null,
      accepted_file_types: [],
      file_max_size_hint: null,
      option_labels: [],
      platform_metadata: {},
      extraction_confidence: "high",
      warnings: [],
      requires_manual_review: false,
      mapping: {
        id: 501,
        snapshot_id: 21,
        field_id: 101,
        suggested_source_entity: "candidate_profile",
        suggested_source_field: "full_name",
        suggested_source_record_id: 1,
        suggested_source_label: "Candidate Profile -> full_name (first_name)",
        preview_value_hint: "Vansh",
        mapping_status: "medium_confidence",
        mapping_reason: "Split from verified single full_name field.",
        requires_manual_confirmation: false,
        is_sensitive_field: false,
        user_decision: "pending",
        user_source_entity: null,
        user_source_field: null,
        user_source_record_id: null,
        user_override_note: null,
        reviewed_at: null,
        created_at: "2026-12-10T21:30:00Z",
        updated_at: "2026-12-10T21:30:00Z",
      },
    },
    {
      id: 102,
      snapshot_id: 21,
      field_order: 2,
      stable_field_key: "visa",
      canonical_field_type: "sponsorship",
      field_group: "work_authorization",
      label: "Will you require sponsorship?",
      section_heading: null,
      control_type: "select",
      required_status: "optional",
      is_visible: true,
      is_multi_select: false,
      is_embedded_frame: false,
      conditional_visibility_hint: null,
      placeholder: null,
      aria_label: null,
      aria_description: null,
      min_length: null,
      max_length: null,
      numeric_min: null,
      numeric_max: null,
      validation_pattern: null,
      accepted_file_types: [],
      file_max_size_hint: null,
      option_labels: ["Yes", "No"],
      platform_metadata: {},
      extraction_confidence: "high",
      warnings: [],
      requires_manual_review: true,
      mapping: {
        id: 502,
        snapshot_id: 21,
        field_id: 102,
        suggested_source_entity: "sensitive_manual_only",
        suggested_source_field: null,
        suggested_source_record_id: null,
        suggested_source_label: "Sensitive / Employer-Specific Manual Answer Required",
        preview_value_hint: null,
        mapping_status: "requires_user_confirmation",
        mapping_reason: "Sponsorship answers are never inferred.",
        requires_manual_confirmation: true,
        is_sensitive_field: true,
        user_decision: "pending",
        user_source_entity: null,
        user_source_field: null,
        user_source_record_id: null,
        user_override_note: null,
        reviewed_at: null,
        created_at: "2026-12-10T21:30:00Z",
        updated_at: "2026-12-10T21:30:00Z",
      },
    },
  ],
  audit_logs: [],
  read_only_notice: "Strictly READ-ONLY inspection snapshot.",
};

describe("FormAnalyzerPanel P11.01", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("requires explicit confirmation before read-only scan, shows schema diff & sensitive guards, and supports mapping override + review", async () => {
    let analyzed = false;
    let reviewed = false;

    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/api/v1/automation/form-analyzer/workspace")) {
        return jsonResp({
          ...emptyWorkspace,
          snapshots: analyzed ? [{ ...sampleSnapshot, review_status: reviewed ? "reviewed" : "unreviewed" }] : [],
          latest_snapshot: analyzed ? { ...sampleSnapshot, review_status: reviewed ? "reviewed" : "unreviewed" } : null,
        });
      }
      if (url.endsWith("/api/v1/automation/form-analyzer/analyze") && init?.method === "POST") {
        analyzed = true;
        return jsonResp({
          run: {
            id: 31,
            job_id: 5,
            application_id: null,
            requested_url_redacted: "https://boards.greenhouse.io/acmeai/jobs/123",
            requested_origin: "https://boards.greenhouse.io",
            resolved_url_redacted: "https://boards.greenhouse.io/acmeai/jobs/123",
            resolved_origin: "https://boards.greenhouse.io",
            status: "succeeded",
            detected_platform: "greenhouse",
            platform_confidence: "high",
            is_supported: true,
            requires_manual_inspection: false,
            detection_evidence: [],
            browser_engine: "chrome",
            playwright_version: "1.65.3",
            blocked_reason: null,
            warnings: [],
            started_at: "2026-12-10T21:30:00Z",
            completed_at: "2026-12-10T21:30:01Z",
            duration_ms: 820,
          },
          snapshot: sampleSnapshot,
          notice: "Read-only snapshot v2 captured (2 field(s)). Zero values were filled or submitted.",
        });
      }
      if (url.includes("/fields/101/mapping") && init?.method === "PATCH") {
        return jsonResp({
          ...sampleSnapshot,
          fields: [
            {
              ...sampleSnapshot.fields[0],
              mapping: {
                ...sampleSnapshot.fields[0].mapping,
                user_decision: "confirmed",
              },
            },
            sampleSnapshot.fields[1],
          ],
        });
      }
      if (url.endsWith("/snapshots/21/review") && init?.method === "POST") {
        reviewed = true;
        return jsonResp({ ...sampleSnapshot, review_status: "reviewed" });
      }
      return jsonResp({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<FormAnalyzerPanel jobId={5} />);

    await screen.findByDisplayValue("https://boards.greenhouse.io/acmeai/jobs/123");
    expect(screen.getByText(/Strictly Read-Only · Zero Auto-Fill/i)).toBeInTheDocument();

    const startBtn = screen.getByRole("button", { name: /Start Read-Only Form Analysis/i });
    expect(startBtn).toBeDisabled();

    fireEvent.click(screen.getByLabelText(/Confirm Read-Only Browser Navigation/i));
    expect(startBtn).toBeEnabled();
    fireEvent.click(startBtn);

    await screen.findByText(/Schema Comparison vs Snapshot v1/i);
    expect(screen.getByText(/First Name/i)).toBeInTheDocument();
    expect(screen.getByText(/Sensitive \/ Employer-Specific Guard Active/i)).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /^Confirm$/i })[0]);
    await waitFor(() =>
      expect(screen.getByText(/Saved mapping review decision \('confirmed'\) for "First Name"/i)).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /Mark Snapshot Reviewed/i }));
    await waitFor(() =>
      expect(screen.getByText(/Snapshot v2 marked reviewed/i)).toBeInTheDocument(),
    );
  });
});
