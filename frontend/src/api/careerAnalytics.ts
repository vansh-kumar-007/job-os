import { apiFetch } from "./client";

export type PeriodPresetChoice = "30d" | "90d" | "6m" | "12m" | "all" | "custom";

export type RoleCategoryChoice =
  | "Software Engineering"
  | "Backend Development"
  | "Python Development"
  | "AI/ML"
  | "Data/Analytics"
  | "Full-Stack / Web"
  | "Other"
  | "Unclassified";

export interface AnalyticsFilterParams {
  period_preset?: PeriodPresetChoice;
  date_from?: string;
  date_to?: string;
  tz?: string;
  company_id?: number;
  role_category?: RoleCategoryChoice;
  source?: string;
  application_status?: string;
  resume_version_id?: number;
}

export interface RateRatioOut {
  numerator: number;
  denominator: number;
  rate_pct: number | null;
}

export interface AnalyticsFilterEcho {
  period_preset: PeriodPresetChoice;
  timezone: string;
  today_local: string;
  date_from: string | null;
  date_to: string | null;
  boundary_note: string;
  company_id: number | null;
  role_category: RoleCategoryChoice | null;
  source: string | null;
  application_status: string | null;
  resume_version_id: number | null;
}

export interface CareerSummaryOverview {
  jobs_discovered: number;
  jobs_shortlisted: number;
  applications_started: number;
  applications_submitted: number;
  applications_confirmed_submitted: number;
  applications_uncertain_submission: number;
  applications_with_responses: number;
  interviews: number;
  offers: number;
  offers_accepted: number;
  rejections: number;
  withdrawals: number;
  pending_applications: number;
  upcoming_followups: number;
  overdue_followups: number;
  pipeline_stage_distribution: Record<string, number>;
}

export interface ConversionTransitionMetric {
  key: string;
  label: string;
  from_stage: string;
  to_stage: string;
  entity: "job" | "application";
  numerator: number;
  denominator: number;
  rate_pct: number | null;
  status: "computed" | "unavailable_insufficient_data";
  date_range: string;
  cohort_method: string;
  data_coverage_note: string;
}

export interface RoleCategoryStatsItem {
  role_category: RoleCategoryChoice;
  jobs_count: number;
  applications_count: number;
  submitted_count: number;
  confirmed_submitted_count: number;
  responses_count: number;
  interviews_count: number;
  offers_count: number;
  accepted_count: number;
  rejections_count: number;
  withdrawals_count: number;
  response_rate: RateRatioOut;
  interview_rate: RateRatioOut;
  offer_rate: RateRatioOut;
  pipeline_distribution: Record<string, number>;
}

export interface JobRoleClassificationItem {
  job_id: number;
  title: string;
  company_name: string;
  role_category: RoleCategoryChoice;
  classification_source: "auto_keyword" | "user_override";
  confidence: "high" | "medium" | "low";
  reason: string | null;
  updated_at: string | null;
}

export interface JobSourceStatsItem {
  source_key: string;
  discovery_source: string;
  ats_platform: string;
  jobs_discovered: number;
  jobs_shortlisted: number;
  applications_submitted: number;
  confirmed_submitted: number;
  responses_count: number;
  interviews_count: number;
  offers_count: number;
  response_rate: RateRatioOut;
  interview_rate: RateRatioOut;
  offer_rate: RateRatioOut;
}

export interface ResumeVersionAnalyticsItem {
  version_ref_key: string;
  resume_version_id: number | null;
  version_label: string;
  job_id_origin: number | null;
  version_status: string;
  is_created: boolean;
  is_approved: boolean;
  is_released: boolean;
  role_categories_targeted: string[];
  applications_associated: number;
  submitted_count: number;
  responses_count: number;
  interviews_count: number;
  offers_count: number;
  rejections_count: number;
  response_rate: RateRatioOut;
  interview_rate: RateRatioOut;
  offer_rate: RateRatioOut;
  association_note: string;
}

export interface ResumeVersionAnalyticsResponse {
  filters: AnalyticsFilterEcho;
  versions_created_count: number;
  versions_approved_count: number;
  versions_released_count: number;
  associated_submitted_apps_count: number;
  unlinked_submitted_apps_count: number;
  items: ResumeVersionAnalyticsItem[];
  observational_disclaimer: string;
}

