import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  FileSearch,
  GitCompareArrows,
  Globe,
  Lock,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import {
  analyzeApplicationForm,
  fetchAnalyzerWorkspace,
  fetchFormSnapshot,
  markSnapshotReviewed,
  updateFieldMapping,
  type FormAnalysisSnapshotDetail,
  type FormAnalyzerWorkspace,
  type FormFieldItem,
  type UserMappingDecision,
} from "../api/formAnalyzer";
import { StatusBadge } from "./StatusBadge";

interface FormAnalyzerPanelProps {
  jobId?: number | null;
  applicationId?: number | null;
}

const GROUP_LABELS: Record<string, string> = {
  all: "All Fields",
  applicant_info: "Applicant Info",
  contact_info: "Contact Info",
  education: "Education",
  employment: "Employment / Experience",
  skills_qualifications: "Skills & Qualifications",
  document_uploads: "Document Uploads",
  screening_questions: "Screening Questions",
  work_authorization: "Work Authorization",
  additional_questions: "Additional Questions",
  voluntary_demographic: "Voluntary Demographic",
  unknown_custom: "Unknown / Custom",
};

function mappingBadgeTone(
  status: string,
): "forest" | "sage" | "earth" | "charcoal" {
  if (status === "high_confidence") return "forest";
  if (status === "medium_confidence" || status === "low_confidence") return "sage";
  if (status === "requires_user_confirmation") return "earth";
  return "charcoal";
}

