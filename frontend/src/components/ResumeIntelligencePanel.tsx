import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Check,
  FileSearch,
  HelpCircle,
  RefreshCw,
  ShieldAlert,
  X,
} from "lucide-react";
import {
  analyzeResumeIntelligence,
  fetchResumeIntelligenceDossier,
  updateEvidenceMapping,
  type EvidenceClassification,
  type EvidenceSourceType,
  type ResumeEvidenceDossier,
} from "../api/resumeIntelligence";
import { StatusBadge } from "./StatusBadge";

const CLASS_BADGE: Record<
  EvidenceClassification,
  { label: string; tone: "forest" | "sage" | "earth" | "charcoal" }
> = {
  direct_evidence: { label: "Direct Evidence", tone: "forest" },
  partial_evidence: { label: "Partial Evidence", tone: "sage" },
  transferable_evidence: { label: "Transferable Sibling", tone: "charcoal" },
  needs_review: { label: "Needs Review", tone: "earth" },
  unsupported: { label: "Unsupported Gap", tone: "earth" },
};

function routeForSourceType(sourceType: EvidenceSourceType): string {
  switch (sourceType) {
    case "skill":
    case "skill_evidence":
      return "/skills";
    case "certification":
      return "/certifications";
    case "github_repo":
    case "project_snapshot":
    case "project_skill_link":
    case "project_code_evidence":
    case "project_dependency":
    case "project_test_evidence":
      return "/projects";
    case "resume_fact":
      return "/resumes";
    case "candidate_profile":
    case "education_record":
      return "/profile";
    case "application":
      return "/applications";
    default:
      return "/skills";
  }
}

interface ResumeIntelligencePanelProps {
  jobId: number;
}

