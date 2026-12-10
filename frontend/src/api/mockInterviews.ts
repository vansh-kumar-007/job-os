import { apiFetch } from "./client";

export type InterviewMode =
  | "technical_fundamentals"
  | "dsa"
  | "python"
  | "sql"
  | "ml"
  | "hr_behavioral"
  | "mixed_technical"
  | "project_deep_dive";

export type QuestionCategory =
  | "technical"
  | "dsa"
  | "python"
  | "sql"
  | "ml"
  | "hr"
  | "project_deep_dive";

export type DifficultyLevel = "beginner" | "intermediate" | "advanced";
export type InterviewStyle = "supportive" | "professional" | "challenging";
export type ExpectedAnswerFormat =
  | "text"
  | "code_dsa"
  | "code_python"
  | "code_sql"
  | "structured_ml"
  | "star_hr"
  | "structured_technical";

export type SessionStatus = "in_progress" | "paused" | "completed" | "abandoned";
export type SessionQuestionState = "pending" | "active" | "answered" | "skipped";
export type EvaluationSource =
  | "deterministic"
  | "local_llm"
  | "cloud_llm_with_consent"
  | "self_review"
  | "not_evaluated";
export type WeakTopicClassification =
  | "weak"
  | "developing"
  | "strong"
  | "insufficient_samples";
export type WeakTopicUserStatus =
  | "active"
  | "priority_flagged"
  | "dismissed"
  | "resolved";

export interface RubricDimensionScore {
  dimension_key: string;
  label: string;
  weight: number;
  score_0_to_5: number;
  weighted_points: number;
  rationale: string;
}

export interface IdealAnswerReveal {
  session_id: number;
  session_question_id: number;
  question_order: number;
  category: QuestionCategory;
  topic: string;
  summary: string | null;
  structure: string[];
  reference_code: string | null;
  edge_cases: string[];
  key_concepts: string[];
  common_mistakes: string[];
  evidence_refs: Record<string, unknown>[];
  truthfulness_note: string | null;
  revealed_at: string;
  reference_useful: boolean | null;
}

export interface MockInterviewEvaluation {
  id: number;
  session_id: number;
  session_question_id: number;
  answer_id: number;
  rubric_version: string;
  category: QuestionCategory;
  evaluation_source: EvaluationSource;
  is_estimate_disclaimer: string;
  model_name: string | null;
  agent_run_id: number | null;
  overall_score_pct: number | null;
  weighted_score_0_to_5: number | null;
  dimension_scores: RubricDimensionScore[];
  strengths: string[];
  missing_concepts: string[];
  misconceptions: string[];
  improvements: string[];
  better_structure_hint: string | null;
  follow_up_questions: string[];
  reference_revealed: boolean;
  reference_revealed_at: string | null;
  reference_useful: boolean | null;
  evaluator_confidence: "high" | "medium" | "low";
  limitation_note: string | null;
  evaluated_revision_number: number;
  revealed_reference: IdealAnswerReveal | null;
  created_at: string;
  updated_at: string;
}

