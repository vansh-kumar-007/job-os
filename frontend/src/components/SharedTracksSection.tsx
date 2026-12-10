import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  Archive,
  ArrowDown,
  ArrowUp,
  BookOpen,
  CheckCircle2,
  ExternalLink,
  Link2,
  PauseCircle,
  PlayCircle,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { fetchJobs, type JobItem } from "../api/jobs";
import {
  addTrackModule,
  attachFreeResourceToTrack,
  createOrReuseSharedTrack,
  fetchLearningTracks,
  linkJobToTrack,
  reorderTrackModules,
  unlinkJobFromTrack,
  updateLearningTrack,
  updateTrackModule,
  type LearningTrackDetail,
  type TargetLevel,
  type TrackStatus,
} from "../api/learningTracks";
import type { CostClassification, ResourceType } from "../api/resources";
import { MetricCard } from "./MetricCard";
import { EmptyState, ErrorState, LoadingState } from "./StatePanels";
import { StatusBadge } from "./StatusBadge";

interface SharedTracksSectionProps {
  initialSelectedTrackId?: number | null;
  externalTrackBanner?: string | null;
  onDismissBanner?: () => void;
  refreshSignal?: number;
  onTrackUpdated?: (track: LearningTrackDetail) => void;
}

function trackStatusTone(status: TrackStatus): "forest" | "sage" | "earth" | "charcoal" {
  switch (status) {
    case "completed":
      return "forest";
    case "in_progress":
      return "sage";
    case "paused":
      return "earth";
    case "not_started":
    case "archived":
    default:
      return "charcoal";
  }
}

function trackStatusLabel(status: TrackStatus): string {
  switch (status) {
    case "not_started":
      return "Not Started";
    case "in_progress":
      return "In Progress";
    case "paused":
      return "Paused";
    case "completed":
      return "Completed";
    case "archived":
      return "Archived";
    default:
      return status;
  }
}

