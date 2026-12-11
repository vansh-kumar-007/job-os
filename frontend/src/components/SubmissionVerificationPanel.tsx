import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  ClipboardCheck,
  FileCheck2,
  Lock,
  ShieldAlert,
  ShieldCheck,
  Upload,
  XCircle,
} from "lucide-react";
import {
  authorizeSubmissionHandoff,
  fetchSubmissionWorkspace,
  previewPreSubmitReview,
  recordManualSubmissionOutcome,
  reviewScreenshotProof,
  updateConfirmationId,
  uploadManualProof,
  verifyBrowserSubmission,
  type PreSubmitReviewSummary,
  type SubmissionVerification,
  type SubmissionWorkspace,
  type VerificationState,
} from "../api/submissions";
import { StatusBadge } from "./StatusBadge";

interface SubmissionVerificationPanelProps {
  applicationId?: number | null;
  autofillSessionId?: number | null;
  onApplicationUpdated?: () => void;
}

function verificationTone(
  state: VerificationState,
): "forest" | "sage" | "earth" | "charcoal" {
  if (state === "verified_submitted") return "forest";
  if (state === "likely_submitted") return "sage";
  if (state === "submission_status_unknown" || state === "submission_failed") return "earth";
  return "charcoal";
}

export function SubmissionVerificationPanel({
  applicationId,
  autofillSessionId,
  onApplicationUpdated,
}: SubmissionVerificationPanelProps) {
  const [workspace, setWorkspace] = useState<SubmissionWorkspace | null>(null);
  const [reviewSummary, setReviewSummary] = useState<PreSubmitReviewSummary | null>(null);
  const [activeVer, setActiveVer] = useState<SubmissionVerification | null>(null);

  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Handoff checkboxes & duplicate override
  const [confirmReviewed, setConfirmReviewed] = useState(false);
  const [authorizePostObs, setAuthorizePostObs] = useState(true);
  const [allowDupOverride, setAllowDupOverride] = useState(false);
  const [dupOverrideReason, setDupOverrideReason] = useState("");

  // Post-submit verification controls
  const [userSaidSubmitted, setUserSaidSubmitted] = useState(false);
  const [updateLifecycle, setUpdateLifecycle] = useState(false);
  const [manualState, setManualState] = useState<VerificationState>("verified_submitted");
  const [manualConfId, setManualConfId] = useState("");
  const [manualUrl, setManualUrl] = useState("");
  const [manualNotes, setManualNotes] = useState("");

  // Confirmation ID edit
  const [cidInput, setCidInput] = useState("");

  const loadWorkspace = useCallback(async () => {
    if (!applicationId) {
      setWorkspace(null);
      setActiveVer(null);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const ws = await fetchSubmissionWorkspace(applicationId);
      setWorkspace(ws);
      setActiveVer(ws.latest_verification);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not load submission verification workspace.",
      );
    } finally {
      setLoading(false);
    }
  }, [applicationId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const handleLoadPreSubmitReview = async () => {
    if (!applicationId) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const summary = await previewPreSubmitReview({
        application_id: applicationId,
        autofill_session_id: autofillSessionId ?? null,
        allow_duplicate_override: allowDupOverride,
        duplicate_override_reason: dupOverrideReason.trim() || null,
      });
      setReviewSummary(summary);
      setNotice("Pre-submission review checklist built cleanly. Check every populated and manual field before submitting in browser.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Pre-submission check blocked.");
    } finally {
      setBusy(false);
    }
  };

  const handleAuthorizeHandoff = async () => {
    if (!applicationId) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const ver = await authorizeSubmissionHandoff({
        application_id: applicationId,
        autofill_session_id: autofillSessionId ?? null,
        confirm_application_reviewed: confirmReviewed,
        authorize_post_observation: authorizePostObs,
        allow_duplicate_override: allowDupOverride,
        duplicate_override_reason: dupOverrideReason.trim() || null,
      });
      setActiveVer(ver);
      setConfirmReviewed(false);
      setNotice(
        `Pre-submission review logged (#${ver.id}). Click the employer's Submit button manually inside the visible browser, then click "Verify Browser Confirmation & Capture Preview".`,
      );
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not authorize manual handoff.");
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyBrowser = async () => {
    if (!activeVer) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const upd = await verifyBrowserSubmission(activeVer.id, {
        user_confirmed_submitted: userSaidSubmitted,
        capture_screenshot_preview: true,
        update_application_lifecycle: updateLifecycle,
      });
      setActiveVer(upd);
      setNotice(
        `Verification classified outcome as '${upd.verification_state}'.` +
          (upd.proofs.some((p) => !p.user_approved && !p.user_rejected)
            ? " Inspect the targeted screenshot preview below before approving archival."
            : ""),
      );
      if (upd.application_updated) {
        onApplicationUpdated?.();
      }
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Browser verification failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleManualOutcome = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeVer) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const upd = await recordManualSubmissionOutcome(activeVer.id, {
        verification_state: manualState,
        user_confirmed_submitted: userSaidSubmitted || manualState === "verified_submitted",
        confirmation_id: manualConfId.trim() || null,
        confirmation_url: manualUrl.trim() || null,
        notes: manualNotes.trim() || null,
        update_application_lifecycle: updateLifecycle,
      });
      setActiveVer(upd);
      setNotice(`Recorded explicit manual outcome '${upd.verification_state}'.`);
      if (upd.application_updated) onApplicationUpdated?.();
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save manual outcome.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveConfId = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeVer || !cidInput.trim()) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const upd = await updateConfirmationId(activeVer.id, {
        confirmation_id: cidInput.trim(),
        note: "Candidate entered confirmation ID manually from portal/email.",
      });
      setActiveVer(upd);
      setCidInput("");
      setNotice("Saved confirmation ID with 'user_entered' provenance.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not save confirmation ID.");
    } finally {
      setBusy(false);
    }
  };

  const handleProofDecision = async (proofId: number, approve: boolean) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const upd = await reviewScreenshotProof(proofId, { approve });
      setActiveVer(upd);
      setNotice(
        approve
          ? "Screenshot proof approved and permanently archived in Vault with verified SHA-256."
          : "Screenshot preview rejected and temporary staging image removed cleanly.",
      );
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Proof action failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleManualProofUpload = async (file: File | undefined) => {
    if (!activeVer || !file) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const upd = await uploadManualProof(activeVer.id, file);
      setActiveVer(upd);
      setNotice(`Archived manually reviewed proof "${file.name}" into local Vault.`);
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Manual proof upload failed.");
    } finally {
      setBusy(false);
    }
  };

  if (!applicationId) {
    return null;
  }

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <ClipboardCheck className="h-4 w-4 text-[var(--accent-forest)]" />
            P11.03 — Human Submission Verification, Confirmation ID &amp; Proof
          </h2>
          <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
            You personally click the employer&apos;s Submit button in the visible browser. JOB OS
            verifies receipt signals without retrying, captures confirmation IDs cleanly, and previews
            targeted screenshot proof before saving.
          </p>
        </div>
        <button
          type="button"
          disabled={busy || loading}
          onClick={() => void handleLoadPreSubmitReview()}
          className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:bg-[#3f5946] disabled:opacity-50"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          Step 6: Load Pre-Submission Checklist
        </button>
      </div>

      {/* Duplicate / Unknown Warning Banner */}
      {workspace?.retry_block_warning && (
        <div className="rounded border border-[#A25C43]/40 bg-[#A25C43]/10 p-3 text-xs text-[#754B39] space-y-2">
          <div className="flex items-center gap-1.5 font-semibold">
            <ShieldAlert className="h-4 w-4" />
            Submission Guardrail Active
          </div>
          <p>{workspace.retry_block_warning}</p>
          {workspace.duplicate_submitted_exists && (
            <div className="space-y-1.5 pt-1 border-t border-[#A25C43]/20">
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={allowDupOverride}
                  onChange={(e) => setAllowDupOverride(e.target.checked)}
                />
                <span>Explicitly override duplicate submission protection (new application attempt)</span>
              </label>
              {allowDupOverride && (
                <input
                  type="text"
                  value={dupOverrideReason}
                  onChange={(e) => setDupOverrideReason(e.target.value)}
                  placeholder="Required reason (>= 5 characters)..."
                  className="w-full rounded border border-[#A25C43]/40 bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
                />
              )}
            </div>
          )}
        </div>
      )}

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

      {/* Pre-Submission Review Screen */}
      {reviewSummary && (
        <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <strong className="text-[var(--text-primary)]">
                Pre-Submission Review: {reviewSummary.job_title} at {reviewSummary.company_name}
              </strong>
              <div className="text-[11px] text-[var(--text-secondary)]">
                ATS: {reviewSummary.platform.toUpperCase()} · URL:{" "}
                <code>{reviewSummary.target_url_redacted ?? "N/A"}</code>
              </div>
            </div>
            <StatusBadge label={`App Status: ${reviewSummary.existing_application_status}`} tone="sage" />
          </div>

          <div className="grid gap-3 md:grid-cols-3">
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5">
              <div className="font-semibold">Populated Fields ({reviewSummary.populated_fields.length})</div>
              <ul className="mt-1 space-y-0.5 text-[11px] text-[var(--text-secondary)]">
                {reviewSummary.populated_fields.map((f, i) => (
                  <li key={i}>• {f.label} ({f.execution_status})</li>
                ))}
              </ul>
            </div>
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5">
              <div className="font-semibold">Legal / Sensitive Manual Action ({reviewSummary.legal_or_sensitive_fields.length})</div>
              <ul className="mt-1 space-y-0.5 text-[11px] text-amber-900">
                {reviewSummary.legal_or_sensitive_fields.map((f, i) => (
                  <li key={i}>• {f.label}</li>
                ))}
              </ul>
            </div>
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5">
              <div className="font-semibold">Approved Documents ({reviewSummary.approved_documents.length})</div>
              <ul className="mt-1 space-y-0.5 text-[11px] text-[var(--text-secondary)]">
                {reviewSummary.approved_documents.map((d, i) => (
                  <li key={i}>
                    • {d.filename} ({d.version}, sha:{d.sha256_prefix})
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                checked={confirmReviewed}
                onChange={(e) => setConfirmReviewed(e.target.checked)}
              />
              <span>
                I personally reviewed all populated fields, manual legal answers, and approved document
                versions, and will click the employer&apos;s final <strong>Submit</strong> button manually.
              </span>
            </label>
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                checked={authorizePostObs}
                onChange={(e) => setAuthorizePostObs(e.target.checked)}
              />
              <span>
                Authorize single same-origin POST status observation cleanly (records HTTP code only;
                zero POST bodies, cookies, or field secrets logged).
              </span>
            </label>
            <button
              type="button"
              disabled={busy || !confirmReviewed}
              onClick={() => void handleAuthorizeHandoff()}
              className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
            >
              <Lock className="h-3.5 w-3.5" />
              Confirm Review &amp; Hand Off for Manual Submit
            </button>
          </div>
        </div>
      )}

      {/* Active Verification Record & Post-Submit Proof Flow */}
      {activeVer && (
        <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-4 text-xs">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <strong>Verification #{activeVer.id}</strong>
                <StatusBadge
                  label={activeVer.verification_state.toUpperCase()}
                  tone={verificationTone(activeVer.verification_state)}
                />
                {activeVer.confirmation_id && (
                  <StatusBadge
                    label={`ID: ${activeVer.confirmation_id} (${activeVer.confirmation_id_status})`}
                    tone="forest"
                  />
                )}
              </div>
              <div className="text-[11px] text-[var(--text-secondary)]">
                User Submitted: <strong>{activeVer.user_confirmed_submitted ? "Yes" : "No"}</strong> ·
                POST Observed:{" "}
                <strong>
                  {activeVer.submission_observed_flag
                    ? `Yes (HTTP ${activeVer.submission_http_status ?? "?"})`
                    : "No"}
                </strong>{" "}
                · Employer Confirmation DOM:{" "}
                <strong>{activeVer.employer_confirmation_detected ? "Detected" : "No"}</strong> ·
                Manually Verified: <strong>{activeVer.user_manually_verified ? "Yes" : "No"}</strong>
              </div>
              {activeVer.confirmation_url_redacted && (
                <div className="text-[11px] text-[var(--text-secondary)]">
                  Receipt URL (redacted): <code>{activeVer.confirmation_url_redacted}</code>
                </div>
              )}
            </div>
          </div>

          {activeVer.warnings.length > 0 && (
            <div className="rounded border border-amber-700/40 bg-amber-50/70 p-2.5 text-[11px] text-amber-950">
              <AlertTriangle className="inline h-3.5 w-3.5 mr-1 text-amber-800" />
              {activeVer.warnings.join(" · ")}
            </div>
          )}

          {/* Step 7: Verify Browser Post-Submit & Stage Targeted Proof Preview */}
          <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
            <div className="font-semibold text-[var(--text-primary)]">
              Step 7 — Verify Post-Submit Confirmation &amp; Capture Proof Preview
            </div>
            <div className="flex flex-wrap items-center gap-4">
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={userSaidSubmitted}
                  onChange={(e) => setUserSaidSubmitted(e.target.checked)}
                />
                <span>I clicked Submit manually in the visible browser</span>
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={updateLifecycle}
                  onChange={(e) => setUpdateLifecycle(e.target.checked)}
                />
                <span>Move Application lifecycle to &apos;Applied&apos; if verified</span>
              </label>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleVerifyBrowser()}
                className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
              >
                <Camera className="h-3.5 w-3.5" />
                Verify Browser Confirmation &amp; Capture Preview
              </button>
            </div>
          </div>

          {/* Step 8: Screenshot Proof Preview & Explicit Archival Approval */}
          <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-semibold text-[var(--text-primary)]">
                Step 8 — Targeted Screenshot Proof &amp; Archival Approval ({activeVer.proofs.length})
              </div>
              <label className="inline-flex items-center gap-1 cursor-pointer rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px]">
                <Upload className="h-3 w-3" />
                Upload Reviewed Manual Proof (.png/.jpg/.pdf)
                <input
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp,.pdf"
                  className="hidden"
                  onChange={(e) => void handleManualProofUpload(e.target.files?.[0])}
                />
              </label>
            </div>

            {activeVer.proofs.map((p) => (
              <div
                key={p.id}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <FileCheck2 className="inline h-3.5 w-3.5 mr-1 text-[#354C3C]" />
                    <strong>Proof #{p.id}</strong> ({p.capture_mode}, {p.redaction_status}) · SHA-256:{" "}
                    <code>{p.screenshot_sha256.slice(0, 12)}</code> · {(p.file_size_bytes / 1024).toFixed(1)} KB
                  </div>
                  <StatusBadge
                    label={
                      p.user_approved
                        ? "APPROVED & SAVED"
                        : p.user_rejected
                          ? "REJECTED / REMOVED"
                          : "PREVIEW PENDING APPROVAL"
                    }
                    tone={p.user_approved ? "forest" : p.user_rejected ? "earth" : "sage"}
                  />
                </div>
                {p.saved_rel_path && (
                  <div className="text-[11px] font-mono-tabular text-[#354C3C]">
                    Vault Path: {p.saved_rel_path}
                  </div>
                )}
                {!p.user_rejected && (
                  <img
                    src={p.image_url}
                    alt={`Submission confirmation proof ${p.id}`}
                    className="max-h-56 rounded border border-[var(--border-subtle)] bg-white"
                  />
                )}
                {!p.user_approved && !p.user_rejected && (
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleProofDecision(p.id, true)}
                      className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 text-[11px] font-medium text-white"
                    >
                      <CheckCircle2 className="h-3 w-3" />
                      Approve &amp; Save Proof Permanently
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleProofDecision(p.id, false)}
                      className="inline-flex items-center gap-1 rounded border border-[#A25C43]/50 px-2.5 py-1 text-[11px] text-[#A25C43]"
                    >
                      <XCircle className="h-3 w-3" />
                      Reject &amp; Delete Preview
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>

          {/* Manual Confirmation ID & Fallback Manual Outcome Recording */}
          <div className="grid gap-3 md:grid-cols-2 border-t border-[var(--border-subtle)] pt-3">
            <form onSubmit={handleSaveConfId} className="space-y-2">
              <div className="font-semibold">Record Confirmation ID Manually (user_entered)</div>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={cidInput}
                  onChange={(e) => setCidInput(e.target.value)}
                  placeholder="Enter portal/email Confirmation ID..."
                  className="flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs"
                />
                <button
                  type="submit"
                  disabled={busy || !cidInput.trim()}
                  className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium disabled:opacity-50"
                >
                  Save ID
                </button>
              </div>
            </form>

            <form onSubmit={handleManualOutcome} className="space-y-2">
              <div className="font-semibold">Manual Verification Fallback</div>
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Manual verification outcome"
                  value={manualState}
                  onChange={(e) => setManualState(e.target.value as VerificationState)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                >
                  <option value="verified_submitted">Verified Submitted</option>
                  <option value="likely_submitted">Likely Submitted</option>
                  <option value="submission_status_unknown">Status Unknown</option>
                  <option value="submission_failed">Submission Failed</option>
                  <option value="not_submitted">Not Submitted</option>
                </select>
                <input
                  type="text"
                  value={manualConfId}
                  onChange={(e) => setManualConfId(e.target.value)}
                  placeholder="Optional Confirmation ID"
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                />
                <input
                  type="url"
                  value={manualUrl}
                  onChange={(e) => setManualUrl(e.target.value)}
                  placeholder="Optional receipt URL"
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                />
                <input
                  type="text"
                  value={manualNotes}
                  onChange={(e) => setManualNotes(e.target.value)}
                  placeholder="Portal / email check notes..."
                  className="flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs text-white disabled:opacity-50"
                >
                  Save Manual Outcome
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </section>
  );
}
