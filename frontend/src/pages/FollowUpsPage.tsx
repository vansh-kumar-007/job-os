import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import {
  BellRing,
  CheckCircle2,
  Clock,
  Plus,
  RefreshCw,
  RotateCcw,
  Trash2,
  XCircle,
} from "lucide-react";
import { fetchApplications, type ApplicationItem } from "../api/applications";
import { fetchCompanies, type CompanyItem } from "../api/companies";
import {
  browseFollowUps,
  completeFollowUp,
  createFollowUp,
  deleteFollowUp,
  dismissFollowUp,
  fetchFollowUpQueue,
  reopenFollowUp,
  snoozeFollowUp,
  updateFollowUp,
  type DashboardActionQueueResponse,
  type FollowUpItem,
  type ReminderPriority,
  type ReminderType,
} from "../api/followups";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { PaginationBar } from "../components/list/PaginationBar";
import { MetricCard } from "../components/MetricCard";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

function addDays(baseIso: string, days: number): string {
  const [y, m, d] = baseIso.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  return dt.toISOString().slice(0, 10);
}

function bucketTone(bucket: FollowUpItem["display_bucket"]): "forest" | "sage" | "earth" | "charcoal" {
  if (bucket === "overdue") return "earth";
  if (bucket === "due_today") return "forest";
  if (bucket === "completed") return "sage";
  if (bucket === "dismissed") return "charcoal";
  return "sage";
}

