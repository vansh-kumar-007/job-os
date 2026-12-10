import { apiFetch } from "./client";
import type { CostClassification, ResourceItem, ResourceType } from "./resources";

export type TrackStatus =
  | "not_started"
  | "in_progress"
  | "paused"
  | "completed"
  | "archived";

export type ModuleStatus =
  | "not_started"
  | "in_progress"
  | "completed"
  | "skipped";

export type TargetLevel = "L1" | "L2" | "L3" | "L4" | "L5";

export interface TrackJobLink {
  id: number;
  track_id: number;
  job_id: number;
  job_title: string;
  company_name: string;
  application_status: string | null;
  requirement_id: number | null;
  relevance_classification: "mandatory" | "preferred" | "optional" | "needs_review";
  relevance_reason: string | null;
  is_active_link: boolean;
  created_at: string;
}

export interface TrackModule {
  id: number;
  track_id: number;
  module_order: number;
  title: string;
  learning_objective: string;
  description: string | null;
  prerequisite_module_id: number | null;
  prerequisite_module_title: string | null;
  prerequisite_note: string | null;
  estimated_minutes: number;
  practice_activity: string | null;
  completion_criteria: string | null;
  assessment_slot_label: string | null;
  status: ModuleStatus;
  is_starter_authored: boolean;
  user_notes: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TrackResourceLink {
  id: number;
  track_id: number;
  module_id: number | null;
  resource_id: number;
  access_verified_free: boolean;
  user_reviewed: boolean;
  usefulness_rating: number | null;
  notes: string | null;
  created_at: string;
  resource: ResourceItem;
}

export interface LearningTrackAudit {
  id: number;
  track_id: number;
  action: string;
  actor: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface LearningTrackDetail {
  id: number;
  canonical_key: string;
  skill_id: number | null;
  skill_display_name: string | null;
  candidate_proficiency: string | null;
  skill_level_auto_promoted: boolean;
  title: string;
  description: string | null;
  track_scope: string;
  target_level: TargetLevel;
  status: TrackStatus;
  estimated_hours: number;
  is_starter_authored: boolean;
  reused_existing_track: boolean;
  notes: string | null;
  progress_pct: number;
  completed_modules_count: number;
  total_modules_count: number;
  linked_jobs: TrackJobLink[];
  modules: TrackModule[];
  resources: TrackResourceLink[];
  audit_logs: LearningTrackAudit[];
  started_at: string | null;
  completed_at: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface GenerateStarterTrackPayload {
  gap_item_id?: number;
  canonical_key?: string;
  display_name?: string;
  target_level?: TargetLevel;
  track_scope?: string;
  job_ids?: number[];
  notes?: string;
}

export async function createOrReuseSharedTrack(
  payload: GenerateStarterTrackPayload,
): Promise<LearningTrackDetail> {
  return apiFetch<LearningTrackDetail>("/learning/tracks/starter", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchLearningTracks(params?: {
  status?: TrackStatus;
  jobId?: number;
}): Promise<LearningTrackDetail[]> {
  const qs = new URLSearchParams();
  if (params?.status) qs.set("status", params.status);
  if (params?.jobId !== undefined) qs.set("job_id", String(params.jobId));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<LearningTrackDetail[]>(`/learning/tracks${suffix}`);
}

export async function fetchLearningTrackDetail(
  trackId: number,
): Promise<LearningTrackDetail> {
  return apiFetch<LearningTrackDetail>(`/learning/tracks/${trackId}`);
}

export async function updateLearningTrack(
  trackId: number,
  payload: {
    title?: string;
    description?: string;
    target_level?: TargetLevel;
    status?: TrackStatus;
    estimated_hours?: number;
    notes?: string;
  },
): Promise<LearningTrackDetail> {
  return apiFetch<LearningTrackDetail>(`/learning/tracks/${trackId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function addTrackModule(
  trackId: number,
  payload: {
    title: string;
    learning_objective: string;
    description?: string;
    prerequisite_module_id?: number | null;
    prerequisite_note?: string;
    estimated_minutes?: number;
    practice_activity?: string;
    completion_criteria?: string;
  },
): Promise<LearningTrackDetail> {
  return apiFetch<LearningTrackDetail>(`/learning/tracks/${trackId}/modules`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateTrackModule(
  trackId: number,
  moduleId: number,
  payload: {
    title?: string;
    learning_objective?: string;
    prerequisite_module_id?: number | null;
    clear_prerequisite?: boolean;
    status?: ModuleStatus;
    user_notes?: string;
    bypass_prerequisite?: boolean;
  },
): Promise<LearningTrackDetail> {
  return apiFetch<LearningTrackDetail>(
    `/learning/tracks/${trackId}/modules/${moduleId}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export async function reorderTrackModules(
  trackId: number,
  orderedModuleIds: number[],
): Promise<LearningTrackDetail> {
  return apiFetch<LearningTrackDetail>(
    `/learning/tracks/${trackId}/modules/reorder`,
    {
      method: "POST",
      body: JSON.stringify({ ordered_module_ids: orderedModuleIds }),
    },
  );
}

export async function linkJobToTrack(
  trackId: number,
  payload: {
    job_id: number;
    relevance_classification?: "mandatory" | "preferred" | "optional" | "needs_review";
    relevance_reason?: string;
  },
): Promise<LearningTrackDetail> {
  return apiFetch<LearningTrackDetail>(`/learning/tracks/${trackId}/jobs`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function unlinkJobFromTrack(
  trackId: number,
  jobId: number,
): Promise<LearningTrackDetail> {
  return apiFetch<LearningTrackDetail>(`/learning/tracks/${trackId}/jobs/${jobId}`, {
    method: "DELETE",
  });
}

export async function attachFreeResourceToTrack(
  trackId: number,
  payload: {
    existing_resource_id?: number;
    title?: string;
    resource_type?: ResourceType;
    url?: string;
    cost_classification?: CostClassification;
    summary?: string;
    module_id?: number | null;
    user_reviewed?: boolean;
    usefulness_rating?: number;
    notes?: string;
  },
): Promise<LearningTrackDetail> {
  return apiFetch<LearningTrackDetail>(`/learning/tracks/${trackId}/resources`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
