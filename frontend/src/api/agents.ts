import { apiFetch } from "./client";

export type ProviderId = "deterministic" | "ollama" | "gemini_free";
export type ExecutionPolicy =
  | "DETERMINISTIC_ONLY"
  | "LOCAL_FIRST"
  | "CLOUD_WITH_EXPLICIT_APPROVAL";
export type DataClassification = "PUBLIC" | "PERSONAL" | "CONFIDENTIAL" | "SECRET";
export type RunStatus =
  | "queued"
  | "running"
  | "awaiting_approval"
  | "succeeded"
  | "failed"
  | "cancelled"
  | "interrupted"
  | "blocked_by_privacy"
  | "provider_unavailable"
  | "quota_exhausted";

export interface ProviderModelInfo {
  model_id: string;
  display_name: string;
  installed: boolean;
  running: boolean;
  size_bytes: number | null;
  parameter_size: string | null;
  quantization: string | null;
  license_name: string;
  free_tier_eligible: boolean;
  recommended_for_hardware: boolean;
  vram_estimate_gb: number | null;
  ram_estimate_gb: number | null;
  hardware_fit_note: string | null;
  notes: string | null;
}

export interface ProviderStatus {
  provider_id: ProviderId;
  display_name: string;
  status: "available" | "not_detected" | "disabled" | "misconfigured" | "quota_exhausted" | "error";
  enabled: boolean;
  configured: boolean;
  local_only: boolean;
  endpoint: string | null;
  executable_found: boolean | null;
  service_running: boolean | null;
  selected_model: string | null;
  available_models: ProviderModelInfo[];
  candidate_recommendations: ProviderModelInfo[];
  free_tier_verified: boolean;
  last_verified_date: string;
  quota_status: Record<string, unknown>;
  privacy_warning: string | null;
  status_message: string;
  action_hint: string | null;
  credentials_present: boolean | null;
}

export interface ProviderTestResponse {
  provider_id: ProviderId;
  success: boolean;
  status: string;
  latency_ms: number;
  message: string;
  details: Record<string, unknown>;
}

export interface AIProviderPreferences {
  default_policy: ExecutionPolicy;
  default_provider: ProviderId;
  prefer_local_inference: boolean;
  allow_cloud_gemini: boolean;
  preferred_ollama_model: string | null;
  preferred_gemini_model: string;
  allowed_providers_by_category: Record<string, ProviderId[]>;
  max_output_tokens: number;
  request_timeout_seconds: number;
  max_retries: number;
  allow_fallback_to_deterministic: boolean;
}

export interface TaskDefinitionItem {
  task_id: string;
  agent_name: string;
  display_name: string;
  description: string;
  category: string;
  implemented: boolean;
  allowed_providers: ProviderId[];
  preferred_provider: ProviderId;
  default_policy: ExecutionPolicy;
  data_classification: DataClassification;
  required_permissions: string[];
  requires_approval: boolean;
  max_execution_seconds: number;
  max_retries: number;
  max_output_tokens: number;
  idempotent_by_key: boolean;
  modifies_app_data: boolean;
  input_schema_name: string;
  output_schema_name: string;
}

export interface AgentRunEventItem {
  id: number;
  run_id: number;
  event_type: string;
  previous_status: string | null;
  new_status: RunStatus;
  occurred_at: string;
  actor: string;
  provider: string | null;
  model_name: string | null;
  safe_details: Record<string, unknown>;
  error_code: string | null;
  safe_error_summary: string | null;
}

export interface ApprovalRequestSummary {
  id: number;
  run_id: number | null;
  approval_token: string;
  task_id: string;
  provider: ProviderId;
  model_name: string | null;
  payload_sha256: string;
  original_data_classification: DataClassification;
  redacted_fields: string[];
  excluded_fields: string[];
  sanitized_payload: Record<string, unknown>;
  provider_terms_notice: string;
  status: string;
  created_at: string;
  expires_at: string;
}

export interface AgentRunItem {
  id: number;
  task_id: string;
  agent_name: string;
  task_category: string;
  requested_operation: string;
  provider: ProviderId | null;
  model_name: string | null;
  execution_policy: ExecutionPolicy;
  execution_mode: "sync" | "async";
  status: RunStatus;
  priority: number;
  input_refs: Record<string, unknown>;
  output_ref: string | null;
  redacted_input_summary: string | null;
  output_summary: string | null;
  result_payload: Record<string, unknown> | null;
  data_classification: DataClassification;
  approval_status: string;
  privacy_gate_status: string;
  token_usage: Record<string, unknown>;
  retry_count: number;
  error_code: string | null;
  safe_error_summary: string | null;
  parent_run_id: number | null;
  idempotency_key: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  updated_at: string;
}

