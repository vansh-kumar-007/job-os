import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowRight, BellRing, History, Kanban, LayoutList, Plus, Table as TableIcon } from "lucide-react";
import {
  appendApplicationEvent,
  browseApplications,
  createApplication,
  fetchApplicationDetail,
  fetchCanonicalStates,
  transitionApplication,
  updateApplication,
  type ApplicationDetail,
  type ApplicationItem,
  type ApplicationState,
  type ApplicationStateSpec,
  type AttentionFlag,
  type OutcomeDisposition,
} from "../api/applications";
import {
  applyApplicationFollowUpSuggestion,
  completeFollowUp,
  fetchApplicationFollowUpSuggestions,
  fetchFollowUps,
  type FollowUpItem,
  type FollowUpSuggestionsResponse,
} from "../api/followups";
import { fetchJobs, type JobItem } from "../api/jobs";
import { PaginationBar } from "../components/list/PaginationBar";
import { FormAnalyzerPanel } from "../components/FormAnalyzerPanel";
import { AutofillRunnerPanel } from "../components/AutofillRunnerPanel";
import { SubmissionVerificationPanel } from "../components/SubmissionVerificationPanel";
import { MetricCard } from "../components/MetricCard";
import { EmptyState, ErrorState, TableSkeleton } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

function stateTone(spec: ApplicationState): "forest" | "sage" | "earth" | "charcoal" {
  if (spec === "offer") return "forest";
  if (spec === "rejected" || spec === "ghosted" || spec === "withdrawn" || spec === "job_closed") {
    return "earth";
  }
  if (spec === "on_hold") return "charcoal";
  return "sage";
}