export function FormAnalyzerPanel({ jobId, applicationId }: FormAnalyzerPanelProps) {
  const [workspace, setWorkspace] = useState<FormAnalyzerWorkspace | null>(null);
  const [activeSnapshot, setActiveSnapshot] =
    useState<FormAnalysisSnapshotDetail | null>(null);
  const [targetUrl, setTargetUrl] = useState("");
  const [confirmNav, setConfirmNav] = useState(false);
  const [groupFilter, setGroupFilter] = useState("all");

  // Inline mapping editor state
  const [editingFieldId, setEditingFieldId] = useState<number | null>(null);
  const [overrideEntity, setOverrideEntity] = useState("");
  const [overrideField, setOverrideField] = useState("");
  const [overrideNote, setOverrideNote] = useState("");

  const [loading, setLoading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [busyFieldId, setBusyFieldId] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    if (!jobId && !applicationId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const ws = await fetchAnalyzerWorkspace({ jobId, applicationId });
      setWorkspace(ws);
      setActiveSnapshot(ws.latest_snapshot);
      if (ws.target_preview?.recommended_url) {
        setTargetUrl((prev) => prev || ws.target_preview?.recommended_url || "");
      }
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Could not load application form analyzer workspace.",
      );
    } finally {
      setLoading(false);
    }
  }, [jobId, applicationId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const handleAnalyze = async () => {
    if (!confirmNav) return;
    setAnalyzing(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const res = await analyzeApplicationForm({
        job_id: jobId ?? null,
        application_id: applicationId ?? null,
        target_url: targetUrl.trim() || null,
        confirm_target_navigation: true,
      });
      setNotice(res.notice);
      setConfirmNav(false);
      await loadWorkspace();
      if (res.snapshot) {
        setActiveSnapshot(res.snapshot);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Form analysis failed cleanly.");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleSelectSnapshot = async (snapshotId: number) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const snap = await fetchFormSnapshot(snapshotId);
      setActiveSnapshot(snap);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not load snapshot.");
    } finally {
      setLoading(false);
    }
  };

  const handleMappingDecision = async (
    field: FormFieldItem,
    decision: UserMappingDecision,
    entity?: string | null,
    srcField?: string | null,
    note?: string | null,
  ) => {
    if (!activeSnapshot) return;
    setBusyFieldId(field.id);
    setErrorMsg(null);
    try {
      const updated = await updateFieldMapping(activeSnapshot.id, field.id, {
        user_decision: decision,
        user_source_entity: entity ?? null,
        user_source_field: srcField ?? null,
        user_override_note: note ?? null,
      });
      setActiveSnapshot(updated);
      setEditingFieldId(null);
      setNotice(`Saved mapping review decision ('${decision}') for "${field.label}".`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save field mapping decision.");
    } finally {
      setBusyFieldId(null);
    }
  };

  const handleMarkReviewed = async () => {
    if (!activeSnapshot) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const updated = await markSnapshotReviewed(
        activeSnapshot.id,
        "Candidate inspected form schema and field mapping suggestions.",
      );
      setActiveSnapshot(updated);
      setNotice(
        `Snapshot v${updated.snapshot_version} marked reviewed (read-only schema record; zero auto-fill).`,
      );
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to mark snapshot reviewed.");
    } finally {
      setLoading(false);
    }
  };

  if (!jobId && !applicationId) return null;

  const avail = workspace?.browser_availability;
  const latestRun = workspace?.runs?.[0] ?? null;
  const visibleFields = (activeSnapshot?.fields ?? []).filter(
    (f) => groupFilter === "all" || f.field_group === groupFilter,
  );

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <FileSearch className="h-4 w-4 text-[var(--accent-forest)]" />
          <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
            ATS Application Form Analyzer (Read-Only · P11.01)
          </h2>
        </div>
        <span className="inline-flex items-center gap-1 rounded bg-[#354C3C]/12 px-2.5 py-1 text-[11px] font-medium text-[var(--accent-forest)]">
          <Lock className="h-3 w-3" />
          Strictly Read-Only · Zero Auto-Fill / Zero Upload / Zero Submit
        </span>
      </div>

      {/* Browser & Prerequisite Status */}
      {avail && (
        <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              <strong>Playwright Engine:</strong>{" "}
              {avail.is_ready
                ? `Ready (${avail.preferred_engine ?? "local"} · v${avail.playwright_version ?? "installed"})`
                : "Unavailable"}
            </span>
            <StatusBadge
              label={avail.is_ready ? "Isolated Browser Ready" : "Browser Setup Needed"}
              tone={avail.is_ready ? "forest" : "earth"}
            />
          </div>
          {avail.missing_prerequisite && (
            <div className="text-[11px] text-[#A25C43]">
              <strong>Missing prerequisite:</strong> {avail.missing_prerequisite}{" "}
              {avail.manual_setup_hint && <code>({avail.manual_setup_hint})</code>}
            </div>
          )}
        </div>
      )}

      {/* Target URL Review & Confirmed Read-Only Inspection Launch */}
      <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--text-primary)]">
            <Globe className="h-3.5 w-3.5 text-[var(--accent-forest)]" />
            Target Application URL (HTTPS Required · Pre-Inspection Review)
          </span>
          {workspace?.target_preview?.hinted_platform && (
            <StatusBadge
              label={`Hinted ATS: ${workspace.target_preview.hinted_platform}`}
              tone="sage"
            />
          )}
        </div>

        {(workspace?.target_preview?.candidate_urls?.length ?? 0) > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {workspace?.target_preview?.candidate_urls.map((opt, idx) => (
              <button
                key={`${opt.url}-${idx}`}
                type="button"
                onClick={() => setTargetUrl(opt.url)}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] text-[var(--text-secondary)] hover:border-[var(--accent-forest)]"
              >
                Use {opt.source}: {opt.url_redacted}
              </button>
            ))}
          </div>
        )}

        <input
          aria-label="Application Form HTTPS URL"
          type="url"
          value={targetUrl}
          onChange={(e) => setTargetUrl(e.target.value)}
          placeholder="https://boards.greenhouse.io/... or https://jobs.lever.co/... or https://jobs.ashbyhq.com/..."
          className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs"
        />

        <label className="flex items-start gap-2 text-xs text-[var(--text-primary)]">
          <input
            aria-label="Confirm Read-Only Browser Navigation"
            type="checkbox"
            checked={confirmNav}
            onChange={(e) => setConfirmNav(e.target.checked)}
            className="mt-0.5"
          />
          <span>
            I confirm launching an isolated ephemeral browser against this exact HTTPS URL for{" "}
            <strong>read-only schema inspection only</strong> (no cookies/profile reuse, no field typing, no uploads, no submission).
          </span>
        </label>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] text-[var(--text-secondary)]">
            Supports Greenhouse, Lever, and Ashby forms (including embedded ATS frames). Never bypasses login or CAPTCHAs.
          </span>
          <button
            type="button"
            disabled={analyzing || !confirmNav || !targetUrl.trim()}
            onClick={() => void handleAnalyze()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3.5 py-1.5 text-xs font-medium text-white disabled:opacity-50"
          >
            <Eye className="h-3.5 w-3.5" />
            {analyzing ? "Inspecting Form (Read-Only)..." : "Start Read-Only Form Analysis"}
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded border border-[var(--accent-forest)]/40 bg-[#354C3C]/10 px-3 py-2 text-xs text-[var(--text-primary)]">
          {notice}
        </div>
      )}
      {errorMsg && (
        <div className="rounded border border-[#A25C43]/40 bg-[#A25C43]/10 px-3 py-2 text-xs text-[#A25C43]">
          {errorMsg}
        </div>
      )}

      {/* Blocked / Login / Unsupported Last Run Banner */}
      {latestRun &&
        ["login_required", "blocked_ssrf", "blocked_captcha", "browser_unavailable", "unsupported", "failed"].includes(
          latestRun.status,
        ) && (
          <div className="rounded border border-amber-600/40 bg-amber-500/10 p-3 text-xs space-y-1">
            <div className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)]">
              <ShieldAlert className="h-4 w-4 text-amber-700" />
              Latest Inspection Run #{latestRun.id}: {latestRun.status.replace(/_/g, " ")} (
              {latestRun.detected_platform})
            </div>
            {latestRun.blocked_reason && (
              <div className="text-[11px] text-[var(--text-secondary)]">
                {latestRun.blocked_reason}
              </div>
            )}
            {latestRun.warnings.map((w, i) => (
              <div key={i} className="text-[11px] text-[var(--text-secondary)]">
                • {w}
              </div>
            ))}
          </div>
        )}

      {/* Snapshot Versions Strip */}
      {(workspace?.snapshots?.length ?? 0) > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          {workspace?.snapshots.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => void handleSelectSnapshot(s.id)}
              className={`rounded border px-2.5 py-1 text-[11px] ${
                activeSnapshot?.id === s.id
                  ? "border-[var(--accent-forest)] bg-[#354C3C]/10 font-semibold text-[var(--text-primary)]"
                  : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-secondary)]"
              }`}
            >
              Snapshot v{s.snapshot_version} ({s.platform}) · {s.review_status}
              {s.is_stale ? " · STALE" : ""}
            </button>
          ))}
        </div>
      )}

      {/* Active Snapshot View */}
      {loading && !activeSnapshot ? (
        <div className="text-xs text-[var(--text-secondary)]">Loading form snapshot...</div>
      ) : activeSnapshot ? (
        <div className="space-y-4 border-t border-[var(--border-subtle)] pt-3">
          {/* Header Badges + Review Action */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <StatusBadge label={`Platform: ${activeSnapshot.platform}`} tone="forest" />
              <StatusBadge
                label={`Confidence: ${activeSnapshot.platform_confidence}`}
                tone={activeSnapshot.platform_confidence === "high" ? "forest" : "sage"}
              />
              <StatusBadge
                label={activeSnapshot.is_supported ? "Supported ATS Form" : "Unsupported / Partial"}
                tone={activeSnapshot.is_supported ? "forest" : "earth"}
              />
              <StatusBadge
                label={`Status: ${activeSnapshot.review_status}`}
                tone={activeSnapshot.review_status === "reviewed" ? "forest" : "charcoal"}
              />
              {activeSnapshot.is_stale && <StatusBadge label="STALE SCHEMA" tone="earth" />}
            </div>

            {activeSnapshot.review_status !== "reviewed" && (
              <button
                type="button"
                onClick={() => void handleMarkReviewed()}
                className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                Mark Snapshot Reviewed
              </button>
            )}
          </div>

          {activeSnapshot.stale_reason && (
            <div className="rounded border border-amber-600/40 bg-amber-500/10 px-3 py-2 text-xs">
              <strong>Stale Notice:</strong> {activeSnapshot.stale_reason}
            </div>
          )}

          {/* Detection Evidence + Uninspected Steps / Warnings */}
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1">
            <div>
              <strong>Target Origin:</strong> {activeSnapshot.target_url_redacted} ·{" "}
              <strong>Schema Hash:</strong> <code>{activeSnapshot.schema_sha256.slice(0, 14)}</code>
            </div>
            {activeSnapshot.detection_evidence.length > 0 && (
              <div className="text-[11px] text-[var(--text-secondary)]">
                <strong>Detection Evidence:</strong> {activeSnapshot.detection_evidence.join(" · ")}
              </div>
            )}
            {activeSnapshot.has_uninspected_steps && (
              <div className="flex items-start gap-1.5 pt-1 text-[11px] text-amber-800">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-700" />
                <span>
                  <strong>Multi-Step Form Warning:</strong> Only{" "}
                  {activeSnapshot.detected_step_label ?? "current step"} inspected.{" "}
                  {activeSnapshot.uninspected_step_notes.join(" ")}
                </span>
              </div>
            )}
            {activeSnapshot.warnings.map((w, idx) => (
              <div key={idx} className="text-[11px] text-[var(--text-secondary)]">
                • {w}
              </div>
            ))}
          </div>

          {/* Schema Diff Comparison Card */}
          {activeSnapshot.diff_from_parent && (
            <div className="rounded border border-amber-600/40 bg-amber-500/10 p-3 text-xs space-y-1.5">
              <div className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)]">
                <GitCompareArrows className="h-4 w-4 text-amber-700" />
                Schema Comparison vs Snapshot v{activeSnapshot.diff_from_parent.parent_version}
              </div>
              {!activeSnapshot.diff_from_parent.schema_changed ? (
                <div className="text-[11px] text-[var(--text-secondary)]">
                  No structural changes detected compared to parent snapshot v
                  {activeSnapshot.diff_from_parent.parent_version}.
                </div>
              ) : (
                <div className="grid gap-1 text-[11px]">
                  {activeSnapshot.diff_from_parent.added_fields.length > 0 && (
                    <div>
                      <strong>Added fields:</strong>{" "}
                      {activeSnapshot.diff_from_parent.added_fields.map((f) => f.label).join(", ")}
                    </div>
                  )}
                  {activeSnapshot.diff_from_parent.removed_fields.length > 0 && (
                    <div>
                      <strong>Removed fields:</strong>{" "}
                      {activeSnapshot.diff_from_parent.removed_fields.map((f) => f.label).join(", ")}
                    </div>
                  )}
                  {activeSnapshot.diff_from_parent.label_changes.length > 0 && (
                    <div>
                      <strong>Labels changed:</strong>{" "}
                      {activeSnapshot.diff_from_parent.label_changes
                        .map((c) => `"${c.old_label}" -> "${c.new_label}"`)
                        .join("; ")}
                    </div>
                  )}
                  {activeSnapshot.diff_from_parent.required_changes.length > 0 && (
                    <div>
                      <strong>Required status changed:</strong>{" "}
                      {activeSnapshot.diff_from_parent.required_changes
                        .map((c) => `${c.label} (${c.old_required} -> ${c.new_required})`)
                        .join("; ")}
                    </div>
                  )}
                  {activeSnapshot.diff_from_parent.option_changes.length > 0 && (
                    <div>
                      <strong>Options changed:</strong>{" "}
                      {activeSnapshot.diff_from_parent.option_changes
                        .map((c) => c.label)
                        .join(", ")}
                    </div>
                  )}
                  {activeSnapshot.diff_from_parent.validation_changes.length > 0 && (
                    <div>
                      <strong>Validation changed:</strong>{" "}
                      {activeSnapshot.diff_from_parent.validation_changes
                        .map((c) => c.label)
                        .join(", ")}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Summary Requirements Strip */}
          <div className="grid gap-2 grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 text-center">
            {[
              ["Total Fields", activeSnapshot.total_fields],
              ["Required", activeSnapshot.required_fields_count],
              ["Optional", activeSnapshot.optional_fields_count],
              ["Uncertain Req.", activeSnapshot.uncertain_required_count],
              ["Unmapped", activeSnapshot.unmapped_fields_count],
              ["Needs Confirm", activeSnapshot.requires_confirmation_count],
              ["Req. Uploads", activeSnapshot.required_file_uploads_count],
              ["Unsupported", activeSnapshot.unsupported_controls_count],
            ].map(([lbl, val]) => (
              <div
                key={String(lbl)}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-2"
              >
                <div className="font-mono-tabular text-sm font-semibold text-[var(--text-primary)]">
                  {val}
                </div>
                <div className="text-[10px] text-[var(--text-secondary)]">{lbl}</div>
              </div>
            ))}
          </div>

          {/* Group Filter Tabs */}
          <div className="flex flex-wrap gap-1.5">
            {["all", ...Object.keys(activeSnapshot.summary_groups)].map((grp) => (
              <button
                key={grp}
                type="button"
                onClick={() => setGroupFilter(grp)}
                className={`rounded border px-2 py-0.5 text-[11px] ${
                  groupFilter === grp
                    ? "border-[var(--accent-forest)] bg-[#354C3C]/10 font-semibold text-[var(--text-primary)]"
                    : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-secondary)]"
                }`}
              >
                {GROUP_LABELS[grp] ?? grp}
                {grp !== "all" ? ` (${activeSnapshot.summary_groups[grp]})` : ""}
              </button>
            ))}
          </div>

          {/* Grouped Field Cards: Control Schema vs Suggested Mapping vs User Review */}
          <div className="space-y-2.5">
            {visibleFields.map((field) => {
              const m = field.mapping;
              const isEditing = editingFieldId === field.id;
              return (
                <div
                  key={field.id}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-2"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <strong className="text-[var(--text-primary)]">{field.label}</strong>
                        <StatusBadge
                          label={field.required_status}
                          tone={
                            field.required_status === "required"
                              ? "earth"
                              : field.required_status === "uncertain"
                                ? "charcoal"
                                : "sage"
                          }
                        />
                        <StatusBadge label={field.control_type} tone="charcoal" />
                        <StatusBadge
                          label={GROUP_LABELS[field.field_group] ?? field.field_group}
                          tone="charcoal"
                        />
                        {field.is_embedded_frame && <StatusBadge label="Embedded Frame" tone="sage" />}
                      </div>
                      <div className="mt-1 text-[11px] text-[var(--text-secondary)]">
                        Key: <code>{field.stable_field_key}</code> · Type:{" "}
                        <code>{field.canonical_field_type}</code>
                        {field.section_heading ? ` · Section: ${field.section_heading}` : ""}
                        {field.accepted_file_types.length > 0 &&
                          ` · Accepts: ${field.accepted_file_types.join(", ")}`}
                        {field.file_max_size_hint && ` (${field.file_max_size_hint})`}
                        {field.option_labels.length > 0 &&
                          ` · Options (${field.option_labels.length}): ${field.option_labels.slice(0, 5).join(", ")}${
                            field.option_labels.length > 5 ? "..." : ""
                          }`}
                      </div>
                    </div>

                    {m && (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusBadge
                          label={m.mapping_status.replace(/_/g, " ")}
                          tone={mappingBadgeTone(m.mapping_status)}
                        />
                        <StatusBadge
                          label={`Review: ${m.user_decision.replace(/_/g, " ")}`}
                          tone={
                            m.user_decision === "confirmed" || m.user_decision === "corrected"
                              ? "forest"
                              : "charcoal"
                          }
                        />
                      </div>
                    )}
                  </div>

                  {/* Candidate-Data Mapping Suggestion + Review Actions */}
                  {m && (
                    <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[11px]">
                          <strong>Suggested Source:</strong>{" "}
                          {m.suggested_source_label ?? "Unmapped"}
                          {m.preview_value_hint ? ` · Preview: ${m.preview_value_hint}` : ""}
                        </span>
                        {m.is_sensitive_field && (
                          <span className="text-[10px] font-semibold text-[#A25C43]">
                            Sensitive / Employer-Specific Guard Active
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-[var(--text-secondary)]">
                        {m.mapping_reason}
                      </div>
                      {(m.user_source_entity || m.user_override_note) && (
                        <div className="text-[11px] text-[var(--accent-forest)]">
                          <strong>User Override:</strong>{" "}
                          {m.user_source_entity ?? ""}
                          {m.user_source_field ? `.${m.user_source_field}` : ""}{" "}
                          {m.user_override_note ? `— ${m.user_override_note}` : ""}
                        </div>
                      )}

                      <div className="flex flex-wrap gap-1.5 pt-1">
                        <button
                          type="button"
                          disabled={busyFieldId === field.id}
                          onClick={() =>
                            void handleMappingDecision(
                              field,
                              "confirmed",
                              m.suggested_source_entity,
                              m.suggested_source_field,
                            )
                          }
                          className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2 py-0.5 text-[11px] text-white"
                        >
                          <CheckCircle2 className="h-3 w-3" />
                          Confirm
                        </button>
                        <button
                          type="button"
                          disabled={busyFieldId === field.id}
                          onClick={() => {
                            setEditingFieldId(isEditing ? null : field.id);
                            setOverrideEntity(m.user_source_entity ?? m.suggested_source_entity ?? "");
                            setOverrideField(m.user_source_field ?? m.suggested_source_field ?? "");
                            setOverrideNote(m.user_override_note ?? "");
                          }}
                          className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px]"
                        >
                          Correct Mapping
                        </button>
                        <button
                          type="button"
                          disabled={busyFieldId === field.id}
                          onClick={() =>
                            void handleMappingDecision(
                              field,
                              "manual_fill_required",
                              "sensitive_manual_only",
                              null,
                              "Flagged for manual answer",
                            )
                          }
                          className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px]"
                        >
                          Manual Only
                        </button>
                        <button
                          type="button"
                          disabled={busyFieldId === field.id}
                          onClick={() =>
                            void handleMappingDecision(
                              field,
                              "rejected",
                              null,
                              null,
                              "Rejected auto-suggestion",
                            )
                          }
                          className="rounded border border-[#A25C43]/50 px-2 py-0.5 text-[11px] text-[#A25C43]"
                        >
                          Reject
                        </button>
                      </div>

                      {isEditing && (
                        <div className="grid gap-2 sm:grid-cols-4 pt-2 border-t border-[var(--border-subtle)]">
                          <select
                            aria-label={`Correct Source Entity for ${field.label}`}
                            value={overrideEntity}
                            onChange={(e) => setOverrideEntity(e.target.value)}
                            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px]"
                          >
                            <option value="">Select Career Vault Source</option>
                            {(workspace?.candidate_mapping_sources ?? []).map((src) => (
                              <option key={src.entity} value={src.entity}>
                                {src.label}
                              </option>
                            ))}
                          </select>
                          <input
                            aria-label={`Correct Source Field for ${field.label}`}
                            type="text"
                            value={overrideField}
                            onChange={(e) => setOverrideField(e.target.value)}
                            placeholder="Field key (e.g., portfolio_url)"
                            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px]"
                          />
                          <input
                            aria-label={`Override Note for ${field.label}`}
                            type="text"
                            value={overrideNote}
                            onChange={(e) => setOverrideNote(e.target.value)}
                            placeholder="Clarification note..."
                            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px]"
                          />
                          <button
                            type="button"
                            disabled={busyFieldId === field.id}
                            onClick={() =>
                              void handleMappingDecision(
                                field,
                                "corrected",
                                overrideEntity || null,
                                overrideField || null,
                                overrideNote || null,
                              )
                            }
                            className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-[11px] font-medium text-white"
                          >
                            Save Correction
                          </button>
                        </div>
                      )}
                    </div>
                  )}

                  {field.warnings.length > 0 && (
                    <div className="text-[11px] text-amber-800">
                      Warnings: {field.warnings.join(" · ")}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="text-xs text-[var(--text-secondary)]">
          No application form snapshots recorded yet. Review a target HTTPS URL above to inspect fields cleanly.
        </div>
      )}
    </section>
  );
}
