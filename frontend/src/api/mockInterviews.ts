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
