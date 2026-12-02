import { apiFetch } from "./client";
import type { PaginatedResponse } from "./search";

export type ReminderType =
  | "application_follow_up"
  | "assessment_deadline"
  | "interview_prep"
  | "recruiter_ping"
  | "general";
export type ReminderPriority = "high" | "medium" | "low";
export type ReminderBaseStatus = "open" | "completed" | "dismissed" | "snoozed";
export type ReminderBucket =
  | "overdue"
  | "due_today"
  | "upcoming"
  | "completed"
  | "dismissed"
  | "snoozed";

export interface FollowUpItem {
  id: number;
  application_id: number | null;
  company_id: number | null;
  job_title_snapshot: string | null;
  company_name_snapshot: string | null;
  application_status: string | null;
  contact_name: string | null;
  title: string;
  description: string | null;
  due_date: string;
  due_time: string | null;
  effective_due_date: string;
  reminder_type: ReminderType;
  priority: ReminderPriority;
  base_status: ReminderBaseStatus;
  display_bucket: ReminderBucket;
  days_delta: number;
  snoozed_until: string | null;
  source_event_id: number | null;
  dedup_key: string | null;
  stale_flag: boolean;
  stale_reason: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FollowUpCreatePayload {
  application_id?: number | null;
  company_id?: number | null;
  contact_name?: string | null;
  title: string;
  description?: string | null;
  due_date: string;
  due_time?: string | null;
  reminder_type: ReminderType;
  priority: ReminderPriority;
}

export interface FollowUpSuggestionItem {
  rule_code: string;
  title: string;
  description: string;
  recommended_due_date: string;
  reminder_type: ReminderType;
  priority: ReminderPriority;
  dedup_key: string;
  already_exists: boolean;
  warning_note: string | null;
}

export interface FollowUpSuggestionsResponse {
  application_id: number;
  application_status: string;
  timezone: string;
  default_follow_up_days: number;
  company_policy_warning: string | null;
  suggestions: FollowUpSuggestionItem[];
}

export interface ApplicationActionSummary {
  application_id: number;
  job_id: number;
  job_title_snapshot: string;
  company_name_snapshot: string;
  current_status: string;
  status_label: string;
  attention_flag: string;
  next_action: string | null;
  last_activity_at: string;
  reason: string;
}

export interface DashboardActionQueueResponse {
  timezone: string;
  today_local: string;
  counts: {
    overdue: number;
    due_today: number;
    upcoming: number;
    snoozed: number;
    completed: number;
    dismissed: number;
    stale: number;
  };
  overdue: FollowUpItem[];
  due_today: FollowUpItem[];
  upcoming: FollowUpItem[];
  completed_recently: FollowUpItem[];
  applications_awaiting_action: ApplicationActionSummary[];
}

export function fetchFollowUpQueue(): Promise<DashboardActionQueueResponse> {
  return apiFetch<DashboardActionQueueResponse>("/follow-ups/queue");
}

export interface FollowUpListFilters {
  bucket?: string;
  application_id?: number;
  company_id?: number;
  priority?: string;
  q?: string;
  sort_by?: string;
  sort_order?: "asc" | "desc";
  limit?: number;
  offset?: number;
}

function buildFollowUpsQs(filters: FollowUpListFilters): string {
  const qs = new URLSearchParams();
  if (filters.bucket) qs.set("bucket", filters.bucket);
  if (filters.application_id !== undefined) {
    qs.set("application_id", String(filters.application_id));
  }
  if (filters.company_id !== undefined) {
    qs.set("company_id", String(filters.company_id));
  }
  if (filters.priority) qs.set("priority", filters.priority);
  if (filters.q?.trim()) qs.set("q", filters.q.trim());
  if (filters.sort_by) qs.set("sort_by", filters.sort_by);
  if (filters.sort_order) qs.set("sort_order", filters.sort_order);
  if (filters.limit !== undefined) qs.set("limit", String(filters.limit));
  if (filters.offset !== undefined) qs.set("offset", String(filters.offset));
  const suffix = qs.toString();
  return suffix ? `?${suffix}` : "";
}

export function fetchFollowUps(filters: FollowUpListFilters = {}): Promise<FollowUpItem[]> {
  return apiFetch<FollowUpItem[]>(`/follow-ups${buildFollowUpsQs(filters)}`);
}

export function browseFollowUps(
  filters: FollowUpListFilters = {},
): Promise<PaginatedResponse<FollowUpItem>> {
  return apiFetch<PaginatedResponse<FollowUpItem>>(
    `/follow-ups/browse${buildFollowUpsQs(filters)}`,
  );
}

export function createFollowUp(payload: FollowUpCreatePayload): Promise<FollowUpItem> {
  return apiFetch<FollowUpItem>("/follow-ups", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateFollowUp(
  followUpId: number,
  payload: Partial<{
    title: string;
    description: string | null;
    due_date: string;
    due_time: string | null;
    priority: ReminderPriority;
    clear_stale: boolean;
  }>,
): Promise<FollowUpItem> {
  return apiFetch<FollowUpItem>(`/follow-ups/${followUpId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function completeFollowUp(followUpId: number): Promise<FollowUpItem> {
  return apiFetch<FollowUpItem>(`/follow-ups/${followUpId}/complete`, { method: "POST" });
}

export function dismissFollowUp(followUpId: number): Promise<FollowUpItem> {
  return apiFetch<FollowUpItem>(`/follow-ups/${followUpId}/dismiss`, { method: "POST" });
}

export function snoozeFollowUp(
  followUpId: number,
  snoozedUntil: string,
): Promise<FollowUpItem> {
  return apiFetch<FollowUpItem>(`/follow-ups/${followUpId}/snooze`, {
    method: "POST",
    body: JSON.stringify({ snoozed_until: snoozedUntil }),
  });
}

export function reopenFollowUp(followUpId: number): Promise<FollowUpItem> {
  return apiFetch<FollowUpItem>(`/follow-ups/${followUpId}/reopen`, { method: "POST" });
}

export function deleteFollowUp(followUpId: number): Promise<{ deleted: boolean; id: number }> {
  return apiFetch<{ deleted: boolean; id: number }>(`/follow-ups/${followUpId}`, {
    method: "DELETE",
  });
}

export function fetchApplicationFollowUpSuggestions(
  applicationId: number,
): Promise<FollowUpSuggestionsResponse> {
  return apiFetch<FollowUpSuggestionsResponse>(`/follow-ups/suggestions/${applicationId}`);
}

export function applyApplicationFollowUpSuggestion(
  applicationId: number,
  ruleCode: string,
): Promise<FollowUpItem> {
  return apiFetch<FollowUpItem>(`/follow-ups/suggestions/${applicationId}/apply`, {
    method: "POST",
    body: JSON.stringify({ rule_code: ruleCode }),
  });
}
