import { apiFetch } from "./client";

export type QuestionType = "mcq" | "multi_select" | "true_false" | "self_eval_short";
export type QuestionSource = "curated_offline" | "user_authored" | "ai_draft";
export type TargetLevel = "L1" | "L2" | "L3" | "L4" | "L5";
export type ProficiencyLevel = "L0" | "L1" | "L2" | "L3" | "L4" | "L5";
export type PlannerSessionType = "concept" | "practice" | "mini_project" | "assessment" | "revision";
export type PlannerSessionStatus =
  | "planned"
  | "in_progress"
  | "completed"
  | "skipped"
  | "rescheduled"
  | "cancelled";
export type WeekdayCode = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";

export interface AssessmentQuestionOption {
  key: string;
  text: string;
}

export interface AssessmentQuestion {
  id: number;
  assessment_id: number;
  question_order: number;
  question_type: QuestionType;
  subtopic: string;
  difficulty_level: TargetLevel;
  prompt: string;
  options: AssessmentQuestionOption[];
  correct_answers: string[];
  rubric_text: string | null;
  explanation: string | null;
  question_source: QuestionSource;
  user_reviewed: boolean;
  version_tag: number;
  created_at: string;
  updated_at: string;
}

export interface AssessmentDetail {
  id: number;
  track_id: number | null;
  skill_id: number | null;
  canonical_key: string;
  skill_display_name: string | null;
  candidate_proficiency: ProficiencyLevel | null;
  title: string;
  description: string | null;
  target_level: TargetLevel;
  question_source: QuestionSource;
  user_reviewed: boolean;
  passing_score_pct: number;
  question_count: number;
  objective_question_count: number;
  self_eval_question_count: number;
  unreviewed_ai_count: number;
  notes: string | null;
  questions: AssessmentQuestion[];
  latest_attempt_score_pct: number | null;
  latest_attempt_passed: boolean | null;
  created_at: string;
  updated_at: string;
}

export interface WeakSubtopic {
  subtopic: string;
  correct_count: number;
  total_count: number;
  accuracy_pct: number;
  recommended_action: string;
}

export interface GradedQuestionBreakdown {
  question_id: number;
  question_type: QuestionType;
  subtopic: string;
  difficulty_level: TargetLevel;
  prompt: string;
  question_source: QuestionSource;
  user_reviewed: boolean;
  version_tag: number;
  is_objective: boolean;
  is_correct: boolean | null;
  selected_answers: string[];
  expected_answers: string[];
  self_eval_response: string | null;
  self_eval_passed: boolean | null;
  explanation: string | null;
}

export interface AssessmentAttempt {
  id: number;
  assessment_id: number;
  track_id: number | null;
  skill_id: number | null;
  canonical_key: string;
  assessment_title: string;
  target_level: TargetLevel;
  status: "completed" | "cancelled";
  objective_score_pct: number | null;
  objective_correct_count: number;
  objective_total_count: number;
  self_eval_count: number;
  self_eval_passed_count: number;
  passed_threshold: boolean;
  weak_subtopics: WeakSubtopic[];
  recommended_level: ProficiencyLevel | null;
  recommendation_rationale: string | null;
  candidate_level_at_attempt: ProficiencyLevel | null;
  skill_level_auto_promoted: boolean;
  user_confirmed_level: ProficiencyLevel | null;
  user_confirmed_at: string | null;
  agent_run_id: number | null;
  question_snapshots: Array<Record<string, unknown>>;
  grading_breakdown: GradedQuestionBreakdown[];
  started_at: string;
  completed_at: string;
}

export interface StudyPlannerPreferences {
  timezone_name: string;
  daily_target_minutes: number;
  max_daily_minutes: number;
  weekly_target_minutes: number;
  session_length_minutes: number;
  preferred_days: WeekdayCode[];
  unavailable_dates: string[];
  prioritize_overdue_first: boolean;
  updated_at: string;
}

