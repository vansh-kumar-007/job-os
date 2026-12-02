import { useCallback, useEffect, useState } from "react";
import { Award, ChevronDown, ChevronUp, ExternalLink, FolderGit2, RefreshCw } from "lucide-react";
import {
  fetchJobProjectRanking,
  rankProjectsForJob,
  type JobProjectRankingReport,
  type RankingTier,
} from "../api/projectRanking";
import { StatusBadge } from "./StatusBadge";

const TIER_BADGE: Record<
  RankingTier,
  { label: string; tone: "forest" | "sage" | "earth" | "charcoal" }
> = {
  strong_match: { label: "Strong Match", tone: "forest" },
  moderate_match: { label: "Moderate Match", tone: "sage" },
  weak_match: { label: "Weak Match", tone: "charcoal" },
  low_relevance: { label: "Low Relevance", tone: "earth" },
};

interface ProjectRankingPanelProps {
  jobId: number;
}

export function ProjectRankingPanel({ jobId }: ProjectRankingPanelProps) {
  const [report, setReport] = useState<JobProjectRankingReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [ranking, setRanking] = useState(false);
  const [expandedRepoId, setExpandedRepoId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadLatest = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchJobProjectRanking(jobId);
      setReport(data);
    } catch {
      // Gracefully tolerate unranked/mocked environments without noisy errors
      setReport(null);
    } finally {
      setLoading(false);
    }
  }, [jobId]);

  useEffect(() => {
    void loadLatest();
  }, [loadLatest]);

  async function handleRankNow() {
    setRanking(true);
    setError(null);
    try {
      const data = await rankProjectsForJob(jobId, 5);
      setReport(data);
      if (data.rankings.length > 0) {
        setExpandedRepoId(data.rankings[0].repository_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to rank projects for job.");
    } finally {
      setRanking(false);
    }
  }

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <FolderGit2 className="h-4 w-4 text-[var(--accent-forest)]" />
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              GitHub Project Relevance Ranking
            </h2>
            {report && (
              <StatusBadge label={`Formula ${report.formula_version}`} tone="charcoal" />
            )}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Deterministic, code-evidence-backed matching across analyzed repositories. Never modifies original resume files.
          </p>
        </div>

        <button
          type="button"
          disabled={ranking}
          onClick={() => void handleRankNow()}
          className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${ranking ? "animate-spin" : ""}`} />
          {ranking ? "Ranking..." : report?.run_id ? "Re-Rank Projects" : "Rank Analyzed Projects"}
        </button>
      </div>

      {error && (
        <p className="rounded border border-[#754B39]/35 bg-[#754B39]/10 px-3 py-2 text-xs text-[#754B39]">
          {error}
        </p>
      )}

      {loading ? (
        <p className="text-xs text-[var(--text-secondary)]">Checking analyzed portfolio snapshots...</p>
      ) : !report ? (
        <p className="text-xs text-[var(--text-secondary)]">
          Click <strong>Rank Analyzed Projects</strong> to score your statically analyzed repositories against this job.
        </p>
      ) : report.ranking_status === "unavailable_no_analyzed_projects" ? (
        <div className="rounded border border-[#754B39]/35 bg-[#754B39]/10 p-3 text-xs text-[#754B39]">
          {report.status_message}
        </div>
      ) : report.rankings.length === 0 ? (
        <p className="text-xs text-[var(--text-secondary)]">{report.status_message}</p>
      ) : (
        <div className="space-y-3">
          <p className="text-xs text-[var(--text-secondary)]">{report.status_message}</p>

          <div className="space-y-2.5">
            {report.rankings.map((item) => {
              const tierInfo = TIER_BADGE[item.tier];
              const isOpen = expandedRepoId === item.repository_id;
              return (
                <div
                  key={item.repository_id}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 p-3.5 space-y-2 text-xs"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono-tabular font-semibold text-[var(--text-primary)]">
                          #{item.rank_position}
                        </span>
                        <a
                          href={item.html_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 font-semibold text-[var(--text-primary)] hover:underline"
                        >
                          {item.full_name}
                          <ExternalLink className="h-3 w-3" />
                        </a>
                        <StatusBadge
                          label={`${item.relevance_score}/100 · ${tierInfo.label}`}
                          tone={tierInfo.tone}
                        />
                        {item.recommended_for_resume && (
                          <span className="inline-flex items-center gap-1 rounded bg-[#354C3C] px-2 py-0.5 text-[11px] font-medium text-white">
                            <Award className="h-3 w-3" />
                            Recommended for Resume
                          </span>
                        )}
                      </div>
                      <p className="text-[var(--text-secondary)]">{item.explanation_summary}</p>
                      {item.matched_requirements.length > 0 && (
                        <p className="text-[11px] text-[#354C3C]">
                          <strong>Verified matches:</strong> {item.matched_requirements.join(", ")}
                        </p>
                      )}
                      {item.missing_requirements.length > 0 && (
                        <p className="text-[11px] text-[#754B39]">
                          <strong>Missing skills:</strong> {item.missing_requirements.join(", ")}
                        </p>
                      )}
                    </div>

                    <button
                      type="button"
                      onClick={() =>
                        setExpandedRepoId((prev) =>
                          prev === item.repository_id ? null : item.repository_id,
                        )
                      }
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px]"
                    >
                      {isOpen ? (
                        <>
                          Hide Breakdown <ChevronUp className="h-3 w-3" />
                        </>
                      ) : (
                        <>
                          Score Breakdown <ChevronDown className="h-3 w-3" />
                        </>
                      )}
                    </button>
                  </div>

                  {isOpen && (
                    <div className="space-y-2 border-t border-[var(--border-subtle)] pt-2">
                      <div className="grid gap-1.5 sm:grid-cols-2">
                        {item.factors.map((f) => (
                          <div
                            key={f.factor_key}
                            className="rounded border border-[var(--border-subtle)]/70 bg-[var(--bg-surface)] p-2"
                          >
                            <div className="flex justify-between font-medium">
                              <span>{f.factor_label}</span>
                              <span className="font-mono-tabular">
                                {f.earned_points} / {f.max_weight}
                              </span>
                            </div>
                            <p className="mt-0.5 text-[11px] text-[var(--text-secondary)]">
                              {f.explanation}
                            </p>
                          </div>
                        ))}
                      </div>

                      {item.verified_talking_points.length > 0 && (
                        <div className="rounded border border-[var(--border-subtle)]/70 bg-[var(--bg-surface)] p-2 space-y-1">
                          <p className="font-semibold text-[var(--text-primary)]">
                            Verified Talking Points (Resume-Tailoring Ready)
                          </p>
                          <ul className="list-disc pl-4 text-[11px] text-[var(--text-secondary)]">
                            {item.verified_talking_points.map((tp, i) => (
                              <li key={i}>{tp}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {item.caution_notes.length > 0 && (
                        <div className="rounded border border-[#754B39]/35 bg-[#754B39]/10 p-2 space-y-0.5 text-[11px] text-[#754B39]">
                          <strong>Verification Caveats:</strong>
                          <ul className="list-disc pl-4">
                            {item.caution_notes.map((cn, i) => (
                              <li key={i}>{cn}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {report.portfolio_skill_gaps.length > 0 && (
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 p-3 text-xs space-y-1">
              <p className="font-semibold text-[var(--text-primary)]">
                Portfolio Skill Gaps for This Role ({report.portfolio_skill_gaps.length})
              </p>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Requirements not evidenced across any ranked repository:{" "}
                {report.portfolio_skill_gaps
                  .map((g) => `${g.display_label} (${g.classification})`)
                  .join(", ")}
              </p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
