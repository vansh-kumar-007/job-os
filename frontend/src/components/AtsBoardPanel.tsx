import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CheckCircle2, History, Link2, Play, RefreshCw, ShieldAlert, Trash2 } from "lucide-react";
import {
  createAtsSource,
  deleteAtsSource,
  extractAtsIdentifier,
  listAtsSources,
  listAtsSyncRuns,
  previewAtsSource,
  syncAtsSource,
  testAtsConnection,
  updateAtsSource,
  type ATSIdentifierExtractResponse,
  type ATSPreviewResponse,
  type ATSProvider,
  type ATSRegion,
  type ATSSourceItem,
  type ATSSyncRun,
  type ATSTestConnectionResponse,
} from "../api/ats";
import { ConfirmDialog } from "./ConfirmDialog";
import { StatusBadge } from "./StatusBadge";

interface AtsBoardPanelProps {
  companyId?: number;
  companyName?: string;
  onJobsImported?: () => void | Promise<void>;
  compact?: boolean;
}

const PROVIDER_LABELS: Record<ATSProvider, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
};

function validationTone(status: ATSSourceItem["validation_status"]) {
  if (status === "valid") return "forest" as const;
  if (status === "unvalidated") return "sage" as const;
  return "earth" as const;
}

function previewStatusTone(status: string) {
  if (status === "new") return "forest" as const;
  if (status === "updated") return "sage" as const;
  if (status === "potential_duplicate") return "earth" as const;
  return "charcoal" as const;
}

function formatPreviewStatus(status: string) {
  if (status === "new") return "New";
  if (status === "updated") return "Updated";
  if (status === "unchanged") return "Already imported";
  return "Potential duplicate";
}

function formatDateTimeShort(raw: string | null): string {
  if (!raw) return "Never";
  return raw.replace("T", " ").replace("Z", " UTC").slice(0, 20);
}