export interface QuestionBankItem {
  id: number;
  question_key: string;
  version_number: number;
  category: QuestionCategory;
  topic: string;
  canonical_skill_key: string | null;
  difficulty: DifficultyLevel;
  question_type: string;
  expected_answer_format: ExpectedAnswerFormat;
  question_text: string;
  constraints_text: string | null;
  provenance: string;
  skill_tags: string[];
  has_reference_answer: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface MockInterviewAnswerRevision {
  id: number;
  revision_number: number;
  answer_text: string;
  revision_reason: string | null;
  created_at: string;
}

export interface MockInterviewAnswer {
  id: number;
  session_id: number;
  session_question_id: number;
  original_answer_text: string;
  current_answer_text: string;
  answer_format: ExpectedAnswerFormat;
  user_notes: string | null;
  revision_count: number;
  revisions: MockInterviewAnswerRevision[];
  submitted_at: string;
  updated_at: string;
}

export interface MockInterviewQuestionPublic {
  id: number;
  session_id: number;
  question_order: number;
  category: QuestionCategory;
  topic: string;
  canonical_skill_key: string | null;
  difficulty: DifficultyLevel;
  question_type: string;
  expected_answer_format: ExpectedAnswerFormat;
  question_text: string;
  constraints_text: string | null;
  selection_reason: string | null;
  style_cue: string;
  state: SessionQuestionState;
  presented_at: string | null;
  answered_at: string | null;
  skipped_at: string | null;
  answer: MockInterviewAnswer | null;
  evaluation?: MockInterviewEvaluation | null;
}

export interface MockInterviewAuditLog {
  id: number;
  session_id: number;
  session_question_id: number | null;
  action: string;
  actor: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface MockInterviewSessionSummary {
  id: number;
  mode: InterviewMode;
  difficulty: DifficultyLevel;
  style: InterviewStyle;
  status: SessionStatus;
  requested_question_count: number;
  actual_question_count: number;
  answered_count: number;
  skipped_count: number;
  current_question_order: number;
  job_id: number | null;
  job_title: string | null;
  company_name: string | null;
  repository_id: number | null;
  repository_name: string | null;
  deep_dive_id: number | null;
  focus_topics: string[];
  mixed_categories: QuestionCategory[];
  started_at: string;
  paused_at: string | null;
  completed_at: string | null;
  abandoned_at: string | null;
  updated_at: string;
  evaluated_count?: number;
  avg_score_pct?: number | null;
  evaluation_sources_used?: EvaluationSource[];
}

export interface MockInterviewSessionDetail extends MockInterviewSessionSummary {
  selection_summary: Record<string, unknown>;
  notes: string | null;
  current_question: MockInterviewQuestionPublic | null;
  completed_questions: MockInterviewQuestionPublic[];
  audit_logs: MockInterviewAuditLog[];
}

export interface StartMockInterviewPayload {
  mode: InterviewMode;
  difficulty: DifficultyLevel;
  question_count: number;
  style: InterviewStyle;
  job_id?: number | null;
  repository_id?: number | null;
  deep_dive_id?: number | null;
  focus_topics?: string[];
  mixed_categories?: QuestionCategory[];
  notes?: string | null;
}

export function fetchQuestionBank(params?: {
  category?: QuestionCategory;
  difficulty?: DifficultyLevel;
  search?: string;
}): Promise<QuestionBankItem[]> {
  const qs = new URLSearchParams();
  if (params?.category) qs.set("category", params.category);
  if (params?.difficulty) qs.set("difficulty", params.difficulty);
  if (params?.search) qs.set("search", params.search);
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<QuestionBankItem[]>(`/api/v1/interviews/questions${query}`);
}

export function listMockInterviewSessions(
  status?: SessionStatus,
): Promise<MockInterviewSessionSummary[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiFetch<MockInterviewSessionSummary[]>(`/api/v1/interviews/sessions${qs}`);
}

export function startMockInterviewSession(
  payload: StartMockInterviewPayload,
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>("/api/v1/interviews/sessions/start", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchMockInterviewSession(
  sessionId: number,
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>(`/api/v1/interviews/sessions/${sessionId}`);
}

export function submitMockInterviewAnswer(
  sessionId: number,
  payload: {
    session_question_id?: number;
    answer_text: string;
    user_notes?: string | null;
    advance?: boolean;
  },
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>(
    `/api/v1/interviews/sessions/${sessionId}/answer`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function advanceMockInterviewSession(
  sessionId: number,
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>(
    `/api/v1/interviews/sessions/${sessionId}/next`,
    { method: "POST" },
  );
}

export function reviseMockInterviewAnswer(
  sessionId: number,
  sessionQuestionId: number,
  payload: { answer_text: string; revision_reason?: string | null },
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>(
    `/api/v1/interviews/sessions/${sessionId}/questions/${sessionQuestionId}/revise`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function skipMockInterviewQuestion(
  sessionId: number,
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>(
    `/api/v1/interviews/sessions/${sessionId}/skip`,
    { method: "POST" },
  );
}

export function pauseMockInterviewSession(
  sessionId: number,
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>(
    `/api/v1/interviews/sessions/${sessionId}/pause`,
    { method: "POST" },
  );
}

export function resumeMockInterviewSession(
  sessionId: number,
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>(
    `/api/v1/interviews/sessions/${sessionId}/resume`,
    { method: "POST" },
  );
}

export function completeMockInterviewSession(
  sessionId: number,
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>(
    `/api/v1/interviews/sessions/${sessionId}/complete`,
    { method: "POST" },
  );
}

export function abandonMockInterviewSession(
  sessionId: number,
): Promise<MockInterviewSessionDetail> {
  return apiFetch<MockInterviewSessionDetail>(
    `/api/v1/interviews/sessions/${sessionId}/abandon`,
    { method: "POST" },
  );
}

// ---------------- P9.03 Scoring Rubric, Post-Submit Ideal Reveal & Weak Topics ----------------

export interface PendingCloudApprovalInfo {
  run_id: number;
  approval_token: string | null;
  provider: string;
  model_name: string | null;
  privacy_gate_status: string;
  block_reason: string | null;
  sanitized_payload: Record<string, unknown>;
  redacted_fields: string[];
  provider_terms_notice: string | null;
}

export interface MockInterviewEvaluateActionResponse {
  status: "evaluated" | "awaiting_approval" | "blocked_by_privacy" | "provider_unavailable";
  evaluation: MockInterviewEvaluation | null;
  pending_cloud_approval: PendingCloudApprovalInfo | null;
  session: MockInterviewSessionDetail;
  provider_notice: string;
}

export interface WeakTopicSourceBreakdown {
  source: EvaluationSource;
  attempts_count: number;
  avg_score_pct: number | null;
}

export interface WeakTopicItem {
  topic_key: string;
  category: QuestionCategory;
  display_topic: string;
  canonical_skill_key: string | null;
  classification: WeakTopicClassification;
  user_status: WeakTopicUserStatus;
  attempts_count: number;
  distinct_sessions_count: number;
  min_attempts_required: number;
  recency_weighted_avg_pct: number | null;
  unweighted_avg_pct: number | null;
  latest_score_pct: number | null;
  trend_direction: "improving" | "stable" | "declining" | "insufficient_data";
  last_practiced_at: string | null;
  recurring_missing_concepts: string[];
  common_dimension_weakness: string | null;
  source_breakdown: WeakTopicSourceBreakdown[];
  has_mixed_sources: boolean;
  linked_skill_id: number | null;
  current_skill_level: string | null;
  skill_gap_classification: string | null;
  linked_track_id: number | null;
  linked_track_title: string | null;
  latest_assessment_id: number | null;
  latest_assessment_score_pct: number | null;
  notes: string | null;
  recommended_action: string;
}

export interface WeakTopicLearningIntegration {
  topic_key: string;
  track_id: number;
  track_title: string;
  reused_existing_track: boolean;
  linked_job_ids: number[];
  assessment_id: number | null;
  skill_level_auto_promoted: boolean;
  message: string;
}

export function evaluateMockInterviewQuestion(
  sessionId: number,
  sessionQuestionId: number,
  payload: {
    mode: "deterministic" | "ollama" | "gemini_free";
    model_name?: string | null;
    approval_token?: string | null;
    confirm_external_data_warning?: boolean;
  },
): Promise<MockInterviewEvaluateActionResponse> {
  return apiFetch<MockInterviewEvaluateActionResponse>(
    `/api/v1/interviews/sessions/${sessionId}/questions/${sessionQuestionId}/evaluate`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function approveCloudMockEvaluation(
  sessionId: number,
  sessionQuestionId: number,
  runId: number,
  payload: {
    approval_token: string;
    confirm_external_data_warning: boolean;
    note?: string | null;
  },
): Promise<MockInterviewEvaluateActionResponse> {
  return apiFetch<MockInterviewEvaluateActionResponse>(
    `/api/v1/interviews/sessions/${sessionId}/questions/${sessionQuestionId}/evaluate/approve/${runId}`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function submitMockSelfReview(
  sessionId: number,
  sessionQuestionId: number,
  payload: {
    dimension_scores: Record<string, number>;
    strengths: string[];
    improvements: string[];
    notes?: string | null;
  },
): Promise<MockInterviewEvaluation> {
  return apiFetch<MockInterviewEvaluation>(
    `/api/v1/interviews/sessions/${sessionId}/questions/${sessionQuestionId}/self-review`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function revealIdealAnswer(
  sessionId: number,
  sessionQuestionId: number,
): Promise<IdealAnswerReveal> {
  return apiFetch<IdealAnswerReveal>(
    `/api/v1/interviews/sessions/${sessionId}/questions/${sessionQuestionId}/ideal-answer`,
    { method: "POST" },
  );
}

export function markIdealAnswerFeedback(
  sessionId: number,
  sessionQuestionId: number,
  useful: boolean,
): Promise<MockInterviewEvaluation> {
  return apiFetch<MockInterviewEvaluation>(
    `/api/v1/interviews/sessions/${sessionId}/questions/${sessionQuestionId}/ideal-answer/feedback`,
    {
      method: "PATCH",
      body: JSON.stringify({ useful }),
    },
  );
}

export function listWeakTopics(params?: {
  category?: QuestionCategory;
  classification?: WeakTopicClassification;
  source?: "all" | EvaluationSource;
  include_dismissed?: boolean;
  min_attempts?: number;
}): Promise<WeakTopicItem[]> {
  const qs = new URLSearchParams();
  if (params?.category) qs.set("category", params.category);
  if (params?.classification) qs.set("classification", params.classification);
  if (params?.source) qs.set("source", params.source);
  if (params?.include_dismissed) qs.set("include_dismissed", "true");
  if (params?.min_attempts) qs.set("min_attempts", String(params.min_attempts));
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<WeakTopicItem[]>(`/api/v1/interviews/weak-topics${query}`);
}

export function updateWeakTopicStatus(
  topicKey: string,
  payload: { user_status: WeakTopicUserStatus; notes?: string | null },
): Promise<WeakTopicItem> {
  return apiFetch<WeakTopicItem>(
    `/api/v1/interviews/weak-topics/${encodeURIComponent(topicKey)}/status`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function addWeakTopicToLearningTrack(
  topicKey: string,
  payload?: { job_id?: number | null; create_assessment?: boolean },
): Promise<WeakTopicLearningIntegration> {
  return apiFetch<WeakTopicLearningIntegration>(
    `/api/v1/interviews/weak-topics/${encodeURIComponent(topicKey)}/add-to-learning-track`,
    {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    },
  );
}
