import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AgentActivityPage } from "./AgentActivityPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("AgentActivityPage", () => {
  it("lists real agent_runs, inspects privacy approval details, and executes once when approved", async () => {
    let runStatus = "awaiting_approval";

    const buildRunSummary = () => ({
      id: 42,
      task_id: "assistant.career_draft",
      agent_name: "CentralOrchestrator",
      task_category: "career_recommendation",
      requested_operation: "Draft Career Reflection",
      provider: "gemini_free",
      model_name: "gemini-3.5-flash-lite",
      execution_policy: "CLOUD_WITH_EXPLICIT_APPROVAL",
      execution_mode: "sync",
      status: runStatus,
      priority: 5,
      input_refs: {},
      output_ref: null,
      redacted_input_summary: "Draft Career Reflection (PERSONAL)",
      output_summary: runStatus === "succeeded" ? "Redacted draft completed." : null,
      result_payload: null,
      data_classification: "PERSONAL",
      approval_status: runStatus === "succeeded" ? "approved" : "pending",
      privacy_gate_status: "redacted_awaiting_approval",
      token_usage: {},
      retry_count: 0,
      error_code: null,
      safe_error_summary: null,
      parent_run_id: null,
      idempotency_key: null,
      created_at: "2026-12-02T18:00:00Z",
      started_at: null,
      completed_at: null,
      duration_ms: runStatus === "succeeded" ? 120 : null,
      updated_at: "2026-12-02T18:00:00Z",
    });

    const buildDetail = () => ({
      ...buildRunSummary(),
      events: [
        {
          id: 1,
          run_id: 42,
          event_type: "run_created",
          previous_status: null,
          new_status: "awaiting_approval",
          occurred_at: "2026-12-02T18:00:00Z",
          actor: "orchestrator",
          provider: "gemini_free",
          model_name: "gemini-3.5-flash-lite",
          safe_details: {},
          error_code: null,
          safe_error_summary: null,
        },
        ...(runStatus === "succeeded"
          ? [
              {
                id: 2,
                run_id: 42,
                event_type: "execution_succeeded",
                previous_status: "running",
                new_status: "succeeded",
                occurred_at: "2026-12-02T18:01:00Z",
                actor: "orchestrator",
                provider: "gemini_free",
                model_name: "gemini-3.5-flash-lite",
                safe_details: {},
                error_code: null,
                safe_error_summary: null,
              },
            ]
          : []),
      ],
      pending_approval:
        runStatus === "awaiting_approval"
          ? {
              id: 5,
              run_id: 42,
              approval_token: "apr_single_use_xyz",
              task_id: "assistant.career_draft",
              provider: "gemini_free",
              model_name: "gemini-3.5-flash-lite",
              payload_sha256: "hash123",
              original_data_classification: "PERSONAL",
              redacted_fields: ["email"],
              excluded_fields: ["resume_text"],
              sanitized_payload: { email: "[REDACTED]" },
              provider_terms_notice: "Google AI Studio Free Tier Notice: prompts may be human-reviewed.",
              status: "pending",
              created_at: "2026-12-02T18:00:00Z",
              expires_at: "2026-12-02T18:15:00Z",
            }
          : null,
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url.startsWith("/api/v1/agents/runs?") && method === "GET") {
        return new Response(JSON.stringify([buildRunSummary()]), { status: 200 });
      }
      if (url === "/api/v1/agents/runs/42" && method === "GET") {
        return new Response(JSON.stringify(buildDetail()), { status: 200 });
      }
      if (url === "/api/v1/agents/runs/42/approve" && method === "POST") {
        runStatus = "succeeded";
        return new Response(JSON.stringify(buildDetail()), { status: 200 });
      }
      return new Response(JSON.stringify({ error: { message: "Unhandled" } }), { status: 404 });
    });

    render(<AgentActivityPage />);
    await screen.findByText(/Draft Career Reflection/i);

    fireEvent.click(screen.getByRole("button", { name: /Inspect Events & Privacy/i }));
    await screen.findByText(/External Cloud Approval Required Before Transmission/i);

    const approveBtn = screen.getByRole("button", { name: /Approve This Request Once/i });
    expect(approveBtn).toBeDisabled();

    fireEvent.click(screen.getByRole("checkbox"));
    expect(approveBtn).not.toBeDisabled();

    fireEvent.click(approveBtn);
    await waitFor(() => expect(screen.getByText(/approved once and executed \(succeeded\)/i)).toBeTruthy());
    expect(screen.getByText(/execution_succeeded/)).toBeTruthy();
  });
});
