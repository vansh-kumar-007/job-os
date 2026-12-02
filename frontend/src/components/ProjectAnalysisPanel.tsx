import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  CheckCircle2,
  Code2,
  FileWarning,
  GitCommit,
  RefreshCw,
  ShieldAlert,
  Wrench,
} from "lucide-react";
import {
  analyzeGitHubRepository,
  confirmProjectSkillLink,
  fetchProjectAnalysis,
  upsertProjectContribution,
  type ClaimVerificationStatus,
  type CompletionStatus,
  type OwnershipType,
  type ProjectAnalysisReport,
} from "../api/projectAnalysis";
import { StatusBadge } from "./StatusBadge";

const CLAIM_BADGE_MAP: Record<
  ClaimVerificationStatus,
  { label: string; tone: "forest" | "sage" | "earth" | "charcoal" }
> = {
  supported_by_code: { label: "Supported by Code", tone: "forest" },
  partially_supported: { label: "Partially Supported", tone: "sage" },
  no_evidence_found: { label: "No Evidence Found", tone: "earth" },
  potentially_inconsistent: { label: "Potentially Inconsistent", tone: "earth" },
  requires_manual_review: { label: "Requires Manual Review", tone: "charcoal" },
};

const OWNERSHIP_OPTIONS: Array<{ value: OwnershipType; label: string }> = [
  { value: "sole_author", label: "Sole Author" },
  { value: "primary_maintainer", label: "Primary Maintainer" },
  { value: "contributor", label: "Contributor" },
  { value: "team_project", label: "Team Project" },
  { value: "unconfirmed", label: "Unconfirmed" },
];

const COMPLETION_OPTIONS: Array<{ value: CompletionStatus; label: string }> = [
  { value: "completed", label: "Completed" },
  { value: "in_progress", label: "In Progress" },
  { value: "prototype", label: "Prototype" },
  { value: "archived", label: "Archived" },
  { value: "unknown", label: "Unknown" },
];

interface ProjectAnalysisPanelProps {
  repositoryId: number;
  hasLocalClone: boolean;
  onUpdated?: () => void;
}