export function ResumeIntelligencePanel({ jobId }: ResumeIntelligencePanelProps) {
  const [dossier, setDossier] = useState<ResumeEvidenceDossier | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [savingMapId, setSavingMapId] = useState<number | null>(null);
  const [filterCls, setFilterCls] = useState<EvidenceClassification | "all">("all");
  const [showFormula, setShowFormula] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDossier = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchResumeIntelligenceDossier(jobId);
      setDossier(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load resume intelligence dossier.",
      );
    } finally {
      setLoading(false);
    }
  }, [jobId]);

  useEffect(() => {
    void loadDossier();
  }, [loadDossier]);

  async function handleAnalyze() {
    setRunning(true);
    setError(null);
    try {
      const updated = await analyzeResumeIntelligence(jobId, true);
      setDossier(updated);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to extract and map candidate evidence.",
      );
    } finally {
      setRunning(false);
    }
  }

  async function handleReviewMapping(
    mappingId: number,
    humanReviewStatus: "confirmed" | "rejected",
    nextCls?: EvidenceClassification,
  ) {
    setSavingMapId(mappingId);
    setError(null);
    try {
      await updateEvidenceMapping(jobId, mappingId, {
        human_review_status: humanReviewStatus,
        match_classification: nextCls,
        reviewer_note:
          humanReviewStatus === "confirmed"
            ? "Verified by candidate for truthful resume tailoring."
            : "Rejected by candidate (keep excluded as gap).",
      });
      await loadDossier();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save evidence review.");
    } finally {
      setSavingMapId(null);
    }
  }

  const filteredItems = useMemo(() => {
    if (!dossier) return [];
    if (filterCls === "all") return dossier.items;
    return dossier.items.filter((item) => {
      const cls =
        item.primary_mapping?.human_review_status === "rejected"
          ? "unsupported"
          : (item.primary_mapping?.match_classification ?? "unsupported");
      return cls === filterCls;
    });
  }, [dossier, filterCls]);

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <FileSearch className="h-4 w-4 text-[var(--accent-forest)]" />
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Resume Intelligence &amp; Candidate Evidence Map
            </h2>
            {dossier && (
              <StatusBadge
                label={`Internal Coverage ${dossier.coverage.coverage_estimate_pct}%`}
                tone={
                  dossier.coverage.coverage_estimate_pct >= 70
                    ? "forest"
                    : dossier.coverage.coverage_estimate_pct >= 45
                      ? "sage"
                      : "earth"
                }
              />
            )}
            {dossier?.latest_extraction &&
              dossier.latest_extraction.injection_signals_detected > 0 && (
                <StatusBadge
                  label={`${dossier.latest_extraction.injection_signals_detected} JD injection warning(s) sanitized`}
                  tone="earth"
                />
              )}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Deterministic extraction &amp; truthful matching across Skills Matrix, Certifications,
            Analyzed Code Repositories, Approved Resume Facts &amp; Profile.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowFormula((v) => !v)}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          >
            <HelpCircle className="h-3.5 w-3.5" />
            Formula
          </button>
          <button
            type="button"
            disabled={running}
            onClick={() => void handleAnalyze()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${running ? "animate-spin" : ""}`} />
            {running ? "Mapping Evidence..." : "Extract JD & Map Evidence"}
          </button>
        </div>
      </div>

      {dossier && (
        <div className="rounded border border-[#D4B896] bg-[#FAF6EF] px-3 py-2 text-xs text-[#6E4925]">
          <strong>Important:</strong> {dossier.coverage.disclaimer} (
          <span className="font-mono-tabular">{dossier.coverage.formula_version}</span>)
        </div>
      )}

      {showFormula && dossier && (
        <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs text-[var(--text-secondary)] space-y-1">
          <p className="font-medium text-[var(--text-primary)]">
            Transparent Internal Evidence-Coverage Weights
          </p>
          <p>
            Evidence Credits: Direct = {dossier.coverage.classification_weights.direct_evidence},
            Partial = {dossier.coverage.classification_weights.partial_evidence}, Transferable
            Sibling = {dossier.coverage.classification_weights.transferable_evidence}, Needs Review
            = {dossier.coverage.classification_weights.needs_review}, Unsupported ={" "}
            {dossier.coverage.classification_weights.unsupported}.
          </p>
          <p>
            Priority Multipliers: Mandatory = {dossier.coverage.priority_weights.mandatory}x, Needs
            Review = {dossier.coverage.priority_weights.needs_review}x, Preferred ={" "}
            {dossier.coverage.priority_weights.preferred}x, Optional ={" "}
            {dossier.coverage.priority_weights.optional}x. Sibling technologies are never promoted
            to direct evidence.
          </p>
        </div>
      )}

      {error && (
        <div className="rounded border border-[#C44536] bg-[#FDF2F2] px-3 py-2 text-xs text-[#8E2E24]">
          {error}
        </div>
      )}

      {dossier && dossier.warnings.length > 0 && (
        <div className="rounded border border-[#D4B896] bg-[#FDF6EC] px-3 py-2 text-xs text-[#7B4B24] space-y-1">
          {dossier.warnings.map((w, idx) => (
            <div key={idx} className="flex items-start gap-1.5">
              <ShieldAlert className="h-3.5 w-3.5 mt-0.5 shrink-0" />
              <span>{w}</span>
            </div>
          ))}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-[var(--text-secondary)]">Loading evidence mapping dossier...</p>
      ) : !dossier || dossier.items.length === 0 ? (
        <p className="text-xs text-[var(--text-secondary)]">
          No mapped requirements yet. Click <strong>Extract JD &amp; Map Evidence</strong> to map
          JD requirements against verified candidate evidence.
        </p>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Mandatory Cov.</div>
              <div className="font-mono-tabular text-base font-semibold text-[var(--text-primary)]">
                {dossier.coverage.mandatory_coverage_pct}%
              </div>
            </div>
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Direct</div>
              <div className="font-mono-tabular text-base font-semibold text-[#2E5A36]">
                {dossier.coverage.direct_count}
              </div>
            </div>
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Partial</div>
              <div className="font-mono-tabular text-base font-semibold text-[var(--text-primary)]">
                {dossier.coverage.partial_count}
              </div>
            </div>
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Transferable</div>
              <div className="font-mono-tabular text-base font-semibold text-[var(--text-primary)]">
                {dossier.coverage.transferable_count}
              </div>
            </div>
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Needs Review</div>
              <div className="font-mono-tabular text-base font-semibold text-[#8A5A2B]">
                {dossier.coverage.needs_review_count}
              </div>
            </div>
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Unsupported</div>
              <div className="font-mono-tabular text-base font-semibold text-[#9B3B2B]">
                {dossier.coverage.unsupported_count}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["all", `All (${dossier.items.length})`],
                ["direct_evidence", `Direct (${dossier.coverage.direct_count})`],
                ["partial_evidence", `Partial (${dossier.coverage.partial_count})`],
                ["transferable_evidence", `Transferable (${dossier.coverage.transferable_count})`],
                ["needs_review", `Needs Review (${dossier.coverage.needs_review_count})`],
                ["unsupported", `Unsupported (${dossier.coverage.unsupported_count})`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilterCls(key)}
                className={`rounded-full border px-2.5 py-1 text-xs ${
                  filterCls === key
                    ? "border-[var(--accent-forest)] bg-[var(--accent-forest)] text-white"
                    : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-secondary)]"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <ul className="space-y-2.5">
            {filteredItems.map((item) => {
              const m = item.primary_mapping;
              const effCls: EvidenceClassification =
                m?.human_review_status === "rejected"
                  ? "unsupported"
                  : (m?.match_classification ?? "unsupported");
              const badge = CLASS_BADGE[effCls];
              return (
                <li
                  key={item.requirement_id}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-sm font-semibold text-[var(--text-primary)]">
                          {item.display_label}
                        </span>
                        <StatusBadge label={badge.label} tone={badge.tone} />
                        <StatusBadge label={item.classification} tone="charcoal" />
                        {item.annotation && (
                          <StatusBadge
                            label={item.annotation.semantic_role.replace("_", " ")}
                            tone="charcoal"
                          />
                        )}
                        {m && m.human_review_status !== "auto" && (
                          <StatusBadge
                            label={`Review: ${m.human_review_status}`}
                            tone={m.human_review_status === "rejected" ? "earth" : "forest"}
                          />
                        )}
                      </div>
                      {item.source_excerpt && (
                        <p className="text-xs text-[var(--text-secondary)]">
                          JD ({item.source_section}): {item.source_excerpt}
                        </p>
                      )}
                    </div>

                    {m && (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          disabled={savingMapId === m.id}
                          onClick={() => void handleReviewMapping(m.id, "confirmed")}
                          className="inline-flex items-center gap-1 rounded border border-[#354C3C] px-2 py-1 text-xs text-[#2B4633] hover:bg-[#EDF3EE] disabled:opacity-50"
                          title="Confirm mapping (preserved across re-analysis)"
                        >
                          <Check className="h-3 w-3" />
                          Confirm
                        </button>
                        <button
                          type="button"
                          disabled={savingMapId === m.id}
                          onClick={() =>
                            void handleReviewMapping(m.id, "rejected", "unsupported")
                          }
                          className="inline-flex items-center gap-1 rounded border border-[#C44536] px-2 py-1 text-xs text-[#8E2E24] hover:bg-[#FDF2F2] disabled:opacity-50"
                          title="Reject mapping and classify as gap"
                        >
                          <X className="h-3 w-3" />
                          Reject
                        </button>
                      </div>
                    )}
                  </div>

                  {m && (
                    <div className="rounded bg-[var(--bg-surface)] px-2.5 py-2 text-xs space-y-1 border border-[var(--border-subtle)]">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-[var(--text-primary)]">
                          {m.source_title}{" "}
                          <span className="font-mono-tabular text-[var(--text-secondary)]">
                            (conf {Math.round(m.confidence * 100)}%)
                          </span>
                        </span>
                        {m.source_type !== "none" && (
                          <Link
                            to={routeForSourceType(m.source_type)}
                            className="text-xs font-medium text-[var(--accent-forest)] underline"
                          >
                            Inspect source ({m.source_type})
                          </Link>
                        )}
                      </div>
                      <p className="text-[var(--text-secondary)]">{m.reason}</p>
                      {m.supporting_excerpt && (
                        <p className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                          Proof: {m.supporting_excerpt}
                        </p>
                      )}
                      {m.proficiency_note && (
                        <p className="text-[11px] text-[#8A5A2B]">Note: {m.proficiency_note}</p>
                      )}
                      {m.reviewer_note && (
                        <p className="text-[11px] text-[#2B4633]">
                          Reviewer Note: {m.reviewer_note}
                        </p>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>

          {dossier.unsupported_gaps.length > 0 && (
            <div className="rounded border border-[#D4B896] bg-[#FAF6EF] p-3 space-y-1.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[#6E4925]">
                <AlertTriangle className="h-3.5 w-3.5" />
                Gaps &amp; Items Not to Fabricate ({dossier.unsupported_gaps.length})
              </div>
              <ul className="space-y-1 text-xs text-[#6E4925]">
                {dossier.unsupported_gaps.map((g) => (
                  <li key={g.requirement_id}>
                    <strong>{g.display_label}</strong> ({g.match_classification.replace("_", " ")}
                    ): {g.suggested_action}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
