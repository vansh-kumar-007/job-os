import { apiFetch } from "./client";

export interface PeriodDelta {
  current: number;
  previous: number | null;
  delta: number | null;
  change_pct: number | null;
  trend: "up" | "down" | "flat" | "insufficient_history";
  note: string | null;
}

export interface AnalyticsKPIResponse {
  timezone: string;
  today_local: string;
  computed_at: string;
  date_from: string | null;
  date_to: string | null;
  jobs: {
    total_jobs: number;
    active_jobs: number;
    eligible_jobs: number;
    ineligible_jobs: number;
    needs_review_jobs: number;
    unassessed_jobs: number;
    jobs_awaiting_application: number;
    expired_or_closed_jobs: number;
  };
  applications: {
    total_applications: number;
    pre_apply_count: number;
    submitted_count: number;
    active_applications: number;
    recruiter_responses: number;
    assessments_current: number;
    assessments_reached: number;
    interviews_current: number;
    interviews_reached: number;
    final_rounds_current: number;
    final_rounds_reached: number;
    offers_current: number;
    offers_reached: number;
    rejections: number;
    withdrawn: number;
    ghosted: number;
    job_closed: number;
    on_hold: number;
    by_status: Record<string, number>;
  };
  follow_ups: {
    due_today: number;
    overdue: number;
    upcoming: number;
    completed: number;
    snoozed: number;
    dismissed: number;
    stale: number;
  };
  career_activity: {
    period_label: string;
    date_from: string | null;
    date_to: string | null;
    new_jobs_imported: number;
    companies_added: number;
    applications_created: number;
    applications_submitted: number;
    application_transitions: number;
    interviews_scheduled: number;
    followups_completed: number;
  };
  comparisons: {
    jobs_imported: PeriodDelta;
    applications_submitted: PeriodDelta;
    interviews_scheduled: PeriodDelta;
    followups_completed: PeriodDelta;
  };
  unavailable_modules: Array<{
    key: string;
    label: string;
    status: "unavailable_module";
    planned_phase: string;
    reason: string;
  }>;
}

export interface FunnelStageItem {
  stage_key: string;
  label: string;
  entity: "job" | "application";
  count: number;
  step_conversion_pct: number | null;
  cumulative_pct: number | null;
  filter_href: string;
  definition: string;
}

export interface ConversionRateMetric {
  key: string;
  label: string;
  numerator: number;
  denominator: number;
  numerator_label: string;
  denominator_label: string;
  rate_pct: number | null;
  status: "computed" | "zero_denominator";
  formula_note: string;
}

export interface ApplicationFunnelResponse {
  timezone: string;
  computed_at: string;
  date_from: string | null;
  date_to: string | null;
  entity_note: string;
  stages: FunnelStageItem[];
  conversions: ConversionRateMetric[];
}

export interface WeeklyActivityPoint {
  week_start: string;
  week_end: string;
  label: string;
  jobs_discovered: number;
  applications_created: number;
  applications_submitted: number;
  recruiter_responses: number;
  interviews: number;
  offers: number;
  followups_completed: number;
}

export interface WeeklyActivityResponse {
  timezone: string;
  today_local: string;
  computed_at: string;
  weeks_requested: number;
  date_from: string;
  date_to: string;
  series: WeeklyActivityPoint[];
}

export interface EligibleQueueJobItem {
  job_id: number;
  company_id: number | null;
  company_name: string;
  title: string;
  location: string | null;
  work_mode: string;
  employment_type: string;
  canonical_url: string | null;
  eligibility_status: "eligible" | "needs_review" | "unknown";
  fit_score: number | null;
  data_confidence_pct: number | null;
  priority_recommendation: string | null;
  has_draft_application: boolean;
  draft_application_id: number | null;
  draft_application_status: string | null;
  deadline_at: string | null;
  days_until_deadline: number | null;
  imported_at: string;
  suggested_next_action: string;
  priority_rank_score: number;
}

export interface EligibleQueueResponse {
  timezone: string;
  today_local: string;
  computed_at: string;
  eligibility_filter: "eligible" | "needs_review" | "all_actionable";
  fit_tier: string | null;
  closing_soon: boolean;
  total: number;
  limit: number;
  offset: number;
  priority_rule: string;
  items: EligibleQueueJobItem[];
}

export interface RecentApplicationActivityItem {
  event_id: number;
  application_id: number;
  job_id: number;
  job_title_snapshot: string;
  company_name_snapshot: string;
  event_type: string;
  previous_state: string | null;
  new_state: string;
  state_label: string;
  notes: string | null;
  occurred_at: string;
}

function buildRangeQs(params: {
  tz?: string;
  date_from?: string;
  date_to?: string;
  weeks?: number;
}): string {
  const qs = new URLSearchParams();
  if (params.tz) qs.set("tz", params.tz);
  if (params.date_from) qs.set("date_from", params.date_from);
  if (params.date_to) qs.set("date_to", params.date_to);
  if (params.weeks !== undefined) qs.set("weeks", String(params.weeks));
  const s = qs.toString();
  return s ? `?${s}` : "";
}

export function fetchAnalyticsKpis(params: {
  tz?: string;
  date_from?: string;
  date_to?: string;
} = {}): Promise<AnalyticsKPIResponse> {
  return apiFetch<AnalyticsKPIResponse>(`/analytics/kpis${buildRangeQs(params)}`);
}

export function fetchAnalyticsFunnel(params: {
  tz?: string;
  date_from?: string;
  date_to?: string;
} = {}): Promise<ApplicationFunnelResponse> {
  return apiFetch<ApplicationFunnelResponse>(`/analytics/funnel${buildRangeQs(params)}`);
}

export function fetchAnalyticsActivity(params: {
  weeks?: number;
  tz?: string;
  date_from?: string;
  date_to?: string;
} = {}): Promise<WeeklyActivityResponse> {
  return apiFetch<WeeklyActivityResponse>(`/analytics/activity${buildRangeQs(params)}`);
}

export function fetchEligibleQueue(params: {
  eligibility_filter?: "eligible" | "needs_review" | "all_actionable";
  fit_tier?: string;
  closing_soon?: boolean;
  sort_by?: string;
  sort_order?: "asc" | "desc";
  limit?: number;
  offset?: number;
  tz?: string;
} = {}): Promise<EligibleQueueResponse> {
  const qs = new URLSearchParams();
  if (params.eligibility_filter) qs.set("eligibility_filter", params.eligibility_filter);
  if (params.fit_tier) qs.set("fit_tier", params.fit_tier);
  if (params.closing_soon) qs.set("closing_soon", "true");
  if (params.sort_by) qs.set("sort_by", params.sort_by);
  if (params.sort_order) qs.set("sort_order", params.sort_order);
  if (params.limit !== undefined) qs.set("limit", String(params.limit));
  if (params.offset !== undefined) qs.set("offset", String(params.offset));
  if (params.tz) qs.set("tz", params.tz);
  const s = qs.toString();
  return apiFetch<EligibleQueueResponse>(`/analytics/eligible-queue${s ? `?${s}` : ""}`);
}

export function fetchRecentApplicationActivity(
  limit = 10,
): Promise<RecentApplicationActivityItem[]> {
  return apiFetch<RecentApplicationActivityItem[]>(`/analytics/recent-activity?limit=${limit}`);
}