export function ProjectAnalysisPanel({
  repositoryId,
  hasLocalClone,
  onUpdated,
}: ProjectAnalysisPanelProps) {
  const [report, setReport] = useState<ProjectAnalysisReport | null>(null);
  const [selectedSnapshotId, setSelectedSnapshotId] = useState<number | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [savingContrib, setSavingContrib] = useState(false);
  const [confirmingSkillId, setConfirmingSkillId] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Contribution form state
  const [ownershipType, setOwnershipType] = useState<OwnershipType>("sole_author");
  const [userRole, setUserRole] = useState("");
  const [responsibilitiesText, setResponsibilitiesText] = useState("");
  const [featuresText, setFeaturesText] = useState("");
  const [completionStatus, setCompletionStatus] = useState<CompletionStatus>("completed");
  const [metricsNotes, setMetricsNotes] = useState("");

  const syncContributionForm = useCallback((rep: ProjectAnalysisReport) => {
    setOwnershipType(rep.contribution.ownership_type ?? "sole_author");
    setUserRole(rep.contribution.user_role ?? "");
    setResponsibilitiesText((rep.contribution.personal_responsibilities ?? []).join("\n"));
    setFeaturesText((rep.contribution.implemented_features ?? []).join("\n"));
    setCompletionStatus(rep.contribution.completion_status ?? "completed");
    setMetricsNotes(rep.contribution.verified_metrics_notes ?? "");
  }, []);

  const loadReport = useCallback(
    async (snapId?: number) => {
      setLoading(true);
      setError(null);
      try {
        const rep = await fetchProjectAnalysis(repositoryId, snapId);
        setReport(rep);
        syncContributionForm(rep);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load static analysis report.");
      } finally {
        setLoading(false);
      }
    },
    [repositoryId, syncContributionForm],
  );

  useEffect(() => {
    void loadReport(selectedSnapshotId);
  }, [loadReport, selectedSnapshotId]);

  async function handleRunAnalysis() {
    setAnalyzing(true);
    setError(null);
    setFeedback(null);
    try {
      const rep = await analyzeGitHubRepository(repositoryId);
      setReport(rep);
      setSelectedSnapshotId(rep.snapshot?.id);
      syncContributionForm(rep);
      setFeedback(
        `Completed pure static analysis v${rep.snapshot?.snapshot_version ?? 1} (${rep.snapshot?.total_files ?? 0} files, ${rep.snapshot?.total_loc ?? 0} LOC). Zero repo scripts were executed.`,
      );
      onUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run static analysis.");
    } finally {
      setAnalyzing(false);
    }
  }

  async function handleToggleSkill(linkId: number, confirm: boolean) {
    setConfirmingSkillId(linkId);
    setError(null);
    setFeedback(null);
    try {
      const updated = await confirmProjectSkillLink(repositoryId, linkId, confirm);
      await loadReport(selectedSnapshotId);
      setFeedback(
        updated.user_confirmed
          ? `Confirmed skill '${updated.skill_name}' and linked project evidence to your Skills Matrix.`
          : `Removed confirmed link for '${updated.skill_name}' from your Skills Matrix.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update skill confirmation.");
    } finally {
      setConfirmingSkillId(null);
    }
  }

  async function handleSaveContribution(e: FormEvent) {
    e.preventDefault();
    setSavingContrib(true);
    setError(null);
    setFeedback(null);
    try {
      const parseLines = (raw: string) =>
        raw
          .split(/\r?\n/)
          .map((s) => s.trim())
          .filter(Boolean);
      const saved = await upsertProjectContribution(repositoryId, {
        ownership_type: ownershipType,
        user_role: userRole.trim() || null,
        personal_responsibilities: parseLines(responsibilitiesText),
        implemented_features: parseLines(featuresText),
        completion_status: completionStatus,
        verified_metrics_notes: metricsNotes.trim() || null,
      });
      setReport((prev) => (prev ? { ...prev, contribution: saved } : prev));
      setFeedback("Saved personal contribution attribution & ownership record.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save contribution.");
    } finally {
      setSavingContrib(false);
    }
  }

  const snap = report?.snapshot ?? null;
  const diff = snap?.diff_from_previous ?? {};
  const addedFiles = Array.isArray(diff.added_files) ? (diff.added_files as string[]) : [];
  const modifiedFiles = Array.isArray(diff.modified_files) ? (diff.modified_files as string[]) : [];
  const addedDeps = Array.isArray(diff.added_dependencies)
    ? (diff.added_dependencies as string[])
    : [];

  return (
    <div className="mt-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 p-4 space-y-4 text-xs">
      {/* Header & Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <Code2 className="h-4 w-4 text-[var(--accent-forest)]" />
            <span className="text-sm font-semibold text-[var(--text-primary)]">
              Static Code Reality &amp; README Claim Inspector
            </span>
            {snap && (
              <StatusBadge label={`Snapshot v${snap.snapshot_version}`} tone="forest" />
            )}
          </div>
          <p className="text-[11px] text-[var(--text-secondary)]">
            Pure static AST, manifest, commit &amp; file inspection only — cloned repository code and tests are never executed.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {report && report.history.length > 1 && (
            <select
              aria-label={`Snapshot version for repo ${repositoryId}`}
              value={selectedSnapshotId ?? snap?.id ?? ""}
              onChange={(e) => setSelectedSnapshotId(Number(e.target.value))}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
            >
              {report.history.map((h) => (
                <option key={h.id} value={h.id}>
                  v{h.snapshot_version} ({h.analyzed_at.slice(0, 10)})
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            disabled={!hasLocalClone || analyzing}
            onClick={() => void handleRunAnalysis()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 font-medium text-white disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${analyzing ? "animate-spin" : ""}`} />
            {analyzing ? "Analyzing..." : snap ? "Re-run Static Analysis" : "Run Static Analysis"}
          </button>
        </div>
      </div>

      {!hasLocalClone && (
        <p className="rounded border border-[#754B39]/35 bg-[#754B39]/10 px-3 py-2 text-[#754B39]">
          Shallow-clone this repository first before running static source-code analysis.
        </p>
      )}
      {error && (
        <p className="rounded border border-[#754B39]/35 bg-[#754B39]/10 px-3 py-2 text-[#754B39]">
          {error}
        </p>
      )}
      {feedback && (
        <p className="rounded border border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/10 px-3 py-2 text-[var(--text-primary)]">
          {feedback}
        </p>
      )}

      {loading ? (
        <p className="text-[var(--text-secondary)]">Loading static analysis details...</p>
      ) : !snap || !report ? (
        <p className="text-[var(--text-secondary)]">
          No static analysis snapshot has been generated for this repository yet. Click <strong>Run Static Analysis</strong> above once shallow-cloned.
        </p>
      ) : (
        <div className="space-y-4">
          {/* Architecture Overview */}
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                label={snap.primary_architecture ?? "General Software Project"}
                tone="forest"
              />
              <StatusBadge
                label={`${snap.total_files} files · ${snap.total_loc} LOC`}
                tone="sage"
              />
              <StatusBadge label={`Confidence: ${snap.overall_evidence_confidence}`} tone="sage" />
              {snap.has_docker && <StatusBadge label="Dockerfile" tone="charcoal" />}
              {snap.has_ci && <StatusBadge label="CI Workflow" tone="forest" />}
              {snap.api_endpoints_count > 0 && (
                <StatusBadge label={`${snap.api_endpoints_count} API routes`} tone="forest" />
              )}
            </div>
            <p className="text-[var(--text-secondary)]">{snap.summary_text}</p>
            <p className="text-[11px] text-[var(--text-secondary)]">
              <strong>Frameworks:</strong>{" "}
              {snap.detected_frameworks.length > 0 ? snap.detected_frameworks.join(", ") : "None detected"}{" "}
              · <strong>Databases:</strong>{" "}
              {snap.detected_databases.length > 0 ? snap.detected_databases.join(", ") : "None detected"}
              {snap.entry_points.length > 0 && (
                <>
                  {" "}
                  · <strong>Entry points:</strong> <code>{snap.entry_points.join(", ")}</code>
                </>
              )}
            </p>
            <p className="text-[11px] text-[var(--text-secondary)]">
              <strong>Test note:</strong> {snap.test_status_note}
            </p>
          </div>

          {/* Snapshot Diff if > v1 */}
          {(addedFiles.length > 0 || modifiedFiles.length > 0 || addedDeps.length > 0) && (
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-1">
              <p className="font-semibold text-[var(--text-primary)]">
                Changes Since Snapshot v{String(diff.previous_snapshot_version ?? "")}
              </p>
              {addedFiles.length > 0 && (
                <p className="text-[11px] text-[var(--text-secondary)]">
                  Added files: <code>{addedFiles.join(", ")}</code>
                </p>
              )}
              {modifiedFiles.length > 0 && (
                <p className="text-[11px] text-[var(--text-secondary)]">
                  Modified files: <code>{modifiedFiles.join(", ")}</code>
                </p>
              )}
              {addedDeps.length > 0 && (
                <p className="text-[11px] text-[var(--text-secondary)]">
                  Added dependencies: <code>{addedDeps.join(", ")}</code>
                </p>
              )}
            </div>
          )}

          {/* Languages & Tests */}
          <div className="grid gap-3 md:grid-cols-2">
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2">
              <p className="font-semibold text-[var(--text-primary)]">Detected Languages</p>
              {report.languages.length === 0 ? (
                <p className="text-[var(--text-secondary)]">No source code files counted.</p>
              ) : (
                <ul className="space-y-1">
                  {report.languages.map((lang) => (
                    <li key={lang.language} className="flex justify-between gap-2">
                      <span>{lang.language}</span>
                      <span className="font-mono text-[var(--text-secondary)]">
                        {lang.loc_count} LOC ({lang.pct}%) · {lang.file_count} files
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2">
              <p className="font-semibold text-[var(--text-primary)]">
                Static Test &amp; CI Evidence ({report.test_evidence.length})
              </p>
              {report.test_evidence.length === 0 ? (
                <p className="text-[var(--text-secondary)]">
                  No automated test suites or CI workflow files detected.
                </p>
              ) : (
                <ul className="space-y-1">
                  {report.test_evidence.map((te) => (
                    <li key={te.id} className="flex flex-wrap items-center justify-between gap-1">
                      <span>
                        <strong>{te.framework}</strong> · <code>{te.file_rel_path}</code>
                      </span>
                      <StatusBadge label="Static only (not executed)" tone="charcoal" />
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Dependencies */}
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2">
            <p className="font-semibold text-[var(--text-primary)]">
              Manifest Dependencies vs Static Imports ({report.dependencies.length})
            </p>
            {report.dependencies.length === 0 ? (
              <p className="text-[var(--text-secondary)]">No dependency manifests detected.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-[11px]">
                  <thead>
                    <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                      <th className="py-1 pr-2">Package</th>
                      <th className="py-1 pr-2">Manifest</th>
                      <th className="py-1 pr-2">Scope</th>
                      <th className="py-1 pr-2">Usage Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.dependencies.map((dep) => (
                      <tr key={dep.id} className="border-b border-[var(--border-subtle)]/40">
                        <td className="py-1 pr-2 font-mono">
                          {dep.name}
                          {dep.version_spec ? ` ${dep.version_spec}` : ""}
                        </td>
                        <td className="py-1 pr-2 font-mono text-[var(--text-secondary)]">
                          {dep.manifest_rel_path}
                        </td>
                        <td className="py-1 pr-2">{dep.scope}</td>
                        <td className="py-1 pr-2">
                          <StatusBadge
                            label={
                              dep.used_in_code
                                ? "Used in code (import verified)"
                                : "Declared in manifest only"
                            }
                            tone={dep.used_in_code ? "forest" : "sage"}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* README Reality Verification */}
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2">
            <div className="flex items-center gap-1.5">
              <FileWarning className="h-4 w-4 text-[var(--accent-forest)]" />
              <p className="font-semibold text-[var(--text-primary)]">
                README Claims vs Code Reality ({report.readme_claims.length})
              </p>
            </div>
            {report.readme_claims.length === 0 ? (
              <p className="text-[var(--text-secondary)]">
                No technical or benchmark claims extracted from README.
              </p>
            ) : (
              <div className="space-y-2">
                {report.readme_claims.map((claim) => {
                  const badge = CLAIM_BADGE_MAP[claim.verification_status];
                  return (
                    <div
                      key={claim.id}
                      className="rounded border border-[var(--border-subtle)]/70 bg-[var(--bg-canvas)]/50 p-2.5 space-y-1"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-[var(--text-primary)]">
                          {claim.section_name ? `[${claim.section_name}] ` : ""}
                          {claim.claim_text}
                        </span>
                        <StatusBadge label={badge.label} tone={badge.tone} />
                      </div>
                      <p className="text-[11px] text-[var(--text-secondary)]">
                        {claim.evidence_summary}
                      </p>
                      {claim.evidence_refs.length > 0 && (
                        <p className="text-[11px] font-mono text-[var(--text-secondary)]">
                          Evidence refs:{" "}
                          {claim.evidence_refs
                            .map(
                              (r) =>
                                `${r.file ?? "?"}${r.line ? `:${r.line}` : ""}${r.symbol ? ` (${r.symbol})` : ""}`,
                            )
                            .join(" · ")}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Detected Skill Suggestions -> Explicit Confirmation */}
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2">
            <div className="flex items-center gap-1.5">
              <Wrench className="h-4 w-4 text-[var(--accent-forest)]" />
              <p className="font-semibold text-[var(--text-primary)]">
                Detected Skills ({report.skill_suggestions.length}) — Manual Confirmation Required
              </p>
            </div>
            {report.skill_suggestions.length === 0 ? (
              <p className="text-[var(--text-secondary)]">No project skill suggestions extracted.</p>
            ) : (
              <div className="grid gap-2 sm:grid-cols-2">
                {report.skill_suggestions.map((sk) => (
                  <div
                    key={sk.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)]/70 p-2"
                  >
                    <div>
                      <p className="font-medium text-[var(--text-primary)]">{sk.skill_name}</p>
                      <p className="text-[11px] text-[var(--text-secondary)]">
                        {sk.detected_from} · {sk.evidence_excerpt}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={confirmingSkillId === sk.id}
                      onClick={() => void handleToggleSkill(sk.id, !sk.user_confirmed)}
                      className={`inline-flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-medium ${
                        sk.user_confirmed
                          ? "border border-[var(--accent-forest)] bg-[var(--accent-forest)]/15 text-[var(--accent-forest)]"
                          : "bg-[var(--accent-forest)] text-white"
                      }`}
                    >
                      <CheckCircle2 className="h-3 w-3" />
                      {sk.user_confirmed ? "Confirmed in Skills" : "Confirm to Skills"}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Code Evidence & Commits */}
          <div className="grid gap-3 md:grid-cols-2">
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-1.5">
              <p className="font-semibold text-[var(--text-primary)]">
                Key Code Evidence ({report.code_evidence.length})
              </p>
              {report.code_evidence.slice(0, 8).map((ev) => (
                <p key={ev.id} className="text-[11px] text-[var(--text-secondary)]">
                  <code>
                    {ev.file_rel_path}
                    {ev.line_start ? `:${ev.line_start}` : ""}
                  </code>{" "}
                  — {ev.explanation}
                </p>
              ))}
            </div>

            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-1.5">
              <div className="flex items-center gap-1.5">
                <GitCommit className="h-3.5 w-3.5 text-[var(--accent-forest)]" />
                <p className="font-semibold text-[var(--text-primary)]">
                  Recent Commits ({report.commits.length})
                </p>
              </div>
              {report.commits.slice(0, 6).map((c) => (
                <p key={c.commit_sha} className="text-[11px] text-[var(--text-secondary)]">
                  <code>{c.commit_sha.slice(0, 8)}</code> · {c.message}{" "}
                  {c.is_shallow_history_only ? "(shallow)" : ""}
                </p>
              ))}
            </div>
          </div>

          {/* Manual Personal Contribution Attribution */}
          <form
            onSubmit={(e) => void handleSaveContribution(e)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-3"
          >
            <div className="flex items-center gap-1.5">
              <ShieldAlert className="h-4 w-4 text-[var(--accent-forest)]" />
              <p className="font-semibold text-[var(--text-primary)]">
                Personal Contribution &amp; Ownership Attribution
              </p>
            </div>
            <div className="grid gap-2 sm:grid-cols-3">
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">Ownership Type</span>
                <select
                  value={ownershipType}
                  onChange={(e) => setOwnershipType(e.target.value as OwnershipType)}
                  className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
                >
                  {OWNERSHIP_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">Your Role</span>
                <input
                  type="text"
                  value={userRole}
                  onChange={(e) => setUserRole(e.target.value)}
                  placeholder="e.g. Solo Backend & ML Engineer"
                  className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">Completion Status</span>
                <select
                  value={completionStatus}
                  onChange={(e) => setCompletionStatus(e.target.value as CompletionStatus)}
                  className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
                >
                  {COMPLETION_OPTIONS.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">
                  Personal Responsibilities (one per line)
                </span>
                <textarea
                  rows={2}
                  value={responsibilitiesText}
                  onChange={(e) => setResponsibilitiesText(e.target.value)}
                  className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">
                  Implemented Features (one per line)
                </span>
                <textarea
                  rows={2}
                  value={featuresText}
                  onChange={(e) => setFeaturesText(e.target.value)}
                  className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
                />
              </label>
            </div>
            <div className="flex flex-wrap items-end justify-between gap-2">
              <label className="flex-1 min-w-[220px] space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">
                  Verified Metrics / Benchmark Caveats
                </span>
                <input
                  type="text"
                  value={metricsNotes}
                  onChange={(e) => setMetricsNotes(e.target.value)}
                  placeholder="Optional verified latency/accuracy notes..."
                  className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
                />
              </label>
              <button
                type="submit"
                disabled={savingContrib}
                className="rounded bg-[var(--accent-forest)] px-3 py-1.5 font-medium text-white disabled:opacity-50"
              >
                {savingContrib ? "Saving..." : "Save Attribution"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