export interface AgentRunDetail extends AgentRunItem {
  events: AgentRunEventItem[];
  pending_approval: ApprovalRequestSummary | null;
}

export interface PrivacyPolicyRule {
  data_classification: DataClassification;
  description: string;
  examples: string[];
  deterministic_allowed: boolean;
  ollama_allowed: boolean;
  gemini_free_policy: string;
}

export interface PrivacyPreviewResponse {
  allowed: boolean;
  requires_user_approval: boolean;
  classification: DataClassification;
  classification_uncertain: boolean;
  privacy_gate_status: string;
  block_reason: string | null;
  provider: ProviderId;
  model_name: string | null;
  payload_sha256: string;
  detections: Array<{
    field_path: string;
    category: DataClassification;
    detector: string;
    action_taken: string;
    reason: string;
  }>;
  redacted_fields: string[];
  excluded_fields: string[];
  sanitized_payload: Record<string, unknown>;
  provider_terms_notice: string;
  free_tier_status_note: string;
  approval_token: string | null;
  approval_expires_at: string | null;
  redaction_honesty_note: string;
}

export function fetchProviderStatuses(): Promise<ProviderStatus[]> {
  return apiFetch<ProviderStatus[]>("/agents/providers/status");
}

export function testProviderConnection(provider: ProviderId): Promise<ProviderTestResponse> {
  return apiFetch<ProviderTestResponse>(`/agents/providers/${provider}/test`, {
    method: "POST",
  });
}

export function fetchAiPreferences(): Promise<AIProviderPreferences> {
  return apiFetch<AIProviderPreferences>("/agents/providers/preferences");
}

export function updateAiPreferences(
  patch: Partial<AIProviderPreferences>,
): Promise<AIProviderPreferences> {
  return apiFetch<AIProviderPreferences>("/agents/providers/preferences", {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function fetchRegisteredTasks(): Promise<TaskDefinitionItem[]> {
  return apiFetch<TaskDefinitionItem[]>("/agents/tasks");
}

export function fetchPrivacyPolicies(): Promise<PrivacyPolicyRule[]> {
  return apiFetch<PrivacyPolicyRule[]>("/agents/privacy/policies");
}

export function previewPrivacy(payload: {
  task_id: string;
  provider: ProviderId;
  model_name?: string;
  payload: Record<string, unknown>;
}): Promise<PrivacyPreviewResponse> {
  return apiFetch<PrivacyPreviewResponse>("/agents/privacy/preview", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function submitAgentRun(payload: {
  task_id: string;
  payload: Record<string, unknown>;
  execution_mode?: "sync" | "async";
  execution_policy?: ExecutionPolicy;
  requested_provider?: ProviderId;
  model_name?: string;
  approval_token?: string;
}): Promise<AgentRunDetail> {
  return apiFetch<AgentRunDetail>("/agents/runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listAgentRuns(params?: {
  status?: string;
  agent_name?: string;
  task_id?: string;
  provider?: string;
  limit?: number;
}): Promise<AgentRunItem[]> {
  const sp = new URLSearchParams();
  if (params?.status) sp.set("status", params.status);
  if (params?.agent_name) sp.set("agent_name", params.agent_name);
  if (params?.task_id) sp.set("task_id", params.task_id);
  if (params?.provider) sp.set("provider", params.provider);
  if (params?.limit) sp.set("limit", String(params.limit));
  const qs = sp.toString();
  return apiFetch<AgentRunItem[]>(`/agents/runs${qs ? `?${qs}` : ""}`);
}

export function fetchAgentRunDetail(runId: number): Promise<AgentRunDetail> {
  return apiFetch<AgentRunDetail>(`/agents/runs/${runId}`);
}

export function approveAgentRun(
  runId: number,
  payload: {
    approval_token: string;
    note?: string;
    confirm_external_data_warning?: boolean;
  },
): Promise<AgentRunDetail> {
  return apiFetch<AgentRunDetail>(`/agents/runs/${runId}/approve`, {
    method: "POST",
    body: JSON.stringify({
      confirm_external_data_warning: true,
      ...payload,
    }),
  });
}

export function rejectAgentRun(runId: number, reason?: string): Promise<AgentRunDetail> {
  return apiFetch<AgentRunDetail>(`/agents/runs/${runId}/reject`, {
    method: "POST",
    body: JSON.stringify({ reason: reason ?? "Rejected by user" }),
  });
}

export function cancelAgentRun(runId: number): Promise<AgentRunDetail> {
  return apiFetch<AgentRunDetail>(`/agents/runs/${runId}/cancel`, {
    method: "POST",
  });
}
