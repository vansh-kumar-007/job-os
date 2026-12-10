"""Pydantic schemas for P6.01 Central Agent Orchestrator, Execution Ledger, Providers & Privacy Gate."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

ProviderId = Literal["deterministic", "ollama", "gemini_free"]
ExecutionPolicy = Literal["DETERMINISTIC_ONLY", "LOCAL_FIRST", "CLOUD_WITH_EXPLICIT_APPROVAL"]
ExecutionMode = Literal["sync", "async"]
DataClassification = Literal["PUBLIC", "PERSONAL", "CONFIDENTIAL", "SECRET"]

RunStatus = Literal[
    "queued",
    "running",
    "awaiting_approval",
    "succeeded",
    "failed",
    "cancelled",
    "interrupted",
    "blocked_by_privacy",
    "provider_unavailable",
    "quota_exhausted",
]
ApprovalStatus = Literal["not_required", "pending", "approved", "rejected", "expired"]
PrivacyGateStatus = Literal[
    "not_evaluated",
    "passed",
    "redacted_awaiting_approval",
    "blocked_secret",
    "blocked_uncertain",
    "blocked_policy",
]

TaskCategory = Literal[
    "company_research",
    "jd_analysis",
    "resume_intelligence",
    "github_analysis",
    "project_ranking",
    "interview_prep",
    "learning_plan",
    "career_recommendation",
    "outreach",
    "job_evaluation",
    "ollama_benchmark",
    "resource_management",
    "system_test",
]


class TaskDefinitionResponse(BaseModel):
    task_id: str
    agent_name: str
    display_name: str
    description: str
    category: TaskCategory
    implemented: bool
    allowed_providers: list[ProviderId]
    preferred_provider: ProviderId
    default_policy: ExecutionPolicy
    data_classification: DataClassification
    required_permissions: list[str]
    requires_approval: bool
    max_execution_seconds: int
    max_retries: int
    max_output_tokens: int
    idempotent_by_key: bool
    modifies_app_data: bool
    input_schema_name: str
    output_schema_name: str


class AgentRunCreateRequest(BaseModel):
    task_id: str = Field(..., min_length=2, max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)
    execution_mode: ExecutionMode = "sync"
    execution_policy: ExecutionPolicy | None = None
    requested_provider: ProviderId | None = None
    model_name: str | None = Field(default=None, max_length=120)
    priority: int = Field(default=5, ge=1, le=10)
    idempotency_key: str | None = Field(default=None, max_length=160)
    parent_run_id: int | None = Field(default=None, ge=1)
    approval_token: str | None = Field(default=None, max_length=160)
    sanitized_payload_override: dict[str, Any] | None = None

    @field_validator("task_id", "model_name", "idempotency_key", "approval_token", mode="before")
    @classmethod
    def _clean_opt(cls, value: Any) -> Any:
        if isinstance(value, str):
            return clean_optional_str(value)
        return value


class AgentRunApprovalRequest(BaseModel):
    approval_token: str = Field(..., min_length=8, max_length=160)
    note: str | None = Field(default=None, max_length=500)
    sanitized_payload_override: dict[str, Any] | None = None
    confirm_external_data_warning: bool = True

    @field_validator("note", mode="before")
    @classmethod
    def _clean_note(cls, value: Any) -> Any:
        return clean_optional_str(value) if isinstance(value, str) else value


class AgentRunRejectRequest(BaseModel):
    approval_token: str | None = Field(default=None, max_length=160)
    reason: str | None = Field(default=None, max_length=500)


class ApprovalRequestSummary(BaseModel):
    id: int
    run_id: int | None = None
    approval_token: str
    task_id: str
    provider: ProviderId
    model_name: str | None = None
    payload_sha256: str
    original_data_classification: DataClassification
    redacted_fields: list[str] = Field(default_factory=list)
    excluded_fields: list[str] = Field(default_factory=list)
    sanitized_payload: dict[str, Any] = Field(default_factory=dict)
    provider_terms_notice: str
    status: Literal["pending", "approved", "rejected", "consumed", "expired", "invalidated"]
    created_at: str
    expires_at: str
    decided_at: str | None = None
    consumed_at: str | None = None
    decision_note: str | None = None


class AgentRunEventResponse(BaseModel):
    id: int
    run_id: int
    event_type: str
    previous_status: str | None = None
    new_status: RunStatus
    occurred_at: str
    actor: str
    provider: str | None = None
    model_name: str | None = None
    safe_details: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    safe_error_summary: str | None = None


class AgentRunResponse(BaseModel):
    id: int
    task_id: str
    agent_name: str
    task_category: str
    requested_operation: str
    provider: ProviderId | None = None
    model_name: str | None = None
    execution_policy: ExecutionPolicy
    execution_mode: ExecutionMode
    status: RunStatus
    priority: int
    input_refs: dict[str, Any] = Field(default_factory=dict)
    output_ref: str | None = None
    redacted_input_summary: str | None = None
    output_summary: str | None = None
    result_payload: dict[str, Any] | None = None
    data_classification: DataClassification
    approval_status: ApprovalStatus
    privacy_gate_status: PrivacyGateStatus
    token_usage: dict[str, Any] = Field(default_factory=dict)
    retry_count: int
    error_code: str | None = None
    safe_error_summary: str | None = None
    parent_run_id: int | None = None
    idempotency_key: str | None = None
    created_at: str
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: int | None = None
    updated_at: str


class AgentRunDetailResponse(AgentRunResponse):
    events: list[AgentRunEventResponse] = Field(default_factory=list)
    pending_approval: ApprovalRequestSummary | None = None


class PrivacyPreviewRequest(BaseModel):
    task_id: str = Field(..., min_length=2, max_length=120)
    provider: ProviderId = "gemini_free"
    model_name: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    run_id: int | None = Field(default=None, ge=1)


class PrivacyDetectionItem(BaseModel):
    field_path: str
    category: DataClassification
    detector: str
    action_taken: Literal["kept", "redacted", "generalized", "excluded", "blocked"]
    reason: str


class PrivacyPreviewResponse(BaseModel):
    allowed: bool
    requires_user_approval: bool
    classification: DataClassification
    classification_uncertain: bool
    privacy_gate_status: PrivacyGateStatus
    block_reason: str | None = None
    provider: ProviderId
    model_name: str | None = None
    payload_sha256: str
    detections: list[PrivacyDetectionItem] = Field(default_factory=list)
    redacted_fields: list[str] = Field(default_factory=list)
    excluded_fields: list[str] = Field(default_factory=list)
    sanitized_payload: dict[str, Any] = Field(default_factory=dict)
    provider_terms_notice: str
    free_tier_status_note: str
    approval_token: str | None = None
    approval_expires_at: str | None = None
    redaction_honesty_note: str


class PrivacyPolicyRuleResponse(BaseModel):
    data_classification: DataClassification
    description: str
    examples: list[str]
    deterministic_allowed: bool
    ollama_allowed: bool
    gemini_free_policy: str


class ProviderModelInfo(BaseModel):
    model_id: str
    display_name: str
    installed: bool = False
    running: bool = False
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    license_name: str
    free_tier_eligible: bool = True
    recommended_for_hardware: bool = False
    vram_estimate_gb: float | None = None
    ram_estimate_gb: float | None = None
    hardware_fit_note: str | None = None
    notes: str | None = None


class ProviderStatusResponse(BaseModel):
    provider_id: ProviderId
    display_name: str
    status: Literal["available", "not_detected", "disabled", "misconfigured", "quota_exhausted", "error"]
    enabled: bool
    configured: bool
    local_only: bool
    endpoint: str | None = None
    executable_found: bool | None = None
    service_running: bool | None = None
    selected_model: str | None = None
    available_models: list[ProviderModelInfo] = Field(default_factory=list)
    candidate_recommendations: list[ProviderModelInfo] = Field(default_factory=list)
    free_tier_verified: bool
    last_verified_date: str
    quota_status: dict[str, Any] = Field(default_factory=dict)
    privacy_warning: str | None = None
    status_message: str
    action_hint: str | None = None
    credentials_present: bool | None = None


class ProviderTestResponse(BaseModel):
    provider_id: ProviderId
    success: bool
    status: str
    latency_ms: int
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class AIProviderPreferences(BaseModel):
    default_policy: ExecutionPolicy = "LOCAL_FIRST"
    default_provider: ProviderId = "ollama"
    prefer_local_inference: bool = True
    allow_cloud_gemini: bool = False
    preferred_ollama_model: str | None = None
    preferred_gemini_model: str = "gemini-3.5-flash-lite"
    allowed_providers_by_category: dict[str, list[ProviderId]] = Field(default_factory=dict)
    max_output_tokens: int = Field(default=1024, ge=64, le=8192)
    request_timeout_seconds: int = Field(default=45, ge=5, le=180)
    max_retries: int = Field(default=1, ge=0, le=3)
    allow_fallback_to_deterministic: bool = True


class AIProviderPreferencesUpdate(BaseModel):
    default_policy: ExecutionPolicy | None = None
    default_provider: ProviderId | None = None
    prefer_local_inference: bool | None = None
    allow_cloud_gemini: bool | None = None
    preferred_ollama_model: str | None = Field(default=None, max_length=120)
    preferred_gemini_model: str | None = Field(default=None, max_length=120)
    allowed_providers_by_category: dict[str, list[ProviderId]] | None = None
    max_output_tokens: int | None = Field(default=None, ge=64, le=8192)
    request_timeout_seconds: int | None = Field(default=None, ge=5, le=180)
    max_retries: int | None = Field(default=None, ge=0, le=3)
    allow_fallback_to_deterministic: bool | None = None
