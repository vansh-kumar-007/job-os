import { useCallback, useEffect, useState } from "react";
import { GitMerge, RefreshCw, ShieldAlert, CheckCircle2, History } from "lucide-react";
import {
  listDedupCandidates,
  listDedupDecisions,
  resolveDedupCandidate,
  scanDedupCandidates,
  type DedupCandidate,
  type DedupCandidateStatus,
  type DedupDecisionLog,
} from "../api/dedup";
import { StatusBadge } from "./StatusBadge";

interface DedupReviewPanelProps {
  onResolved?: () => void;
}

const TIER_LABELS: Record<string, { label: string; tone: "forest" | "sage" | "earth" | "charcoal" }> = {
  exact_match: { label: "Exact Match", tone: "forest" },
  high_confidence_duplicate: { label: "High-Confidence Duplicate", tone: "forest" },
  possible_duplicate: { label: "Possible Duplicate", tone: "earth" },
  similar_opportunity: { label: "Similar Opportunity", tone: "sage" },
  distinct_job: { label: "Distinct Job", tone: "charcoal" },
};

function formatSalary(side: DedupCandidate["job_a"]): string {
  if (!side.salary_disclosed) return "Not disclosed";
  const parts = [side.salary_currency ?? "", side.salary_min ?? "", side.salary_max ? `– ${side.salary_max}` : ""];
  return `${parts.filter(Boolean).join(" ")} (${side.salary_period ?? "unspecified"})`.trim();
}

