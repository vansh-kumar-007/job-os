import { apiFetch } from "./client";

export interface DiskDriveStatus {
  drive: string;
  total_gb: number;
  free_gb: number;
}

export interface HealthResponse {
  status: string;
  version: string;
  environment: string;
  python_version: string;
  data_dir: {
    path: string;
    exists: boolean;
    writable: boolean;
  };
  database: {
    connected: boolean;
    db_path: string;
    journal_mode: string | null;
    foreign_keys_enabled: boolean | null;
    migrations_applied: number | null;
    error: string | null;
  };
  disk_headroom: DiskDriveStatus[];
  timestamp: string;
}

export interface SettingsResponse {
  runtime: {
    jobos_env: string;
    jobos_log_level: string;
    jobos_data_dir: string;
    sqlite_db_path: string;
    jobos_api_host: string;
    jobos_api_port: number;
    jobos_frontend_url: string;
    cache_paths: {
      uv_cache_dir: string | null;
      playwright_browsers_path: string | null;
      ollama_models: string | null;
      jobos_latex_cache_dir: string | null;
    };
    ai: {
      default_provider: string;
      ollama_base_url: string;
      ollama_default_model: string | null;
      gemini_default_model: string;
      gemini_allow_sensitive_data: boolean;
      gemini_require_approval_for_pii: boolean;
      gemini_disable_grounding: boolean;
    };
    github_username: string;
    jobos_automation_mode: string;
    credentials_configured: {
      gemini_api_key: boolean;
      github_token: boolean;
      himalayas_api_key: boolean;
      the_muse_api_key: boolean;
      adzuna_credentials: boolean;
    };
  };
  preferences: {
    theme: "light" | "dark";
    default_follow_up_days: number;
    compact_tables: boolean;
    timezone: string;
  };
}

export interface SettingsUpdatePayload {
  theme?: "light" | "dark";
  default_follow_up_days?: number;
  compact_tables?: boolean;
  timezone?: string;
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/health");
}

export function fetchSettings(): Promise<SettingsResponse> {
  return apiFetch<SettingsResponse>("/settings");
}

export function updateSettings(payload: SettingsUpdatePayload): Promise<SettingsResponse> {
  return apiFetch<SettingsResponse>("/settings", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}