export interface StudyPlanSession {
  id: number;
  track_id: number;
  track_title: string;
  canonical_key: string;
  linked_jobs_count: number;
  module_id: number | null;
  module_title: string | null;
  assessment_id: number | null;
  scheduled_date: string;
  session_order: number;
  session_type: PlannerSessionType;
  title: string;
  planned_minutes: number;
  actual_minutes: number | null;
  status: PlannerSessionStatus;
  is_manually_edited: boolean;
  priority_score: number;
  selection_reason: string;
  completion_notes: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface StudyPlanGenerationSummary {
  timezone_name: string;
  local_today: string;
  start_date: string;
  end_date: string;
  horizon_days: number;
  planned_sessions_created: number;
  preserved_completed_sessions: number;
  preserved_manual_sessions: number;
  missed_sessions_rescheduled: number;
  total_scheduled_minutes: number;
  available_budget_minutes: number;
  total_active_backlog_minutes: number;
  unscheduled_backlog_minutes: number;
  budget_shortfall: boolean;
  shortfall_notice: string | null;
  preview_only: boolean;
  planned_changes_summary: string[];
  sessions: StudyPlanSession[];
}

export interface SkillProgressSignal {
  canonical_key: string;
  display_name: string;
  track_id: number | null;
  track_status: string | null;
  module_completion_pct: number | null;
  completed_modules: number;
  total_modules: number;
  study_minutes_completed: number;
  study_sessions_completed: number;
  latest_quiz_score_pct: number | null;
  latest_quiz_passed: boolean | null;
  weak_subtopics_count: number;
  official_proficiency_level: ProficiencyLevel | null;
  verified_evidence_count: number;
  unconfirmed_recommended_level: ProficiencyLevel | null;
}

export interface LearningProgressSummary {
  timezone_name: string;
  local_today: string;
  total_tracks: number;
  completed_tracks: number;
  total_modules_completed: number;
  total_modules: number;
  total_study_sessions_completed: number;
  total_study_minutes_completed: number;
  total_assessment_attempts: number;
  passed_assessment_attempts: number;
  skills_with_unconfirmed_recommendation: number;
  signal_separation_notice: string;
  skills: SkillProgressSignal[];
}

export async function createOrBootstrapAssessment(payload: {
  track_id?: number;
  canonical_key?: string;
  display_name?: string;
  target_level?: TargetLevel;
  passing_score_pct?: number;
  seed_curated_offline?: boolean;
}): Promise<AssessmentDetail> {
  return apiFetch<AssessmentDetail>("/learning/assessments", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchAssessments(): Promise<AssessmentDetail[]> {
  return apiFetch<AssessmentDetail[]>("/learning/assessments");
}

export async function addAssessmentQuestion(
  assessmentId: number,
  payload: {
    question_type: QuestionType;
    subtopic: string;
    difficulty_level?: TargetLevel;
    prompt: string;
    options?: AssessmentQuestionOption[];
    correct_answers?: string[];
    rubric_text?: string;
    explanation?: string;
  },
): Promise<AssessmentDetail> {
  return apiFetch<AssessmentDetail>(`/learning/assessments/${assessmentId}/questions`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function markQuestionReviewed(
  assessmentId: number,
  questionId: number,
  userReviewed = true,
): Promise<AssessmentDetail> {
  return apiFetch<AssessmentDetail>(
    `/learning/assessments/${assessmentId}/questions/${questionId}`,
    {
      method: "PATCH",
      body: JSON.stringify({ user_reviewed: userReviewed }),
    },
  );
}

export async function draftQuestionsWithOllama(
  assessmentId: number,
  payload: { subtopic?: string; count?: number },
): Promise<AssessmentDetail> {
  return apiFetch<AssessmentDetail>(
    `/learning/assessments/${assessmentId}/draft-ollama`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export async function submitAssessmentAttempt(
  assessmentId: number,
  answers: Array<{
    question_id: number;
    selected_answers?: string[];
    self_eval_response?: string;
    self_eval_passed?: boolean;
  }>,
): Promise<AssessmentAttempt> {
  return apiFetch<AssessmentAttempt>(`/learning/assessments/${assessmentId}/attempts`, {
    method: "POST",
    body: JSON.stringify({ answers }),
  });
}

export async function fetchAssessmentAttempts(
  assessmentId?: number,
): Promise<AssessmentAttempt[]> {
  const qs = assessmentId !== undefined ? `?assessment_id=${assessmentId}` : "";
  return apiFetch<AssessmentAttempt[]>(`/learning/assessments/attempts${qs}`);
}

export async function confirmProficiencyFromAttempt(
  attemptId: number,
  payload: {
    target_level: ProficiencyLevel;
    create_skill_if_missing?: boolean;
    notes?: string;
  },
): Promise<AssessmentAttempt> {
  return apiFetch<AssessmentAttempt>(
    `/learning/assessments/attempts/${attemptId}/confirm-proficiency`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export async function fetchPlannerPreferences(): Promise<StudyPlannerPreferences> {
  return apiFetch<StudyPlannerPreferences>("/learning/planner/preferences");
}

export async function updatePlannerPreferences(
  payload: Partial<StudyPlannerPreferences>,
): Promise<StudyPlannerPreferences> {
  return apiFetch<StudyPlannerPreferences>("/learning/planner/preferences", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function generateStudyPlan(payload?: {
  start_date?: string;
  horizon_days?: number;
  include_weak_subtopic_revisions?: boolean;
}): Promise<StudyPlanGenerationSummary> {
  return apiFetch<StudyPlanGenerationSummary>("/learning/planner/generate", {
    method: "POST",
    body: JSON.stringify(payload ?? {}),
  });
}

export async function replanStudySchedule(payload: {
  apply: boolean;
  start_date?: string;
  horizon_days?: number;
  mark_past_planned_as_missed?: boolean;
  preserve_manual_edits?: boolean;
}): Promise<StudyPlanGenerationSummary> {
  return apiFetch<StudyPlanGenerationSummary>("/learning/planner/replan", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchStudySessions(params?: {
  startDate?: string;
  endDate?: string;
}): Promise<StudyPlanSession[]> {
  const qs = new URLSearchParams();
  if (params?.startDate) qs.set("start_date", params.startDate);
  if (params?.endDate) qs.set("end_date", params.endDate);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<StudyPlanSession[]>(`/learning/planner/sessions${suffix}`);
}

export async function updateStudySession(
  sessionId: number,
  payload: {
    scheduled_date?: string;
    planned_minutes?: number;
    actual_minutes?: number;
    status?: PlannerSessionStatus;
    completion_notes?: string;
  },
): Promise<StudyPlanSession> {
  return apiFetch<StudyPlanSession>(`/learning/planner/sessions/${sessionId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function fetchLearningProgress(): Promise<LearningProgressSummary> {
  return apiFetch<LearningProgressSummary>("/learning/progress");
}
