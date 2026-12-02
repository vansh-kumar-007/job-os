import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AiAgentsPage } from "./AiAgentsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

const MOCK_PROVIDERS = [
  {
    provider_id: "deterministic",
    display_name: "Deterministic Python Engine",
    status: "available",
    enabled: true,
    configured: true,
    local_only: true,
    endpoint: "local-in-process",
    executable_found: true,
    service_running: true,
    selected_model: "rule-engine-v1",
    available_models: [],
    candidate_recommendations: [],
    free_tier_verified: true,
    last_verified_date: "2026-12-02",
    quota_status: {},
    privacy_warning: null,
    status_message: "Always active offline.",
    action_hint: null,
    credentials_present: false,
  },
  {
    provider_id: "ollama",
    display_name: "Local Ollama",
    status: "not_detected",
    enabled: true,
    configured: false,
    local_only: true,
    endpoint: "http://127.0.0.1:11434",
    executable_found: false,
    service_running: false,
    selected_model: null,
    available_models: [],
    candidate_recommendations: [
      {
        model_id: "qwen2.5:3b",
        display_name: "Qwen 2.5 3B",
        installed: false,
        running: false,
        size_bytes: 2000000000,
        parameter_size: "3B",
        quantization: "Q4_K_M",
        license_name: "Apache 2.0",
        free_tier_eligible: true,
        recommended_for_hardware: true,
        vram_estimate_gb: 2.4,
        ram_estimate_gb: 3.5,
        hardware_fit_note: "Fits 6 GB VRAM",
        notes: null,
      },
    ],
    free_tier_verified: true,
    last_verified_date: "2026-12-02",
    quota_status: {},
    privacy_warning: "Local inference only.",
    status_message: "Local Ollama daemon is not reachable at http://127.0.0.1:11434.",
    action_hint: "Install Ollama manually.",
    credentials_present: false,
  },
  {
    provider_id: "gemini_free",
    display_name: "Google Gemini API (Free Tier)",
    status: "disabled",
    enabled: false,
    configured: true,
    local_only: false,
    endpoint: "https://generativelanguage.googleapis.com/v1beta",
    executable_found: null,
    service_running: null,
    selected_model: "gemini-3.5-flash-lite",
    available_models: [],
    candidate_recommendations: [],
    free_tier_verified: true,
    last_verified_date: "2026-12-02",
    quota_status: { requests_today: 0 },
    privacy_warning: "Google AI Studio Free Tier Notice: inputs may be human-reviewed.",
    status_message: "Disabled by privacy default.",
    action_hint: "Opt in only if consenting.",
    credentials_present: true,
  },
];

