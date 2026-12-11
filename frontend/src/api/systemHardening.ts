import { API_BASE, apiFetch } from "./client";

export type BackupTriggerMode = "manual" | "cli_scheduled" | "pre_restore";
export type BackupStatusChoice = "in_progress" | "verified" | "failed" | "incomplete";
export type RestoreModeChoice = "staging_drill" | "new_directory" | "active_replacement";
export type ExportFormatChoice = "csv_bundle" | "json";

export interface BackupPolicyConfig {
  frequency: "manual_only" | "daily" | "weekly";
  retention_count: number;
  retention_days: number;
  min_free_disk_mb: number;
}

export interface BackupRunResponse {
  id: number;
  backup_id: string;
  trigger_mode: BackupTriggerMode;
  status: BackupStatusChoice;
  backup_rel_path: string;
  schema_version: string;
  migration_version: string;
  db_sha256: string | null;
  db_integrity_result: string | null;
  included_artifact_count: number;
  total_size_bytes: number;
  manifest_rel_path: string | null;
  manifest_sha256: string | null;
  missing_files: string[];
  excluded_categories: string[];
  disk_free_bytes: number;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface RestoreDrillResponse {
  id: number;
  backup_run_id: number | null;
  backup_id_ref: string;
  restore_mode: RestoreModeChoice;
  target_dir_label: string;
  status: "staged_verified" | "failed" | "activated" | "rolled_back";
  manifest_verified: boolean;
  db_integrity_ok: boolean;
  fk_check_ok: boolean;
  artifact_hashes_matched: number;
  total_artifacts_checked: number;
  missing_or_mismatched: string[];
  report: Record<string, unknown>;
  user_confirmed: boolean;
  pre_restore_backup_id: string | null;
  created_at: string;
}

export interface ExportPreviewOrResultResponse {
  id: number | null;
  preview_only: boolean;
  export_format: ExportFormatChoice;
  selected_entities: string[];
  date_from: string | null;
  date_to: string | null;
  include_private_notes: boolean;
  pii_confirmed: boolean;
  pii_warning: string;
  non_recoverable_notice: string;
  excluded_sensitive_categories: string[];
  record_counts: Record<string, number>;
  output_rel_path: string | null;
  bundle_sha256: string | null;
  warnings: string[];
  created_at: string | null;
}

export interface SecurityFindingItem {
  finding_key: string;
  title: string;
  severity: "critical" | "high" | "medium" | "low" | "informational";
  affected_component: string;
  evidence_ref: string;
  impact: string;
  validation_method: string;
  remediation: string;
  status: "pass_verified" | "finding_open" | "manual_review_needed" | "out_of_scope";
}

export interface SecurityAuditRunResponse {
  id: number;
  audit_version: string;
  status: "completed" | "completed_with_findings";
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  info_count: number;
  disclaimer: string;
  findings: SecurityFindingItem[];
  created_at: string;
}

export interface ReleaseCheckItem {
  check_key: string;
  category: string;
  title: string;
  status: "passed" | "failed" | "blocked" | "not_run" | "manual_verification_required";
  details: string;
}

export interface ReleaseVerificationRunResponse {
  id: number;
  app_version: string;
  migration_version: string;
  overall_status: "passed" | "passed_with_manual_notes" | "failed" | "blocked";
  passed_count: number;
  failed_count: number;
  blocked_count: number;
  not_run_count: number;
  manual_required_count: number;
  checks: ReleaseCheckItem[];
  known_limitations: string[];
  created_at: string;
}

export interface SystemHardeningWorkspaceResponse {
  backup_policy: BackupPolicyConfig;
  last_verified_backup_at: string | null;
  scheduler_command: string;
  backups: BackupRunResponse[];
  restore_drills: RestoreDrillResponse[];
  exports: ExportPreviewOrResultResponse[];
  latest_security_audit: SecurityAuditRunResponse | null;
  latest_release_verification: ReleaseVerificationRunResponse | null;
}

export function fetchSystemWorkspace(): Promise<SystemHardeningWorkspaceResponse> {
  return apiFetch<SystemHardeningWorkspaceResponse>("/system/workspace");
}

export function updateBackupPolicy(
  patch: Partial<BackupPolicyConfig>,
): Promise<BackupPolicyConfig> {
  return apiFetch<BackupPolicyConfig>("/system/backups/policy", {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function runManualBackup(): Promise<BackupRunResponse> {
  return apiFetch<BackupRunResponse>("/system/backups/run", {
    method: "POST",
    body: JSON.stringify({ trigger_mode: "manual", apply_retention: true }),
  });
}

export function runRestoreDrill(payload: {
  backup_id: string;
  restore_mode: RestoreModeChoice;
  target_new_dir?: string;
  confirm_destructive_replacement?: boolean;
  confirmation_phrase?: string;
}): Promise<RestoreDrillResponse> {
  return apiFetch<RestoreDrillResponse>("/system/backups/restore", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function runExportAction(payload: {
  export_format: ExportFormatChoice;
  entities: string[];
  include_private_notes: boolean;
  confirm_pii_export: boolean;
  preview_only: boolean;
}): Promise<ExportPreviewOrResultResponse> {
  return apiFetch<ExportPreviewOrResultResponse>("/system/exports/run", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function exportDownloadUrl(exportId: number): string {
  return `${API_BASE}/system/exports/${exportId}/download`;
}

export function runSecurityAudit(): Promise<SecurityAuditRunResponse> {
  return apiFetch<SecurityAuditRunResponse>("/system/security-audit/run", {
    method: "POST",
  });
}

export function runReleaseVerification(): Promise<ReleaseVerificationRunResponse> {
  return apiFetch<ReleaseVerificationRunResponse>("/system/release-verification/run", {
    method: "POST",
  });
}
