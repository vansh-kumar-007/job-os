import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { Award, CheckCircle2, Download, Plus, Trash2, Upload } from "lucide-react";
import {
  createCertification,
  deleteCertification,
  linkCertificationSkill,
  listCertifications,
  unlinkCertificationSkill,
  updateCertification,
  uploadCertificationDocument,
  type CertificationCategory,
  type CertificationCostType,
  type CertificationItem,
  type CertificationStatus,
} from "../api/certifications";
import { readFileAsBase64 } from "../api/resumes";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, ErrorState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

export function CertificationsPage() {
  const [items, setItems] = useState<CertificationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<CertificationItem | null>(null);

  // Add form state
  const [name, setName] = useState("");
  const [org, setOrg] = useState("");
  const [category, setCategory] = useState<CertificationCategory>("professional_certification");
  const [costType, setCostType] = useState<CertificationCostType>("free");
  const [costInr, setCostInr] = useState("0");
  const [status, setStatus] = useState<CertificationStatus>("completed");
  const [credentialId, setCredentialId] = useState("");
  const [credentialUrl, setCredentialUrl] = useState("");
  const [issueDate, setIssueDate] = useState("");
  const [skillsCsv, setSkillsCsv] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [skillInputByCert, setSkillInputByCert] = useState<Record<number, string>>({});

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listCertifications(statusFilter || undefined);
      setItems(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load certifications.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setFeedback(null);
    try {
      const skillNames = skillsCsv
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const created = await createCertification({
        name,
        issuing_organization: org,
        category,
        cost_type: costType,
        cost_inr: costType === "free" ? 0 : Number(costInr || "0"),
        status,
        credential_id: credentialId.trim() || undefined,
        credential_url: credentialUrl.trim() || undefined,
        issue_date: issueDate || undefined,
        skill_names: skillNames,
      });
      setName("");
      setOrg("");
      setCredentialId("");
      setCredentialUrl("");
      setIssueDate("");
      setSkillsCsv("");
      setFeedback(`Added "${created.name}". Uploading a certificate file stays user_declared until you confirm verification.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save certification.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDocUpload(certId: number, e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError(null);
    setFeedback(null);
    try {
      const b64 = await readFileAsBase64(file);
      const updated = await uploadCertificationDocument(certId, {
        filename: file.name,
        content_base64: b64,
      });
      setFeedback(
        `Uploaded certificate proof for "${updated.name}". Confirm verification explicitly if credential proof is authentic.`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload certificate document.");
    }
  }

  async function handleConfirmVerify(cert: CertificationItem) {
    setError(null);
    setFeedback(null);
    try {
      const updated = await updateCertification(cert.id, { confirm_verified: true });
      setFeedback(`Verified "${updated.name}" and synced linked skill evidence.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cannot verify without proof.");
    }
  }

  async function handleAddSkillLink(certId: number) {
    const raw = (skillInputByCert[certId] ?? "").trim();
    if (!raw) return;
    setError(null);
    try {
      await linkCertificationSkill(certId, { skill_name: raw });
      setSkillInputByCert((prev) => ({ ...prev, [certId]: "" }));
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to link skill.");
    }
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    try {
      await deleteCertification(deleteTarget.id);
      setDeleteTarget(null);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete certification.");
    }
  }

  const verifiedCount = items.filter((i) => i.verification_status === "verified").length;
  const freeCount = items.filter((i) => i.is_free).length;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
          Certifications &amp; Credentials Vault
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Track free and paid credentials separately, store proofs inside{" "}
          <code>D:\JobOS_Data\Career_Vault\Certificates</code>, and link evidence to your Skills
          Matrix without auto-inflating L4/L5 mastery.
        </p>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <span className="text-xs uppercase tracking-wide text-[var(--text-secondary)]">Total Credentials</span>
          <p className="font-mono-tabular mt-1 text-2xl font-semibold">{items.length}</p>
        </div>
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <span className="text-xs uppercase tracking-wide text-[var(--text-secondary)]">₹0 Free Credentials</span>
          <p className="font-mono-tabular mt-1 text-2xl font-semibold">{freeCount}</p>
        </div>
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <span className="text-xs uppercase tracking-wide text-[var(--text-secondary)]">User-Confirmed Verified</span>
          <p className="font-mono-tabular mt-1 text-2xl font-semibold">{verifiedCount}</p>
        </div>
      </div>

      {/* Add Certification Form */}
      <form
        onSubmit={handleCreate}
        className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4"
      >
        <h2 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
          Add Certification or Course Completion
        </h2>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <div>
            <label htmlFor="cert-name" className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Certification Name *
            </label>
            <input
              id="cert-name"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g., AWS Cloud Practitioner"
              className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label htmlFor="cert-org" className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Issuing Organization *
            </label>
            <input
              id="cert-org"
              required
              value={org}
              onChange={(e) => setOrg(e.target.value)}
              placeholder="e.g., NPTEL / AWS / Coursera"
              className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label htmlFor="cert-cat" className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Credential Type
            </label>
            <select
              id="cert-cat"
              value={category}
              onChange={(e) => setCategory(e.target.value as CertificationCategory)}
              className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
            >
              <option value="professional_certification">Professional Certification</option>
              <option value="course_completion">Course Completion</option>
              <option value="participation">Participation Certificate</option>
              <option value="micro_credential">Micro-Credential</option>
            </select>
          </div>
          <div>
            <label htmlFor="cert-cost-type" className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Free / Cost Classification
            </label>
            <select
              id="cert-cost-type"
              value={costType}
              onChange={(e) => setCostType(e.target.value as CertificationCostType)}
              className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
            >
              <option value="free">Completely Free (₹0)</option>
              <option value="free_course_paid_exam">Free Course / Paid Exam</option>
              <option value="paid">Paid Certification</option>
            </select>
          </div>
          <div>
            <label htmlFor="cert-status" className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Status
            </label>
            <select
              id="cert-status"
              value={status}
              onChange={(e) => setStatus(e.target.value as CertificationStatus)}
              className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
            >
              <option value="planned">Planned</option>
              <option value="in_progress">In Progress</option>
              <option value="completed">Completed</option>
              <option value="expired">Expired</option>
              <option value="inactive">Inactive</option>
            </select>
          </div>
          <div>
            <label htmlFor="cert-skills" className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Relevant Skills (comma-separated)
            </label>
            <input
              id="cert-skills"
              value={skillsCsv}
              onChange={(e) => setSkillsCsv(e.target.value)}
              placeholder="Python, SQL, Cloud"
              className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label htmlFor="cert-url" className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Credential Verification URL
            </label>
            <input
              id="cert-url"
              value={credentialUrl}
              onChange={(e) => setCredentialUrl(e.target.value)}
              placeholder="https://..."
              className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label htmlFor="cert-id" className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              Credential ID
            </label>
            <input
              id="cert-id"
              value={credentialId}
              onChange={(e) => setCredentialId(e.target.value)}
              placeholder="Optional ID"
              className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
            />
          </div>
          {costType !== "free" && (
            <div>
              <label htmlFor="cert-cost-inr" className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
                Cost (INR)
              </label>
              <input
                id="cert-cost-inr"
                type="number"
                min="0"
                value={costInr}
                onChange={(e) => setCostInr(e.target.value)}
                className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
              />
            </div>
          )}
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-white hover:bg-[var(--accent-forest)]/90"
          >
            <Plus className="h-3.5 w-3.5" />
            {submitting ? "Saving..." : "Add Certification"}
          </button>
        </div>
      </form>

      {feedback && (
        <div className="rounded border border-[#354C3C]/40 bg-[#354C3C]/10 px-3 py-2 text-xs text-[#354C3C]">
          {feedback}
        </div>
      )}
      {error && <ErrorState title="Certifications Error" message={error} />}

      {/* Filter Bar */}
      <div className="flex items-center justify-between">
        <select
          aria-label="Filter certifications by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs"
        >
          <option value="">All Statuses</option>
          <option value="planned">Planned</option>
          <option value="in_progress">In Progress</option>
          <option value="completed">Completed</option>
          <option value="verified">Verified</option>
          <option value="expired">Expired</option>
          <option value="inactive">Inactive</option>
        </select>
      </div>

      {loading ? (
        <p className="text-sm text-[var(--text-secondary)]">Loading certifications...</p>
      ) : items.length === 0 ? (
        <EmptyState
          title="No Certifications Added Yet"
          description="Add free courses, professional certifications, or upload proof documents to build verified evidence in your Skills Matrix."
        />
      ) : (
        <div className="space-y-3">
          {items.map((cert) => {
            const hasProof = Boolean(
              cert.certificate_rel_path || cert.credential_url || cert.credential_id,
            );
            return (
              <div
                key={cert.id}
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Award className="h-4 w-4 text-[var(--accent-forest)]" />
                      <h3 className="text-base font-semibold text-[var(--text-primary)]">{cert.name}</h3>
                      <StatusBadge label={cert.category.replace("_", " ")} tone="charcoal" />
                      <StatusBadge label={`Status: ${cert.status}`} tone="sage" />
                      <StatusBadge
                        label={`Proof: ${cert.verification_status}`}
                        tone={cert.verification_status === "verified" ? "forest" : "earth"}
                      />
                      <StatusBadge
                        label={cert.is_free ? "₹0 Free" : `₹${cert.cost_inr} (${cert.cost_type})`}
                        tone={cert.is_free ? "forest" : "sage"}
                      />
                    </div>
                    <p className="text-xs text-[var(--text-secondary)]">
                      <strong>Issuer:</strong> {cert.issuing_organization}
                      {cert.credential_id && ` · ID: ${cert.credential_id}`}
                      {cert.issue_date && ` · Issued: ${cert.issue_date}`}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="inline-flex cursor-pointer items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs font-medium">
                      <Upload className="h-3.5 w-3.5" />
                      Upload Proof
                      <input
                        type="file"
                        accept=".pdf,.png,.jpg,.jpeg,.webp"
                        onChange={(e) => void handleDocUpload(cert.id, e)}
                        className="hidden"
                      />
                    </label>
                    {cert.certificate_download_url && (
                      <a
                        href={cert.certificate_download_url}
                        download={cert.certificate_original_filename ?? "certificate"}
                        className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
                      >
                        <Download className="h-3.5 w-3.5" />
                        View File
                      </a>
                    )}
                    {cert.verification_status !== "verified" && (
                      <button
                        type="button"
                        disabled={!hasProof}
                        onClick={() => void handleConfirmVerify(cert)}
                        className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-white disabled:opacity-45"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Confirm Verified
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(cert)}
                      className="rounded border border-[#754B39]/40 px-2 py-1 text-xs text-[#754B39]"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {/* Linked Skills */}
                <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border-subtle)] pt-2 text-xs">
                  <span className="font-medium text-[var(--text-secondary)]">Linked Skills:</span>
                  {cert.linked_skills.map((ls) => (
                    <span
                      key={ls.id}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5"
                    >
                      {ls.skill_name} ({ls.proficiency_level})
                      <button
                        type="button"
                        onClick={() => void unlinkCertificationSkill(cert.id, ls.skill_id).then(loadAll)}
                        className="text-[var(--text-secondary)] hover:text-[#754B39]"
                        aria-label={`Unlink ${ls.skill_name}`}
                      >
                        ×
                      </button>
                    </span>
                  ))}
                  <input
                    type="text"
                    placeholder="Link skill..."
                    value={skillInputByCert[cert.id] ?? ""}
                    onChange={(e) =>
                      setSkillInputByCert((prev) => ({ ...prev, [cert.id]: e.target.value }))
                    }
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-xs w-32"
                  />
                  <button
                    type="button"
                    onClick={() => void handleAddSkillLink(cert.id)}
                    className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-xs hover:bg-[var(--bg-canvas)]"
                  >
                    + Link
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete Certification"
        description={`Delete "${deleteTarget?.name}" and its stored proof/skill evidence links?`}
        confirmLabel="Delete"
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void handleConfirmDelete()}
      />
    </div>
  );
}