export function AtsBoardPanel({
  companyId,
  companyName,
  onJobsImported,
  compact = false,
}: AtsBoardPanelProps) {
  const [sources, setSources] = useState<ATSSourceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Registration form
  const [showAddForm, setShowAddForm] = useState(false);
  const [boardInput, setBoardInput] = useState("");
  const [providerHint, setProviderHint] = useState<ATSProvider | "">("");
  const [atsRegion, setAtsRegion] = useState<ATSRegion>("global");
  const [companyNameInput, setCompanyNameInput] = useState(companyName ?? "");
  const [notesInput, setNotesInput] = useState("");
  const [extractedInfo, setExtractedInfo] = useState<ATSIdentifierExtractResponse | null>(null);
  const [testResult, setTestResult] = useState<ATSTestConnectionResponse | null>(null);
  const [testingConn, setTestingConn] = useState(false);
  const [savingSource, setSavingSource] = useState(false);

  // Per-source preview & run history state
  const [testingSourceId, setTestingSourceId] = useState<number | null>(null);
  const [previewingSourceId, setPreviewingSourceId] = useState<number | null>(null);
  const [activePreview, setActivePreview] = useState<ATSPreviewResponse | null>(null);
  const [selectedExtIds, setSelectedExtIds] = useState<Record<string, boolean>>({});
  const [allowDuplicates, setAllowDuplicates] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const [runsSourceId, setRunsSourceId] = useState<number | null>(null);
  const [runsHistory, setRunsHistory] = useState<ATSSyncRun[]>([]);
  const [runsLoading, setRunsLoading] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ATSSourceItem | null>(null);

  useEffect(() => {
    if (companyName) {
      setCompanyNameInput(companyName);
    }
  }, [companyName]);

  const loadSources = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await listAtsSources(
        companyId !== undefined ? { company_id: companyId } : undefined,
      );
      setSources(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load ATS board sources.");
    } finally {
      setLoading(false);
    }
  }, [companyId]);

  useEffect(() => {
    void loadSources();
  }, [loadSources]);

  const handleExtractBoardInput = async () => {
    const trimmed = boardInput.trim();
    if (!trimmed) {
      setExtractedInfo(null);
      return;
    }
    try {
      const info = await extractAtsIdentifier(
        trimmed,
        providerHint || null,
        atsRegion,
      );
      setExtractedInfo(info);
      if (!companyId && !companyNameInput.trim()) {
        setCompanyNameInput(
          info.company_match?.exact_match?.name ?? info.inferred_company_name,
        );
      }
      if (info.provider === "lever") {
        setAtsRegion(info.ats_region);
      }
    } catch {
      setExtractedInfo(null);
    }
  };

  const handleTestDraftConnection = async () => {
    if (!boardInput.trim()) return;
    setTestingConn(true);
    setFeedback(null);
    setTestResult(null);
    try {
      const res = await testAtsConnection({
        board_url_or_token: boardInput.trim(),
        provider: providerHint || null,
        ats_region: atsRegion,
      });
      setTestResult(res);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Connection test failed.",
      });
    } finally {
      setTestingConn(false);
    }
  };

  const handleCreateSource = async (e: FormEvent) => {
    e.preventDefault();
    if (!boardInput.trim()) return;
    setSavingSource(true);
    setFeedback(null);
    try {
      const created = await createAtsSource({
        company_id: companyId ?? null,
        company_name: companyId ? null : companyNameInput.trim() || null,
        board_url_or_token: boardInput.trim(),
        provider: providerHint || null,
        ats_region: atsRegion,
        enabled: true,
        notes: notesInput.trim() || null,
      });
      setBoardInput("");
      setNotesInput("");
      setExtractedInfo(null);
      setTestResult(null);
      setShowAddForm(false);
      setFeedback({
        kind: "ok",
        text: `Connected ${PROVIDER_LABELS[created.provider]} board "${created.board_identifier}" for ${created.company_name}. Click Preview Jobs to review openings before importing.`,
      });
      await loadSources();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to register ATS board.",
      });
    } finally {
      setSavingSource(false);
    }
  };

  const handleTestRegisteredSource = async (source: ATSSourceItem) => {
    setTestingSourceId(source.id);
    setFeedback(null);
    try {
      const res = await testAtsConnection({ source_id: source.id });
      setFeedback({
        kind: res.ok ? "ok" : "err",
        text: res.message,
      });
      await loadSources();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to test board connectivity.",
      });
    } finally {
      setTestingSourceId(null);
    }
  };

  const handleToggleEnabled = async (source: ATSSourceItem) => {
    setFeedback(null);
    try {
      const updated = await updateAtsSource(source.id, { enabled: !source.enabled });
      setFeedback({
        kind: "ok",
        text: `${PROVIDER_LABELS[updated.provider]} board "${updated.board_identifier}" ${updated.enabled ? "enabled" : "disabled"}.`,
      });
      await loadSources();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to toggle board state.",
      });
    }
  };

  const handlePreviewBoard = async (source: ATSSourceItem) => {
    setPreviewingSourceId(source.id);
    setFeedback(null);
    try {
      const res = await previewAtsSource(source.id);
      setActivePreview(res);
      setAllowDuplicates(false);
      const initialSelection: Record<string, boolean> = {};
      for (const item of res.postings) {
        if (item.status === "new" || item.status === "updated") {
          initialSelection[item.external_posting_id] = true;
        }
      }
      setSelectedExtIds(initialSelection);
      await loadSources();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to fetch live ATS job board preview.",
      });
      await loadSources();
    } finally {
      setPreviewingSourceId(null);
    }
  };

  const handleExecuteSync = async (importAll: boolean) => {
    if (!activePreview) return;
    const chosenIds = Object.entries(selectedExtIds)
      .filter(([, checked]) => checked)
      .map(([extId]) => extId);
    if (!importAll && chosenIds.length === 0) {
      setFeedback({
        kind: "err",
        text: "Select at least one job posting or click Import All.",
      });
      return;
    }

    setSyncing(true);
    setFeedback(null);
    try {
      const res = await syncAtsSource(activePreview.source.id, {
        import_all: importAll,
        selected_external_ids: importAll ? [] : chosenIds,
        allow_all_duplicates: allowDuplicates,
        mark_missing_delisted: true,
      });
      const r = res.run;
      setFeedback({
        kind: r.failed_count > 0 && r.new_count + r.updated_count === 0 ? "err" : "ok",
        text: `Sync ${r.status}: ${r.new_count} imported, ${r.updated_count} updated, ${r.unchanged_count} unchanged, ${r.duplicate_count} duplicate-skipped, ${r.delisted_count} marked removed from board${r.failed_count > 0 ? `, ${r.failed_count} failed` : ""}.`,
      });
      setActivePreview(null);
      await loadSources();
      if (onJobsImported) {
        await onJobsImported();
      }
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "ATS sync failed.",
      });
    } finally {
      setSyncing(false);
    }
  };

  const handleToggleRuns = async (sourceId: number) => {
    if (runsSourceId === sourceId) {
      setRunsSourceId(null);
      setRunsHistory([]);
      return;
    }
    setRunsSourceId(sourceId);
    setRunsLoading(true);
    try {
      const runs = await listAtsSyncRuns(sourceId);
      setRunsHistory(runs);
    } catch {
      setRunsHistory([]);
    } finally {
      setRunsLoading(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    const id = deleteTarget.id;
    const label = `${PROVIDER_LABELS[deleteTarget.provider]} (${deleteTarget.board_identifier})`;
    setDeleteTarget(null);
    try {
      await deleteAtsSource(id);
      if (activePreview?.source.id === id) setActivePreview(null);
      if (runsSourceId === id) setRunsSourceId(null);
      setFeedback({
        kind: "ok",
        text: `Removed board connection "${label}". Existing imported jobs and workspace files remain intact.`,
      });
      await loadSources();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to remove board registration.",
      });
    }
  };

  const selectedCount = Object.values(selectedExtIds).filter(Boolean).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3
            className={`font-serif-heading font-semibold text-[var(--text-primary)] ${
              compact ? "text-sm" : "text-base"
            }`}
          >
            Official Public ATS Boards ({sources.length})
          </h3>
          <p className="text-xs text-[var(--text-secondary)]">
            Keyless read-only official feeds for Greenhouse, Lever (Global/EU), and Ashby public
            postings. Always previews before importing.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setShowAddForm((v) => !v);
            setTestResult(null);
          }}
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
        >
          <Link2 className="h-3.5 w-3.5" />
          {showAddForm ? "Close Form" : "Connect ATS Board"}
        </button>
      </div>

      {feedback && (
        <div
          role="status"
          className={`rounded-md border px-3 py-2 text-xs ${
            feedback.kind === "ok"
              ? "border-[#354C3C]/35 bg-[#354C3C]/10 text-[var(--text-primary)]"
              : "border-[#754B39]/45 bg-[#754B39]/12 text-[#754B39]"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {showAddForm && (
        <form
          onSubmit={handleCreateSource}
          className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-3"
        >
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <label className="block text-xs font-medium text-[var(--text-secondary)] md:col-span-2">
              Public ATS Board URL or Token *
              <input
                type="text"
                required
                aria-label="Public ATS Board URL or Token"
                value={boardInput}
                onChange={(e) => setBoardInput(e.target.value)}
                onBlur={() => void handleExtractBoardInput()}
                placeholder="https://boards.greenhouse.io/company or https://jobs.lever.co/company"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
              />
            </label>
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Provider (optional if URL pasted)
              <select
                aria-label="ATS Provider"
                value={providerHint}
                onChange={(e) => setProviderHint(e.target.value as ATSProvider | "")}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
              >
                <option value="">Auto-detect from URL</option>
                <option value="greenhouse">Greenhouse</option>
                <option value="lever">Lever</option>
                <option value="ashby">Ashby (Listed Only)</option>
              </select>
            </label>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {!companyId && (
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Company Name (auto-links or creates workspace)
                <input
                  type="text"
                  aria-label="ATS Company Name"
                  value={companyNameInput}
                  onChange={(e) => setCompanyNameInput(e.target.value)}
                  placeholder="Inferred from board URL if blank"
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                />
              </label>
            )}
            {(providerHint === "lever" || extractedInfo?.provider === "lever") && (
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Lever API Region
                <select
                  aria-label="Lever API Region"
                  value={atsRegion}
                  onChange={(e) => setAtsRegion(e.target.value as ATSRegion)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                >
                  <option value="global">Global (api.lever.co)</option>
                  <option value="eu">EU (api.eu.lever.co)</option>
                </select>
              </label>
            )}
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Notes (optional)
              <input
                type="text"
                aria-label="ATS Board Notes"
                value={notesInput}
                onChange={(e) => setNotesInput(e.target.value)}
                placeholder="e.g., India & remote roles"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
              />
            </label>
          </div>

          {extractedInfo && (
            <div className="rounded border border-[#354C3C]/30 bg-[#354C3C]/8 px-3 py-2 text-xs text-[var(--text-primary)]">
              Detected <strong>{PROVIDER_LABELS[extractedInfo.provider]}</strong> token{" "}
              <code className="font-mono-tabular">{extractedInfo.board_identifier}</code> (
              {extractedInfo.ats_region})
              {extractedInfo.existing_source && (
                <span className="ml-2 font-medium text-[#754B39]">
                  Already connected to {extractedInfo.existing_source.company_name}.
                </span>
              )}
            </div>
          )}

          {testResult && (
            <div
              className={`rounded border px-3 py-2 text-xs ${
                testResult.ok
                  ? "border-[#354C3C]/35 bg-[#354C3C]/10 text-[var(--text-primary)]"
                  : "border-[#754B39]/45 bg-[#754B39]/12 text-[#754B39]"
              }`}
            >
              <p className="font-medium">{testResult.message}</p>
              <p className="mt-0.5 text-[11px] text-[var(--text-secondary)]">
                Endpoint: <code className="font-mono-tabular">{testResult.endpoint_url}</code> ·{" "}
                {testResult.latency_ms}ms
              </p>
              {testResult.sample_titles.length > 0 && (
                <p className="mt-1 text-[11px]">
                  Sample titles: {testResult.sample_titles.join(" · ")}
                </p>
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={testingConn || !boardInput.trim()}
              onClick={() => void handleTestDraftConnection()}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)] disabled:opacity-50"
            >
              {testingConn ? "Testing..." : "Test Connection"}
            </button>
            <button
              type="submit"
              disabled={savingSource || !boardInput.trim()}
              className="rounded bg-[var(--accent-forest)] px-3.5 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-50"
            >
              {savingSource ? "Connecting..." : "Save Board Connection"}
            </button>
          </div>
        </form>
      )}

      {error && (
        <div className="rounded border border-[#754B39]/45 bg-[#754B39]/10 p-3 text-xs text-[#754B39]">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-[var(--text-secondary)]">Loading connected ATS boards...</p>
      ) : sources.length === 0 ? (
        <p className="rounded border border-dashed border-[var(--border-subtle)] p-3 text-xs text-[var(--text-secondary)]">
          No public ATS boards connected yet. Add a Greenhouse, Lever, or Ashby board URL to
          preview and import open roles directly.
        </p>
      ) : (
        <ul className="space-y-2.5">
          {sources.map((src) => (
            <li
              key={src.id}
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-[var(--text-primary)]">
                      {!companyId ? `${src.company_name} — ` : ""}
                      {PROVIDER_LABELS[src.provider]} ({src.board_identifier}
                      {src.ats_region === "eu" ? " · EU" : ""})
                    </span>
                    <StatusBadge
                      label={src.validation_status}
                      tone={validationTone(src.validation_status)}
                    />
                    {!src.enabled && <StatusBadge label="disabled" tone="charcoal" />}
                  </div>
                  <p className="mt-1 text-[11px] text-[var(--text-secondary)]">
                    Last sync: {formatDateTimeShort(src.last_successful_sync_at)} · Postings on last
                    fetch: {src.last_posting_count ?? "—"} · Linked active:{" "}
                    {src.linked_active_postings_count}
                    {src.delisted_postings_count > 0
                      ? ` · Removed from board: ${src.delisted_postings_count}`
                      : ""}
                  </p>
                  {src.last_error && (
                    <p className="mt-1 inline-flex items-center gap-1 text-[11px] text-[#754B39]">
                      <ShieldAlert className="h-3 w-3 shrink-0" />
                      {src.last_error}
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={testingSourceId === src.id}
                    onClick={() => void handleTestRegisteredSource(src)}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)] disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-3 w-3" />
                    {testingSourceId === src.id ? "Testing..." : "Test"}
                  </button>
                  <button
                    type="button"
                    disabled={!src.enabled || previewingSourceId === src.id}
                    onClick={() => void handlePreviewBoard(src)}
                    className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 text-[11px] font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-50"
                  >
                    <Play className="h-3 w-3" />
                    {previewingSourceId === src.id ? "Fetching..." : "Preview Jobs"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleToggleEnabled(src)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    {src.enabled ? "Disable" : "Enable"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleToggleRuns(src.id)}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    <History className="h-3 w-3" />
                    Runs
                  </button>
                  <button
                    type="button"
                    aria-label={`Remove ${src.board_identifier}`}
                    onClick={() => setDeleteTarget(src)}
                    className="rounded border border-[#754B39]/35 px-2 py-1 text-[11px] text-[#754B39] hover:bg-[#754B39]/10"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              </div>

              {runsSourceId === src.id && (
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 text-[11px]">
                  <div className="font-semibold text-[var(--text-primary)] mb-1.5">
                    Recent Sync &amp; Preview Runs
                  </div>
                  {runsLoading ? (
                    <p className="text-[var(--text-secondary)]">Loading run history...</p>
                  ) : runsHistory.length === 0 ? (
                    <p className="text-[var(--text-secondary)]">No test or sync runs logged yet.</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left border-collapse">
                        <thead>
                          <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                            <th className="py-1 pr-2">Mode</th>
                            <th className="py-1 pr-2">Status</th>
                            <th className="py-1 pr-2">Fetched</th>
                            <th className="py-1 pr-2">New</th>
                            <th className="py-1 pr-2">Updated</th>
                            <th className="py-1 pr-2">Delisted</th>
                            <th className="py-1 pr-2">Time</th>
                          </tr>
                        </thead>
                        <tbody>
                          {runsHistory.map((run) => (
                            <tr
                              key={run.id}
                              className="border-b border-[var(--border-subtle)]/50 last:border-0"
                            >
                              <td className="py-1 pr-2 capitalize">{run.mode}</td>
                              <td className="py-1 pr-2">{run.status}</td>
                              <td className="py-1 pr-2 font-mono-tabular">{run.total_retrieved}</td>
                              <td className="py-1 pr-2 font-mono-tabular">{run.new_count}</td>
                              <td className="py-1 pr-2 font-mono-tabular">{run.updated_count}</td>
                              <td className="py-1 pr-2 font-mono-tabular">{run.delisted_count}</td>
                              <td className="py-1 pr-2 font-mono-tabular">
                                {formatDateTimeShort(run.started_at)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {activePreview && (
        <div className="rounded-lg border-2 border-[var(--accent-forest)]/45 bg-[var(--bg-surface)] p-4 space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--border-subtle)] pb-2.5">
            <div>
              <h4 className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                Live Board Preview — {activePreview.source.company_name} (
                {PROVIDER_LABELS[activePreview.source.provider]}:{" "}
                {activePreview.source.board_identifier})
              </h4>
              <p className="text-xs text-[var(--text-secondary)]">
                Retrieved {activePreview.total_retrieved} public posting
                {activePreview.total_retrieved === 1 ? "" : "s"} · {activePreview.new_count} New ·{" "}
                {activePreview.updated_count} Updated · {activePreview.unchanged_count} Already
                imported · {activePreview.potential_duplicate_count} Potential duplicates
                {activePreview.excluded_unlisted_count > 0
                  ? ` · ${activePreview.excluded_unlisted_count} unlisted excluded`
                  : ""}
                {activePreview.would_delist_count > 0
                  ? ` · ${activePreview.would_delist_count} removed from board`
                  : ""}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActivePreview(null)}
              className="text-xs text-[var(--text-secondary)] hover:underline"
            >
              Cancel Preview
            </button>
          </div>

          {activePreview.postings.length === 0 ? (
            <p className="rounded border border-dashed border-[var(--border-subtle)] p-3 text-xs text-[var(--text-secondary)]">
              This board returned 0 open public job postings.
            </p>
          ) : (
            <>
              <div className="max-h-80 overflow-y-auto overflow-x-auto rounded border border-[var(--border-subtle)]">
                <table className="w-full text-left text-xs border-collapse">
                  <thead className="bg-[var(--bg-canvas)] text-[var(--text-secondary)]">
                    <tr className="border-b border-[var(--border-subtle)]">
                      <th className="p-2">Select</th>
                      <th className="p-2">Role &amp; Departments</th>
                      <th className="p-2">Location / Mode</th>
                      <th className="p-2">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activePreview.postings.map((item) => {
                      const checked = Boolean(selectedExtIds[item.external_posting_id]);
                      return (
                        <tr
                          key={item.external_posting_id}
                          className="border-b border-[var(--border-subtle)]/60 last:border-0"
                        >
                          <td className="p-2 align-top">
                            <input
                              type="checkbox"
                              aria-label={`Select ${item.title}`}
                              checked={checked}
                              onChange={(e) =>
                                setSelectedExtIds((prev) => ({
                                  ...prev,
                                  [item.external_posting_id]: e.target.checked,
                                }))
                              }
                            />
                          </td>
                          <td className="p-2 align-top">
                            <div className="font-semibold text-[var(--text-primary)]">
                              {item.title}
                            </div>
                            <div className="text-[11px] text-[var(--text-secondary)]">
                              {item.departments.length > 0
                                ? item.departments.join(", ")
                                : "General"}
                              {item.salary_disclosed &&
                              (item.salary_min !== null || item.salary_max !== null)
                                ? ` · ${item.salary_currency ?? ""} ${item.salary_min ?? ""}${item.salary_max ? `–${item.salary_max}` : ""} (${item.salary_period})`
                                : ""}
                            </div>
                            {item.changed_fields.length > 0 && (
                              <div className="text-[11px] text-[#354C3C]">
                                Changed: {item.changed_fields.join(", ")}
                                {item.preserved_user_fields.length > 0
                                  ? ` (preserving user edits: ${item.preserved_user_fields.join(", ")})`
                                  : ""}
                              </div>
                            )}
                            {item.duplicate_candidates.length > 0 && (
                              <div className="text-[11px] text-[#754B39]">
                                Matches saved job #{item.duplicate_candidates[0].id}:{" "}
                                {item.duplicate_candidates[0].match_reason}
                              </div>
                            )}
                          </td>
                          <td className="p-2 align-top text-[11px] text-[var(--text-secondary)]">
                            <div>{item.location ?? "Unspecified"}</div>
                            <div>
                              {item.work_mode} · {item.employment_type.replace("_", " ")}
                            </div>
                          </td>
                          <td className="p-2 align-top">
                            <StatusBadge
                              label={formatPreviewStatus(item.status)}
                              tone={previewStatusTone(item.status)}
                            />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
                  <input
                    type="checkbox"
                    checked={allowDuplicates}
                    onChange={(e) => setAllowDuplicates(e.target.checked)}
                  />
                  Allow importing checked potential duplicates
                </label>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={syncing || selectedCount === 0}
                    onClick={() => void handleExecuteSync(false)}
                    className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-50"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    {syncing ? "Syncing..." : `Import Selected (${selectedCount})`}
                  </button>
                  <button
                    type="button"
                    disabled={syncing}
                    onClick={() => void handleExecuteSync(true)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)] disabled:opacity-50"
                  >
                    Import All ({activePreview.postings.length})
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      )}

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Remove ATS Board Connection?"
        description={`Disconnect "${deleteTarget?.board_identifier ?? ""}" (${deleteTarget?.provider ?? ""})? Already imported jobs, applications, and Companies/ files remain untouched.`}
        confirmLabel="Disconnect Board"
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
