import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  History,
  KeyRound,
  RefreshCw,
  Search,
  ShieldAlert,
} from "lucide-react";
import {
  checkFeedExpiries,
  fetchFeedPresets,
  listFeedRuns,
  listFeedSources,
  previewFeedJobs,
  syncFeedJobs,
  testFeedSource,
  updateFeedSource,
  type FeedInterestPresetsResponse,
  type FeedSearchParams,
  type FeedSearchPreviewResponse,
  type FeedSourceItem,
  type FeedSyncRun,
} from "../api/feeds";
import type { EmploymentType, WorkMode } from "../api/jobs";
import { StatusBadge } from "./StatusBadge";

interface FeedSourcesPanelProps {
  onJobsImported?: () => void | Promise<void>;
}

function availabilityBadgeTone(status: FeedSourceItem["availability_status"]) {
  if (status === "available") return "forest" as const;
  if (status === "optional_credentials_required") return "sage" as const;
  if (status === "blocked") return "earth" as const;
  return "charcoal" as const;
}

function indiaBadgeTone(val: boolean | null) {
  if (val === true) return "forest" as const;
  if (val === false) return "earth" as const;
  return "sage" as const;
}

function previewTone(status: string) {
  if (status === "new") return "forest" as const;
  if (status === "updated") return "sage" as const;
  if (status === "potential_duplicate") return "earth" as const;
  return "charcoal" as const;
}

