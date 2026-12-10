import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Download,
  Eye,
  FileText,
  Lock,
  Send,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import type { ContactDetail, InteractionChannel } from "../api/contacts";
import type { JobItem } from "../api/jobs";
import {
  approveCloudOutreachDraft,
  confirmOutreachDraftSent,
  fetchOutreachDraft,
  fetchOutreachRecommendations,
  generateOutreachDraft,
  getOutreachExportUrl,
  listOutreachDrafts,
  updateOutreachDraft,
  type OutreachChannel,
  type OutreachDraftDetail,
  type OutreachDraftGeneratePayload,
  type OutreachDraftSummary,
  type OutreachLength,
  type OutreachPendingCloudApproval,
  type OutreachProviderMode,
  type OutreachPurpose,
  type OutreachRecommendation,
  type OutreachTone,
} from "../api/outreach";
import { StatusBadge } from "./StatusBadge";

interface OutreachDrafterPanelProps {
  contact: ContactDetail;
  jobs: JobItem[];
  onContactUpdated: (updated: ContactDetail) => void;
}

export function OutreachDrafterPanel({
  contact,
  jobs,
  onContactUpdated,
}: OutreachDrafterPanelProps) {
  const [rec, setRec] = useState<OutreachRecommendation | null>(null);
  const [drafts, setDrafts] = useState<OutreachDraftSummary[]>([]);
  const [activeDraft, setActiveDraft] = useState<OutreachDraftDetail | null>(null);

  // Generation controls
  const [purpose, setPurpose] = useState<OutreachPurpose>("cold_recruiter_intro");
  const [channel, setChannel] = useState<OutreachChannel>("email");
  const [tone, setTone] = useState<OutreachTone>("professional_direct");
  const [lengthPref, setLengthPref] = useState<OutreachLength>("medium");
  const [jobId, setJobId] = useState<string>("");
  const [talkingPoints, setTalkingPoints] = useState("");
  const [providerMode, setProviderMode] = useState<OutreachProviderMode>("deterministic");

  // Privacy consent state for Gemini
  const [pendingCloud, setPendingCloud] = useState<OutreachPendingCloudApproval | null>(null);
  const [pendingPayload, setPendingPayload] = useState<OutreachDraftGeneratePayload | null>(null);
  const [consentChecked, setConsentChecked] = useState(false);

  // Editor state (keeps generated_subject/generated_body untouched cleanly!)
  const [editSubject, setEditSubject] = useState("");
  const [editBody, setEditBody] = useState("");
  const [changeNote, setChangeNote] = useState("");
  const [showOriginalDiff, setShowOriginalDiff] = useState(false);
  const [showEvidenceDrawer, setShowEvidenceDrawer] = useState(false);

  // Confirm manual send state (NEVER auto-sends!)
  const [confirmChannel, setConfirmChannel] = useState<InteractionChannel>("email");
  const [confirmSummary, setConfirmSummary] = useState("");
  const [confirmOutcome, setConfirmOutcome] = useState("");
  const [confirmFollowUpDate, setConfirmFollowUpDate] = useState("");

  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const loadDrafterState = useCallback(async (selectDraftId?: number) => {
    try {
      const [recRes, draftsRes] = await Promise.all([
        fetchOutreachRecommendations(contact.id),
        listOutreachDrafts({ contact_id: contact.id, limit: 20 }),
      ]);
      setRec(recRes);
      setDrafts(draftsRes.items);

      if (selectDraftId) {
        const d = await fetchOutreachDraft(selectDraftId);
        setActiveDraft(d);
        setEditSubject(d.effective_subject ?? "");
        setEditBody(d.effective_body);
      } else if (draftsRes.items.length > 0) {
        const firstId = draftsRes.items[0].id;
        const d = await fetchOutreachDraft(firstId);
        setActiveDraft(d);
        setEditSubject(d.effective_subject ?? "");
        setEditBody(d.effective_body);
      } else {
        setActiveDraft(null);
        setPurpose(recRes.recommended_purpose);
        setChannel(recRes.recommended_channel);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load outreach drafter context.");
    }
  }, [contact.id]);

  useEffect(() => {
    setPendingCloud(null);
    setPendingPayload(null);
    setNotice(null);
    setErrorMsg(null);
    const linkedJob = contact.opportunity_links.find((l) => l.job_id)?.job_id;
    setJobId(linkedJob ? String(linkedJob) : "");
    void loadDrafterState();
  }, [contact.id, contact.opportunity_links, loadDrafterState]);

  const handleSelectDraft = async (id: number) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const d = await fetchOutreachDraft(id);
      setActiveDraft(d);
      setEditSubject(d.effective_subject ?? "");
      setEditBody(d.effective_body);
      setConfirmChannel(
        d.channel === "linkedin_connection" || d.channel === "linkedin_message"
          ? d.channel
          : "email",
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load draft.");
    } finally {
      setBusy(false);
    }
  };

  const handleGenerate = async () => {
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    setPendingCloud(null);
    const linkedApp = jobId
      ? contact.opportunity_links.find((l) => l.job_id === Number(jobId))?.application_id
      : undefined;
    const reqPayload: OutreachDraftGeneratePayload = {
      contact_id: contact.id,
      company_id: contact.primary_company_id,
      job_id: jobId ? Number(jobId) : null,
      application_id: linkedApp ?? null,
      purpose,
      channel,
      tone,
      length_preference: lengthPref,
      user_talking_points: talkingPoints.trim() || null,
      provider_mode: providerMode,
    };
    try {
      const res = await generateOutreachDraft(reqPayload);
      setNotice(res.provider_notice);
      if (res.status === "awaiting_approval" && res.pending_cloud_approval) {
        setPendingCloud(res.pending_cloud_approval);
        setPendingPayload(reqPayload);
        setConsentChecked(false);
        return;
      }
      if (res.draft) {
        setActiveDraft(res.draft);
        setEditSubject(res.draft.effective_subject ?? "");
        setEditBody(res.draft.effective_body);
        await loadDrafterState(res.draft.id);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to generate outreach draft.");
    } finally {
      setBusy(false);
    }
  };

  const handleCloudConsentDecision = async (approve: boolean) => {
    if (!pendingCloud || !pendingPayload || !pendingCloud.approval_token) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await approveCloudOutreachDraft(pendingCloud.run_id, {
        approve,
        approval_token: pendingCloud.approval_token,
        confirm_external_data_warning: approve && consentChecked,
        decision_note: approve
          ? "User reviewed redacted payload and consented for single outreach draft."
          : "User declined external Gemini call.",
        draft_request: pendingPayload,
      });
      setPendingCloud(null);
      setPendingPayload(null);
      setNotice(res.provider_notice);
      if (res.draft) {
        await loadDrafterState(res.draft.id);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Cloud approval step failed cleanly.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveEdit = async (targetStatus?: "draft" | "edited" | "ready_to_send" | "archived") => {
    if (!activeDraft) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const updated = await updateOutreachDraft(activeDraft.id, {
        edited_subject:
          activeDraft.channel === "linkedin_connection" ? null : editSubject.trim() || null,
        edited_body: editBody,
        status: targetStatus,
        change_note: changeNote.trim() || "Candidate edit",
      });
      setActiveDraft(updated);
      setEditSubject(updated.effective_subject ?? "");
      setEditBody(updated.effective_body);
      setChangeNote("");
      setNotice(
        `Saved draft v${updated.current_version_number} (${updated.status.replace(/_/g, " ")}). Original generated draft preserved cleanly; NOT logged as sent yet.`,
      );
      await loadDrafterState(updated.id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save draft edits.");
    } finally {
      setBusy(false);
    }
  };

  const handleCopy = async () => {
    if (!activeDraft) return;
    const text = editSubject.trim() && activeDraft.channel !== "linkedin_connection"
      ? `Subject: ${editSubject.trim()}\n\n${editBody}`
      : editBody;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setNotice("Clipboard write unavailable in this browser context; select & copy from the editor box.");
    }
  };

  const handleConfirmSent = async () => {
    if (!activeDraft) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await confirmOutreachDraftSent(activeDraft.id, {
        channel: confirmChannel,
        interaction_summary: confirmSummary.trim() || null,
        outcome: confirmOutcome.trim() || null,
        follow_up_required: Boolean(confirmFollowUpDate),
        schedule_follow_up_date: confirmFollowUpDate || null,
      });
      setActiveDraft(res.draft);
      setConfirmSummary("");
      setConfirmOutcome("");
      setConfirmFollowUpDate("");
      setNotice(
        `Confirmed sent! Linked outgoing interaction #${res.draft.confirmed_interaction_id} to ${contact.full_name}'s timeline.`,
      );
      onContactUpdated(res.contact);
      await loadDrafterState(res.draft.id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to confirm sent outreach.");
    } finally {
      setBusy(false);
    }
  };

  const isConnOverLimit =
    activeDraft?.channel === "linkedin_connection" && editBody.length > 300;

  return (
    <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-[var(--accent-forest)]" />
          <h3 className="text-sm font-semibold text-[var(--text-primary)]">
            Truthful Outreach & Follow-Up Drafter
          </h3>
        </div>
        <span className="inline-flex items-center gap-1 rounded bg-[#354C3C]/10 px-2.5 py-0.5 text-[11px] font-medium text-[var(--accent-forest)]">
          <Lock className="h-3 w-3" />
          Manual Copy / Export Only · Never Auto-Sends
        </span>
      </div>

      {/* Recommendations & Safety Banner */}
      {rec && (
        <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              <strong>Recommended Purpose:</strong>{" "}
              {rec.available_purposes.find((p) => p.purpose === rec.recommended_purpose)?.label ??
                rec.recommended_purpose}{" "}
              · <strong>Confirmed interactions:</strong> {rec.confirmed_interaction_count}
            </span>
            <button
              type="button"
              onClick={() => {
                setPurpose(rec.recommended_purpose);
                setChannel(rec.recommended_channel);
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 text-[11px] hover:border-[var(--accent-forest)]"
            >
              Apply Recommended
            </button>
          </div>
          <div className="text-[11px] text-[var(--text-secondary)]">{rec.purpose_reason}</div>
          {rec.recent_contact_warning && (
            <div className="flex items-center gap-1.5 pt-1 text-[11px] text-amber-800">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-700" />
              <span>{rec.recent_contact_warning}</span>
            </div>
          )}
          {rec.due_follow_up_warning && (
            <div className="text-[11px] text-[var(--accent-forest)]">
              {rec.due_follow_up_warning}
            </div>
          )}
        </div>
      )}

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

      {/* Generator Controls */}
      <div className="space-y-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5">
        <div className="grid gap-2.5 sm:grid-cols-4">
          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Message Purpose
            </label>
            <select
              aria-label="Outreach Purpose"
              value={purpose}
              onChange={(e) => setPurpose(e.target.value as OutreachPurpose)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
            >
              {(rec?.available_purposes ?? [
                { purpose: "cold_recruiter_intro", label: "Cold Recruiter Introduction" },
                { purpose: "cold_hiring_manager_intro", label: "Cold Hiring Manager Introduction" },
                { purpose: "alumni_networking", label: "Alumni Networking" },
                { purpose: "connection_request", label: "LinkedIn Connection Request Note" },
                { purpose: "referral_request", label: "Polite Referral Enquiry" },
                { purpose: "job_opportunity_enquiry", label: "Job Opportunity Enquiry" },
                { purpose: "application_follow_up", label: "Job Application Follow-Up" },
                { purpose: "post_application_follow_up", label: "Post-Application Follow-Up" },
                { purpose: "interview_follow_up", label: "Interview Follow-Up" },
                { purpose: "thank_you", label: "Thank-You Message" },
                { purpose: "post_conversation_follow_up", label: "Post-Conversation Follow-Up" },
                { purpose: "reconnect", label: "Reconnect With Contact" },
              ]).map((opt) => (
                <option key={opt.purpose} value={opt.purpose}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Target Format / Channel
            </label>
            <select
              aria-label="Outreach Channel"
              value={channel}
              onChange={(e) => setChannel(e.target.value as OutreachChannel)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
            >
              <option value="email">Email (Subject + Body)</option>
              <option value="linkedin_connection">LinkedIn Connection (&lt;=300 chars)</option>
              <option value="linkedin_message">LinkedIn DM</option>
              <option value="follow_up">Follow-Up Message</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Tone
            </label>
            <select
              aria-label="Outreach Tone"
              value={tone}
              onChange={(e) => setTone(e.target.value as OutreachTone)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
            >
              <option value="professional_direct">Professional &amp; Direct</option>
              <option value="warm_conversational">Warm &amp; Conversational</option>
              <option value="concise">Concise</option>
              <option value="formal">Formal</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Length &amp; AI Mode
            </label>
            <div className="mt-1 flex gap-1.5">
              <select
                aria-label="Outreach Length"
                value={lengthPref}
                onChange={(e) => setLengthPref(e.target.value as OutreachLength)}
                className="w-1/2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
              >
                <option value="short">Short</option>
                <option value="medium">Medium</option>
                <option value="standard">Standard</option>
              </select>
              <select
                aria-label="Outreach AI Provider"
                value={providerMode}
                onChange={(e) => setProviderMode(e.target.value as OutreachProviderMode)}
                className="w-1/2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
              >
                <option value="deterministic">Offline (Rs. 0)</option>
                <option value="ollama">Local Ollama</option>
                <option value="gemini_free">Gemini (Consent)</option>
              </select>
            </div>
          </div>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2">
          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Associated Job Role (Optional)
            </label>
            <select
              aria-label="Outreach Job Role"
              value={jobId}
              onChange={(e) => setJobId(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
            >
              <option value="">No specific job selected</option>
              {jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.title} — {j.company_name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Optional Verified Talking Points / Custom Context
            </label>
            <input
              aria-label="Verified Talking Points"
              type="text"
              value={talkingPoints}
              onChange={(e) => setTalkingPoints(e.target.value)}
              placeholder="e.g., Built open-source FastAPI analyzer in repo job-os..."
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] text-[var(--text-secondary)]">
            Grounded strictly from Candidate Profile, verified skills (L1+), approved resume, deep-dives &amp; P6.03 Verified/Likely company claims.
          </span>
          <button
            type="button"
            disabled={busy || contact.do_not_contact}
            onClick={() => void handleGenerate()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3.5 py-1.5 text-xs font-medium text-white disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            {contact.do_not_contact ? "Blocked (Do Not Contact)" : "Generate Outreach Draft"}
          </button>
        </div>
      </div>

      {/* P6.01 Explicit Privacy Consent Modal/Card for Gemini Free */}
      {pendingCloud && (
        <div className="rounded-lg border-2 border-amber-600/50 bg-amber-500/10 p-4 space-y-2.5 text-xs">
          <div className="flex items-center gap-2 font-semibold text-[var(--text-primary)]">
            <ShieldAlert className="h-4 w-4 text-amber-700" />
            Privacy Gate Review Before External Gemini Dispatch (Run #{pendingCloud.run_id})
          </div>
          {pendingCloud.provider_terms_notice && (
            <p className="text-[11px] text-[var(--text-secondary)]">
              {pendingCloud.provider_terms_notice}
            </p>
          )}
          <div className="text-[11px]">
            <strong>Redacted/Generalized Fields:</strong>{" "}
            {pendingCloud.redacted_fields.length > 0
              ? pendingCloud.redacted_fields.join(", ")
              : "None detected"}
          </div>
          <pre className="max-h-40 overflow-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 text-[11px]">
            {JSON.stringify(pendingCloud.sanitized_payload, null, 2)}
          </pre>
          <label className="flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              checked={consentChecked}
              onChange={(e) => setConsentChecked(e.target.checked)}
            />
            <span>
              I inspected the anonymized payload above and approve sending it to Gemini Free Tier once.
            </span>
          </label>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy || !consentChecked}
              onClick={() => void handleCloudConsentDecision(true)}
              className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
            >
              Approve &amp; Generate
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleCloudConsentDecision(false)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs"
            >
              Decline &amp; Keep Local
            </button>
          </div>
        </div>
      )}

      {/* Saved Drafts Tabs */}
      {drafts.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {drafts.map((d) => (
            <button
              key={d.id}
              type="button"
              onClick={() => void handleSelectDraft(d.id)}
              className={`rounded border px-2.5 py-1 text-[11px] ${
                activeDraft?.id === d.id
                  ? "border-[var(--accent-forest)] bg-[#354C3C]/10 font-semibold text-[var(--text-primary)]"
                  : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-secondary)]"
              }`}
            >
              #{d.id} {d.purpose_label} · v{d.current_version_number} ({d.status.replace(/_/g, " ")})
            </button>
          ))}
        </div>
      )}

      {/* Active Draft Workspace */}
      {activeDraft ? (
        <div className="space-y-3 border-t border-[var(--border-subtle)] pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <StatusBadge label={activeDraft.purpose_label} tone="charcoal" />
              <StatusBadge label={activeDraft.channel.replace(/_/g, " ")} tone="sage" />
              <StatusBadge label={activeDraft.provider} tone="sage" />
              <StatusBadge
                label={activeDraft.status.replace(/_/g, " ")}
                tone={activeDraft.status === "confirmed_sent" ? "forest" : "earth"}
              />
              {activeDraft.has_manual_edits && (
                <StatusBadge label="Manually Edited" tone="charcoal" />
              )}
            </div>
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => void handleCopy()}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px]"
              >
                {copied ? <ClipboardCheck className="h-3.5 w-3.5 text-[var(--accent-forest)]" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "Copied" : "Copy Text"}
              </button>
              <a
                href={getOutreachExportUrl(activeDraft.id, "txt")}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px]"
              >
                <Download className="h-3.5 w-3.5" />
                Export .txt
              </a>
              <a
                href={getOutreachExportUrl(activeDraft.id, "md")}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px]"
              >
                <FileText className="h-3.5 w-3.5" />
                Export .md
              </a>
            </div>
          </div>

          {/* Warnings: Missing Context / Ungrounded / Safety */}
          {(activeDraft.missing_context_warnings.length > 0 ||
            activeDraft.ungrounded_warnings.length > 0 ||
            activeDraft.safety_notices.length > 0) && (
            <div className="space-y-1.5 text-xs">
              {activeDraft.missing_context_warnings.map((w, idx) => (
                <div
                  key={`mc-${idx}`}
                  className="flex items-start gap-2 rounded border border-amber-600/40 bg-amber-500/10 p-2 text-[11px]"
                >
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-700 mt-0.5" />
                  <span>
                    <strong>Missing Context:</strong> {w}
                  </span>
                </div>
              ))}
              {activeDraft.ungrounded_warnings.map((w, idx) => (
                <div
                  key={`ug-${idx}`}
                  className="flex items-start gap-2 rounded border border-[#A25C43]/40 bg-[#A25C43]/10 p-2 text-[11px] text-[#A25C43]"
                >
                  <ShieldAlert className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                  <span>
                    <strong>Verification Warning:</strong> {w}
                  </span>
                </div>
              ))}
              {activeDraft.safety_notices.map((w, idx) => (
                <div
                  key={`sn-${idx}`}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-[11px] text-[var(--text-secondary)]"
                >
                  {w}
                </div>
              ))}
            </div>
          )}

          {/* Subject & Body Editor */}
          {activeDraft.channel !== "linkedin_connection" && (
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Subject Line
              </label>
              <input
                aria-label="Draft Subject"
                type="text"
                disabled={activeDraft.status === "confirmed_sent"}
                value={editSubject}
                onChange={(e) => setEditSubject(e.target.value)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs disabled:opacity-60"
              />
            </div>
          )}

          <div>
            <div className="flex items-center justify-between">
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Message Body (Editable Copy — Original Baseline Remains Saved Separately)
              </label>
              <span
                className={`text-[11px] ${
                  isConnOverLimit ? "font-semibold text-[#A25C43]" : "text-[var(--text-secondary)]"
                }`}
              >
                {editBody.length}
                {activeDraft.channel === "linkedin_connection" ? " / 300 chars" : " chars"}
              </span>
            </div>
            <textarea
              aria-label="Draft Body"
              rows={7}
              disabled={activeDraft.status === "confirmed_sent"}
              value={editBody}
              onChange={(e) => setEditBody(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs leading-relaxed disabled:opacity-60"
            />
          </div>

          {activeDraft.status !== "confirmed_sent" && (
            <div className="flex flex-wrap items-center gap-2">
              <input
                aria-label="Edit Note"
                type="text"
                value={changeNote}
                onChange={(e) => setChangeNote(e.target.value)}
                placeholder="Optional edit note..."
                className="flex-1 min-w-[160px] rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              />
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSaveEdit()}
                className="rounded border border-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[var(--accent-forest)]"
              >
                Save Edits
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSaveEdit("ready_to_send")}
                className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
              >
                Mark Ready to Send
              </button>
            </div>
          )}

          {/* Original vs Edited & Evidence Inspection Toggles */}
          <div className="flex flex-wrap gap-2 text-[11px]">
            <button
              type="button"
              onClick={() => setShowOriginalDiff((v) => !v)}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1"
            >
              <Eye className="h-3 w-3" />
              {showOriginalDiff ? "Hide" : "Show"} Original Generated &amp; Versions (
              {activeDraft.versions.length})
            </button>
            <button
              type="button"
              onClick={() => setShowEvidenceDrawer((v) => !v)}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1"
            >
              <CheckCircle2 className="h-3 w-3" />
              {showEvidenceDrawer ? "Hide" : "Show"} Evidence Citations (
              {activeDraft.evidence_refs.length}) &amp; Excluded Claims (
              {activeDraft.excluded_claims.length})
            </button>
          </div>

          {showOriginalDiff && (
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2 text-xs">
              <div className="font-semibold text-[var(--text-primary)]">
                Immutable Original Generated Draft (v1)
              </div>
              {activeDraft.generated_subject && (
                <div className="text-[11px] text-[var(--text-secondary)]">
                  <strong>Original Subject:</strong> {activeDraft.generated_subject}
                </div>
              )}
              <pre className="whitespace-pre-wrap rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 text-[11px]">
                {activeDraft.generated_body}
              </pre>
              <div className="text-[11px] font-medium text-[var(--text-secondary)]">
                Version History ({activeDraft.versions.length}):
              </div>
              <div className="space-y-1">
                {activeDraft.versions.map((v) => (
                  <div key={v.id} className="text-[11px] text-[var(--text-secondary)]">
                    v{v.version_number} · {v.edit_kind} · {v.change_note ?? ""} ({v.created_at.slice(0, 16)})
                  </div>
                ))}
              </div>
            </div>
          )}

          {showEvidenceDrawer && (
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2 text-xs">
              <div className="font-semibold text-[var(--text-primary)]">
                Verified Grounding Sources
              </div>
              {activeDraft.evidence_refs.length === 0 ? (
                <p className="text-[11px] text-[var(--text-secondary)]">
                  No verified profile/project/company facts attached yet.
                </p>
              ) : (
                <ul className="space-y-1 text-[11px]">
                  {activeDraft.evidence_refs.map((ev) => (
                    <li key={ev.evidence_key}>
                      <strong>[{ev.source_type}]</strong> {ev.source_title}
                      {ev.supporting_excerpt ? ` — ${ev.supporting_excerpt}` : ""}
                      {ev.source_url ? ` (${ev.source_url})` : ""}
                    </li>
                  ))}
                </ul>
              )}
              {activeDraft.excluded_claims.length > 0 && (
                <div className="pt-1 border-t border-[var(--border-subtle)]">
                  <div className="font-semibold text-amber-800">
                    Excluded Unverified / L0 Claims (Protected From Fabrication)
                  </div>
                  <ul className="mt-1 space-y-0.5 text-[11px] text-[var(--text-secondary)]">
                    {activeDraft.excluded_claims.map((ex, idx) => (
                      <li key={idx}>
                        [{ex.source_type}] {ex.excerpt} — <em>{ex.reason}</em>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {/* Explicit Manual Send Confirmation -> Links Outgoing Contact Interaction */}
          {activeDraft.status === "confirmed_sent" ? (
            <div className="rounded border border-[var(--accent-forest)]/40 bg-[#354C3C]/10 p-3 text-xs">
              <strong>Confirmed Sent Manually:</strong> {activeDraft.confirmed_sent_at?.slice(0, 16)}{" "}
              · Logged as Interaction #{activeDraft.confirmed_interaction_id}.
            </div>
          ) : (
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                <Send className="h-3.5 w-3.5 text-[var(--accent-forest)]" />
                Manual Send Confirmation (Logs Interaction Only After You Actually Send It)
              </div>
              <div className="grid gap-2 sm:grid-cols-4">
                <select
                  aria-label="Sent Via Channel"
                  value={confirmChannel}
                  onChange={(e) => setConfirmChannel(e.target.value as InteractionChannel)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
                >
                  <option value="email">Email</option>
                  <option value="linkedin_message">LinkedIn Message</option>
                  <option value="linkedin_connection">LinkedIn Connection</option>
                  <option value="phone">Phone</option>
                  <option value="other">Other</option>
                </select>
                <input
                  aria-label="Sent Interaction Summary"
                  type="text"
                  value={confirmSummary}
                  onChange={(e) => setConfirmSummary(e.target.value)}
                  placeholder="Optional summary (defaults cleanly)..."
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
                />
                <input
                  aria-label="Follow-up Reminder Date"
                  type="date"
                  value={confirmFollowUpDate}
                  onChange={(e) => setConfirmFollowUpDate(e.target.value)}
                  title="Optional follow-up date"
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
                />
                <button
                  type="button"
                  disabled={busy || contact.do_not_contact}
                  onClick={() => void handleConfirmSent()}
                  className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                >
                  Confirm Sent &amp; Log Interaction
                </button>
              </div>
              <input
                aria-label="Initial Send Outcome"
                type="text"
                value={confirmOutcome}
                onChange={(e) => setConfirmOutcome(e.target.value)}
                placeholder="Optional note/outcome (e.g., Emailed recruiting inbox manually)..."
                className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
              />
            </div>
          )}
        </div>
      ) : (
        <div className="text-xs text-[var(--text-secondary)]">
          No outreach drafts saved for {contact.full_name} yet. Choose a purpose above to generate a truthful draft.
        </div>
      )}
    </div>
  );
}