export function ApplicationsPage() {
  const [states, setStates] = useState<ApplicationStateSpec[]>([]);
  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [selected, setSelected] = useState<ApplicationDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [viewMode, setViewMode] = useState<"list" | "kanban" | "table">("list");

  // URL-synced Filters, Sorting & Pagination
  const [searchParams, setSearchParams] = useSearchParams();
  const [statusFilter, setStatusFilter] = useState<ApplicationState | "">(
    () => (searchParams.get("status") as ApplicationState | "") ?? "",
  );
  const [companyQuery, setCompanyQuery] = useState(() => searchParams.get("company_q") ?? "");
  const [titleQuery, setTitleQuery] = useState(() => searchParams.get("title_q") ?? "");
  const [dateFrom, setDateFrom] = useState(() => searchParams.get("date_from") ?? "");
  const [dateTo, setDateTo] = useState(() => searchParams.get("date_to") ?? "");
  const [sortBy, setSortBy] = useState(() => searchParams.get("sort_by") ?? "last_activity_at");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">(
    () => (searchParams.get("sort_order") === "asc" ? "asc" : "desc"),
  );
  const [page, setPage] = useState(() => Math.max(1, Number(searchParams.get("page") || "1")));
  const [pageSize, setPageSize] = useState(20);
  const [totalApps, setTotalApps] = useState(0);
  const highlightParam = Number(searchParams.get("highlight") || "0") || null;

  // New application form
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newJobId, setNewJobId] = useState<string>("");
  const [newInitStatus, setNewInitStatus] = useState<ApplicationState>("shortlisted");
  const [newNextAction, setNewNextAction] = useState("");
  const [creating, setCreating] = useState(false);

  // Transition & Event inputs
  const [transitionNote, setTransitionNote] = useState("");
  const [transitioning, setTransitioning] = useState(false);
  const [eventType, setEventType] = useState<
    "note" | "correction" | "interview" | "assessment" | "outreach"
  >("note");
  const [eventNotes, setEventNotes] = useState("");
  const [editNextAction, setEditNextAction] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [editAttention, setEditAttention] = useState<AttentionFlag>("none");
  const [appFollowUps, setAppFollowUps] = useState<FollowUpItem[]>([]);
  const [appSuggestions, setAppSuggestions] = useState<FollowUpSuggestionsResponse | null>(null);

  const hasActiveFilters = Boolean(
    statusFilter || companyQuery.trim() || titleQuery.trim() || dateFrom || dateTo,
  );

  const clearAppFilters = () => {
    setStatusFilter("");
    setCompanyQuery("");
    setTitleQuery("");
    setDateFrom("");
    setDateTo("");
    setSortBy("last_activity_at");
    setSortOrder("desc");
    setPage(1);
    setSearchParams({}, { replace: true });
  };

  useEffect(() => {
    const next = new URLSearchParams();
    if (statusFilter) next.set("status", statusFilter);
    if (companyQuery.trim()) next.set("company_q", companyQuery.trim());
    if (titleQuery.trim()) next.set("title_q", titleQuery.trim());
    if (dateFrom) next.set("date_from", dateFrom);
    if (dateTo) next.set("date_to", dateTo);
    if (sortBy !== "last_activity_at") next.set("sort_by", sortBy);
    if (sortOrder !== "desc") next.set("sort_order", sortOrder);
    if (page > 1) next.set("page", String(page));
    setSearchParams(next, { replace: true });
  }, [
    statusFilter,
    companyQuery,
    titleQuery,
    dateFrom,
    dateTo,
    sortBy,
    sortOrder,
    page,
    setSearchParams,
  ]);

  const loadAppFollowUps = useCallback(async (appId: number) => {
    const [fus, sugs] = await Promise.all([
      fetchFollowUps({ application_id: appId }).catch(() => [] as FollowUpItem[]),
      fetchApplicationFollowUpSuggestions(appId).catch(() => null),
    ]);
    setAppFollowUps(fus);
    setAppSuggestions(sugs);
  }, []);

  const loadData = useCallback(
    async (selectId?: number | null) => {
      setLoading(true);
      setError(null);
      try {
        const [stateSpecs, pagedApps, savedJobs] = await Promise.all([
          fetchCanonicalStates(),
          browseApplications({
            status: statusFilter,
            company_q: companyQuery,
            title_q: titleQuery,
            date_from: dateFrom || undefined,
            date_to: dateTo || undefined,
            sort_by: sortBy,
            sort_order: sortOrder,
            limit: pageSize,
            offset: (page - 1) * pageSize,
          }),
          fetchJobs().catch(() => [] as JobItem[]),
        ]);
        const appList = pagedApps.items;
        setStates(stateSpecs);
        setApplications(appList);
        setTotalApps(pagedApps.total);
        setJobs(savedJobs);
        if (!newJobId && savedJobs.length > 0) {
          setNewJobId(String(savedJobs[0].id));
        }

        const targetId =
          selectId !== undefined
            ? selectId
            : highlightParam ?? selected?.id ?? appList[0]?.id ?? null;
        if (targetId && appList.some((a) => a.id === targetId)) {
          const detail = await fetchApplicationDetail(targetId);
          setSelected(detail);
          setEditNextAction(detail.next_action ?? "");
          setEditNotes(detail.notes ?? "");
          setEditAttention(detail.attention_flag);
          await loadAppFollowUps(detail.id);
        } else if (appList.length === 0) {
          setSelected(null);
          setAppFollowUps([]);
          setAppSuggestions(null);
        } else if (appList.length > 0) {
          const detail = await fetchApplicationDetail(appList[0].id);
          setSelected(detail);
          setEditNextAction(detail.next_action ?? "");
          setEditNotes(detail.notes ?? "");
          setEditAttention(detail.attention_flag);
          await loadAppFollowUps(detail.id);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load applications.");
      } finally {
        setLoading(false);
      }
    },
    [
      statusFilter,
      companyQuery,
      titleQuery,
      dateFrom,
      dateTo,
      sortBy,
      sortOrder,
      page,
      pageSize,
      highlightParam,
      selected?.id,
      newJobId,
      loadAppFollowUps,
    ],
  );

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selectApplication = async (appId: number) => {
    try {
      const detail = await fetchApplicationDetail(appId);
      setSelected(detail);
      setEditNextAction(detail.next_action ?? "");
      setEditNotes(detail.notes ?? "");
      setEditAttention(detail.attention_flag);
      await loadAppFollowUps(detail.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Unable to load application.",
      });
    }
  };

  const handleApplySuggestion = async (ruleCode: string) => {
    if (!selected) return;
    setFeedback(null);
    try {
      const created = await applyApplicationFollowUpSuggestion(selected.id, ruleCode);
      setFeedback({
        kind: "ok",
        text: `Follow-up scheduled: '${created.title}' (${created.due_date}).`,
      });
      await loadAppFollowUps(selected.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to schedule suggested follow-up.",
      });
    }
  };

  const handleCompleteLinkedFollowUp = async (fuId: number) => {
    if (!selected) return;
    try {
      await completeFollowUp(fuId);
      await loadAppFollowUps(selected.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to complete follow-up.",
      });
    }
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    const jid = Number(newJobId);
    if (!Number.isFinite(jid) || jid <= 0) {
      setFeedback({ kind: "err", text: "Select a saved job first." });
      return;
    }
    setCreating(true);
    setFeedback(null);
    try {
      const created = await createApplication({
        job_id: jid,
        initial_status: newInitStatus,
        next_action: newNextAction.trim() || null,
      });
      setShowCreateForm(false);
      setNewNextAction("");
      setFeedback({
        kind: "ok",
        text: `Created application #${created.id} (${created.job_title_snapshot}) in "${created.status_label}".`,
      });
      await loadData(created.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Could not create application.",
      });
    } finally {
      setCreating(false);
    }
  };

  const handleTransition = async (toStatus: ApplicationState) => {
    if (!selected) return;
    setTransitioning(true);
    setFeedback(null);
    try {
      const updated = await transitionApplication(selected.id, {
        to_status: toStatus,
        notes: transitionNote.trim() || null,
      });
      setTransitionNote("");
      setSelected(updated);
      setFeedback({
        kind: "ok",
        text: `Transitioned "${updated.job_title_snapshot}" -> ${updated.status_label}. Immutable event appended.`,
      });
      await loadData(updated.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "State transition rejected.",
      });
    } finally {
      setTransitioning(false);
    }
  };

  const handleAddEvent = async (e: FormEvent) => {
    e.preventDefault();
    if (!selected || !eventNotes.trim()) return;
    try {
      const updated = await appendApplicationEvent(selected.id, {
        event_type: eventType,
        notes: eventNotes.trim(),
      });
      setEventNotes("");
      setSelected(updated);
      setFeedback({ kind: "ok", text: `Recorded immutable ${eventType} event.` });
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to record event.",
      });
    }
  };

  const handleOfferDecision = async (disp: OutcomeDisposition) => {
    if (!selected) return;
    try {
      const updated = await appendApplicationEvent(selected.id, {
        event_type: "outcome_decision",
        outcome_disposition: disp,
        notes: `Recorded offer disposition: ${disp.replace("_", " ")}.`,
      });
      setSelected(updated);
      setFeedback({ kind: "ok", text: `Offer disposition updated to ${disp}.` });
      await loadData(updated.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to record offer decision.",
      });
    }
  };

  const handleSaveOperationalMeta = async (e: FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    try {
      const updated = await updateApplication(selected.id, {
        next_action: editNextAction.trim() || null,
        notes: editNotes.trim() || null,
        attention_flag: editAttention,
      });
      setSelected(updated);
      setFeedback({ kind: "ok", text: "Saved next action and notes." });
      await loadData(updated.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to save changes.",
      });
    }
  };

  const stateLabelMap = Object.fromEntries(states.map((s) => [s.id, s.label])) as Record<
    string,
    string
  >;
  const activeCount = applications.filter((a) => !a.is_terminal).length;
  const interviewCount = applications.filter((a) =>
    ["assessment", "recruiter_screening", "technical_interview", "hr_interview", "final_round"].includes(
      a.current_status,
    ),
  ).length;
  const offerCount = applications.filter((a) => a.current_status === "offer").length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
            16-State Application Lifecycle Tracker
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Every transition is validated against canonical states and persisted atomically with
            an append-only <code>application_events</code> ledger.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setViewMode("list")}
            className={`inline-flex items-center gap-1 rounded px-2.5 py-1.5 text-xs font-medium ${
              viewMode === "list"
                ? "bg-[var(--accent-forest)] text-[#E9E2D0]"
                : "border border-[var(--border-subtle)] text-[var(--text-secondary)]"
            }`}
          >
            <LayoutList className="h-3.5 w-3.5" /> List
          </button>
          <button
            type="button"
            onClick={() => setViewMode("kanban")}
            className={`inline-flex items-center gap-1 rounded px-2.5 py-1.5 text-xs font-medium ${
              viewMode === "kanban"
                ? "bg-[var(--accent-forest)] text-[#E9E2D0]"
                : "border border-[var(--border-subtle)] text-[var(--text-secondary)]"
            }`}
          >
            <Kanban className="h-3.5 w-3.5" /> Kanban
          </button>
          <button
            type="button"
            onClick={() => setViewMode("table")}
            className={`inline-flex items-center gap-1 rounded px-2.5 py-1.5 text-xs font-medium ${
              viewMode === "table"
                ? "bg-[var(--accent-forest)] text-[#E9E2D0]"
                : "border border-[var(--border-subtle)] text-[var(--text-secondary)]"
            }`}
          >
            <TableIcon className="h-3.5 w-3.5" /> Table
          </button>
          <button
            type="button"
            onClick={() => setShowCreateForm((p) => !p)}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3.5 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95"
          >
            <Plus className="h-3.5 w-3.5" /> Start Application
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard title="Tracked Applications" value={String(applications.length)} />
        <MetricCard title="Active Pipeline" value={String(activeCount)} />
        <MetricCard title="Assessment / Interviews" value={String(interviewCount)} />
        <MetricCard
          title="Offers"
          value={String(offerCount)}
          badge={<StatusBadge label="16-State Guarded" tone="forest" />}
        />
      </div>

      {feedback && (
        <div
          role="status"
          className={`rounded-md border px-4 py-2.5 text-sm ${
            feedback.kind === "ok"
              ? "border-[#354C3C]/35 bg-[#354C3C]/10 text-[var(--text-primary)]"
              : "border-[#754B39]/45 bg-[#754B39]/12 text-[#754B39]"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {showCreateForm && (
        <form
          onSubmit={handleCreate}
          className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Create Application from Saved Job
            </h2>
            <button
              type="button"
              onClick={() => setShowCreateForm(false)}
              className="text-xs text-[var(--text-secondary)] hover:underline"
            >
              Cancel
            </button>
          </div>
          {jobs.length === 0 ? (
            <p className="text-xs text-[var(--text-secondary)]">
              No saved jobs found yet. Import a job first in{" "}
              <Link to="/jobs" className="underline">
                Job Discovery
              </Link>
              .
            </p>
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Saved Job *
                <select
                  value={newJobId}
                  onChange={(e) => setNewJobId(e.target.value)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                >
                  {jobs.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.title} — {j.company_name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Initial State *
                <select
                  value={newInitStatus}
                  onChange={(e) => setNewInitStatus(e.target.value as ApplicationState)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                >
                  <option value="discovered">Discovered</option>
                  <option value="shortlisted">Shortlisted</option>
                  <option value="preparing">Preparing</option>
                  <option value="ready_to_apply">Ready to Apply</option>
                  <option value="applied">Applied</option>
                </select>
              </label>

              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Next Action
                <input
                  type="text"
                  value={newNextAction}
                  onChange={(e) => setNewNextAction(e.target.value)}
                  placeholder="e.g., Customize resume, verify eligibility"
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                />
              </label>
            </div>
          )}
          {jobs.length > 0 && (
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={creating}
                className="rounded bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
              >
                {creating ? "Creating..." : "Create Application"}
              </button>
            </div>
          )}
        </form>
      )}

      {/* Search, Filter & Sort Controls */}
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-5">
          <input
            type="search"
            aria-label="Filter by company"
            value={companyQuery}
            onChange={(e) => {
              setCompanyQuery(e.target.value);
              setPage(1);
            }}
            placeholder="Search company..."
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
          />
          <input
            type="search"
            aria-label="Filter by job title"
            value={titleQuery}
            onChange={(e) => {
              setTitleQuery(e.target.value);
              setPage(1);
            }}
            placeholder="Search job title..."
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
          />
          <select
            aria-label="Filter by lifecycle state"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value as ApplicationState | "");
              setPage(1);
            }}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
          >
            <option value="">All 16 States</option>
            {states.map((st) => (
              <option key={st.id} value={st.id}>
                {st.label}
              </option>
            ))}
          </select>
          <input
            type="date"
            aria-label="From date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
          />
          <input
            type="date"
            aria-label="To date"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.target.value);
              setPage(1);
            }}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)]">Sort by:</span>
            <select
              aria-label="Sort applications by"
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(1);
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
            >
              <option value="last_activity_at">Last Activity</option>
              <option value="application_date">Application Date</option>
              <option value="company_name">Company</option>
              <option value="job_title">Job Title</option>
              <option value="current_status">Current Status</option>
            </select>
            <select
              aria-label="Sort applications direction"
              value={sortOrder}
              onChange={(e) => {
                setSortOrder(e.target.value as "asc" | "desc");
                setPage(1);
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
            >
              <option value="desc">Descending</option>
              <option value="asc">Ascending</option>
            </select>
          </div>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={clearAppFilters}
              className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
            >
              Clear Filters
            </button>
          )}
        </div>
      </div>

      {loading ? (
        <TableSkeleton rows={4} />
      ) : error ? (
        <ErrorState
          title="Applications Unavailable"
          message={error}
          onRetry={() => void loadData()}
          onResetFilters={hasActiveFilters ? clearAppFilters : undefined}
        />
      ) : applications.length === 0 ? (
        <EmptyState
          title={hasActiveFilters ? "No applications match active filters" : "No applications created yet"}
          description={
            hasActiveFilters
              ? "No tracked applications match your selected state, company, or date range."
              : "Saving or importing a job keeps it in Job Discovery. Create an application explicitly when you shortlist or start pursuing an opportunity."
          }
          actionLabel={hasActiveFilters ? "Clear Filters" : "Start Application"}
          onAction={hasActiveFilters ? clearAppFilters : () => setShowCreateForm(true)}
        />
      ) : (
        <div className="space-y-6">
          {viewMode === "kanban" && (
            <div className="overflow-x-auto pb-2">
              <div className="flex gap-3 min-w-max">
                {states.map((col) => {
                  const colItems = applications.filter((a) => a.current_status === col.id);
                  if (colItems.length === 0 && !["shortlisted", "preparing", "applied", "assessment", "technical_interview", "offer"].includes(col.id)) {
                    return null;
                  }
                  return (
                    <div
                      key={col.id}
                      className="w-60 shrink-0 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2"
                    >
                      <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-primary)]">
                        <span>{col.label}</span>
                        <span className="font-mono-tabular text-[var(--text-secondary)]">
                          {colItems.length}
                        </span>
                      </div>
                      {colItems.map((app) => (
                        <button
                          key={app.id}
                          type="button"
                          onClick={() => void selectApplication(app.id)}
                          className={`w-full text-left rounded border p-2.5 text-xs space-y-1 ${
                            selected?.id === app.id
                              ? "border-[var(--accent-forest)] bg-[var(--bg-canvas)]"
                              : "border-[var(--border-subtle)] bg-[var(--bg-canvas)]"
                          }`}
                        >
                          <div className="font-semibold text-[var(--text-primary)]">
                            {app.job_title_snapshot}
                          </div>
                          <div className="text-[var(--text-secondary)]">
                            {app.company_name_snapshot}
                          </div>
                        </button>
                      ))}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {viewMode === "table" && (
            <div className="overflow-x-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                  <tr>
                    <th className="px-4 py-2.5">Role / Attempt</th>
                    <th className="px-4 py-2.5">Company</th>
                    <th className="px-4 py-2.5">State</th>
                    <th className="px-4 py-2.5">Date</th>
                    <th className="px-4 py-2.5">Next Action</th>
                  </tr>
                </thead>
                <tbody>
                  {applications.map((app) => (
                    <tr
                      key={app.id}
                      onClick={() => void selectApplication(app.id)}
                      className={`cursor-pointer border-b border-[var(--border-subtle)] last:border-b-0 ${
                        selected?.id === app.id ? "bg-[#354C3C]/8" : "hover:bg-[var(--bg-canvas)]"
                      }`}
                    >
                      <td className="px-4 py-2.5 font-medium text-[var(--text-primary)]">
                        {app.job_title_snapshot} (#{app.attempt_number})
                      </td>
                      <td className="px-4 py-2.5 text-[var(--text-secondary)]">
                        {app.company_name_snapshot}
                      </td>
                      <td className="px-4 py-2.5">
                        <StatusBadge label={app.status_label} tone={stateTone(app.current_status)} />
                      </td>
                      <td className="px-4 py-2.5 font-mono-tabular text-[var(--text-secondary)]">
                        {app.application_date ?? app.created_at.slice(0, 10)}
                      </td>
                      <td className="px-4 py-2.5 text-[var(--text-secondary)]">
                        {app.next_action ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
            {viewMode === "list" && (
              <div className="xl:col-span-5 space-y-3">
                {applications.map((app) => (
                  <div
                    key={app.id}
                    onClick={() => void selectApplication(app.id)}
                    className={`cursor-pointer rounded-lg border p-4 space-y-1.5 ${
                      selected?.id === app.id
                        ? "border-[var(--accent-forest)] bg-[var(--bg-surface)]"
                        : "border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-[var(--accent-sage)]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-[var(--text-primary)]">
                        {app.job_title_snapshot}
                      </span>
                      <StatusBadge label={app.status_label} tone={stateTone(app.current_status)} />
                    </div>
                    <p className="text-xs text-[var(--text-secondary)]">
                      {app.company_name_snapshot} · Attempt #{app.attempt_number} ·{" "}
                      {app.application_date ?? app.created_at.slice(0, 10)}
                    </p>
                    {app.next_action && (
                      <p className="text-xs text-[#354C3C]">Next: {app.next_action}</p>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Selected Application Detail & Immutable Event Timeline */}
            <div className={viewMode === "list" ? "xl:col-span-7" : "xl:col-span-12"}>
              {selected && (
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
                          {selected.job_title_snapshot}
                        </h2>
                        <StatusBadge
                          label={selected.status_label}
                          tone={stateTone(selected.current_status)}
                        />
                        {selected.outcome_disposition !== "none" && (
                          <StatusBadge
                            label={selected.outcome_disposition.replace("_", " ")}
                            tone={selected.outcome_disposition === "offer_accepted" ? "forest" : "earth"}
                          />
                        )}
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-secondary)]">
                        {selected.company_name_snapshot} · Attempt #{selected.attempt_number} ·{" "}
                        {selected.history_consistent ? "History verified" : "History mismatch!"}
                      </p>
                    </div>
                    <Link
                      to={`/jobs/${selected.job_id}`}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                    >
                      Job Workbench <ArrowRight className="h-3 w-3" />
                    </Link>
                  </div>

                  {/* Valid State Transitions ONLY */}
                  <div className="space-y-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                      Permitted State Transitions
                    </h3>
                    {selected.is_terminal ? (
                      <div className="space-y-2">
                        <p className="text-xs text-[var(--text-secondary)]">
                          State <strong>{selected.status_label}</strong> is terminal; invalid
                          backwards transitions are disabled.
                        </p>
                        {selected.current_status === "offer" &&
                          selected.outcome_disposition !== "offer_accepted" && (
                            <div className="flex flex-wrap gap-2">
                              <button
                                type="button"
                                onClick={() => void handleOfferDecision("offer_accepted")}
                                className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0]"
                              >
                                Record Offer Accepted
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleOfferDecision("offer_declined")}
                                className="rounded border border-[#754B39] px-3 py-1.5 text-xs font-medium text-[#754B39]"
                              >
                                Record Offer Declined
                              </button>
                            </div>
                          )}
                      </div>
                    ) : (
                      <div className="space-y-2">
                        <input
                          type="text"
                          value={transitionNote}
                          onChange={(e) => setTransitionNote(e.target.value)}
                          placeholder="Optional note for this transition event..."
                          className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
                        />
                        <div className="flex flex-wrap gap-2">
                          {selected.allowed_transitions.map((nextState) => (
                            <button
                              key={nextState}
                              type="button"
                              disabled={transitioning}
                              onClick={() => void handleTransition(nextState)}
                              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent-forest)] disabled:opacity-60"
                            >
                              Move to {stateLabelMap[nextState] ?? nextState}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Operational Next Action / Attention Flag */}
                  <form
                    onSubmit={handleSaveOperationalMeta}
                    className="grid grid-cols-1 gap-3 border-t border-[var(--border-subtle)] pt-4 md:grid-cols-3"
                  >
                    <label className="block text-xs font-medium text-[var(--text-secondary)]">
                      Next Action
                      <input
                        type="text"
                        value={editNextAction}
                        onChange={(e) => setEditNextAction(e.target.value)}
                        className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                      />
                    </label>
                    <label className="block text-xs font-medium text-[var(--text-secondary)]">
                      Attention Flag
                      <select
                        value={editAttention}
                        onChange={(e) => setEditAttention(e.target.value as AttentionFlag)}
                        className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                      >
                        <option value="none">None</option>
                        <option value="no_response">No Response</option>
                        <option value="deadline_approaching">Deadline Approaching</option>
                      </select>
                    </label>
                    <div className="flex items-end">
                      <button
                        type="submit"
                        className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0]"
                      >
                        Save Next Action
                      </button>
                    </div>
                  </form>

                  {/* Linked Follow-Up Reminders & Stage Suggestions */}
                  <div className="space-y-2.5 border-t border-[var(--border-subtle)] pt-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                        <BellRing className="h-3.5 w-3.5" /> Follow-Up Reminders ({appFollowUps.length})
                      </h3>
                      <Link
                        to="/follow-ups"
                        className="text-xs font-medium text-[#354C3C] hover:underline"
                      >
                        Open Follow-Ups Queue →
                      </Link>
                    </div>

                    {appSuggestions?.company_policy_warning && (
                      <p className="rounded border border-[#754B39]/40 bg-[#754B39]/10 px-2.5 py-1.5 text-[11px] text-[#754B39]">
                        {appSuggestions.company_policy_warning}
                      </p>
                    )}

                    {appSuggestions && appSuggestions.suggestions.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {appSuggestions.suggestions.map((sug) => (
                          <button
                            key={sug.rule_code}
                            type="button"
                            disabled={sug.already_exists}
                            onClick={() => void handleApplySuggestion(sug.rule_code)}
                            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-primary)] hover:border-[#354C3C] disabled:opacity-50"
                          >
                            {sug.already_exists
                              ? `Scheduled: ${sug.title}`
                              : `+ Suggest (${sug.recommended_due_date}): ${sug.title}`}
                          </button>
                        ))}
                      </div>
                    )}

                    {appFollowUps.length > 0 && (
                      <ul className="space-y-1.5">
                        {appFollowUps.map((fu) => (
                          <li
                            key={fu.id}
                            className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
                          >
                            <div>
                              <span className="font-medium text-[var(--text-primary)]">
                                {fu.title}
                              </span>
                              <span className="ml-2 text-[11px] text-[var(--text-secondary)]">
                                Due {fu.effective_due_date} ({fu.display_bucket.replace("_", " ")})
                                {fu.stale_flag ? " · STALE" : ""}
                              </span>
                            </div>
                            {(fu.base_status === "open" || fu.base_status === "snoozed") && (
                              <button
                                type="button"
                                onClick={() => void handleCompleteLinkedFollowUp(fu.id)}
                                className="rounded bg-[#354C3C] px-2 py-0.5 text-[11px] text-[#E9E2D0]"
                              >
                                Done
                              </button>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {/* Append Event + Immutable Timeline */}
                  <div className="space-y-3 border-t border-[var(--border-subtle)] pt-4">
                    <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                      <History className="h-3.5 w-3.5" /> Immutable Event History (
                      {selected.events.length})
                    </h3>
                    <form onSubmit={handleAddEvent} className="flex flex-wrap gap-2">
                      <select
                        aria-label="Event type"
                        value={eventType}
                        onChange={(e) =>
                          setEventType(
                            e.target.value as
                              | "note"
                              | "correction"
                              | "interview"
                              | "assessment"
                              | "outreach",
                          )
                        }
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                      >
                        <option value="note">Note</option>
                        <option value="outreach">Recruiter Outreach</option>
                        <option value="assessment">Assessment Log</option>
                        <option value="interview">Interview Log</option>
                        <option value="correction">Correction Entry</option>
                      </select>
                      <input
                        type="text"
                        required
                        value={eventNotes}
                        onChange={(e) => setEventNotes(e.target.value)}
                        placeholder="Append note, correction, or interview detail (cannot be edited once saved)..."
                        className="flex-1 min-w-48 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
                      />
                      <button
                        type="submit"
                        className="rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                      >
                        Append Event
                      </button>
                    </form>

                    <ul className="space-y-2 max-h-72 overflow-y-auto">
                      {selected.events.map((ev) => (
                        <li
                          key={ev.id}
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-semibold text-[var(--text-primary)]">
                              [{ev.event_type}]{" "}
                              {ev.previous_state
                                ? `${stateLabelMap[ev.previous_state] ?? ev.previous_state} -> `
                                : ""}
                              {stateLabelMap[ev.new_state] ?? ev.new_state}
                            </span>
                            <span className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                              {ev.occurred_at} ({ev.actor})
                            </span>
                          </div>
                          {ev.notes && <p className="text-[var(--text-secondary)]">{ev.notes}</p>}
                        </li>
                      ))}
                    </ul>
                  </div>

                  {/* P11.01 Form Analyzer, P11.02 Approval-Gated Autofill & P11.03 Submission Verification */}
                  <FormAnalyzerPanel jobId={selected.job_id} applicationId={selected.id} />
                  <AutofillRunnerPanel applicationId={selected.id} />
                  <SubmissionVerificationPanel
                    applicationId={selected.id}
                    onApplicationUpdated={() => void loadData(selected.id)}
                  />
                </div>
              )}
            </div>
          </div>

          <PaginationBar
            total={totalApps}
            page={page}
            pageSize={pageSize}
            onPageChange={setPage}
            onPageSizeChange={(sz) => {
              setPageSize(sz);
              setPage(1);
            }}
          />
        </div>
      )}
    </div>
  );
}
