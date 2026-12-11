import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  EyeOff,
  FileCheck2,
  KeyRound,
  Lock,
  PauseCircle,
  Play,
  RotateCw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import {
  approveAutofillSession,
  cancelAutofillSession,
  executeAutofillSession,
  fetchAutofillWorkspace,
  pauseAutofillSession,
  prepareAutofillSession,
  resumeAutofillSession,
  selectAutofillDocument,
  updateAutofillFields,
  type AutofillSessionDetail,
  type AutofillSessionField,
  type AutofillWorkspace,
  type EligibleDocumentCandidate,
  type FieldApprovalDecision,
} from "../api/autofill";
import { StatusBadge } from "./StatusBadge";

interface AutofillRunnerPanelProps {
  applicationId?: number | null;
  onSessionChanged?: (session: AutofillSessionDetail | null) => void;
}

function sessionTone(
  status: AutofillSessionDetail["status"],
): "forest" | "sage" | "earth" | "charcoal" {
  if (status === "filled_pending_review" || status === "approved") return "forest";
  if (status === "paused_for_human" || status === "ready_for_review") return "sage";
  if (status === "blocked" || status === "expired" || status === "cancelled") return "earth";
  return "charcoal";
}

export function AutofillRunnerPanel({
  applicationId,
  onSessionChanged,
}: AutofillRunnerPanelProps) {
  const [workspace, setWorkspace] = useState<AutofillWorkspace | null>(null);
  const [activeSession, setActiveSession] = useState<AutofillSessionDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Per-field editing & masking toggles
  const [revealSensitive, setRevealSensitive] = useState(false);
  const [editingFieldId, setEditingFieldId] = useState<number | null>(null);
  const [editValueText, setEditValueText] = useState("");
  const [selectedDocs, setSelectedDocs] = useState<Record<number, string>>({});

  // Approval & execution gate state (token kept strictly in component memory for one-time execution)
  const [confirmExactApp, setConfirmExactApp] = useState(false);
  const [confirmValuesReviewed, setConfirmValuesReviewed] = useState(false);
  const [issuedToken, setIssuedToken] = useState<string | null>(null);
  const [overrideTargetUrl, setOverrideTargetUrl] = useState("");
  const [confirmHumanDone, setConfirmHumanDone] = useState(false);
  const [resumeNote, setResumeNote] = useState("");

  const loadWorkspace = useCallback(async () => {
    if (!applicationId) {
      setWorkspace(null);
      setActiveSession(null);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const ws = await fetchAutofillWorkspace(applicationId);
      setWorkspace(ws);
      setActiveSession(ws.active_session);
      onSessionChanged?.(ws.active_session);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not load autofill runner workspace.",
      );
    } finally {
      setLoading(false);
    }
  }, [applicationId, onSessionChanged]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const syncSession = (sess: AutofillSessionDetail, msg?: string) => {
    setActiveSession(sess);
    onSessionChanged?.(sess);
    if (msg) setNotice(msg);
  };

  const handlePrepare = async () => {
    if (!applicationId) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    setIssuedToken(null);
    try {
      const sess = await prepareAutofillSession({
        application_id: applicationId,
        visible_browser: true,
      });
      syncSession(
        sess,
        `Prepared reviewable autofill session #${sess.id} (${sess.fields.length} fields; no values pre-authorized).`,
      );
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not prepare autofill session.");
    } finally {
      setBusy(false);
    }
  };

  const handleFieldDecision = async (
    field: AutofillSessionField,
    decision: FieldApprovalDecision,
    valueOverride?: string | null,
    edited?: boolean,
  ) => {
    if (!activeSession) return;
    setBusy(true);
    setErrorMsg(null);
    setIssuedToken(null);
    try {
      const updated = await updateAutofillFields(activeSession.id, [
        {
          session_field_id: field.id,
          approval_status: decision,
          approved_value: valueOverride !== undefined ? valueOverride : field.proposed_value,
          user_edited: Boolean(edited),
        },
      ]);
      setEditingFieldId(null);
      syncSession(updated, `Updated approval decision ('${decision}') for "${field.label}".`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save field decision.");
    } finally {
      setBusy(false);
    }
  };

  const handleDocumentApprove = async (
    field: AutofillSessionField,
    doc: EligibleDocumentCandidate,
    approve: boolean,
  ) => {
    if (!activeSession) return;
    setBusy(true);
    setErrorMsg(null);
    setIssuedToken(null);
    try {
      const updated = await selectAutofillDocument(activeSession.id, {
        session_field_id: field.id,
        document_kind: doc.document_kind,
        source_record_id: doc.source_record_id,
        approve,
      });
      syncSession(
        updated,
        approve
          ? `Approved verified document "${doc.original_filename}" (${doc.version_label ?? doc.document_kind}) for "${field.label}".`
          : `Cleared document selection for "${field.label}".`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Document verification rejected.");
    } finally {
      setBusy(false);
    }
  };

  const handleIssueApproval = async () => {
    if (!activeSession) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const res = await approveAutofillSession(activeSession.id, {
        confirm_exact_application: confirmExactApp,
        confirm_values_reviewed: confirmValuesReviewed,
        ttl_minutes: 15,
      });
      setIssuedToken(res.approval_token);
      setConfirmExactApp(false);
      setConfirmValuesReviewed(false);
      syncSession(
        res.session,
        `Issued one-time application-bound authorization token (expires ${res.expires_at}). Launch Autofill stops strictly before Submit.`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not authorize session.");
    } finally {
      setBusy(false);
    }
  };

  const handleExecuteAutofill = async () => {
    if (!activeSession || !issuedToken) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const res = await executeAutofillSession(activeSession.id, {
        approval_token: issuedToken,
        target_url: overrideTargetUrl.trim() || null,
      });
      setIssuedToken(null);
      syncSession(
        res,
        res.status === "filled_pending_review"
          ? `Populated ${res.populated_fields_count} approved field(s) in isolated browser and paused before submission for human review.`
          : `Autofill paused at '${res.status}': ${res.pause_reason_detail ?? "Inspect visible browser."}`,
      );
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Autofill execution halted.");
    } finally {
      setBusy(false);
    }
  };

  const handlePause = async () => {
    if (!activeSession) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await pauseAutofillSession(
        activeSession.id,
        "Candidate paused autofill to inspect/edit fields manually.",
      );
      syncSession(res, "Session paused for human takeover.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not pause session.");
    } finally {
      setBusy(false);
    }
  };

  const handleResume = async () => {
    if (!activeSession) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await resumeAutofillSession(activeSession.id, {
        confirm_human_step_completed: confirmHumanDone,
        note: resumeNote.trim() || null,
      });
      setConfirmHumanDone(false);
      setResumeNote("");
      syncSession(res, `Resumed session -> status '${res.status}'.`);
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not resume session.");
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = async () => {
    if (!activeSession) return;
    setBusy(true);
    setErrorMsg(null);
    setIssuedToken(null);
    try {
      const res = await cancelAutofillSession(activeSession.id, "Cancelled cleanly by candidate.");
      syncSession(res, "Session cancelled and isolated browser closed.");
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to cancel session.");
    } finally {
      setBusy(false);
    }
  };

  if (!applicationId) {
    return (
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-2">
        <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)] flex items-center gap-2">
          <KeyRound className="h-4 w-4 text-[var(--accent-forest)]" />
          P11.02 — Approval-Gated Autofill Runner
        </h2>
        <p className="text-xs text-[var(--text-secondary)]">
          Create or select an application attempt for this job first so approval tokens bind cleanly
          to one specific application.
        </p>
      </section>
    );
  }

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-[var(--accent-forest)]" />
            P11.02 — Approval-Gated Playwright Autofill Runner
          </h2>
          <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
            Requires explicit per-field &amp; P7.04/P7.05 verified document approvals plus a
            one-time bound token. Never populates consent/legal/OTP/CAPTCHA controls and stops
            strictly before <strong>Submit</strong>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy || loading}
            onClick={() => void handlePrepare()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:bg-[#3f5946] disabled:opacity-50"
          >
            <RotateCw className="h-3.5 w-3.5" />
            Prepare Field Review from Snapshot
          </button>
          <button
            type="button"
            onClick={() => setRevealSensitive((v) => !v)}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)]"
          >
            {revealSensitive ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
            {revealSensitive ? "Mask Values" : "Reveal Values"}
          </button>
        </div>
      </div>

      {/* Strict Boundary Notice */}
      <div className="flex items-start gap-2.5 rounded border border-[#354C3C]/30 bg-[#354C3C]/5 px-3 py-2 text-xs text-[var(--text-primary)]">
        <Lock className="h-4 w-4 shrink-0 text-[#354C3C] mt-0.5" />
        <div>
          <strong>Human-Controlled Submission Boundary:</strong> Visible isolated browser context
          populates ONLY explicitly approved fields, blocks background POST writes, and halts at{" "}
          <code>filled_pending_review</code>. You personally review and click Submit in Section P11.03.
        </div>
      </div>

      {notice && (
        <div className="rounded border border-[#354C3C]/30 bg-[#354C3C]/10 px-3 py-2 text-xs text-[#2D3B32]">
          {notice}
        </div>
      )}
      {errorMsg && (
        <div className="rounded border border-[#A25C43]/40 bg-[#A25C43]/10 px-3 py-2 text-xs text-[#754B39]">
          {errorMsg}
        </div>
      )}

      {/* Historical Sessions Switcher */}
      {workspace && workspace.sessions.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium text-[var(--text-secondary)]">Sessions:</span>
          {workspace.sessions.slice(0, 6).map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => {
                setIssuedToken(null);
                syncSession(s);
              }}
              className={`rounded border px-2 py-1 text-[11px] ${
                activeSession?.id === s.id
                  ? "border-[var(--accent-forest)] bg-[var(--accent-forest)]/10 font-semibold"
                  : "border-[var(--border-subtle)]"
              }`}
            >
              Session #{s.id} · {s.status} ({s.populated_fields_count}/{s.fields.length})
            </button>
          ))}
        </div>
      )}

      {loading && !activeSession ? (
        <p className="text-xs text-[var(--text-secondary)]">Loading autofill workspace...</p>
      ) : activeSession ? (
        <div className="space-y-4">
          {/* Status & Summary Bar */}
          <div className="grid gap-3 md:grid-cols-4 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs">
            <div className="space-y-1">
              <div className="text-[11px] text-[var(--text-secondary)]">Session State</div>
              <StatusBadge
                label={activeSession.status.toUpperCase()}
                tone={sessionTone(activeSession.status)}
              />
              <div className="text-[11px] text-[var(--text-secondary)]">
                Platform: <strong>{activeSession.platform.toUpperCase()}</strong>
              </div>
            </div>
            <div className="space-y-1">
              <div className="text-[11px] text-[var(--text-secondary)]">Execution Counts</div>
              <div>
                Populated: <strong>{activeSession.populated_fields_count}</strong> · Manual:{" "}
                <strong>{activeSession.manual_required_count}</strong>
              </div>
              <div>
                Skipped: <strong>{activeSession.skipped_fields_count}</strong> · Failed/Blocked:{" "}
                <strong>{activeSession.failed_fields_count}</strong>
              </div>
            </div>
            <div className="space-y-1">
              <div className="text-[11px] text-[var(--text-secondary)]">Token &amp; Snapshot Binding</div>
              <div className="font-mono-tabular text-[11px]">
                Schema: {activeSession.schema_sha256.slice(0, 12)} · Snap #{activeSession.snapshot_id}
              </div>
              <div className="text-[11px] text-[var(--text-secondary)]">
                Token:{" "}
                {activeSession.token_consumed
                  ? "Consumed (1-time)"
                  : activeSession.has_active_token
                    ? "Issued (Ready)"
                    : "Not Issued"}
              </div>
            </div>
            <div className="space-y-1">
              <div className="text-[11px] text-[var(--text-secondary)]">Visible Browser State</div>
              <div>
                {activeSession.browser_live ? (
                  <span className="inline-flex items-center gap-1 text-[#354C3C] font-medium">
                    <ShieldCheck className="h-3.5 w-3.5" /> Isolated Context Live
                  </span>
                ) : (
                  <span className="text-[var(--text-secondary)]">Not currently running</span>
                )}
              </div>
              {activeSession.last_step_label && (
                <div className="text-[11px]">Step: {activeSession.last_step_label}</div>
              )}
            </div>
          </div>

          {/* Mandatory Pause / Recovery Banner */}
          {activeSession.pause_reason_detail && (
            <div className="rounded border border-amber-700/40 bg-amber-50/70 p-3 text-xs text-amber-950 space-y-1">
              <div className="flex items-center gap-1.5 font-semibold">
                <ShieldAlert className="h-4 w-4 text-amber-800" />
                Intervention / Pause Notice ({activeSession.pause_reason_code ?? "paused"}):
              </div>
              <p>{activeSession.pause_reason_detail}</p>
              {activeSession.recovery_note && <p className="italic">{activeSession.recovery_note}</p>}
            </div>
          )}

          {/* Live Session Pause / Resume / Cancel Controls */}
          {(activeSession.status === "paused_for_human" ||
            activeSession.status === "filled_pending_review" ||
            activeSession.status === "approved") && (
            <div className="flex flex-wrap items-center gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs">
              {activeSession.status === "filled_pending_review" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handlePause()}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs"
                >
                  <PauseCircle className="h-3.5 w-3.5" />
                  Mark Paused for Manual Takeover
                </button>
              )}

              {activeSession.status === "paused_for_human" && (
                <div className="flex flex-wrap items-center gap-2 flex-1">
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={confirmHumanDone}
                      onChange={(e) => setConfirmHumanDone(e.target.checked)}
                    />
                    <span>I completed the manual step cleanly in the visible browser</span>
                  </label>
                  <input
                    type="text"
                    value={resumeNote}
                    onChange={(e) => setResumeNote(e.target.value)}
                    placeholder="Optional intervention note..."
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                  />
                  <button
                    type="button"
                    disabled={busy || !confirmHumanDone}
                    onClick={() => void handleResume()}
                    className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs text-white disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" />
                    Resume Remaining Approved Fields
                  </button>
                </div>
              )}

              <button
                type="button"
                disabled={busy}
                onClick={() => void handleCancel()}
                className="inline-flex items-center gap-1 rounded border border-[#A25C43]/50 px-2.5 py-1 text-xs text-[#A25C43]"
              >
                <XCircle className="h-3.5 w-3.5" />
                Cancel &amp; Close Context
              </button>
            </div>
          )}

          {/* Field-by-Field Review & Document Approval Table */}
          <div className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Step 2 &amp; 3 — Per-Field Value &amp; Verified Document Approvals (
              {activeSession.fields.length})
            </h3>
            <div className="space-y-2 max-h-[30rem] overflow-y-auto pr-1">
              {activeSession.fields.map((f) => {
                const isEditing = editingFieldId === f.id;
                const displayVal = revealSensitive
                  ? f.approved_value ?? f.proposed_value
                  : f.approved_value_masked ?? f.proposed_value_masked;
                const eligibleDocs = (workspace?.eligible_documents ?? []).filter((d) => {
                  if (f.canonical_field_type === "resume_upload") {
                    return (
                      d.document_kind === "resume_tailored_version" ||
                      d.document_kind === "resume_document"
                    );
                  }
                  if (f.canonical_field_type === "cover_letter") {
                    return d.document_kind === "cover_letter";
                  }
                  return true;
                });
                const pickedKey =
                  selectedDocs[f.id] ??
                  (f.document_approval
                    ? `${f.document_approval.document_kind}:${f.document_approval.source_record_id}`
                    : eligibleDocs.find((d) => d.is_eligible_for_autofill)?.document_kind
                      ? `${eligibleDocs.find((d) => d.is_eligible_for_autofill)!.document_kind}:${eligibleDocs.find((d) => d.is_eligible_for_autofill)!.source_record_id}`
                      : "");
                const pickedDocObj = eligibleDocs.find(
                  (d) => `${d.document_kind}:${d.source_record_id}` === pickedKey,
                );

                return (
                  <div
                    key={f.id}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-2"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="space-y-0.5">
                        <div className="font-semibold text-[var(--text-primary)] flex flex-wrap items-center gap-1.5">
                          <span>{f.label}</span>
                          <span className="rounded bg-black/5 px-1.5 py-0.5 text-[10px]">
                            {f.control_type}
                          </span>
                          <span className="rounded bg-black/5 px-1.5 py-0.5 text-[10px]">
                            {f.required_status}
                          </span>
                          {f.is_sensitive_or_legal && (
                            <span className="inline-flex items-center gap-0.5 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-900">
                              <AlertTriangle className="h-2.5 w-2.5" /> Sensitive / Legal
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-[var(--text-secondary)]">
                          Source: <strong>{f.source_label ?? f.source_entity ?? "Unmapped"}</strong> ·
                          Confidence: {f.mapping_confidence}
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5">
                        <StatusBadge
                          label={`Approval: ${f.approval_status}`}
                          tone={
                            f.approval_status === "approved"
                              ? "forest"
                              : f.approval_status === "manual_required"
                                ? "earth"
                                : "charcoal"
                          }
                        />
                        {f.execution_status !== "pending" && (
                          <StatusBadge
                            label={`Run: ${f.execution_status}`}
                            tone={
                              f.execution_status === "filled" || f.execution_status === "uploaded"
                                ? "forest"
                                : "sage"
                            }
                          />
                        )}
                      </div>
                    </div>

                    {f.is_upload_field ? (
                      <div className="space-y-2 border-t border-[var(--border-subtle)] pt-2">
                        {f.document_approval && (
                          <div className="flex flex-wrap items-center gap-2 rounded bg-[#354C3C]/10 px-2.5 py-1.5 text-[11px]">
                            <FileCheck2 className="h-3.5 w-3.5 text-[#354C3C]" />
                            <span>
                              Approved File: <strong>{f.document_approval.original_filename}</strong> (
                              {f.document_approval.version_label ?? f.document_approval.document_kind}
                              ) · SHA-256: <code>{f.document_approval.expected_sha256.slice(0, 12)}</code> ·
                              P7.04 QA: <strong>{f.document_approval.p704_qa_status ?? "verified"}</strong>
                            </span>
                          </div>
                        )}
                        <div className="flex flex-wrap items-center gap-2">
                          <select
                            aria-label={`Select verified file for ${f.label}`}
                            value={pickedKey}
                            onChange={(e) =>
                              setSelectedDocs((prev) => ({ ...prev, [f.id]: e.target.value }))
                            }
                            className="flex-1 min-w-56 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px]"
                          >
                            <option value="">-- Choose Verified Document --</option>
                            {eligibleDocs.map((d) => (
                              <option
                                key={`${d.document_kind}:${d.source_record_id}`}
                                value={`${d.document_kind}:${d.source_record_id}`}
                              >
                                {d.display_label} [{d.is_eligible_for_autofill ? "ELIGIBLE" : `BLOCKED: ${d.block_reason}`}]
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            disabled={busy || !pickedDocObj || !pickedDocObj.is_eligible_for_autofill}
                            onClick={() =>
                              pickedDocObj && void handleDocumentApprove(f, pickedDocObj, true)
                            }
                            className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-[11px] font-medium text-white disabled:opacity-50"
                          >
                            Approve Verified Upload
                          </button>
                          {f.document_approval && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                void handleDocumentApprove(
                                  f,
                                  eligibleDocs.find(
                                    (d) =>
                                      d.document_kind === f.document_approval!.document_kind &&
                                      d.source_record_id === f.document_approval!.source_record_id,
                                  ) ?? {
                                    ...eligibleDocs[0],
                                    document_kind: f.document_approval!.document_kind,
                                    source_record_id: f.document_approval!.source_record_id,
                                  },
                                  false,
                                )
                              }
                              className="rounded border border-[#A25C43]/50 px-2 py-1 text-[11px] text-[#A25C43]"
                            >
                              Clear Upload
                            </button>
                          )}
                        </div>
                        {pickedDocObj && !pickedDocObj.is_eligible_for_autofill && (
                          <div className="text-[11px] text-[#A25C43]">
                            Blocked: {pickedDocObj.block_reason}
                          </div>
                        )}
                      </div>
                    ) : f.always_manual_only ? (
                      <div className="rounded border border-amber-700/30 bg-amber-50/50 px-2.5 py-1.5 text-[11px] text-amber-900">
                        Strictly <code>manual_required</code>: work authorization, sponsorship, consent,
                        legal attestation, signature, checkbox, OTP, or custom control will never be
                        auto-populated.
                      </div>
                    ) : (
                      <div className="space-y-2 border-t border-[var(--border-subtle)] pt-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="text-[11px]">
                            Value to populate:{" "}
                            <strong>{displayVal ?? "(None — requires edit or leave blank)"}</strong>
                            {f.user_edited && <span className="ml-1 text-[#354C3C]">(User Edited)</span>}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <button
                              type="button"
                              disabled={busy || !(f.approved_value ?? f.proposed_value)}
                              onClick={() =>
                                void handleFieldDecision(
                                  f,
                                  "approved",
                                  f.approved_value ?? f.proposed_value,
                                  f.user_edited,
                                )
                              }
                              className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2 py-0.5 text-[11px] text-white disabled:opacity-50"
                            >
                              <CheckCircle2 className="h-3 w-3" />
                              Approve Value
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => {
                                setEditingFieldId(isEditing ? null : f.id);
                                setEditValueText(f.approved_value ?? f.proposed_value ?? "");
                              }}
                              className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px]"
                            >
                              Edit Value
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void handleFieldDecision(f, "manual_required", null, false)}
                              className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px]"
                            >
                              Manual Only
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void handleFieldDecision(f, "leave_blank", null, false)}
                              className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px]"
                            >
                              Leave Blank
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void handleFieldDecision(f, "rejected", null, false)}
                              className="rounded border border-[#A25C43]/50 px-2 py-0.5 text-[11px] text-[#A25C43]"
                            >
                              Reject
                            </button>
                          </div>
                        </div>

                        {isEditing && (
                          <div className="flex flex-wrap gap-2">
                            <input
                              aria-label={`Edit exact value for ${f.label}`}
                              type="text"
                              value={editValueText}
                              onChange={(e) => setEditValueText(e.target.value)}
                              className="flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs"
                            />
                            <button
                              type="button"
                              disabled={busy || !editValueText.trim()}
                              onClick={() =>
                                void handleFieldDecision(f, "approved", editValueText.trim(), true)
                              }
                              className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-[11px] font-medium text-white disabled:opacity-50"
                            >
                              Save &amp; Approve Edited Value
                            </button>
                          </div>
                        )}
                      </div>
                    )}

                    {f.execution_message && (
                      <div className="text-[11px] text-[var(--text-secondary)]">
                        Result: {f.execution_message}
                      </div>
                    )}
                    {f.warnings.length > 0 && (
                      <div className="text-[11px] text-amber-800">{f.warnings.join(" · ")}</div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Step 4: One-Time Authorization & Isolated Browser Execution */}
          {(activeSession.status === "ready_for_review" ||
            activeSession.status === "approved") && (
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                Step 4 — One-Time Application Approval &amp; Safe Populate (Stops Before Submit)
              </h3>
              {!issuedToken ? (
                <div className="space-y-2 text-xs">
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      checked={confirmExactApp}
                      onChange={(e) => setConfirmExactApp(e.target.checked)}
                    />
                    <span>
                      Bind this single-use authorization exclusively to application #
                      {activeSession.application_id} on{" "}
                      <code>{activeSession.target_origin}</code>.
                    </span>
                  </label>
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      checked={confirmValuesReviewed}
                      onChange={(e) => setConfirmValuesReviewed(e.target.checked)}
                    />
                    <span>
                      I have reviewed every approved field value and verified document hash above;
                      any drift will invalidate this token.
                    </span>
                  </label>
                  <button
                    type="button"
                    disabled={busy || !confirmExactApp || !confirmValuesReviewed}
                    onClick={() => void handleIssueApproval()}
                    className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] disabled:opacity-50"
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    Generate One-Time Approval Token
                  </button>
                </div>
              ) : (
                <div className="space-y-2 text-xs">
                  <div className="rounded bg-[#354C3C]/10 px-3 py-2 text-[#2D3B32]">
                    One-time token held securely in memory for this session only. Clicking below
                    launches the isolated visible Playwright browser, revalidates the live DOM schema
                    and file hashes, populates strictly approved fields, and stops cleanly before
                    submission.
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <input
                      type="url"
                      aria-label="Target URL confirmation override"
                      value={overrideTargetUrl}
                      onChange={(e) => setOverrideTargetUrl(e.target.value)}
                      placeholder={`Optional full apply URL matching ${activeSession.target_origin}`}
                      className="flex-1 min-w-64 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
                    />
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleExecuteAutofill()}
                      className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                    >
                      <Play className="h-3.5 w-3.5" />
                      Launch Visible Autofill (Stop Before Submit)
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      ) : (
        <p className="text-xs text-[var(--text-secondary)]">
          No autofill session prepared yet. Analyze the application form above first, then click{" "}
          <strong>Prepare Field Review from Snapshot</strong>.
        </p>
      )}
    </section>
  );
}