export function SharedTracksSection({
  initialSelectedTrackId = null,
  externalTrackBanner = null,
  onDismissBanner,
  refreshSignal = 0,
  onTrackUpdated,
}: SharedTracksSectionProps) {
  const [tracks, setTracks] = useState<LearningTrackDetail[]>([]);
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedTrackId, setSelectedTrackId] = useState<number | null>(
    initialSelectedTrackId,
  );

  // Create shared track form
  const [newSkillName, setNewSkillName] = useState("");
  const [newTargetLevel, setNewTargetLevel] = useState<TargetLevel>("L3");
  const [newNotes, setNewNotes] = useState("");

  // Add module form
  const [modTitle, setModTitle] = useState("");
  const [modObjective, setModObjective] = useState("");
  const [modMinutes, setModMinutes] = useState(45);
  const [modPrereqId, setModPrereqId] = useState<string>("");

  // Attach free resource form
  const [resTitle, setResTitle] = useState("");
  const [resUrl, setResUrl] = useState("");
  const [resType, setResType] = useState<ResourceType>("docs");
  const [resCost, setResCost] = useState<CostClassification>("free");
  const [resSummary, setResSummary] = useState("");
  const [resModuleId, setResModuleId] = useState<string>("");

  // Link job form
  const [linkJobId, setLinkJobId] = useState<string>("");
  const [linkRelevance, setLinkRelevance] = useState<
    "mandatory" | "preferred" | "optional" | "needs_review"
  >("mandatory");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [trackRows, jobRows] = await Promise.all([
        fetchLearningTracks(),
        fetchJobs().catch(() => [] as JobItem[]),
      ]);
      const safeTracks = Array.isArray(trackRows) ? trackRows : [];
      setTracks(safeTracks);
      setJobs(Array.isArray(jobRows) ? jobRows : []);
      if (safeTracks.length > 0) {
        setSelectedTrackId((prev) => {
          if (initialSelectedTrackId && safeTracks.some((t) => t.id === initialSelectedTrackId)) {
            return initialSelectedTrackId;
          }
          if (prev && safeTracks.some((t) => t.id === prev)) {
            return prev;
          }
          return safeTracks[0].id;
        });
      } else {
        setSelectedTrackId(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load shared learning tracks.");
    } finally {
      setLoading(false);
    }
  }, [initialSelectedTrackId]);

  useEffect(() => {
    void loadData();
  }, [loadData, refreshSignal]);

  useEffect(() => {
    if (initialSelectedTrackId) {
      setSelectedTrackId(initialSelectedTrackId);
    }
  }, [initialSelectedTrackId]);

  const filteredTracks = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return tracks.filter((t) => {
      if (statusFilter !== "all" && t.status !== statusFilter) return false;
      if (q) {
        const hay = `${t.title} ${t.canonical_key} ${t.skill_display_name ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [tracks, statusFilter, searchQuery]);

  const selectedTrack = useMemo(
    () =>
      filteredTracks.find((t) => t.id === selectedTrackId) ??
      tracks.find((t) => t.id === selectedTrackId) ??
      filteredTracks[0] ??
      null,
    [filteredTracks, tracks, selectedTrackId],
  );

  const replaceTrackInState = useCallback(
    (updated: LearningTrackDetail) => {
      setTracks((prev) => {
        const idx = prev.findIndex((t) => t.id === updated.id);
        if (idx === -1) return [updated, ...prev];
        return prev.map((t) => (t.id === updated.id ? updated : t));
      });
      setSelectedTrackId(updated.id);
      onTrackUpdated?.(updated);
    },
    [onTrackUpdated],
  );

  const handleCreateTrack = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = newSkillName.trim();
    if (!cleaned) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const detail = await createOrReuseSharedTrack({
        display_name: cleaned,
        target_level: newTargetLevel,
        notes: newNotes.trim() || undefined,
      });
      replaceTrackInState(detail);
      setNewSkillName("");
      setNewNotes("");
      setFeedback(
        detail.reused_existing_track
          ? `Reused existing shared track "${detail.title}" — zero duplicate tracks created.`
          : `Created authored starter track "${detail.title}" with ${detail.modules.length} ordered modules.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create shared learning track.");
    } finally {
      setBusy(false);
    }
  };

  const handleStatusChange = async (trackId: number, status: TrackStatus) => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await updateLearningTrack(trackId, { status });
      replaceTrackInState(updated);
      setFeedback(
        status === "completed"
          ? `Track marked Completed. Your Skills Matrix level (${updated.candidate_proficiency ?? "unrated"}) was NOT auto-promoted; confirm mastery explicitly when ready.`
          : `Track status updated to "${trackStatusLabel(status)}".`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update track status.");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleModule = async (
    trackId: number,
    moduleId: number,
    currentStatus: string,
    bypassPrereq = false,
  ) => {
    const nextStatus = currentStatus === "completed" ? "not_started" : "completed";
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await updateTrackModule(trackId, moduleId, {
        status: nextStatus,
        bypass_prerequisite: bypassPrereq,
      });
      replaceTrackInState(updated);
      setFeedback(
        nextStatus === "completed"
          ? "Module marked completed. Official Skills Matrix proficiency stays unchanged until explicit assessment/review."
          : "Module status reset to Not Started.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update module.");
    } finally {
      setBusy(false);
    }
  };

  const handleMoveModule = async (
    track: LearningTrackDetail,
    index: number,
    direction: -1 | 1,
  ) => {
    const targetIdx = index + direction;
    if (targetIdx < 0 || targetIdx >= track.modules.length) return;
    const ids = track.modules.map((m) => m.id);
    const tmp = ids[index];
    ids[index] = ids[targetIdx];
    ids[targetIdx] = tmp;
    setBusy(true);
    setError(null);
    try {
      const updated = await reorderTrackModules(track.id, ids);
      replaceTrackInState(updated);
      setFeedback("Updated module order.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reorder modules.");
    } finally {
      setBusy(false);
    }
  };

  const handleAddModule = async (e: FormEvent, trackId: number) => {
    e.preventDefault();
    if (!modTitle.trim() || !modObjective.trim()) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await addTrackModule(trackId, {
        title: modTitle.trim(),
        learning_objective: modObjective.trim(),
        estimated_minutes: Number(modMinutes) || 45,
        prerequisite_module_id: modPrereqId ? Number(modPrereqId) : null,
      });
      replaceTrackInState(updated);
      setModTitle("");
      setModObjective("");
      setModPrereqId("");
      setFeedback("Added learning module with verified prerequisite ordering.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add module.");
    } finally {
      setBusy(false);
    }
  };

  const handleAttachResource = async (e: FormEvent, trackId: number) => {
    e.preventDefault();
    if (!resTitle.trim() || !resUrl.trim()) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await attachFreeResourceToTrack(trackId, {
        title: resTitle.trim(),
        url: resUrl.trim(),
        resource_type: resType,
        cost_classification: resCost,
        summary: resSummary.trim() || undefined,
        module_id: resModuleId ? Number(resModuleId) : null,
      });
      replaceTrackInState(updated);
      setResTitle("");
      setResUrl("");
      setResSummary("");
      setResModuleId("");
      setFeedback("Attached verified free resource to shared learning track.");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not attach free resource.",
      );
    } finally {
      setBusy(false);
    }
  };

  const handleLinkJob = async (trackId: number) => {
    if (!linkJobId) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await linkJobToTrack(trackId, {
        job_id: Number(linkJobId),
        relevance_classification: linkRelevance,
      });
      replaceTrackInState(updated);
      setLinkJobId("");
      setFeedback("Linked job to shared track (reused existing curriculum without duplicating).");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not link job.");
    } finally {
      setBusy(false);
    }
  };

  const handleUnlinkJob = async (trackId: number, jobId: number, jobTitle: string) => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await unlinkJobFromTrack(trackId, jobId);
      replaceTrackInState(updated);
      setFeedback(
        `Unlinked "${jobTitle}". All module progress, notes, and attached free resources on this track were preserved.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not unlink job.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return <LoadingState message="Loading shared learning tracks..." />;
  }

  const activeTracksCount = tracks.filter((t) =>
    ["not_started", "in_progress", "paused"].includes(t.status),
  ).length;
  const totalLinkedJobs = tracks.reduce((sum, t) => sum + t.linked_jobs.length, 0);
  const completedModulesAll = tracks.reduce(
    (sum, t) => sum + t.completed_modules_count,
    0,
  );
  const totalModulesAll = tracks.reduce((sum, t) => sum + t.total_modules_count, 0);

  return (
    <div className="space-y-6">
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Shared Learning Tracks (One Skill Track · Multiple Jobs)
            </h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              One canonical skill creates one deduplicated learning track shared across every matching
              job. Resource links enforce ₹0 free-only rules and module completion never silently
              auto-promotes your official L0–L5 Skills Matrix level.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => void loadData()}
            className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>

        <form
          onSubmit={(e) => void handleCreateTrack(e)}
          className="grid gap-3 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 md:grid-cols-12"
        >
          <div className="md:col-span-5">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Skill Name (deduplicated automatically via canonical aliases)
            </label>
            <input
              type="text"
              required
              placeholder="e.g. PostgreSQL, FastAPI, Docker"
              value={newSkillName}
              onChange={(e) => setNewSkillName(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Target Level
            </label>
            <select
              aria-label="New Track Target Level"
              value={newTargetLevel}
              onChange={(e) => setNewTargetLevel(e.target.value as TargetLevel)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
            >
              {(["L1", "L2", "L3", "L4", "L5"] as TargetLevel[]).map((lvl) => (
                <option key={lvl} value={lvl}>
                  {lvl}
                </option>
              ))}
            </select>
          </div>
          <div className="md:col-span-3">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Notes (optional)
            </label>
            <input
              type="text"
              placeholder="Focus areas or constraints"
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
            />
          </div>
          <div className="md:col-span-2 flex items-end">
            <button
              type="submit"
              disabled={busy}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-60"
            >
              <Plus className="h-3.5 w-3.5" />
              Create / Reuse Track
            </button>
          </div>
        </form>

        {externalTrackBanner && (
          <div className="flex items-center justify-between gap-2 rounded-md border border-[var(--accent-forest)]/40 bg-[#354C3C]/10 px-3 py-2 text-xs text-[var(--text-primary)]">
            <span>{externalTrackBanner}</span>
            {onDismissBanner && (
              <button
                type="button"
                onClick={onDismissBanner}
                className="text-[11px] underline text-[var(--text-secondary)]"
              >
                Dismiss
              </button>
            )}
          </div>
        )}

        {feedback && (
          <div className="rounded-md border border-[var(--accent-forest)]/30 bg-[#354C3C]/5 px-3 py-2 text-xs text-[var(--accent-forest)]">
            {feedback}
          </div>
        )}

        {error && <ErrorState message={error} />}
      </section>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <MetricCard title="Shared Tracks" value={String(tracks.length)} />
        <MetricCard title="Active Tracks" value={String(activeTracksCount)} />
        <MetricCard title="Linked Job Requirements" value={String(totalLinkedJobs)} />
        <MetricCard
          title="Modules Completed"
          value={`${completedModulesAll} / ${totalModulesAll}`}
        />
      </div>

      {tracks.length === 0 ? (
        <EmptyState
          title="No shared learning tracks yet"
          description="Create one above or click 'Create Shared Track' next to a missing or weak skill in the Skill Gap Aggregator tab."
        />
      ) : (
        <div className="grid gap-5 xl:grid-cols-12">
          {/* Track List Column */}
          <div className="xl:col-span-4 space-y-3">
            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                placeholder="Search tracks..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="min-w-[140px] flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
              />
              <select
                aria-label="Track Status Filter"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
              >
                <option value="all">All Statuses</option>
                <option value="not_started">Not Started</option>
                <option value="in_progress">In Progress</option>
                <option value="paused">Paused</option>
                <option value="completed">Completed</option>
                <option value="archived">Archived</option>
              </select>
            </div>

            {filteredTracks.length === 0 ? (
              <EmptyState
                title="No tracks match your filter"
                description="Reset the status filter or search query to inspect all tracks."
              />
            ) : (
              <div className="space-y-2.5">
                {filteredTracks.map((track) => {
                  const isSelected = selectedTrack?.id === track.id;
                  return (
                    <button
                      key={track.id}
                      type="button"
                      onClick={() => setSelectedTrackId(track.id)}
                      className={`w-full text-left rounded-lg border p-3.5 transition-colors space-y-2 ${
                        isSelected
                          ? "border-[var(--accent-forest)] bg-[#354C3C]/5"
                          : "border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-[var(--accent-forest)]/45"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                          {track.title}
                        </span>
                        <StatusBadge
                          label={trackStatusLabel(track.status)}
                          tone={trackStatusTone(track.status)}
                        />
                      </div>
                      <div className="text-[11px] text-[var(--text-secondary)]">
                        Key: <code>{track.canonical_key}</code> · Target:{" "}
                        <strong>{track.target_level}</strong> · Skills Matrix:{" "}
                        <strong>{track.candidate_proficiency ?? "Unrated"}</strong>
                      </div>
                      <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)]">
                        <span>
                          {track.completed_modules_count}/{track.total_modules_count} modules (
                          {track.progress_pct.toFixed(0)}%)
                        </span>
                        <span>{track.linked_jobs.length} linked job(s)</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Track Detail Inspector */}
          <div className="xl:col-span-8">
            {selectedTrack ? (
              <div className="space-y-5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
                {/* Header & Lifecycle Actions */}
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
                        {selectedTrack.title}
                      </h3>
                      <StatusBadge
                        label={trackStatusLabel(selectedTrack.status)}
                        tone={trackStatusTone(selectedTrack.status)}
                      />
                      <StatusBadge
                        label={`Target ${selectedTrack.target_level}`}
                        tone="sage"
                      />
                    </div>
                    <p className="text-xs text-[var(--text-secondary)]">
                      {selectedTrack.description}
                    </p>
                    <p className="text-[11px] text-[var(--text-secondary)]">
                      Authored Starter Structure: {selectedTrack.is_starter_authored ? "Yes" : "No"}{" "}
                      · Current Official Skills Matrix Level:{" "}
                      <strong>{selectedTrack.candidate_proficiency ?? "Not in Skills Matrix"}</strong>{" "}
                      (auto-promotion disabled — requires verified assessment/evidence review).
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-1.5">
                    {selectedTrack.status !== "in_progress" &&
                      selectedTrack.status !== "archived" && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            void handleStatusChange(selectedTrack.id, "in_progress")
                          }
                          className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-white"
                        >
                          <PlayCircle className="h-3.5 w-3.5" />
                          {selectedTrack.status === "paused" ? "Resume" : "Start Track"}
                        </button>
                      )}
                    {selectedTrack.status === "in_progress" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleStatusChange(selectedTrack.id, "paused")}
                        className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium"
                      >
                        <PauseCircle className="h-3.5 w-3.5" />
                        Pause
                      </button>
                    )}
                    {selectedTrack.status !== "completed" &&
                      selectedTrack.status !== "archived" && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            void handleStatusChange(selectedTrack.id, "completed")
                          }
                          className="inline-flex items-center gap-1 rounded border border-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-[var(--accent-forest)]"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Mark Completed
                        </button>
                      )}
                    {selectedTrack.status !== "archived" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          void handleStatusChange(selectedTrack.id, "archived")
                        }
                        className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs text-[var(--text-secondary)]"
                      >
                        <Archive className="h-3.5 w-3.5" />
                        Archive
                      </button>
                    )}
                  </div>
                </div>

                {/* Linked Jobs Section */}
                <section className="space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="flex items-center gap-1.5 text-sm font-semibold text-[var(--text-primary)]">
                      <Link2 className="h-4 w-4 text-[var(--accent-forest)]" />
                      Linked Jobs Sharing This Curriculum ({selectedTrack.linked_jobs.length})
                    </h4>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <select
                        aria-label="Select Job to Link"
                        value={linkJobId}
                        onChange={(e) => setLinkJobId(e.target.value)}
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                      >
                        <option value="">Link another job...</option>
                        {jobs
                          .filter(
                            (j) =>
                              !selectedTrack.linked_jobs.some((lj) => lj.job_id === j.id),
                          )
                          .map((j) => (
                            <option key={j.id} value={j.id}>
                              {j.title} ({j.company_name ?? "Unknown"})
                            </option>
                          ))}
                      </select>
                      <select
                        aria-label="Job Link Relevance"
                        value={linkRelevance}
                        onChange={(e) =>
                          setLinkRelevance(
                            e.target.value as
                              | "mandatory"
                              | "preferred"
                              | "optional"
                              | "needs_review",
                          )
                        }
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                      >
                        <option value="mandatory">Mandatory</option>
                        <option value="preferred">Preferred</option>
                        <option value="optional">Optional</option>
                        <option value="needs_review">Needs Review</option>
                      </select>
                      <button
                        type="button"
                        disabled={busy || !linkJobId}
                        onClick={() => void handleLinkJob(selectedTrack.id)}
                        className="rounded border border-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-[var(--accent-forest)] disabled:opacity-50"
                      >
                        Link Job
                      </button>
                    </div>
                  </div>

                  {selectedTrack.linked_jobs.length === 0 ? (
                    <p className="text-xs text-[var(--text-secondary)]">
                      No active job links. Progress remains preserved so you can re-link future jobs
                      requiring {selectedTrack.skill_display_name ?? selectedTrack.canonical_key}.
                    </p>
                  ) : (
                    <div className="grid gap-2 md:grid-cols-2">
                      {selectedTrack.linked_jobs.map((jl) => (
                        <div
                          key={jl.id}
                          className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
                        >
                          <div>
                            <Link
                              to={`/jobs/${jl.job_id}`}
                              className="font-medium text-[var(--accent-forest)] hover:underline"
                            >
                              {jl.job_title}
                            </Link>
                            <div className="text-[11px] text-[var(--text-secondary)]">
                              {jl.company_name} · {jl.relevance_classification}
                              {jl.application_status ? ` · Status: ${jl.application_status}` : ""}
                            </div>
                          </div>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              void handleUnlinkJob(selectedTrack.id, jl.job_id, jl.job_title)
                            }
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                            title="Unlinks job while keeping all module & resource progress"
                          >
                            <Trash2 className="h-3 w-3" />
                            Unlink
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                {/* Modules & Ordering */}
                <section className="space-y-3 border-t border-[var(--border-subtle)] pt-4">
                  <div className="flex items-center justify-between">
                    <h4 className="flex items-center gap-1.5 text-sm font-semibold text-[var(--text-primary)]">
                      <BookOpen className="h-4 w-4 text-[var(--accent-forest)]" />
                      Ordered Learning Modules ({selectedTrack.completed_modules_count}/
                      {selectedTrack.total_modules_count} completed ·{" "}
                      {selectedTrack.estimated_hours.toFixed(1)}h est.)
                    </h4>
                  </div>

                  <div className="space-y-2">
                    {selectedTrack.modules.map((mod, idx) => (
                      <div
                        key={mod.id}
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-1.5"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="space-y-0.5">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-xs font-semibold text-[var(--text-primary)]">
                                {mod.module_order}. {mod.title}
                              </span>
                              <StatusBadge
                                label={mod.status.replace("_", " ")}
                                tone={mod.status === "completed" ? "forest" : "earth"}
                              />
                              {mod.is_starter_authored && (
                                <span className="rounded bg-[var(--bg-surface)] px-1.5 py-0.5 text-[10px] text-[var(--text-secondary)]">
                                  Authored Guidance
                                </span>
                              )}
                            </div>
                            <p className="text-xs text-[var(--text-secondary)]">
                              Objective: {mod.learning_objective}
                            </p>
                            {mod.practice_activity && (
                              <p className="text-[11px] text-[var(--text-secondary)]">
                                Practice: {mod.practice_activity} ({mod.estimated_minutes} min)
                              </p>
                            )}
                            {mod.prerequisite_module_title && (
                              <p className="text-[11px] text-[var(--text-secondary)]">
                                Prerequisite: <strong>{mod.prerequisite_module_title}</strong>
                              </p>
                            )}
                          </div>

                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              disabled={busy || idx === 0}
                              onClick={() => void handleMoveModule(selectedTrack, idx, -1)}
                              className="rounded border border-[var(--border-subtle)] p-1 text-xs disabled:opacity-40"
                              aria-label={`Move ${mod.title} up`}
                            >
                              <ArrowUp className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={busy || idx === selectedTrack.modules.length - 1}
                              onClick={() => void handleMoveModule(selectedTrack, idx, 1)}
                              className="rounded border border-[var(--border-subtle)] p-1 text-xs disabled:opacity-40"
                              aria-label={`Move ${mod.title} down`}
                            >
                              <ArrowDown className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                void handleToggleModule(selectedTrack.id, mod.id, mod.status)
                              }
                              className={`rounded px-2.5 py-1 text-xs font-medium ${
                                mod.status === "completed"
                                  ? "border border-[var(--border-subtle)] text-[var(--text-secondary)]"
                                  : "bg-[var(--accent-forest)] text-white"
                              }`}
                            >
                              {mod.status === "completed" ? "Reopen" : "Mark Complete"}
                            </button>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>

                  {/* Add Custom Module Form */}
                  <form
                    onSubmit={(e) => void handleAddModule(e, selectedTrack.id)}
                    className="grid gap-2 rounded border border-dashed border-[var(--border-subtle)] p-3 md:grid-cols-12"
                  >
                    <input
                      type="text"
                      required
                      placeholder="New module title"
                      value={modTitle}
                      onChange={(e) => setModTitle(e.target.value)}
                      className="md:col-span-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    />
                    <input
                      type="text"
                      required
                      placeholder="Concrete learning objective"
                      value={modObjective}
                      onChange={(e) => setModObjective(e.target.value)}
                      className="md:col-span-4 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    />
                    <select
                      aria-label="New Module Prerequisite"
                      value={modPrereqId}
                      onChange={(e) => setModPrereqId(e.target.value)}
                      className="md:col-span-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    >
                      <option value="">No prerequisite</option>
                      {selectedTrack.modules.map((m) => (
                        <option key={m.id} value={m.id}>
                          After #{m.module_order}
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      min={5}
                      max={600}
                      value={modMinutes}
                      onChange={(e) => setModMinutes(Number(e.target.value))}
                      className="md:col-span-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                      aria-label="Module minutes"
                    />
                    <button
                      type="submit"
                      disabled={busy}
                      className="md:col-span-2 rounded border border-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-[var(--accent-forest)]"
                    >
                      + Add Module
                    </button>
                  </form>
                </section>

                {/* Verified Free Resources Section */}
                <section className="space-y-3 border-t border-[var(--border-subtle)] pt-4">
                  <div className="flex items-center justify-between">
                    <h4 className="flex items-center gap-1.5 text-sm font-semibold text-[var(--text-primary)]">
                      <ShieldCheck className="h-4 w-4 text-[var(--accent-forest)]" />
                      Verified ₹0 Free Study Resources ({selectedTrack.resources.length})
                    </h4>
                  </div>

                  {selectedTrack.resources.length === 0 ? (
                    <p className="text-xs text-[var(--text-secondary)]">
                      No verified free resources attached yet. Starter tracks never fabricate
                      third-party course links — attach official documentation or verified free
                      courses below.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {selectedTrack.resources.map((rl) => (
                        <div
                          key={rl.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
                        >
                          <div>
                            <div className="flex items-center gap-2 font-medium text-[var(--text-primary)]">
                              <span>{rl.resource.title}</span>
                              <StatusBadge label={rl.resource.cost_classification} tone="forest" />
                              <span className="text-[11px] text-[var(--text-secondary)]">
                                ({rl.resource.resource_type})
                              </span>
                            </div>
                            {rl.resource.summary && (
                              <p className="text-[11px] text-[var(--text-secondary)]">
                                {rl.resource.summary}
                              </p>
                            )}
                          </div>
                          {rl.resource.url && (
                            <a
                              href={rl.resource.url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent-forest)] hover:underline"
                            >
                              Open <ExternalLink className="h-3 w-3" />
                            </a>
                          )}
                        </div>
                      ))}
                    </div>
                  )}

                  <form
                    onSubmit={(e) => void handleAttachResource(e, selectedTrack.id)}
                    className="grid gap-2 rounded border border-dashed border-[var(--border-subtle)] p-3 md:grid-cols-12"
                  >
                    <input
                      type="text"
                      required
                      placeholder="Resource title (e.g. Official PostgreSQL Docs)"
                      value={resTitle}
                      onChange={(e) => setResTitle(e.target.value)}
                      className="md:col-span-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    />
                    <input
                      type="url"
                      required
                      placeholder="https://..."
                      value={resUrl}
                      onChange={(e) => setResUrl(e.target.value)}
                      className="md:col-span-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    />
                    <select
                      aria-label="Resource Type"
                      value={resType}
                      onChange={(e) => setResType(e.target.value as ResourceType)}
                      className="md:col-span-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    >
                      <option value="docs">Official Docs</option>
                      <option value="course">Free Course</option>
                      <option value="article">Article</option>
                      <option value="video">Video</option>
                      <option value="practice">Practice</option>
                    </select>
                    <select
                      aria-label="Resource Cost Classification"
                      value={resCost}
                      onChange={(e) => setResCost(e.target.value as CostClassification)}
                      className="md:col-span-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    >
                      <option value="free">Verified Free (₹0)</option>
                      <option value="free_course_paid_certificate">
                        Free Course (Audit ₹0)
                      </option>
                      <option value="paid">Paid (Rejected)</option>
                    </select>
                    <button
                      type="submit"
                      disabled={busy}
                      className="md:col-span-2 rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-white"
                    >
                      Attach Free Resource
                    </button>
                    <input
                      type="text"
                      placeholder="Short note / why helpful"
                      value={resSummary}
                      onChange={(e) => setResSummary(e.target.value)}
                      className="md:col-span-8 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    />
                    <select
                      aria-label="Target Track Module"
                      value={resModuleId}
                      onChange={(e) => setResModuleId(e.target.value)}
                      className="md:col-span-4 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    >
                      <option value="">Track-level resource</option>
                      {selectedTrack.modules.map((m) => (
                        <option key={m.id} value={m.id}>
                          Module {m.module_order}: {m.title}
                        </option>
                      ))}
                    </select>
                  </form>
                </section>

                {/* Append-Only Track Audit Logs */}
                <section className="space-y-1.5 border-t border-[var(--border-subtle)] pt-3">
                  <h4 className="text-xs font-semibold text-[var(--text-secondary)]">
                    Track History ({selectedTrack.audit_logs.length} audit entries)
                  </h4>
                  <ul className="space-y-1 text-[11px] text-[var(--text-secondary)]">
                    {selectedTrack.audit_logs.slice(0, 6).map((a) => (
                      <li key={a.id}>
                        <code>{a.action}</code> · {a.created_at}
                      </li>
                    ))}
                  </ul>
                </section>
              </div>
            ) : (
              <EmptyState
                title="Select a shared track"
                description="Choose a track on the left to manage modules, free resources, and linked jobs."
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