export function DedupReviewPanel({ onResolved }: DedupReviewPanelProps) {
  const [viewTab, setViewTab] = useState<"queue" | "history">("queue");
  const [statusFilter, setStatusFilter] = useState<DedupCandidateStatus | "all">("pending_review");
  const [includeSimilar, setIncludeSimilar] = useState(false);
  const [candidates, setCandidates] = useState<DedupCandidate[]>([]);
  const [decisions, setDecisions] = useState<DedupDecisionLog[]>([]);
  const [scanSummary, setScanSummary] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [resolvingId, setResolvingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [selectedCanonicalByCand, setSelectedCanonicalByCand] = useState<Record<number, number>>({});
  const [noteByCand, setNoteByCand] = useState<Record<number, string>>({});

  const loadQueue = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, logs] = await Promise.all([
        listDedupCandidates(statusFilter),
        listDedupDecisions(50),
      ]);
      setCandidates(list);
      setDecisions(logs);
      setSelectedCanonicalByCand((prev) => {
        const next = { ...prev };
        for (const c of list) {
          if (next[c.id] === undefined) {
            next[c.id] = c.recommended_survivor_job_id;
          }
        }
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load deduplication queue.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  async function handleScan() {
    setScanning(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await scanDedupCandidates({ include_similar: includeSimilar });
      setScanSummary(
        `Scanned ${res.scanned_jobs} saved jobs · ${res.pairs_evaluated} company/URL pairs evaluated · ${res.new_candidates} new, ${res.updated_candidates} updated, ${res.pending_count} pending review.`,
      );
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run deduplication scan.");
    } finally {
      setScanning(false);
    }
  }

  async function handleResolve(
    cand: DedupCandidate,
    action: "merge" | "keep_separate" | "similar_distinct" | "dismiss",
  ) {
    setResolvingId(cand.id);
    setError(null);
    setFeedback(null);
    try {
      const chosenCanonical = selectedCanonicalByCand[cand.id] ?? cand.recommended_survivor_job_id;
      const res = await resolveDedupCandidate(cand.id, {
        action,
        canonical_job_id: action === "merge" ? chosenCanonical : undefined,
        note: noteByCand[cand.id] || undefined,
      });
      setFeedback(res.message);
      await loadQueue();
      onResolved?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve duplicate pair.");
    } finally {
      setResolvingId(null);
    }
  }

  return (
    <div className="space-y-4 pt-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setViewTab("queue")}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
              viewTab === "queue"
                ? "bg-[var(--accent-forest)] text-white"
                : "border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-primary)]"
            }`}
          >
            Review Queue ({candidates.length})
          </button>
          <button
            type="button"
            onClick={() => setViewTab("history")}
            className={`inline-flex items-center gap-1 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              viewTab === "history"
                ? "bg-[var(--accent-forest)] text-white"
                : "border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-primary)]"
            }`}
          >
            <History className="h-3.5 w-3.5" />
            Decision Log ({decisions.length})
          </button>
          {viewTab === "queue" && (
            <select
              aria-label="Filter dedup queue status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as DedupCandidateStatus | "all")}
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            >
              <option value="pending_review">Pending Review</option>
              <option value="kept_separate">Kept Separate</option>
              <option value="similar_distinct">Similar Distinct</option>
              <option value="dismissed">Dismissed</option>
              <option value="all">All Statuses</option>
            </select>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={includeSimilar}
              onChange={(e) => setIncludeSimilar(e.target.checked)}
            />
            Include similar opportunities
          </label>
          <button
            type="button"
            onClick={() => void handleScan()}
            disabled={scanning}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white hover:bg-[var(--accent-forest)]/90 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
            {scanning ? "Scanning..." : "Scan Saved Jobs for Duplicates"}
          </button>
        </div>
      </div>

      {scanSummary && (
        <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs text-[var(--text-secondary)]">
          {scanSummary}
        </div>
      )}
      {feedback && (
        <div className="flex items-center gap-2 rounded-md border border-[#354C3C]/40 bg-[#354C3C]/10 px-3 py-2 text-xs text-[#354C3C]">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{feedback}</span>
        </div>
      )}
      {error && (
        <div className="flex items-center gap-2 rounded-md border border-[#754B39]/40 bg-[#754B39]/10 px-3 py-2 text-xs text-[#754B39]">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <p className="text-xs text-[var(--text-secondary)]">Loading deduplication workspace...</p>
      ) : viewTab === "queue" ? (
        candidates.length === 0 ? (
          <div className="rounded-md border border-dashed border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-5 text-center text-xs text-[var(--text-secondary)]">
            No deduplication candidates in <strong>{statusFilter.replace("_", " ")}</strong>. Click{" "}
            <strong>Scan Saved Jobs for Duplicates</strong> to evaluate your job database across
            multi-signal matching rules.
          </div>
        ) : (
          <div className="space-y-4">
            {candidates.map((cand) => {
              const tierMeta = TIER_LABELS[cand.confidence_tier] ?? {
                label: cand.confidence_tier,
                tone: "sage" as const,
              };
              const selectedCanonical =
                selectedCanonicalByCand[cand.id] ?? cand.recommended_survivor_job_id;
              return (
                <div
                  key={cand.id}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <GitMerge className="h-4 w-4 text-[var(--accent-forest)]" />
                      <span className="text-sm font-semibold text-[var(--text-primary)]">
                        Pair #{cand.id}: Job #{cand.job_a_id} vs Job #{cand.job_b_id}
                      </span>
                      <StatusBadge
                        label={`${tierMeta.label} (${cand.confidence_score.toFixed(0)}/100)`}
                        tone={tierMeta.tone}
                      />
                      <StatusBadge label={`Status: ${cand.status}`} tone="charcoal" />
                    </div>
                    <span className="text-xs text-[var(--text-secondary)]">
                      Recommended survivor: <strong>Job #{cand.recommended_survivor_job_id}</strong>
                    </span>
                  </div>

                  {/* Matched Signals & Mismatch Blockers */}
                  <div className="flex flex-wrap gap-1.5 text-[11px]">
                    {cand.matched_signals.map((sig) => (
                      <span
                        key={sig}
                        className="rounded border border-[#354C3C]/30 bg-[#354C3C]/10 px-2 py-0.5 text-[#354C3C]"
                      >
                        + {sig}
                      </span>
                    ))}
                    {cand.mismatch_blockers.map((blk) => (
                      <span
                        key={blk}
                        className="rounded border border-[#754B39]/40 bg-[#754B39]/15 px-2 py-0.5 font-medium text-[#754B39]"
                      >
                        Blocker: {blk}
                      </span>
                    ))}
                  </div>

                  {/* Side-by-Side Job Cards */}
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    {[cand.job_a, cand.job_b].map((side) => {
                      const isChosen = selectedCanonical === side.id;
                      const isRecommended = cand.recommended_survivor_job_id === side.id;
                      return (
                        <div
                          key={side.id}
                          className={`rounded-md border p-3 text-xs space-y-1.5 ${
                            isChosen
                              ? "border-[var(--accent-forest)] bg-[var(--bg-surface)]"
                              : "border-[var(--border-subtle)] bg-[var(--bg-surface)]/60"
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <label className="flex items-center gap-2 font-semibold text-[var(--text-primary)] cursor-pointer">
                              <input
                                type="radio"
                                name={`canonical-${cand.id}`}
                                checked={isChosen}
                                onChange={() =>
                                  setSelectedCanonicalByCand((prev) => ({
                                    ...prev,
                                    [cand.id]: side.id,
                                  }))
                                }
                              />
                              <span>
                                Keep #{side.id}: {side.title}
                              </span>
                            </label>
                            {isRecommended && <StatusBadge label="Recommended" tone="forest" />}
                          </div>
                          <p className="text-[var(--text-secondary)]">
                            <strong>Company:</strong> {side.company_name} ·{" "}
                            <strong>Location:</strong> {side.location ?? "Unspecified"} ({side.work_mode},{" "}
                            {side.employment_type})
                          </p>
                          <p className="text-[var(--text-secondary)]">
                            <strong>Salary:</strong> {formatSalary(side)} ·{" "}
                            <strong>Active:</strong> {side.is_active ? "Yes" : "Inactive"}
                          </p>
                          <p className="text-[var(--text-secondary)]">
                            <strong>Sources ({side.source_links_count}):</strong>{" "}
                            {side.source_providers.join(", ") || "manual"}
                            {side.requisition_ids.length > 0 &&
                              ` · Req: ${side.requisition_ids.join(", ")}`}
                          </p>
                          {side.applications_count > 0 && (
                            <p className="font-medium text-[#754B39]">
                              Has {side.applications_count} active application record(s) — protected
                              during merge
                            </p>
                          )}
                          {side.primary_apply_url && (
                            <p className="truncate text-[11px] text-[var(--text-secondary)]">
                              <strong>Apply URL:</strong> {side.primary_apply_url}
                            </p>
                          )}
                          {side.jd_excerpt && (
                            <p className="line-clamp-2 text-[11px] text-[var(--text-secondary)] italic">
                              “{side.jd_excerpt}”
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>

                  {/* Action Controls */}
                  {cand.status === "pending_review" && (
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-3">
                      <input
                        type="text"
                        placeholder="Optional decision note..."
                        value={noteByCand[cand.id] ?? ""}
                        onChange={(e) =>
                          setNoteByCand((prev) => ({ ...prev, [cand.id]: e.target.value }))
                        }
                        className="min-w-[220px] flex-1 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
                      />
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          disabled={resolvingId === cand.id}
                          onClick={() => void handleResolve(cand, "merge")}
                          className="rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white hover:bg-[var(--accent-forest)]/90 disabled:opacity-60"
                        >
                          Confirm Merge into #{selectedCanonical}
                        </button>
                        <button
                          type="button"
                          disabled={resolvingId === cand.id}
                          onClick={() => void handleResolve(cand, "keep_separate")}
                          className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)] disabled:opacity-60"
                        >
                          Keep Separate
                        </button>
                        <button
                          type="button"
                          disabled={resolvingId === cand.id}
                          onClick={() => void handleResolve(cand, "similar_distinct")}
                          className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)] disabled:opacity-60"
                        >
                          Similar Distinct Role
                        </button>
                        <button
                          type="button"
                          disabled={resolvingId === cand.id}
                          onClick={() => void handleResolve(cand, "dismiss")}
                          className="rounded-md border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-surface)] disabled:opacity-60"
                        >
                          Dismiss
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )
      ) : decisions.length === 0 ? (
        <p className="text-xs text-[var(--text-secondary)]">No deduplication decisions recorded yet.</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-[var(--border-subtle)]">
          <table className="w-full text-left text-xs">
            <thead className="bg-[var(--bg-canvas)] text-[var(--text-secondary)]">
              <tr>
                <th className="px-3 py-2">When</th>
                <th className="px-3 py-2">Action</th>
                <th className="px-3 py-2">Survivor</th>
                <th className="px-3 py-2">Merged / Peer</th>
                <th className="px-3 py-2">Tier &amp; Score</th>
                <th className="px-3 py-2">Moved / Note</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {decisions.map((log) => (
                <tr key={log.id}>
                  <td className="px-3 py-2 whitespace-nowrap text-[var(--text-secondary)]">
                    {log.created_at}
                  </td>
                  <td className="px-3 py-2">
                    <StatusBadge
                      label={log.action}
                      tone={log.action === "merged" || log.action === "auto_linked" ? "forest" : "sage"}
                    />
                  </td>
                  <td className="px-3 py-2">
                    {log.survivor_job_id ? `Job #${log.survivor_job_id}` : "—"}
                  </td>
                  <td className="px-3 py-2">
                    {log.merged_job_id ? `Job #${log.merged_job_id}` : "—"}
                  </td>
                  <td className="px-3 py-2">
                    {log.confidence_tier} ({log.confidence_score.toFixed(0)})
                  </td>
                  <td className="px-3 py-2 text-[var(--text-secondary)]">
                    {Object.entries(log.moved_records)
                      .filter(([, count]) => count > 0)
                      .map(([k, count]) => `${k}: ${count}`)
                      .join(", ") || "—"}
                    {log.note ? ` · ${log.note}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