export function FeedSourcesPanel({ onJobsImported }: FeedSourcesPanelProps) {
  const [sources, setSources] = useState<FeedSourceItem[]>([]);
  const [presets, setPresets] = useState<FeedInterestPresetsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Unified search & filter parameters
  const [keyword, setKeyword] = useState("AI Engineer");
  const [locationInput, setLocationInput] = useState("");
  const [workMode, setWorkMode] = useState<WorkMode | "">("");
  const [employmentType, setEmploymentType] = useState<EmploymentType | "">("");
  const [seniority, setSeniority] = useState("");
  const [indiaRemoteOnly, setIndiaRemoteOnly] = useState(false);
  const [limit, setLimit] = useState(25);

  const [busySourceId, setBusySourceId] = useState<number | null>(null);
  const [activePreview, setActivePreview] = useState<FeedSearchPreviewResponse | null>(null);
  const [selectedExtIds, setSelectedExtIds] = useState<Record<string, boolean>>({});
  const [allowDuplicates, setAllowDuplicates] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const [runsSourceId, setRunsSourceId] = useState<number | null>(null);
  const [runsHistory, setRunsHistory] = useState<FeedSyncRun[]>([]);
  const [credNoticeId, setCredNoticeId] = useState<number | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [srcList, presetData] = await Promise.all([
        listFeedSources(),
        fetchFeedPresets().catch(() => null),
      ]);
      setSources(srcList);
      setPresets(presetData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load free feed sources.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const buildQueryParams = (): FeedSearchParams => ({
    keyword: keyword.trim() || null,
    location: locationInput.trim() || null,
    country: locationInput.trim().toLowerCase() === "india" ? "IN" : null,
    geo:
      locationInput.trim().toLowerCase() === "india"
        ? "apac"
        : indiaRemoteOnly
          ? "anywhere"
          : null,
    work_mode: workMode || null,
    employment_type: employmentType || null,
    seniority: seniority || null,
    india_remote_only: indiaRemoteOnly,
    limit,
  });

  const handleToggleEnabled = async (src: FeedSourceItem) => {
    setFeedback(null);
    try {
      const updated = await updateFeedSource(src.id, { enabled: !src.enabled });
      setFeedback({
        kind: "ok",
        text: `${updated.display_name} ${updated.enabled ? "enabled" : "disabled"}.`,
      });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to update source state.",
      });
    }
  };

  const handleTest = async (src: FeedSourceItem) => {
    setBusySourceId(src.id);
    setFeedback(null);
    try {
      const res = await testFeedSource(src.id);
      setFeedback({ kind: res.ok ? "ok" : "err", text: res.message });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Feed connection test failed.",
      });
    } finally {
      setBusySourceId(null);
    }
  };

  const handlePreview = async (src: FeedSourceItem) => {
    setBusySourceId(src.id);
    setFeedback(null);
    try {
      const res = await previewFeedJobs(src.id, buildQueryParams());
      setActivePreview(res);
      setAllowDuplicates(false);
      const initial: Record<string, boolean> = {};
      for (const item of res.postings) {
        if (item.status === "new" || item.status === "updated") {
          initial[item.external_job_id] = true;
        }
      }
      setSelectedExtIds(initial);
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to search public feed.",
      });
      await loadAll();
    } finally {
      setBusySourceId(null);
    }
  };

  const handleSyncConfirm = async (importAll: boolean, bypassCooldown = false) => {
    if (!activePreview) return;
    const chosen = Object.entries(selectedExtIds)
      .filter(([, checked]) => checked)
      .map(([id]) => id);
    if (!importAll && chosen.length === 0) {
      setFeedback({ kind: "err", text: "Select at least one posting or click Sync All." });
      return;
    }
    setSyncing(true);
    setFeedback(null);
    try {
      const res = await syncFeedJobs(activePreview.source.id, {
        query: buildQueryParams(),
        import_all: importAll,
        selected_external_ids: importAll ? [] : chosen,
        allow_all_duplicates: allowDuplicates,
        force_bypass_cooldown: bypassCooldown,
      });
      const r = res.run;
      setFeedback({
        kind: "ok",
        text: `${res.source.display_name} sync ${r.status}: ${r.new_count} imported, ${r.updated_count} updated, ${r.unchanged_count} unchanged, ${r.duplicate_count} duplicate-skipped, ${r.expired_count} expired.`,
      });
      setActivePreview(null);
      await loadAll();
      if (onJobsImported) await onJobsImported();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Feed synchronization failed.",
      });
    } finally {
      setSyncing(false);
    }
  };

  const handleCheckExpiries = async (src: FeedSourceItem) => {
    setBusySourceId(src.id);
    setFeedback(null);
    try {
      const res = await checkFeedExpiries(src.id);
      setFeedback({
        kind: "ok",
        text: `Checked ${res.checked} stored ${src.display_name} jobs: ${res.marked_closed} marked closed.`,
      });
      await loadAll();
      if (onJobsImported) await onJobsImported();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Expiry status check failed.",
      });
    } finally {
      setBusySourceId(null);
    }
  };

  const handleToggleRuns = async (sourceId: number) => {
    if (runsSourceId === sourceId) {
      setRunsSourceId(null);
      setRunsHistory([]);
      return;
    }
    setRunsSourceId(sourceId);
    try {
      setRunsHistory(await listFeedRuns(sourceId));
    } catch {
      setRunsHistory([]);
    }
  };

  const selectedCount = Object.values(selectedExtIds).filter(Boolean).length;

  return (
    <div className="space-y-4">
      {/* Shared Search & Target Interest Controls */}
      <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-3">
        {presets && (
          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--text-secondary)]">
              Target Roles &amp; Locations
            </div>
            <div className="flex flex-wrap gap-1.5">
              {presets.target_roles.map((role) => (
                <button
                  key={role}
                  type="button"
                  onClick={() => setKeyword(role)}
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] transition-colors ${
                    keyword.toLowerCase() === role.toLowerCase()
                      ? "border-[var(--accent-forest)] bg-[var(--accent-forest)] text-[#E9E2D0]"
                      : "border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-primary)] hover:border-[var(--accent-sage)]"
                  }`}
                >
                  {role}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {presets.target_locations.map((loc) => (
                <button
                  key={loc}
                  type="button"
                  onClick={() => setLocationInput(loc)}
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] transition-colors ${
                    locationInput.toLowerCase() === loc.toLowerCase()
                      ? "border-[#354C3C] bg-[#354C3C]/15 text-[#354C3C] font-medium"
                      : "border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)]"
                  }`}
                >
                  {loc}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 md:grid-cols-3 lg:grid-cols-6">
          <label className="block text-xs font-medium text-[var(--text-secondary)] lg:col-span-2">
            Keyword
            <input
              type="text"
              aria-label="Feed Search Keyword"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              placeholder="e.g., AI Engineer, Python"
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            />
          </label>
          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            Location / Geo
            <input
              type="text"
              aria-label="Feed Location Filter"
              value={locationInput}
              onChange={(e) => setLocationInput(e.target.value)}
              placeholder="India, Bengaluru, anywhere"
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            />
          </label>
          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            Seniority
            <select
              aria-label="Feed Seniority Filter"
              value={seniority}
              onChange={(e) => setSeniority(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            >
              <option value="">All Levels</option>
              <option value="intern">Intern</option>
              <option value="entry">Entry / Junior</option>
              <option value="mid">Mid-level</option>
              <option value="senior">Senior</option>
            </select>
          </label>
          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            Employment Type
            <select
              aria-label="Feed Employment Filter"
              value={employmentType}
              onChange={(e) => setEmploymentType(e.target.value as EmploymentType | "")}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            >
              <option value="">Any</option>
              <option value="full_time">Full-time</option>
              <option value="internship">Internship</option>
              <option value="contract">Contract</option>
            </select>
          </label>
          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            Max Results
            <input
              type="number"
              min={1}
              max={100}
              aria-label="Feed Result Limit"
              value={limit}
              onChange={(e) => setLimit(Math.max(1, Math.min(100, Number(e.target.value) || 25)))}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs">
          <label className="inline-flex items-center gap-1.5 text-[var(--text-primary)]">
            <input
              type="checkbox"
              checked={indiaRemoteOnly}
              onChange={(e) => setIndiaRemoteOnly(e.target.checked)}
            />
            Remote roles explicitly accepting India only (excludes US/EU-only)
          </label>
          <select
            aria-label="Feed Work Mode Filter"
            value={workMode}
            onChange={(e) => setWorkMode(e.target.value as WorkMode | "")}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs text-[var(--text-primary)]"
          >
            <option value="">All Work Modes</option>
            <option value="remote">Remote</option>
            <option value="hybrid">Hybrid</option>
            <option value="onsite">On-site</option>
          </select>
        </div>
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

      {error && (
        <div className="rounded border border-[#754B39]/45 bg-[#754B39]/10 p-3 text-xs text-[#754B39]">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-[var(--text-secondary)]">Loading public feed connectors...</p>
      ) : (
        <div className="space-y-2.5">
          {sources.map((src) => (
            <div
              key={src.id}
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 space-y-2"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-[var(--text-primary)]">
                      {src.display_name}
                    </span>
                    <StatusBadge
                      label={src.availability_status.replace(/_/g, " ")}
                      tone={availabilityBadgeTone(src.availability_status)}
                    />
                    <StatusBadge
                      label={src.enabled ? "enabled" : "disabled"}
                      tone={src.enabled ? "forest" : "charcoal"}
                    />
                    <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 py-0.5 text-[10px] text-[var(--text-secondary)]">
                      {src.rate_limit_status}
                    </span>
                  </div>
                  <p className="text-[11px] text-[var(--text-secondary)]">
                    Last sync: {src.last_successful_sync_at?.slice(0, 19).replace("T", " ") ?? "Never"} ·
                    Last attempt: {src.last_sync_attempt_at?.slice(0, 19).replace("T", " ") ?? "Never"} ·
                    Available on fetch: {src.last_available_count ?? "—"} · Imported:{" "}
                    {src.linked_jobs_count} ({src.active_jobs_count} active) ·{" "}
                    <a
                      href={src.attribution_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-0.5 text-[#354C3C] hover:underline"
                    >
                      {src.attribution_text} <ExternalLink className="h-2.5 w-2.5" />
                    </a>
                  </p>
                  {src.availability_reason && (
                    <p className="text-[11px] text-[var(--text-secondary)]">
                      {src.availability_reason}
                    </p>
                  )}
                  {src.last_error && (
                    <p className="inline-flex items-center gap-1 text-[11px] text-[#754B39]">
                      <ShieldAlert className="h-3 w-3 shrink-0" />
                      {src.last_error}
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={src.availability_status === "blocked"}
                    onClick={() => void handleToggleEnabled(src)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] text-[var(--text-primary)] disabled:opacity-45"
                  >
                    {src.enabled ? "Disable" : "Enable"}
                  </button>
                  <button
                    type="button"
                    disabled={busySourceId === src.id}
                    onClick={() => void handleTest(src)}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] text-[var(--text-primary)] disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-3 w-3" />
                    Test
                  </button>
                  <button
                    type="button"
                    disabled={
                      !src.enabled ||
                      src.availability_status === "blocked" ||
                      (src.requires_key && !src.credentials_configured) ||
                      busySourceId === src.id
                    }
                    onClick={() => void handlePreview(src)}
                    className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 text-[11px] font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-45"
                  >
                    <Search className="h-3 w-3" />
                    {busySourceId === src.id ? "Searching..." : "Search & Sync"}
                  </button>
                  {(src.optional_key_supported || src.requires_key) && (
                    <button
                      type="button"
                      onClick={() => setCredNoticeId(credNoticeId === src.id ? null : src.id)}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] text-[var(--text-secondary)]"
                    >
                      <KeyRound className="h-3 w-3" />
                      Credentials ({src.credentials_configured ? "Set" : "None"})
                    </button>
                  )}
                  {src.provider === "jobicy" && src.active_jobs_count > 0 && (
                    <button
                      type="button"
                      disabled={busySourceId === src.id}
                      onClick={() => void handleCheckExpiries(src)}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] text-[var(--text-secondary)]"
                    >
                      Verify Status
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void handleToggleRuns(src.id)}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] text-[var(--text-secondary)]"
                  >
                    <History className="h-3 w-3" />
                    History
                  </button>
                </div>
              </div>

              {credNoticeId === src.id && (
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 text-[11px] text-[var(--text-secondary)]">
                  API credentials are held exclusively in backend environment variables (
                  <code>D:\JobOS\.env</code>) and never sent to browser storage:{" "}
                  {src.provider === "himalayas" ? (
                    <code>HIMALAYAS_API_KEY</code>
                  ) : src.provider === "adzuna_in" ? (
                    <>
                      <code>ADZUNA_APP_ID</code> &amp; <code>ADZUNA_APP_KEY</code>
                    </>
                  ) : (
                    <code>THE_MUSE_API_KEY</code>
                  )}
                  . Currently configured: <strong>{src.credentials_configured ? "Yes" : "No"}</strong>.
                </div>
              )}

              {runsSourceId === src.id && (
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 text-[11px]">
                  <div className="mb-1 font-semibold text-[var(--text-primary)]">
                    Sync Run History
                  </div>
                  {runsHistory.length === 0 ? (
                    <p className="text-[var(--text-secondary)]">No sync runs logged yet.</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left border-collapse">
                        <thead>
                          <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                            <th className="py-1 pr-2">Mode</th>
                            <th className="py-1 pr-2">Status</th>
                            <th className="py-1 pr-2">Fetched</th>
                            <th className="py-1 pr-2">Filtered</th>
                            <th className="py-1 pr-2">New</th>
                            <th className="py-1 pr-2">Dup</th>
                            <th className="py-1 pr-2">Expired</th>
                            <th className="py-1 pr-2">Started</th>
                          </tr>
                        </thead>
                        <tbody>
                          {runsHistory.map((r) => (
                            <tr key={r.id} className="border-b border-[var(--border-subtle)]/40">
                              <td className="py-1 pr-2">{r.mode}</td>
                              <td className="py-1 pr-2">{r.status}</td>
                              <td className="py-1 pr-2 font-mono-tabular">{r.total_retrieved}</td>
                              <td className="py-1 pr-2 font-mono-tabular">
                                {r.after_local_filter_count}
                              </td>
                              <td className="py-1 pr-2 font-mono-tabular">{r.new_count}</td>
                              <td className="py-1 pr-2 font-mono-tabular">{r.duplicate_count}</td>
                              <td className="py-1 pr-2 font-mono-tabular">{r.expired_count}</td>
                              <td className="py-1 pr-2 font-mono-tabular">
                                {r.started_at.slice(0, 19).replace("T", " ")}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Search Preview & Confirm Import Panel */}
      {activePreview && (
        <div className="rounded-lg border-2 border-[var(--accent-forest)]/45 bg-[var(--bg-surface)] p-4 space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--border-subtle)] pb-2.5">
            <div>
              <h4 className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                {activePreview.source.display_name} — Live Search Results ({activePreview.after_local_filter_count} of{" "}
                {activePreview.total_retrieved} retrieved)
              </h4>
              <p className="text-[11px] text-[var(--text-secondary)]">
                {activePreview.new_count} New · {activePreview.updated_count} Updated ·{" "}
                {activePreview.unchanged_count} Already imported ·{" "}
                {activePreview.potential_duplicate_count} Potential duplicates
                {activePreview.local_filters_applied.length > 0
                  ? ` · Local filters applied post-fetch: ${activePreview.local_filters_applied.join(", ")}`
                  : ""}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActivePreview(null)}
              className="text-xs text-[var(--text-secondary)] hover:underline"
            >
              Cancel
            </button>
          </div>

          {activePreview.postings.length === 0 ? (
            <p className="rounded border border-dashed border-[var(--border-subtle)] p-3 text-xs text-[var(--text-secondary)]">
              No postings matched the active search and geographic criteria.
            </p>
          ) : (
            <>
              <div className="max-h-80 overflow-y-auto overflow-x-auto rounded border border-[var(--border-subtle)]">
                <table className="w-full text-left text-xs border-collapse">
                  <thead className="bg-[var(--bg-canvas)] text-[var(--text-secondary)]">
                    <tr className="border-b border-[var(--border-subtle)]">
                      <th className="p-2">Select</th>
                      <th className="p-2">Role, Company &amp; Attribution</th>
                      <th className="p-2">India / Geo &amp; Pay</th>
                      <th className="p-2">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activePreview.postings.map((item) => (
                      <tr
                        key={item.external_job_id}
                        className="border-b border-[var(--border-subtle)]/50 last:border-0"
                      >
                        <td className="p-2 align-top">
                          <input
                            type="checkbox"
                            aria-label={`Select feed job ${item.title}`}
                            checked={Boolean(selectedExtIds[item.external_job_id])}
                            onChange={(e) =>
                              setSelectedExtIds((prev) => ({
                                ...prev,
                                [item.external_job_id]: e.target.checked,
                              }))
                            }
                          />
                        </td>
                        <td className="p-2 align-top space-y-0.5">
                          <div className="font-semibold text-[var(--text-primary)]">
                            {item.title}
                          </div>
                          <div className="text-[11px] text-[var(--text-secondary)]">
                            {item.company_name} · {item.seniority} ·{" "}
                            {item.employment_type.replace("_", " ")}
                          </div>
                          <div className="flex flex-wrap items-center gap-2 text-[11px]">
                            {item.attribution_url && (
                              <a
                                href={item.attribution_url}
                                target="_blank"
                                rel="noreferrer"
                                className="text-[#354C3C] hover:underline"
                              >
                                Source: {item.attribution_text ?? item.source_provider}
                              </a>
                            )}
                            {item.apply_url && (
                              <a
                                href={item.apply_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-0.5 text-[var(--text-secondary)] hover:underline"
                              >
                                Apply link <ExternalLink className="h-2.5 w-2.5" />
                              </a>
                            )}
                          </div>
                        </td>
                        <td className="p-2 align-top space-y-1 text-[11px]">
                          <div className="text-[var(--text-primary)]">
                            {item.location ?? "Unspecified"}
                          </div>
                          <StatusBadge
                            label={item.india_eligibility_reason}
                            tone={indiaBadgeTone(item.india_eligible)}
                          />
                          {item.salary_disclosed ? (
                            <div className="text-[var(--text-secondary)]">
                              {item.salary_currency ?? ""} {item.salary_min ?? ""}
                              {item.salary_max ? `–${item.salary_max}` : ""} ({item.salary_period})
                            </div>
                          ) : item.salary_raw_text ? (
                            <div className="text-[var(--text-secondary)]">
                              Pay: {item.salary_raw_text}
                            </div>
                          ) : item.salary_is_estimated ? (
                            <div className="text-[#754B39]">Provider estimate only (excluded)</div>
                          ) : null}
                        </td>
                        <td className="p-2 align-top">
                          <StatusBadge
                            label={item.status.replace("_", " ")}
                            tone={previewTone(item.status)}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
                  <input
                    type="checkbox"
                    checked={allowDuplicates}
                    onChange={(e) => setAllowDuplicates(e.target.checked)}
                  />
                  Import checked potential duplicates separately
                </label>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={syncing || selectedCount === 0}
                    onClick={() => void handleSyncConfirm(false, false)}
                    className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] disabled:opacity-50"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    {syncing ? "Importing..." : `Import Selected (${selectedCount})`}
                  </button>
                  <button
                    type="button"
                    disabled={syncing}
                    onClick={() => void handleSyncConfirm(true, false)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] disabled:opacity-50"
                  >
                    Sync All ({activePreview.postings.length})
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
