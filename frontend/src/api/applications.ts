import { apiFetch } from "./client";
import type { PaginatedResponse } from "./search";

export type ApplicationState =
  | "discovered"
  | "shortlisted"
  | "preparing"
  | "ready_to_apply"
  | "applied"
  | "assessment"
  | "recruiter_screening"
  | "technical_interview"
  | "hr_interview"
  | "final_round"
  | "offer"
  | "rejected"
  | "ghosted"
  | "withdrawn"
  | "job_closed"
  | "on_hold";

export type OutcomeDisposition =
  | "none"
  | "offer_pending"
  | "offer_accepted"
  | "offer_declined";
export type AttentionFlag = "none" | "no_response" | "deadline_approaching";

export interface ApplicationStateSpec {
  id: ApplicationState;
  label: string;
  description: string;
  is_terminal: boolean;
  stage_group: "pre_apply" | "submitted" | "interviewing" | "outcome" | "paused";
  allowed_transitions: ApplicationState[];
}

export interface ApplicationEvent {
  id: number;
  application_id: number;
  previous_state: ApplicationState | null;
  new_state: ApplicationState;
  event_type: string;
  occurred_at: string;
  actor: "user" | "system";
  notes: string | null;
  metadata: Record<string, unknown>;
}

export interface ApplicationItem {
  id: number;
  job_id: number;
  company_id: number | null;
  attempt_number: number;
  job_title_snapshot: string;
  company_name_snapshot: string;
  application_date: string | null;
  applied_at: string | null;
  application_url: string | null;
  current_status: ApplicationState;
  status_label: string;
  is_terminal: boolean;
  allowed_transitions: ApplicationState[];
  outcome_disposition: OutcomeDisposition;
  attention_flag: AttentionFlag;
  resume_version_ref: string | null;
  cover_letter_ref: string | null;
  application_source: string | null;
  referral_details: string | null;
  recruiter_contact: string | null;
  assessment_deadline_at: string | null;
  interview_date_at: string | null;
  last_activity_at: string;
  next_action: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApplicationDetail extends ApplicationItem {
  events: ApplicationEvent[];
  history_consistent: boolean;
}

export interface ApplicationCreatePayload {
  job_id: number;
  initial_status: ApplicationState;
  application_date?: string | null;
  application_url?: string | null;
  next_action?: string | null;
  notes?: string | null;
  recruiter_contact?: string | null;
  allow_new_attempt?: boolean;
}

export function fetchCanonicalStates(): Promise<ApplicationStateSpec[]> {
  return apiFetch<ApplicationStateSpec[]>("/applications/states");
}

export interface ApplicationListFilters {
  status?: ApplicationState | "";
  job_id?: number;
  company_q?: string;
  title_q?: string;
  date_from?: string;
  date_to?: string;
  q?: string;
  has_next_action?: boolean;
  sort_by?: string;
  sort_order?: "asc" | "desc";
  limit?: number;
  offset?: number;
}

function buildAppsQs(filters: ApplicationListFilters): string {
  const qs = new URLSearchParams();
  if (filters.status) qs.set("status", filters.status);
  if (filters.job_id !== undefined) qs.set("job_id", String(filters.job_id));
  if (filters.company_q?.trim()) qs.set("company_q", filters.company_q.trim());
  if (filters.title_q?.trim()) qs.set("title_q", filters.title_q.trim());
  if (filters.date_from) qs.set("date_from", filters.date_from);
  if (filters.date_to) qs.set("date_to", filters.date_to);
  if (filters.q?.trim()) qs.set("q", filters.q.trim());
  if (filters.has_next_action !== undefined) {
    qs.set("has_next_action", String(filters.has_next_action));
  }
  if (filters.sort_by) qs.set("sort_by", filters.sort_by);
  if (filters.sort_order) qs.set("sort_order", filters.sort_order);
  if (filters.limit !== undefined) qs.set("limit", String(filters.limit));
  if (filters.offset !== undefined) qs.set("offset", String(filters.offset));
  const suffix = qs.toString();
  return suffix ? `?${suffix}` : "";
}

export function fetchApplications(
  filters: ApplicationListFilters = {},
): Promise<ApplicationItem[]> {
  return apiFetch<ApplicationItem[]>(`/applications${buildAppsQs(filters)}`);
}

export function browseApplications(
  filters: ApplicationListFilters = {},
): Promise<PaginatedResponse<ApplicationItem>> {
  return apiFetch<PaginatedResponse<ApplicationItem>>(
    `/applications/browse${buildAppsQs(filters)}`,
  );
}

export function fetchApplicationDetail(appId: number): Promise<ApplicationDetail> {
  return apiFetch<ApplicationDetail>(`/applications/${appId}`);
}

export function createApplication(payload: ApplicationCreatePayload): Promise<ApplicationDetail> {
  return apiFetch<ApplicationDetail>("/applications", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateApplication(
  appId: number,
  payload: Partial<{
    next_action: string | null;
    notes: string | null;
    recruiter_contact: string | null;
    assessment_deadline_at: string | null;
    interview_date_at: string | null;
    attention_flag: AttentionFlag;
  }>,
): Promise<ApplicationDetail> {
  return apiFetch<ApplicationDetail>(`/applications/${appId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function transitionApplication(
  appId: number,
  payload: {
    to_status: ApplicationState;
    notes?: string | null;
    next_action?: string | null;
  },
): Promise<ApplicationDetail> {
  return apiFetch<ApplicationDetail>(`/applications/${appId}/transition`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function appendApplicationEvent(
  appId: number,
  payload: {
    event_type: "note" | "correction" | "outcome_decision" | "assessment" | "interview" | "outreach";
    notes: string;
    outcome_disposition?: OutcomeDisposition;
  },
): Promise<ApplicationDetail> {
  return apiFetch<ApplicationDetail>(`/applications/${appId}/events`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