describe("AiAgentsPage", () => {
  it("renders all 3 providers, privacy warning, task registry, tests connections, and previews PII redaction", async () => {
    let prefs = {
      default_policy: "LOCAL_FIRST",
      default_provider: "ollama",
      prefer_local_inference: true,
      allow_cloud_gemini: false,
      preferred_ollama_model: null,
      preferred_gemini_model: "gemini-3.5-flash-lite",
      allowed_providers_by_category: {},
      max_output_tokens: 1024,
      request_timeout_seconds: 45,
      max_retries: 1,
      allow_fallback_to_deterministic: true,
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url === "/api/v1/agents/providers/status" && method === "GET") {
        return new Response(JSON.stringify(MOCK_PROVIDERS), { status: 200 });
      }
      if (url === "/api/v1/agents/providers/preferences" && method === "GET") {
        return new Response(JSON.stringify(prefs), { status: 200 });
      }
      if (url === "/api/v1/agents/providers/preferences" && method === "PATCH") {
        const patch = JSON.parse(String(init?.body ?? "{}"));
        prefs = { ...prefs, ...patch };
        return new Response(JSON.stringify(prefs), { status: 200 });
      }
      if (url === "/api/v1/agents/providers/ollama/test" && method === "POST") {
        return new Response(
          JSON.stringify({
            provider_id: "ollama",
            success: false,
            status: "not_detected",
            latency_ms: 4,
            message: "Local Ollama daemon is not reachable at http://127.0.0.1:11434.",
            details: {},
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/agents/tasks" && method === "GET") {
        return new Response(
          JSON.stringify([
            {
              task_id: "assistant.career_draft",
              agent_name: "CentralOrchestrator",
              display_name: "Draft Career Reflection",
              description: "Drafts reflection",
              category: "career_recommendation",
              implemented: true,
              allowed_providers: ["ollama", "gemini_free"],
              preferred_provider: "ollama",
              default_policy: "LOCAL_FIRST",
              data_classification: "PERSONAL",
              required_permissions: ["read:profile"],
              requires_approval: true,
              max_execution_seconds: 45,
              max_retries: 1,
              max_output_tokens: 900,
              idempotent_by_key: true,
              modifies_app_data: false,
              input_schema_name: "CareerDraftTaskInput",
              output_schema_name: "TextSummaryOutput",
            },
            {
              task_id: "company_research.gather_public_brief",
              agent_name: "CompanyResearcher",
              display_name: "Company Research Brief",
              description: "Planned P6.03",
              category: "company_research",
              implemented: false,
              allowed_providers: ["ollama"],
              preferred_provider: "ollama",
              default_policy: "LOCAL_FIRST",
              data_classification: "PUBLIC",
              required_permissions: ["read:jobs"],
              requires_approval: false,
              max_execution_seconds: 30,
              max_retries: 1,
              max_output_tokens: 1024,
              idempotent_by_key: true,
              modifies_app_data: false,
              input_schema_name: "FuturePlaceholderInput",
              output_schema_name: "GenericStructuredResult",
            },
          ]),
          { status: 200 },
        );
      }
      if (url === "/api/v1/agents/privacy/policies" && method === "GET") {
        return new Response(
          JSON.stringify([
            {
              data_classification: "SECRET",
              description: "Credentials and keys",
              examples: ["GEMINI_API_KEY"],
              deterministic_allowed: false,
              ollama_allowed: false,
              gemini_free_policy: "NEVER transmitted.",
            },
          ]),
          { status: 200 },
        );
      }
      if (url === "/api/v1/agents/privacy/preview" && method === "POST") {
        return new Response(
          JSON.stringify({
            allowed: false,
            requires_user_approval: true,
            classification: "PERSONAL",
            classification_uncertain: false,
            privacy_gate_status: "redacted_awaiting_approval",
            block_reason: "External Gemini Free requires explicit single-request consent.",
            provider: "gemini_free",
            model_name: "gemini-3.5-flash-lite",
            payload_sha256: "abc",
            detections: [],
            redacted_fields: ["candidate_context.email", "candidate_context.university"],
            excluded_fields: [],
            sanitized_payload: {
              prompt_goal: "Polish intro paragraph",
              candidate_context: { full_name: "Candidate A", email: "[REDACTED]" },
            },
            provider_terms_notice: "Google AI Studio Free Tier Notice: inputs may be human-reviewed.",
            free_tier_status_note: "Free Tier",
            approval_token: "apr_tok",
            approval_expires_at: "2026-12-02T23:59:00Z",
            redaction_honesty_note: "Automated redaction cannot guarantee complete anonymization.",
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ error: { message: "Unhandled" } }), { status: 404 });
    });

    render(<AiAgentsPage />);
    await screen.findByRole("heading", { name: "Deterministic Python Engine" });
    expect(screen.getByRole("heading", { name: "Local Ollama" })).toBeTruthy();
    expect(
      screen.getByRole("heading", { name: "Google Gemini API (Free Tier)" }),
    ).toBeTruthy();
    expect(screen.getByText(/Free-Tier Data Privacy Warning/i)).toBeTruthy();
    expect(screen.getByText("Implemented")).toBeTruthy();
    expect(screen.getByText("Planned")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Test Local Ollama/i }));
    await screen.findByText(/Connection test/i);

    fireEvent.click(screen.getByRole("button", { name: /Cloud Gemini: OFF/i }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Cloud Gemini Opt-In: ON/i })).toBeTruthy(),
    );

    fireEvent.click(screen.getByRole("button", { name: /Preview Privacy & Redaction/i }));
    await screen.findByText(/Explicit Single-Use Approval Required/i);
    expect(screen.getByText(/candidate_context.email/)).toBeTruthy();
  });
});