export interface ResponseTimeObservationSample {
  application_id: number;
  job_id: number;
  company_name: string;
  job_title: string;
  days: number;
  start_at: string;
  end_at: string;
  start_source: string;
  end_source: string;
}

export interface ResponseTimeMetricStats {
  metric_key: string;
  label: string;
  median_days: number | null;
  mean_days: number | null;
  min_days: number | null;
  max_days: number | null;
  observation_count: number;
  missing_data_count: number;
  unanswered_count: number;
  date_range: string;
  methodology_note: string;
  samples: ResponseTimeObservationSample[];
}

export interface ResponseTimeAnalyticsResponse {
  filters: AnalyticsFilterEcho;
  metrics: ResponseTimeMetricStats[];
  unanswered_applications_count: number;
  recorded_response_disclaimer: string;
}

export interface AnalyticsDataQualityReport {
  total_jobs: number;
  jobs_with_recorded_source: number;
  jobs_unknown_source: number;
  jobs_unclassified_role: number;
  total_applications: number;
  submitted_applications: number;
  confirmed_submitted_applications: number;
  uncertain_submission_applications: number;
  apps_missing_applied_at: number;
  submitted_apps_linked_resume: number;
  submitted_apps_unlinked_resume: number;
  submitted_apps_with_recorded_response: number;
  submitted_apps_unanswered: number;
  warnings: string[];
}

export interface CareerTrendPoint {
  bucket_label: string;
  bucket_start: string;
  bucket_end: string;
  jobs_discovered: number;
  applications_submitted: number;
  responses_recorded: number;
  interviews_reached: number;
}

export interface CareerAnalyticsDashboardResponse {
  filters: AnalyticsFilterEcho;
  summary: CareerSummaryOverview;
  funnel_transitions: ConversionTransitionMetric[];
  role_categories: RoleCategoryStatsItem[];
  job_classifications: JobRoleClassificationItem[];
  sources: JobSourceStatsItem[];
  resume_versions: ResumeVersionAnalyticsResponse;
  response_times: ResponseTimeAnalyticsResponse;
  trend_series: CareerTrendPoint[];
  data_quality: AnalyticsDataQualityReport;
  filter_options: {
    companies?: Array<{ id: number; label: string }>;
    role_categories?: Array<{ id: string; label: string }>;
    sources?: Array<{ id: string; label: string }>;
    statuses?: Array<{ id: string; label: string }>;
    resume_versions?: Array<{ id: number; label: string }>;
  };
}

function buildFilterQuery(params: AnalyticsFilterParams): string {
  const sp = new URLSearchParams();
  if (params.period_preset) sp.set("period_preset", params.period_preset);
  if (params.date_from) sp.set("date_from", params.date_from);
  if (params.date_to) sp.set("date_to", params.date_to);
  if (params.tz) sp.set("tz", params.tz);
  if (params.company_id) sp.set("company_id", String(params.company_id));
  if (params.role_category) sp.set("role_category", params.role_category);
  if (params.source) sp.set("source", params.source);
  if (params.application_status) sp.set("application_status", params.application_status);
  if (params.resume_version_id) sp.set("resume_version_id", String(params.resume_version_id));
  const q = sp.toString();
  return q ? `?${q}` : "";
}

export function fetchCareerAnalyticsDashboard(
  params: AnalyticsFilterParams = {},
): Promise<CareerAnalyticsDashboardResponse> {
  return apiFetch<CareerAnalyticsDashboardResponse>(
    `/analytics/career/dashboard${buildFilterQuery(params)}`,
  );
}

export function updateJobRoleCategory(
  jobId: number,
  roleCategory: RoleCategoryChoice,
  reason?: string,
): Promise<JobRoleClassificationItem> {
  return apiFetch<JobRoleClassificationItem>(
    `/analytics/career/role-categories/${jobId}`,
    {
      method: "PUT",
      body: JSON.stringify({ role_category: roleCategory, reason: reason || null }),
    },
  );
}
