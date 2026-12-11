import { useCallback, useEffect, useState } from "react";
import { Download, Play, RefreshCw, ShieldAlert } from "lucide-react";
import {
  exportDownloadUrl,
  fetchSystemWorkspace,
  runExportAction,
  runManualBackup,
  runReleaseVerification,
  runRestoreDrill,
  runSecurityAudit,
  updateBackupPolicy,
  type ExportFormatChoice,
  type ExportPreviewOrResultResponse,
  type RestoreModeChoice,
  type SystemHardeningWorkspaceResponse,
} from "../api/systemHardening";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

const ENTITY_OPTIONS = [
  "profile_and_education",
  "skills_and_evidence",
  "companies_and_jobs",
  "applications_and_history",
  "follow_ups",
  "contacts_and_interactions",
  "resume_metadata",
  "learning_and_assessments",
  "mock_interviews",
  "project_deep_dives",
  "outreach_drafts",
  "submission_verifications",
];

export function BackupsPage() {
  const [ws, setWs] = useState<SystemHardeningWorkspaceResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Restore controls
  const [selectedBackupId, setSelectedBackupId] = useState("");
  const [restoreMode, setRestoreMode] = useState<RestoreModeChoice>("staging_drill");
  const [targetNewDir, setTargetNewDir] = useState("");
  const [confirmActive, setConfirmActive] = useState(false);
  const [confirmPhrase, setConfirmPhrase] = useState("");

  // Export controls
  const [exportFormat, setExportFormat] = useState<ExportFormatChoice>("json");
  const [selectedEntities, setSelectedEntities] = useState<string[]>(ENTITY_OPTIONS);
  const [includePrivateNotes, setIncludePrivateNotes] = useState(false);
  const [confirmPii, setConfirmPii] = useState(false);
  const [exportPreview, setExportPreview] = useState<ExportPreviewOrResultResponse | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchSystemWorkspace();
      setWs(data);
      const firstVerified = data.backups.find((b) => b.status === "verified");
      if (firstVerified && !selectedBackupId) {
        setSelectedBackupId(firstVerified.backup_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load system hardening workspace.");
    } finally {
      setLoading(false);
    }
  }, [selectedBackupId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleBackupNow() {
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const b = await runManualBackup();
      setSelectedBackupId(b.backup_id);
      setNotice(`Backup ${b.backup_id} finished with status "${b.status}".`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backup failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRestore() {
    if (!selectedBackupId) return;
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const d = await runRestoreDrill({
        backup_id: selectedBackupId,
        restore_mode: restoreMode,
        target_new_dir: restoreMode === "new_directory" ? targetNewDir || undefined : undefined,
        confirm_destructive_replacement: restoreMode === "active_replacement" && confirmActive,
        confirmation_phrase: restoreMode === "active_replacement" ? confirmPhrase : undefined,
      });
      setNotice(
        `Restore (${d.restore_mode}) status: ${d.status}. Verified hashes: ${d.artifact_hashes_matched}/${d.total_artifacts_checked}.`,
      );
      setConfirmActive(false);
      setConfirmPhrase("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Restore failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleExport(previewOnly: boolean) {
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const res = await runExportAction({
        export_format: exportFormat,
        entities: selectedEntities,
        include_private_notes: includePrivateNotes,
        confirm_pii_export: confirmPii,
        preview_only: previewOnly,
      });
      if (previewOnly) {
        setExportPreview(res);
      } else {
        setExportPreview(res);
        setNotice(`Export saved to ${res.output_rel_path} (SHA-256 verified).`);
        await load();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSecurityAudit() {
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const res = await runSecurityAudit();
      setNotice(`Security Audit ${res.audit_version}: ${res.status} (${res.findings.length} checks).`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Security audit failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReleaseCheck() {
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const res = await runReleaseVerification();
      setNotice(
        `Release verification: ${res.overall_status} (${res.passed_count} passed, ${res.blocked_count} blocked, ${res.manual_required_count} manual).`,
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Release verification failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
            Backups, Restore Drills, Data Export &amp; Hardening
          </h2>
          <p className="text-sm text-[var(--text-secondary)]">
            WAL-consistent hot backups under D:\JobOS_Data, staging restore verification, CSV/JSON export controls, local security audit &amp; release verification.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge
            label={ws?.last_verified_backup_at ? "Verified Backup Present" : "No Backup Yet"}
            tone={ws?.last_verified_backup_at ? "forest" : "earth"}
          />
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {notice && (
        <div role="status" className="rounded border border-[#354C3C]/35 bg-[#354C3C]/12 px-3 py-2 text-xs font-medium">
          {notice}
        </div>
      )}
      {error && <ErrorState title="Action Error" message={error} onRetry={() => void load()} />}
      {loading && !ws && (
        <LoadingState message="Loading Backup Manager, Export Center & Hardening diagnostics..." />
      )}
      {ws && (
        <>

      {/* 1. Backup Manager */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              1. Atomic Backup Manager
            </h3>
            <p className="text-xs text-[var(--text-secondary)]">
              SQLite hot backup API + vault documents + SHA-256 manifests. Excludes .venv, node_modules, caches, cookies, and .env secrets.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleBackupNow()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0]"
          >
            <Play className="h-3.5 w-3.5" />
            Create Verified Backup
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-4 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs">
          <label className="flex items-center gap-1.5">
            Schedule:
            <select
              aria-label="Backup Frequency"
              value={ws.backup_policy.frequency}
              onChange={(e) =>
                void updateBackupPolicy({
                  frequency: e.target.value as "manual_only" | "daily" | "weekly",
                }).then(load)
              }
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
            >
              <option value="manual_only">Manual Only</option>
              <option value="daily">Daily CLI</option>
              <option value="weekly">Weekly CLI</option>
            </select>
          </label>
          <span>Retention count: {ws.backup_policy.retention_count} · Days: {ws.backup_policy.retention_days}</span>
          <span className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
            CLI: {ws.scheduler_command}
          </span>
        </div>

        {ws.backups.length === 0 ? (
          <EmptyState
            title="No Vault Backups Recorded Yet"
            description="Create a verified backup to establish your recoverable restore point."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                  <th className="py-2 pr-3">Backup ID</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Migration</th>
                  <th className="py-2 pr-3">Artifacts</th>
                  <th className="py-2 pr-3">Size</th>
                  <th className="py-2 pr-3">DB SHA-256 (prefix)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]/60">
                {ws.backups.map((b) => (
                  <tr key={b.id}>
                    <td className="py-2 pr-3 font-mono-tabular font-medium">{b.backup_id}</td>
                    <td className="py-2 pr-3">
                      <StatusBadge
                        label={b.status}
                        tone={b.status === "verified" ? "forest" : b.status === "incomplete" ? "earth" : "charcoal"}
                      />
                    </td>
                    <td className="py-2 pr-3 font-mono-tabular">{b.migration_version}</td>
                    <td className="py-2 pr-3 font-mono-tabular">{b.included_artifact_count}</td>
                    <td className="py-2 pr-3 font-mono-tabular">{b.total_size_bytes} B</td>
                    <td className="py-2 pr-3 font-mono-tabular">{b.db_sha256?.slice(0, 12) ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* 2. Restore Workflow & Drill */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
        <div>
          <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
            2. Restore Verification Drill &amp; Safe Recovery
          </h3>
          <p className="text-xs text-[var(--text-secondary)]">
            Defaults to isolated staging drill or restoring into a clean new directory without ever modifying live active data.
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-3 text-xs">
          <label className="block">
            Backup Point
            <select
              aria-label="Select Backup for Restore"
              value={selectedBackupId}
              onChange={(e) => setSelectedBackupId(e.target.value)}
              className="mt-1 block rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            >
              <option value="">-- Select verified backup --</option>
              {ws.backups
                .filter((b) => b.status === "verified")
                .map((b) => (
                  <option key={b.backup_id} value={b.backup_id}>
                    {b.backup_id} ({b.included_artifact_count} files)
                  </option>
                ))}
            </select>
          </label>

          <label className="block">
            Restore Mode
            <select
              aria-label="Restore Mode"
              value={restoreMode}
              onChange={(e) => setRestoreMode(e.target.value as RestoreModeChoice)}
              className="mt-1 block rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            >
              <option value="staging_drill">Isolated Staging Drill (Non-Destructive)</option>
              <option value="new_directory">Restore to New Directory (Safe Default Copy)</option>
              <option value="active_replacement">Replace Active DB (Guarded Confirmation)</option>
            </select>
          </label>

          {restoreMode === "new_directory" && (
            <input
              type="text"
              placeholder="snapshot_folder_name"
              value={targetNewDir}
              onChange={(e) => setTargetNewDir(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            />
          )}

          <button
            type="button"
            disabled={busy || !selectedBackupId}
            onClick={() => void handleRestore()}
            className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] disabled:opacity-50"
          >
            Run Restore Drill
          </button>
        </div>

        {restoreMode === "active_replacement" && (
          <div className="rounded border border-[#754B39]/50 bg-[#754B39]/10 p-3 text-xs space-y-2">
            <div className="flex items-center gap-1.5 font-semibold text-[#754B39]">
              <ShieldAlert className="h-4 w-4" />
              Destructive Active Replacement Safeguard
            </div>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={confirmActive}
                onChange={(e) => setConfirmActive(e.target.checked)}
              />
              I confirm creating a pre-restore backup and replacing the active SQLite database.
            </label>
            <input
              type="text"
              placeholder="Type: REPLACE ACTIVE VAULT"
              value={confirmPhrase}
              onChange={(e) => setConfirmPhrase(e.target.value)}
              className="w-full max-w-xs rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
            />
          </div>
        )}

        {ws.restore_drills.length > 0 && (
          <div className="space-y-1 text-xs">
            {ws.restore_drills.slice(0, 5).map((d) => (
              <div
                key={d.id}
                className="flex flex-wrap items-center justify-between rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5"
              >
                <span>
                  <strong>{d.backup_id_ref}</strong> · {d.restore_mode} → <code className="font-mono-tabular">{d.target_dir_label}</code>
                </span>
                <span className="font-mono-tabular">
                  {d.status} · DB OK={String(d.db_integrity_ok)} · FK OK={String(d.fk_check_ok)} · Hashes {d.artifact_hashes_matched}/{d.total_artifacts_checked}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 3. Data Export Center */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              3. Portable CSV Bundle &amp; JSON Export Center
            </h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Inspection export ONLY (cannot restore Vault binaries/files; excludes resume PDFs, .tex, API keys, and cookies; neutralizes CSV formulas).
            </p>
          </div>
          <StatusBadge label="Non-Recoverable Data Export" tone="charcoal" />
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <select
            aria-label="Export Format"
            value={exportFormat}
            onChange={(e) => setExportFormat(e.target.value as ExportFormatChoice)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
          >
            <option value="json">Portable Versioned JSON</option>
            <option value="csv_bundle">UTF-8 Normalized CSV Bundle (.zip)</option>
          </select>

          <label className="inline-flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={includePrivateNotes}
              onChange={(e) => setIncludePrivateNotes(e.target.checked)}
            />
            Include private notes &amp; contact PII
          </label>

          <label className="inline-flex items-center gap-1.5 font-medium text-[#754B39]">
            <input
              type="checkbox"
              checked={confirmPii}
              onChange={(e) => setConfirmPii(e.target.checked)}
            />
            Confirm PII review before exporting
          </label>

          <button
            type="button"
            disabled={busy || selectedEntities.length === 0}
            onClick={() => void handleExport(true)}
            className="rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs disabled:opacity-50"
          >
            Preview Export
          </button>
          <button
            type="button"
            disabled={busy || !confirmPii || selectedEntities.length === 0}
            onClick={() => void handleExport(false)}
            className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] disabled:opacity-50"
          >
            Generate Export
          </button>
        </div>

        <div className="flex flex-wrap gap-2 text-[11px]">
          {ENTITY_OPTIONS.map((ent) => {
            const checked = selectedEntities.includes(ent);
            return (
              <label
                key={ent}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 cursor-pointer"
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={(e) => {
                    if (e.target.checked) {
                      setSelectedEntities((prev) => (prev.includes(ent) ? prev : [...prev, ent]));
                    } else {
                      setSelectedEntities((prev) => prev.filter((item) => item !== ent));
                    }
                  }}
                />
                <span>{ent}</span>
              </label>
            );
          })}
        </div>

        {exportPreview && (
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1">
            <div className="font-semibold">{exportPreview.non_recoverable_notice}</div>
            <div>PII Warning: {exportPreview.pii_warning}</div>
            <div className="font-mono-tabular text-[11px]">
              Counts: {JSON.stringify(exportPreview.record_counts)}
            </div>
            {exportPreview.id && (
              <a
                href={exportDownloadUrl(exportPreview.id)}
                className="inline-flex items-center gap-1 font-medium text-[var(--accent-forest)] underline"
              >
                <Download className="h-3.5 w-3.5" />
                Download {exportPreview.output_rel_path}
              </a>
            )}
          </div>
        )}
      </section>

      {/* 4 & 5. Security Audit & Release Verification */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                4. Local Security Audit
              </h3>
              <p className="text-xs text-[var(--text-secondary)]">
                Deterministic static &amp; runtime config check (NOT a penetration test).
              </p>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleSecurityAudit()}
              className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0]"
            >
              Run Security Audit
            </button>
          </div>
          {ws.latest_security_audit ? (
            <div className="space-y-1.5 text-xs">
              <div className="font-mono-tabular">
                Status: <strong>{ws.latest_security_audit.status}</strong> · Crit:{" "}
                {ws.latest_security_audit.critical_count} · High:{" "}
                {ws.latest_security_audit.high_count} · Med:{" "}
                {ws.latest_security_audit.medium_count} · Low:{" "}
                {ws.latest_security_audit.low_count}
              </div>
              {ws.latest_security_audit.findings.slice(0, 6).map((f) => (
                <div
                  key={f.finding_key}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2"
                >
                  <div className="flex items-center justify-between gap-2 font-medium">
                    <span>{f.title}</span>
                    <StatusBadge
                      label={`${f.severity} · ${f.status}`}
                      tone={f.status === "pass_verified" ? "forest" : "earth"}
                    />
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)]">{f.evidence_ref}</div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-[var(--text-secondary)]">No security audit recorded yet.</p>
          )}
        </section>

        <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                5. Release Readiness Verification
              </h3>
              <p className="text-xs text-[var(--text-secondary)]">
                Distinguishes passed, failed, blocked, not_run &amp; manual verification gates cleanly.
              </p>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleReleaseCheck()}
              className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0]"
            >
              Run Release Check
            </button>
          </div>
          {ws.latest_release_verification ? (
            <div className="space-y-1.5 text-xs">
              <div className="font-mono-tabular">
                Overall: <strong>{ws.latest_release_verification.overall_status}</strong> · Migration:{" "}
                {ws.latest_release_verification.migration_version} · Passed:{" "}
                {ws.latest_release_verification.passed_count} · Blocked:{" "}
                {ws.latest_release_verification.blocked_count} · Manual:{" "}
                {ws.latest_release_verification.manual_required_count}
              </div>
              {ws.latest_release_verification.checks.map((ck) => (
                <div
                  key={ck.check_key}
                  className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
                >
                  <span>{ck.title}</span>
                  <StatusBadge
                    label={ck.status}
                    tone={ck.status === "passed" ? "forest" : ck.status === "failed" ? "earth" : "charcoal"}
                  />
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-[var(--text-secondary)]">No release verification report recorded yet.</p>
          )}
        </section>
      </div>
        </>
      )}
    </div>
  );
}
