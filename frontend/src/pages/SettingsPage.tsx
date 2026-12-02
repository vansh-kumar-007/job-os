import { useCallback, useEffect, useState } from "react";
import {
  fetchSettings,
  updateSettings,
  type SettingsResponse,
} from "../api/system";
import { AiProvidersDashboard } from "../components/AiProvidersDashboard";
import { LatexCompilerStatusPanel } from "../components/LatexCompilerStatusPanel";
import { ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

interface SettingsPageProps {
  onThemeSync?: (theme: "light" | "dark") => void;
}

export function SettingsPage({ onThemeSync }: SettingsPageProps) {
  const [data, setData] = useState<SettingsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchSettings();
      setData(res);
      onThemeSync?.(res.preferences.theme);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings.");
    } finally {
      setLoading(false);
    }
  }, [onThemeSync]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handlePreferenceChange(
    patch: Partial<SettingsResponse["preferences"]>,
  ) {
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      const updated = await updateSettings(patch);
      setData(updated);
      onThemeSync?.(updated.preferences.theme);
      setNotice("Preferences saved to SQLite settings table.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <LoadingState message="Loading non-secret runtime settings..." />;
  if (error && !data) {
    return (
      <ErrorState
        title="Settings Unavailable"
        message={error}
        onRetry={() => void load()}
      />
    );
  }
  if (!data) return null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-[var(--text-primary)]">
            Runtime Settings &amp; Path Diagnostics
          </h2>
          <p className="text-sm text-[var(--text-secondary)]">
            Environment configuration read from FastAPI without exposing API keys or secrets.
          </p>
        </div>
        <StatusBadge label="Secrets Masked" tone="forest" />
      </div>

      {error && (
        <ErrorState
          title="Update Error"
          message={error}
          onRetry={() => void load()}
        />
      )}

      {notice && (
        <div
          role="status"
          className="rounded-md border border-[#354C3C]/35 bg-[#354C3C]/12 px-3 py-2 text-xs font-medium text-[var(--text-primary)]"
        >
          {notice}
        </div>
      )}

      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
        <h3 className="text-sm font-semibold text-[var(--text-primary)]">
          Stored UI &amp; Workflow Preferences
        </h3>
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Theme Palette
            </label>
            <div className="mt-1.5 flex gap-2">
              {(["light", "dark"] as const).map((option) => (
                <button
                  key={option}
                  type="button"
                  disabled={saving}
                  onClick={() => void handlePreferenceChange({ theme: option })}
                  className={`rounded-md border px-3 py-1.5 text-xs font-medium capitalize transition ${
                    data.preferences.theme === option
                      ? "border-[var(--accent-forest)] bg-[var(--accent-forest)] text-[#E9E2D0]"
                      : "border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-primary)]"
                  }`}
                >
                  {option}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label
              htmlFor="follow-up-days"
              className="block text-xs font-medium text-[var(--text-secondary)]"
            >
              Default Follow-Up Interval (days)
            </label>
            <select
              id="follow-up-days"
              disabled={saving}
              value={data.preferences.default_follow_up_days}
              onChange={(e) =>
                void handlePreferenceChange({
                  default_follow_up_days: Number(e.target.value),
                })
              }
              className="mt-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            >
              {[3, 5, 7, 10, 14].map((days) => (
                <option key={days} value={days}>
                  {days} days
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="timezone-select"
              className="block text-xs font-medium text-[var(--text-secondary)]"
            >
              Reminder Timezone
            </label>
            <select
              id="timezone-select"
              disabled={saving}
              value={data.preferences.timezone}
              onChange={(e) =>
                void handlePreferenceChange({
                  timezone: e.target.value,
                })
              }
              className="mt-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            >
              {[
                "Asia/Kolkata",
                "UTC",
                "Asia/Singapore",
                "Asia/Dubai",
                "Europe/London",
                "America/New_York",
                "America/Los_Angeles",
              ].map((tz) => (
                <option key={tz} value={tz}>
                  {tz}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Table Density
            </label>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                void handlePreferenceChange({
                  compact_tables: !data.preferences.compact_tables,
                })
              }
              className="mt-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)]"
            >
              {data.preferences.compact_tables ? "Compact (On)" : "Standard (Off)"}
            </button>
          </div>
        </div>
      </section>

      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
        <h3 className="text-sm font-semibold text-[var(--text-primary)]">
          External Paths &amp; Cache Configuration
        </h3>
        <dl className="mt-3 grid gap-3 text-xs sm:grid-cols-2">
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
            <dt className="text-[var(--text-secondary)]">JOBOS_DATA_DIR</dt>
            <dd className="font-mono-tabular mt-1 text-[var(--text-primary)]">
              {data.runtime.jobos_data_dir}
            </dd>
          </div>
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
            <dt className="text-[var(--text-secondary)]">SQLite DB Path</dt>
            <dd className="font-mono-tabular mt-1 text-[var(--text-primary)]">
              {data.runtime.sqlite_db_path}
            </dd>
          </div>
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
            <dt className="text-[var(--text-secondary)]">AI Default &amp; Safety</dt>
            <dd className="font-mono-tabular mt-1 text-[var(--text-primary)]">
              {data.runtime.ai.default_provider} · PII Gate:{" "}
              {String(data.runtime.ai.gemini_require_approval_for_pii)} · Grounding Disabled:{" "}
              {String(data.runtime.ai.gemini_disable_grounding)}
            </dd>
          </div>
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
            <dt className="text-[var(--text-secondary)]">Automation Mode &amp; GitHub</dt>
            <dd className="font-mono-tabular mt-1 text-[var(--text-primary)]">
              {data.runtime.jobos_automation_mode} · @{data.runtime.github_username}
            </dd>
          </div>
        </dl>
      </section>

      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
        <h3 className="text-sm font-semibold text-[var(--text-primary)]">
          Optional Credential Flags (Values Never Exposed)
        </h3>
        <div className="mt-3 flex flex-wrap gap-2">
          {Object.entries(data.runtime.credentials_configured).map(([name, configured]) => (
            <StatusBadge
              key={name}
              label={`${name}: ${configured ? "Set" : "Not Set"}`}
              tone={configured ? "forest" : "sage"}
            />
          ))}
        </div>
      </section>

      <AiProvidersDashboard />
      <LatexCompilerStatusPanel />
    </div>
  );
}