export function FollowUpsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [queue, setQueue] = useState<DashboardActionQueueResponse | null>(null);
  const [items, setItems] = useState<FollowUpItem[]>([]);
  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [companies, setCompanies] = useState<CompanyItem[]>([]);
  const [bucketFilter, setBucketFilter] = useState<string>(
    () => searchParams.get("bucket") ?? "active",
  );
  const [priorityFilter, setPriorityFilter] = useState<string>(
    () => searchParams.get("priority") ?? "",
  );
  const [searchQ, setSearchQ] = useState(() => searchParams.get("q") ?? "");
  const [sortBy, setSortBy] = useState(() => searchParams.get("sort_by") ?? "due_date");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">(
    () => (searchParams.get("sort_order") === "desc" ? "desc" : "asc"),
  );
  const [page, setPage] = useState(() => Math.max(1, Number(searchParams.get("page") || "1")));
  const [pageSize, setPageSize] = useState(20);
  const [totalItems, setTotalItems] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Create form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newDueDate, setNewDueDate] = useState("");
  const [newDueTime, setNewDueTime] = useState("");
  const [newType, setNewType] = useState<ReminderType>("application_follow_up");
  const [newPriority, setNewPriority] = useState<ReminderPriority>("medium");
  const [newAppId, setNewAppId] = useState<string>("");
  const [newCompanyId, setNewCompanyId] = useState<string>("");
  const [newContact, setNewContact] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [saving, setSaving] = useState(false);

  // Inline reschedule state
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editDueDate, setEditDueDate] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<FollowUpItem | null>(null);

  const hasActiveFilters = Boolean(bucketFilter !== "active" || priorityFilter || searchQ.trim());

  const clearFollowUpFilters = () => {
    setBucketFilter("active");
    setPriorityFilter("");
    setSearchQ("");
    setSortBy("due_date");
    setSortOrder("asc");
    setPage(1);
    setSearchParams({}, { replace: true });
  };

  useEffect(() => {
    const next = new URLSearchParams();
    if (bucketFilter !== "active") next.set("bucket", bucketFilter);
    if (priorityFilter) next.set("priority", priorityFilter);
    if (searchQ.trim()) next.set("q", searchQ.trim());
    if (sortBy !== "due_date") next.set("sort_by", sortBy);
    if (sortOrder !== "asc") next.set("sort_order", sortOrder);
    if (page > 1) next.set("page", String(page));
    setSearchParams(next, { replace: true });
  }, [bucketFilter, priorityFilter, searchQ, sortBy, sortOrder, page, setSearchParams]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [qData, pagedList, appList, compList] = await Promise.all([
        fetchFollowUpQueue(),
        browseFollowUps({
          bucket: bucketFilter,
          priority: priorityFilter || undefined,
          q: searchQ,
          sort_by: sortBy,
          sort_order: sortOrder,
          limit: pageSize,
          offset: (page - 1) * pageSize,
        }),
        fetchApplications().catch(() => []),
        fetchCompanies().catch(() => []),
      ]);
      setQueue(qData);
      setItems(pagedList.items);
      setTotalItems(pagedList.total);
      setApplications(appList);
      setCompanies(compList);
      setNewDueDate((prev) => prev || qData.today_local);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load follow-up reminders.");
    } finally {
      setLoading(false);
    }
  }, [bucketFilter, priorityFilter, searchQ, sortBy, sortOrder, page, pageSize]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      const created = await createFollowUp({
        title: newTitle.trim(),
        due_date: newDueDate,
        due_time: newDueTime.trim() || null,
        reminder_type: newType,
        priority: newPriority,
        application_id: newAppId ? Number(newAppId) : null,
        company_id: newCompanyId ? Number(newCompanyId) : null,
        contact_name: newContact.trim() || null,
        description: newDesc.trim() || null,
      });
      setShowCreateForm(false);
      setNewTitle("");
      setNewDesc("");
      setNewContact("");
      setNewDueTime("");
      setFeedback({
        kind: "ok",
        text: `Reminder '${created.title}' scheduled for ${created.due_date} (${created.display_bucket.replace("_", " ")}).`,
      });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to create reminder.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleComplete = async (id: number) => {
    setFeedback(null);
    try {
      const res = await completeFollowUp(id);
      setFeedback({ kind: "ok", text: `Completed reminder '${res.title}'.` });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to complete reminder.",
      });
    }
  };

  const handleDismiss = async (id: number) => {
    setFeedback(null);
    try {
      const res = await dismissFollowUp(id);
      setFeedback({ kind: "ok", text: `Dismissed reminder '${res.title}'.` });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to dismiss reminder.",
      });
    }
  };

  const handleSnooze = async (item: FollowUpItem, days: number) => {
    setFeedback(null);
    const todayLocal = queue?.today_local ?? item.effective_due_date;
    const until = addDays(todayLocal, days);
    try {
      const res = await snoozeFollowUp(item.id, until);
      setFeedback({ kind: "ok", text: `Snoozed '${res.title}' until ${until}.` });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to snooze reminder.",
      });
    }
  };

  const handleReopen = async (id: number) => {
    setFeedback(null);
    try {
      const res = await reopenFollowUp(id);
      setFeedback({ kind: "ok", text: `Reopened reminder '${res.title}'.` });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to reopen reminder.",
      });
    }
  };

  const handleRescheduleSave = async (id: number) => {
    if (!editDueDate) return;
    setFeedback(null);
    try {
      const res = await updateFollowUp(id, { due_date: editDueDate, clear_stale: true });
      setEditingId(null);
      setFeedback({ kind: "ok", text: `Rescheduled '${res.title}' to ${res.due_date}.` });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to reschedule reminder.",
      });
    }
  };

  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return;
    const id = deleteTarget.id;
    const title = deleteTarget.title;
    setDeleteTarget(null);
    try {
      await deleteFollowUp(id);
      setFeedback({ kind: "ok", text: `Deleted reminder '${title}'.` });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to delete reminder.",
      });
    }
  };

  if (loading && !queue) {
    return <LoadingState message="Loading follow-up schedule & action queue..." />;
  }
  if (error && !queue) {
    return (
      <ErrorState
        title="Follow-Ups Unavailable"
        message={error}
        onRetry={() => void loadAll()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <BellRing className="h-5 w-5 text-[#354C3C]" />
            Follow-Ups &amp; Reminders
          </h1>
          <p className="text-sm text-[var(--text-secondary)]">
            Timezone-aware follow-up rules, overdue queue, snooze &amp; reschedule controls.{" "}
            {queue ? (
              <span className="font-mono-tabular text-xs">
                [{queue.timezone} · Local Date: {queue.today_local}]
              </span>
            ) : null}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadAll()}
            className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => {
              setShowCreateForm((v) => !v);
              setFeedback(null);
            }}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3.5 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95"
          >
            <Plus className="h-3.5 w-3.5" />
            New Reminder
          </button>
        </div>
      </div>

      {queue && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <MetricCard
            title="Overdue"
            value={String(queue.counts.overdue)}
            badge={
              queue.counts.overdue > 0 ? (
                <StatusBadge label="Needs Action" tone="earth" />
              ) : (
                <StatusBadge label="Clear" tone="forest" />
              )
            }
          />
          <MetricCard
            title="Due Today"
            value={String(queue.counts.due_today)}
            subtitle={`Today (${queue.today_local})`}
          />
          <MetricCard
            title="Upcoming / Snoozed"
            value={String(queue.counts.upcoming + queue.counts.snoozed)}
            subtitle={`${queue.counts.snoozed} snoozed`}
          />
          <MetricCard
            title="Stale After Stage Move"
            value={String(queue.counts.stale)}
            subtitle="Review or dismiss cleanly"
          />
        </div>
      )}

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
              Create Follow-Up Reminder
            </h2>
            <button
              type="button"
              onClick={() => setShowCreateForm(false)}
              className="text-xs text-[var(--text-secondary)] hover:underline"
            >
              Cancel
            </button>
          </div>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <label className="block text-xs font-medium text-[var(--text-secondary)] md:col-span-2">
              Reminder Title *
              <input
                type="text"
                required
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="e.g., Follow up with Priya on technical screen status"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Reminder Type *
              <select
                value={newType}
                onChange={(e) => setNewType(e.target.value as ReminderType)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                <option value="application_follow_up">Application Follow-Up</option>
                <option value="recruiter_ping">Recruiter Ping</option>
                <option value="assessment_deadline">Assessment Deadline</option>
                <option value="interview_prep">Interview Prep</option>
                <option value="general">General Career Action</option>
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Due Date *
              <input
                type="date"
                required
                value={newDueDate}
                onChange={(e) => setNewDueDate(e.target.value)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Due Time (Optional HH:MM)
              <input
                type="time"
                value={newDueTime}
                onChange={(e) => setNewDueTime(e.target.value)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Priority
              <select
                value={newPriority}
                onChange={(e) => setNewPriority(e.target.value as ReminderPriority)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Linked Application (Optional)
              <select
                value={newAppId}
                onChange={(e) => setNewAppId(e.target.value)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                <option value="">None (standalone / company)</option>
                {applications.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.job_title_snapshot} — {a.company_name_snapshot} ({a.status_label})
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Linked Company (Optional)
              <select
                value={newCompanyId}
                onChange={(e) => setNewCompanyId(e.target.value)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                <option value="">Auto from application / None</option>
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Contact Name (Optional)
              <input
                type="text"
                value={newContact}
                onChange={(e) => setNewContact(e.target.value)}
                placeholder="e.g., Recruiter / Hiring Manager"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
          </div>
          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            Description / Notes
            <textarea
              rows={2}
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
            />
          </label>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={saving}
              className="rounded bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save Reminder"}
            </button>
          </div>
        </form>
      )}

      {/* Bucket Filter Tabs & Search */}
      {/* Bucket Filter Tabs, Priority, Sort & Search */}
      <div className="space-y-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {[
              { id: "active", label: "Active" },
              { id: "overdue", label: "Overdue" },
              { id: "due_today", label: "Due Today" },
              { id: "upcoming", label: "Upcoming" },
              { id: "snoozed", label: "Snoozed" },
              { id: "stale", label: "Stale" },
              { id: "completed", label: "Completed" },
              { id: "dismissed", label: "Dismissed" },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  setBucketFilter(tab.id);
                  setPage(1);
                }}
                className={`rounded-md px-3 py-1 text-xs font-medium transition ${
                  bucketFilter === tab.id
                    ? "bg-[#354C3C] text-[#E9E2D0]"
                    : "border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <input
            type="search"
            aria-label="Search reminders"
            value={searchQ}
            onChange={(e) => {
              setSearchQ(e.target.value);
              setPage(1);
            }}
            placeholder="Search title, company, or contact..."
            className="w-64 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter reminders by priority"
              value={priorityFilter}
              onChange={(e) => {
                setPriorityFilter(e.target.value);
                setPage(1);
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
            >
              <option value="">All Priorities</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
            <select
              aria-label="Sort reminders by"
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(1);
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
            >
              <option value="due_date">Sort: Due Date</option>
              <option value="priority">Sort: Priority</option>
              <option value="title">Sort: Title</option>
              <option value="created_at">Sort: Created Date</option>
            </select>
            <select
              aria-label="Sort reminders direction"
              value={sortOrder}
              onChange={(e) => {
                setSortOrder(e.target.value as "asc" | "desc");
                setPage(1);
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
            >
              <option value="asc">Ascending</option>
              <option value="desc">Descending</option>
            </select>
          </div>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={clearFollowUpFilters}
              className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
            >
              Clear Filters
            </button>
          )}
        </div>
      </div>

      {/* Reminders List */}
      {items.length === 0 ? (
        <EmptyState
          title={hasActiveFilters ? "No reminders match your filters" : "No Reminders in This Bucket"}
          description={
            hasActiveFilters
              ? "Clear filters or switch bucket tabs to view other follow-up reminders."
              : "Create a follow-up reminder manually or generate one from any tracked application's detail panel."
          }
          actionLabel={hasActiveFilters ? "Clear Filters" : "Create Reminder"}
          onAction={hasActiveFilters ? clearFollowUpFilters : () => setShowCreateForm(true)}
        />
      ) : (
        <div className="space-y-4">
        <ul className="space-y-3">
          {items.map((item) => (
            <li
              key={item.id}
              className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2.5"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      label={item.display_bucket.replace("_", " ")}
                      tone={bucketTone(item.display_bucket)}
                    />
                    <StatusBadge label={item.priority.toUpperCase()} tone="charcoal" />
                    <span className="text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                      {item.reminder_type.replace("_", " ")}
                    </span>
                    {item.stale_flag && (
                      <StatusBadge label="Stale — Stage Changed" tone="earth" />
                    )}
                  </div>
                  <h3 className="text-sm font-semibold text-[var(--text-primary)]">{item.title}</h3>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Due: <strong className="font-mono-tabular">{item.effective_due_date}</strong>
                    {item.due_time ? ` at ${item.due_time}` : ""}
                    {item.company_name_snapshot ? ` · ${item.company_name_snapshot}` : ""}
                    {item.job_title_snapshot ? ` (${item.job_title_snapshot})` : ""}
                    {item.contact_name ? ` · Contact: ${item.contact_name}` : ""}
                  </p>
                  {item.description && (
                    <p className="text-xs text-[var(--text-primary)]">{item.description}</p>
                  )}
                  {item.stale_flag && item.stale_reason && (
                    <p className="text-xs text-[#754B39]">{item.stale_reason}</p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  {(item.base_status === "open" || item.base_status === "snoozed") && (
                    <>
                      <button
                        type="button"
                        onClick={() => void handleComplete(item.id)}
                        className="inline-flex items-center gap-1 rounded bg-[#354C3C] px-2.5 py-1 text-xs font-medium text-[#E9E2D0]"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Complete
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleSnooze(item, 3)}
                        className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                      >
                        <Clock className="h-3.5 w-3.5" />
                        +3d
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(editingId === item.id ? null : item.id);
                          setEditDueDate(item.due_date);
                        }}
                        className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                      >
                        Reschedule
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDismiss(item.id)}
                        className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Dismiss
                      </button>
                    </>
                  )}
                  {(item.base_status === "completed" ||
                    item.base_status === "dismissed" ||
                    item.base_status === "snoozed") && (
                    <button
                      type="button"
                      onClick={() => void handleReopen(item.id)}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Reopen
                    </button>
                  )}
                  <button
                    type="button"
                    aria-label={`Delete ${item.title}`}
                    onClick={() => setDeleteTarget(item)}
                    className="inline-flex items-center gap-1 rounded border border-[#754B39]/40 px-2.5 py-1 text-xs font-medium text-[#754B39] hover:bg-[#754B39]/10"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              {editingId === item.id && (
                <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border-subtle)] pt-2.5 text-xs">
                  <span>New Due Date:</span>
                  <input
                    type="date"
                    aria-label="New due date"
                    value={editDueDate}
                    onChange={(e) => setEditDueDate(e.target.value)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
                  />
                  <button
                    type="button"
                    onClick={() => void handleRescheduleSave(item.id)}
                    className="rounded bg-[#354C3C] px-3 py-1 font-medium text-[#E9E2D0]"
                  >
                    Apply Date
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingId(null)}
                    className="text-[var(--text-secondary)] hover:underline"
                  >
                    Cancel
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>

        <PaginationBar
          total={totalItems}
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

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete Follow-Up Reminder?"
        description={
          deleteTarget
            ? `Permanently delete '${deleteTarget.title}'? You can alternatively Dismiss it to retain history.`
            : ""
        }
        confirmLabel="Delete Reminder"
        onConfirm={() => void handleDeleteConfirm()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
