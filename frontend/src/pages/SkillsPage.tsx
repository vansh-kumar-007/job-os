import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useInRouterContext } from "react-router-dom";
import { Pencil, Plus, ShieldCheck, Trash2 } from "lucide-react";
import {
  addSkillEvidence,
  BUILTIN_SKILL_CATEGORIES,
  createSkill,
  deleteSkill,
  deleteSkillEvidence,
  EVIDENCE_TYPE_LABELS,
  fetchSkillDetail,
  fetchSkills,
  PROFICIENCY_META,
  updateSkill,
  type EvidenceType,
  type ProficiencyLevel,
  type SkillDetail,
  type SkillItem,
  type SkillsSummary,
  type VerificationStatus,
} from "../api/skills";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { MetricCard } from "../components/MetricCard";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

const EMPTY_SUMMARY: SkillsSummary = {
  total_skills: 0,
  verified_skills: 0,
  user_declared_skills: 0,
  unverified_skills: 0,
  core_skills: 0,
  categories: [],
  level_counts: { L0: 0, L1: 0, L2: 0, L3: 0, L4: 0, L5: 0 },
};

function verificationBadgeProps(state: VerificationStatus): {
  label: string;
  tone: "forest" | "sage" | "earth";
} {
  if (state === "verified") return { label: "Verified", tone: "forest" };
  if (state === "user_declared") return { label: "User Declared", tone: "sage" };
  return { label: "Unverified", tone: "earth" };
}

function formatCategoryLabel(category: string): string {
  const builtin = BUILTIN_SKILL_CATEGORIES.find((item) => item.value === category);
  if (builtin) return builtin.label;
  return category.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

interface SkillFormState {
  display_name: string;
  category_choice: string;
  custom_category: string;
  proficiency_level: ProficiencyLevel;
  experience_months: string;
  last_practiced_at: string;
  is_core_target_skill: boolean;
  notes: string;
  reason: string;
}

interface EvidenceFormState {
  evidence_type: EvidenceType;
  title: string;
  reference_url_or_path: string;
  source_excerpt: string;
  verification_status: VerificationStatus;
  evidence_date: string;
}

function emptySkillForm(): SkillFormState {
  return {
    display_name: "",
    category_choice: "language",
    custom_category: "",
    proficiency_level: "L2",
    experience_months: "",
    last_practiced_at: "",
    is_core_target_skill: false,
    notes: "",
    reason: "",
  };
}

function skillToForm(skill: SkillItem): SkillFormState {
  const isBuiltin = BUILTIN_SKILL_CATEGORIES.some((item) => item.value === skill.category);
  return {
    display_name: skill.display_name,
    category_choice: isBuiltin ? skill.category : "__custom__",
    custom_category: isBuiltin ? "" : skill.category,
    proficiency_level: skill.proficiency_level,
    experience_months:
      skill.experience_months !== null && skill.experience_months !== undefined
        ? String(skill.experience_months)
        : "",
    last_practiced_at: skill.last_practiced_at ?? "",
    is_core_target_skill: skill.is_core_target_skill,
    notes: skill.notes ?? "",
    reason: "",
  };
}

function emptyEvidenceForm(): EvidenceFormState {
  return {
    evidence_type: "project",
    title: "",
    reference_url_or_path: "",
    source_excerpt: "",
    verification_status: "user_declared",
    evidence_date: "",
  };
}

export function SkillsPage() {
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [summary, setSummary] = useState<SkillsSummary>(EMPTY_SUMMARY);
  const [selectedDetail, setSelectedDetail] = useState<SkillDetail | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [levelFilter, setLevelFilter] = useState<ProficiencyLevel | "">("");
  const [verificationFilter, setVerificationFilter] = useState<VerificationStatus | "">("");
  const [coreOnly, setCoreOnly] = useState(false);

  // Skill Add/Edit Form
  const [showSkillForm, setShowSkillForm] = useState(false);
  const [editingSkillId, setEditingSkillId] = useState<number | null>(null);
  const [skillForm, setSkillForm] = useState<SkillFormState>(emptySkillForm);
  const [savingSkill, setSavingSkill] = useState(false);

  // Evidence Form
  const [showEvidenceForm, setShowEvidenceForm] = useState(false);
  const [evidenceForm, setEvidenceForm] = useState<EvidenceFormState>(emptyEvidenceForm);
  const [savingEvidence, setSavingEvidence] = useState(false);

  // Confirmed deletion targets
  const [deleteSkillTarget, setDeleteSkillTarget] = useState<SkillItem | null>(null);
  const [deleteEvidenceTargetId, setDeleteEvidenceTargetId] = useState<number | null>(null);

  const loadSkills = useCallback(
    async (selectId?: number | null) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchSkills({
          category: categoryFilter || undefined,
          proficiency_level: levelFilter,
          verification_state: verificationFilter,
          core_only: coreOnly,
          q: searchQuery,
        });
        setSkills(res.skills);
        setSummary(res.summary);

        const targetId =
          selectId !== undefined ? selectId : selectedDetail?.id ?? res.skills[0]?.id ?? null;
        if (targetId && res.skills.some((item) => item.id === targetId)) {
          const detail = await fetchSkillDetail(targetId);
          setSelectedDetail(detail);
        } else if (res.skills.length > 0 && targetId === null) {
          const detail = await fetchSkillDetail(res.skills[0].id);
          setSelectedDetail(detail);
        } else if (res.skills.length === 0) {
          setSelectedDetail(null);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load skills matrix.");
      } finally {
        setLoading(false);
      }
    },
    [categoryFilter, levelFilter, verificationFilter, coreOnly, searchQuery, selectedDetail?.id],
  );

  useEffect(() => {
    void loadSkills();
  }, [loadSkills]);

  const selectSkill = async (skillId: number) => {
    try {
      const detail = await fetchSkillDetail(skillId);
      setSelectedDetail(detail);
      setShowEvidenceForm(false);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to inspect skill.",
      });
    }
  };

  const openNewSkillForm = () => {
    setEditingSkillId(null);
    setSkillForm(emptySkillForm());
    setShowSkillForm(true);
    setFeedback(null);
  };

  const openEditSkillForm = (skill: SkillItem) => {
    setEditingSkillId(skill.id);
    setSkillForm(skillToForm(skill));
    setShowSkillForm(true);
    setFeedback(null);
  };

  const handleSaveSkill = async (e: FormEvent) => {
    e.preventDefault();
    setSavingSkill(true);
    setFeedback(null);

    const category =
      skillForm.category_choice === "__custom__"
        ? skillForm.custom_category.trim()
        : skillForm.category_choice;
    if (!category) {
      setFeedback({ kind: "err", text: "Please specify a custom category name." });
      setSavingSkill(false);
      return;
    }

    const expMonths = skillForm.experience_months.trim()
      ? Number.parseInt(skillForm.experience_months, 10)
      : null;

    try {
      let detail: SkillDetail;
      if (editingSkillId === null) {
        detail = await createSkill({
          display_name: skillForm.display_name.trim(),
          category,
          proficiency_level: skillForm.proficiency_level,
          experience_months: Number.isFinite(expMonths) ? expMonths : null,
          last_practiced_at: skillForm.last_practiced_at.trim() || null,
          is_core_target_skill: skillForm.is_core_target_skill,
          notes: skillForm.notes.trim() || null,
          initial_reason: skillForm.reason.trim() || null,
        });
        setFeedback({ kind: "ok", text: `Added skill "${detail.display_name}".` });
      } else {
        detail = await updateSkill(editingSkillId, {
          display_name: skillForm.display_name.trim(),
          category,
          proficiency_level: skillForm.proficiency_level,
          experience_months: Number.isFinite(expMonths) ? expMonths : null,
          last_practiced_at: skillForm.last_practiced_at.trim() || null,
          is_core_target_skill: skillForm.is_core_target_skill,
          notes: skillForm.notes.trim() || null,
          change_reason: skillForm.reason.trim() || null,
        });
        setFeedback({ kind: "ok", text: `Updated "${detail.display_name}".` });
      }
      setShowSkillForm(false);
      setEditingSkillId(null);
      await loadSkills(detail.id);
      setSelectedDetail(detail);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Unable to save skill.",
      });
    } finally {
      setSavingSkill(false);
    }
  };

  const handleConfirmDeleteSkill = async () => {
    if (!deleteSkillTarget) return;
    const removedName = deleteSkillTarget.display_name;
    const removedId = deleteSkillTarget.id;
    setDeleteSkillTarget(null);
    try {
      await deleteSkill(removedId);
      setFeedback({ kind: "ok", text: `Deleted "${removedName}" and its linked evidence.` });
      await loadSkills(selectedDetail?.id === removedId ? null : selectedDetail?.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to delete skill.",
      });
    }
  };

  const handleAddEvidence = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedDetail) return;
    setSavingEvidence(true);
    setFeedback(null);
    try {
      const updated = await addSkillEvidence(selectedDetail.id, {
        evidence_type: evidenceForm.evidence_type,
        title: evidenceForm.title.trim(),
        reference_url_or_path: evidenceForm.reference_url_or_path.trim() || null,
        source_excerpt: evidenceForm.source_excerpt.trim() || null,
        verification_status: evidenceForm.verification_status,
        evidence_date: evidenceForm.evidence_date.trim() || null,
      });
      setSelectedDetail(updated);
      setEvidenceForm(emptyEvidenceForm());
      setShowEvidenceForm(false);
      setFeedback({ kind: "ok", text: `Evidence linked to ${updated.display_name}.` });
      await loadSkills(updated.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to attach evidence.",
      });
    } finally {
      setSavingEvidence(false);
    }
  };

  const handleConfirmDeleteEvidence = async () => {
    if (!selectedDetail || deleteEvidenceTargetId === null) return;
    const targetEvId = deleteEvidenceTargetId;
    setDeleteEvidenceTargetId(null);
    try {
      const updated = await deleteSkillEvidence(selectedDetail.id, targetEvId);
      setSelectedDetail(updated);
      setFeedback({ kind: "ok", text: "Evidence item removed." });
      await loadSkills(updated.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to remove evidence.",
      });
    }
  };

  const allCategoryOptions = Array.from(
    new Set([...BUILTIN_SKILL_CATEGORIES.map((c) => c.value), ...summary.categories]),
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
            Skills Matrix (L0–L5) &amp; Verified Evidence
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Track real proficiency separately from proof: verified claims require an attached URL,
            Career Vault file reference, or excerpt.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {useInRouterContext() ? (
            <>
              <Link
                to="/learning"
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--accent-forest)] px-3 py-2 text-xs font-medium text-[var(--accent-forest)] hover:bg-[#354C3C]/5"
              >
                View Cross-Job Skill Gaps
              </Link>
              <Link
                to="/learning?tab=assessments"
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
              >
                Skill Quizzes &amp; Planner
              </Link>
            </>
          ) : (
            <a
              href="/learning"
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--accent-forest)] px-3 py-2 text-xs font-medium text-[var(--accent-forest)] hover:bg-[#354C3C]/5"
            >
              View Cross-Job Skill Gaps
            </a>
          )}
          <button
            type="button"
            onClick={openNewSkillForm}
            className="inline-flex items-center gap-2 rounded-md bg-[var(--accent-forest)] px-3.5 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Skill
          </button>
        </div>
      </div>

      {/* Summary metrics */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard
          title="Total Skills"
          value={String(summary.total_skills)}
          subtitle={`${summary.core_skills} core target skills`}
        />
        <MetricCard
          title="Verified"
          value={String(summary.verified_skills)}
          subtitle="Backed by verified proof"
          badge={<StatusBadge label="Verified" tone="forest" />}
        />
        <MetricCard
          title="User Declared"
          value={String(summary.user_declared_skills)}
          subtitle="Self-reported context only"
          badge={<StatusBadge label="Declared" tone="sage" />}
        />
        <MetricCard
          title="Unverified"
          value={String(summary.unverified_skills)}
          subtitle="No supporting evidence yet"
          badge={<StatusBadge label="Needs Proof" tone="earth" />}
        />
      </div>

      {feedback && (
        <div
          role="status"
          className={`rounded-md border px-4 py-2.5 text-sm ${
            feedback.kind === "ok"
              ? "border-[#354C3C]/35 bg-[#354C3C]/10 text-[var(--text-primary)]"
              : "border-[#754B39]/45 bg-[#754B39]/12 text-[#754B39]"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Add/Edit Skill Form */}
      {showSkillForm && (
        <form
          onSubmit={handleSaveSkill}
          className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              {editingSkillId === null ? "Add New Skill" : "Edit Skill"}
            </h2>
            <button
              type="button"
              onClick={() => setShowSkillForm(false)}
              className="text-xs text-[var(--text-secondary)] hover:underline"
            >
              Cancel
            </button>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Skill Name *
                <input
                  type="text"
                  required
                  value={skillForm.display_name}
                  onChange={(e) =>
                    setSkillForm((prev) => ({ ...prev, display_name: e.target.value }))
                  }
                  placeholder="e.g., FastAPI, PostgreSQL, PyTorch"
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                />
              </label>
            </div>

            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Category *
                <select
                  value={skillForm.category_choice}
                  onChange={(e) =>
                    setSkillForm((prev) => ({ ...prev, category_choice: e.target.value }))
                  }
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                >
                  {BUILTIN_SKILL_CATEGORIES.map((cat) => (
                    <option key={cat.value} value={cat.value}>
                      {cat.label}
                    </option>
                  ))}
                  <option value="__custom__">Custom Category...</option>
                </select>
              </label>
            </div>

            {skillForm.category_choice === "__custom__" && (
              <div>
                <label className="block text-xs font-medium text-[var(--text-secondary)]">
                  Custom Category Name *
                  <input
                    type="text"
                    required
                    value={skillForm.custom_category}
                    onChange={(e) =>
                      setSkillForm((prev) => ({ ...prev, custom_category: e.target.value }))
                    }
                    placeholder="e.g., Distributed Systems"
                    className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                  />
                </label>
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Proficiency Level (L0–L5) *
                <select
                  value={skillForm.proficiency_level}
                  onChange={(e) =>
                    setSkillForm((prev) => ({
                      ...prev,
                      proficiency_level: e.target.value as ProficiencyLevel,
                    }))
                  }
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                >
                  {(Object.keys(PROFICIENCY_META) as ProficiencyLevel[]).map((lvl) => (
                    <option key={lvl} value={lvl}>
                      {lvl} — {PROFICIENCY_META[lvl].title} ({PROFICIENCY_META[lvl].description})
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Experience (Months)
                <input
                  type="number"
                  min={0}
                  max={600}
                  value={skillForm.experience_months}
                  onChange={(e) =>
                    setSkillForm((prev) => ({ ...prev, experience_months: e.target.value }))
                  }
                  placeholder="e.g., 12"
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                />
              </label>
            </div>

            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Last Practiced Date
                <input
                  type="date"
                  value={skillForm.last_practiced_at}
                  onChange={(e) =>
                    setSkillForm((prev) => ({ ...prev, last_practiced_at: e.target.value }))
                  }
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                />
              </label>
            </div>

            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                {editingSkillId === null ? "Initial Level Note" : "Level Change Reason"}
                <input
                  type="text"
                  value={skillForm.reason}
                  onChange={(e) =>
                    setSkillForm((prev) => ({ ...prev, reason: e.target.value }))
                  }
                  placeholder="Optional note recorded in proficiency history"
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                />
              </label>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4">
            <label className="inline-flex items-center gap-2 text-xs font-medium text-[var(--text-primary)]">
              <input
                type="checkbox"
                checked={skillForm.is_core_target_skill}
                onChange={(e) =>
                  setSkillForm((prev) => ({
                    ...prev,
                    is_core_target_skill: e.target.checked,
                  }))
                }
              />
              Mark as Core Target Role Skill
            </label>
          </div>

          <div>
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Notes
              <textarea
                rows={2}
                value={skillForm.notes}
                onChange={(e) => setSkillForm((prev) => ({ ...prev, notes: e.target.value }))}
                placeholder="Strengths, blind spots, libraries mastered..."
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="submit"
              disabled={savingSkill}
              className="rounded-md bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
            >
              {savingSkill
                ? "Saving..."
                : editingSkillId === null
                  ? "Save Skill"
                  : "Update Skill"}
            </button>
          </div>
        </form>
      )}

      {/* Filters */}
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-5">
          <input
            type="search"
            aria-label="Search skills"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search skills or notes..."
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          />
          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Categories</option>
            {allCategoryOptions.map((cat) => (
              <option key={cat} value={cat}>
                {formatCategoryLabel(cat)}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by level"
            value={levelFilter}
            onChange={(e) => setLevelFilter(e.target.value as ProficiencyLevel | "")}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Levels (L0–L5)</option>
            {(Object.keys(PROFICIENCY_META) as ProficiencyLevel[]).map((lvl) => (
              <option key={lvl} value={lvl}>
                {lvl} — {PROFICIENCY_META[lvl].title}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by verification status"
            value={verificationFilter}
            onChange={(e) => setVerificationFilter(e.target.value as VerificationStatus | "")}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Verification States</option>
            <option value="verified">Verified</option>
            <option value="user_declared">User Declared</option>
            <option value="unverified">Unverified</option>
          </select>
          <label className="inline-flex items-center gap-2 px-2 text-xs font-medium text-[var(--text-primary)]">
            <input
              type="checkbox"
              checked={coreOnly}
              onChange={(e) => setCoreOnly(e.target.checked)}
            />
            Core Target Skills Only
          </label>
        </div>
      </div>

      {/* Main Content */}
      {loading ? (
        <LoadingState message="Loading Skills Matrix..." />
      ) : error ? (
        <ErrorState
          title="Skills Matrix Unavailable"
          message={error}
          onRetry={() => void loadSkills()}
        />
      ) : skills.length === 0 ? (
        <EmptyState
          title="No skills in your matrix yet"
          description="Add your programming languages, frameworks, ML/AI tools, and CS fundamentals with honest L0–L5 ratings and link supporting evidence."
          actionLabel={summary.total_skills === 0 ? "Add First Skill" : "Reset Filters"}
          onAction={() => {
            if (summary.total_skills === 0) {
              openNewSkillForm();
            } else {
              setSearchQuery("");
              setCategoryFilter("");
              setLevelFilter("");
              setVerificationFilter("");
              setCoreOnly(false);
            }
          }}
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          {/* Skills list */}
          <div className="xl:col-span-7 space-y-3">
            {skills.map((skill) => {
              const badge = verificationBadgeProps(skill.verification_state);
              const selected = selectedDetail?.id === skill.id;
              return (
                <div
                  key={skill.id}
                  onClick={() => void selectSkill(skill.id)}
                  className={`cursor-pointer rounded-lg border p-4 transition-colors ${
                    selected
                      ? "border-[var(--accent-forest)] bg-[var(--bg-surface)] shadow-sm"
                      : "border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-[var(--accent-sage)]"
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-[var(--text-primary)]">
                          {skill.display_name}
                        </span>
                        <span className="rounded bg-[#292D28]/10 px-2 py-0.5 font-mono-tabular text-xs font-semibold text-[var(--text-primary)]">
                          {skill.proficiency_level}
                        </span>
                        <StatusBadge label={badge.label} tone={badge.tone} />
                        {skill.is_core_target_skill && (
                          <StatusBadge label="Core" tone="charcoal" />
                        )}
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-secondary)]">
                        {formatCategoryLabel(skill.category)}
                        {skill.experience_months !== null
                          ? ` · ${skill.experience_months} mo exp`
                          : ""}
                        {` · ${skill.evidence_count} evidence (${skill.verified_evidence_count} verified)`}
                      </p>
                    </div>
                    <div
                      className="flex items-center gap-1"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <button
                        type="button"
                        aria-label={`Edit ${skill.display_name}`}
                        onClick={() => openEditSkillForm(skill)}
                        className="rounded p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)]"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete ${skill.display_name}`}
                        onClick={() => setDeleteSkillTarget(skill)}
                        className="rounded p-1.5 text-[#754B39] hover:bg-[#754B39]/10"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Selected skill evidence & history inspector */}
          <div className="xl:col-span-5">
            {selectedDetail ? (
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--border-subtle)] pb-4">
                  <div>
                    <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
                      {selectedDetail.display_name}
                    </h2>
                    <p className="mt-1 text-xs text-[var(--text-secondary)]">
                      {selectedDetail.proficiency_level} —{" "}
                      {PROFICIENCY_META[selectedDetail.proficiency_level].title} ·{" "}
                      {formatCategoryLabel(selectedDetail.category)}
                    </p>
                  </div>
                  <StatusBadge
                    label={verificationBadgeProps(selectedDetail.verification_state).label}
                    tone={verificationBadgeProps(selectedDetail.verification_state).tone}
                  />
                </div>

                {selectedDetail.notes && (
                  <p className="text-sm text-[var(--text-secondary)]">{selectedDetail.notes}</p>
                )}

                {/* Linked Evidence */}
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                      Supporting Evidence ({selectedDetail.evidence.length})
                    </h3>
                    <button
                      type="button"
                      onClick={() => setShowEvidenceForm((prev) => !prev)}
                      className="inline-flex items-center gap-1 rounded-md border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                    >
                      <ShieldCheck className="h-3.5 w-3.5" />
                      {showEvidenceForm ? "Close" : "Link Evidence"}
                    </button>
                  </div>

                  {showEvidenceForm && (
                    <form
                      onSubmit={handleAddEvidence}
                      className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 space-y-3"
                    >
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <label className="block text-xs font-medium text-[var(--text-secondary)]">
                          Evidence Type
                          <select
                            value={evidenceForm.evidence_type}
                            onChange={(e) =>
                              setEvidenceForm((prev) => ({
                                ...prev,
                                evidence_type: e.target.value as EvidenceType,
                              }))
                            }
                            className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                          >
                            {(Object.keys(EVIDENCE_TYPE_LABELS) as EvidenceType[]).map((t) => (
                              <option key={t} value={t}>
                                {EVIDENCE_TYPE_LABELS[t]}
                              </option>
                            ))}
                          </select>
                        </label>

                        <label className="block text-xs font-medium text-[var(--text-secondary)]">
                          Verification Status
                          <select
                            value={evidenceForm.verification_status}
                            onChange={(e) =>
                              setEvidenceForm((prev) => ({
                                ...prev,
                                verification_status: e.target.value as VerificationStatus,
                              }))
                            }
                            className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                          >
                            <option value="user_declared">User Declared</option>
                            <option value="verified">Verified (Proof Required)</option>
                            <option value="unverified">Unverified</option>
                          </select>
                        </label>
                      </div>

                      <label className="block text-xs font-medium text-[var(--text-secondary)]">
                        Evidence Title *
                        <input
                          type="text"
                          required
                          value={evidenceForm.title}
                          onChange={(e) =>
                            setEvidenceForm((prev) => ({ ...prev, title: e.target.value }))
                          }
                          placeholder="e.g., Built FastAPI REST core in JOB OS"
                          className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                        />
                      </label>

                      <label className="block text-xs font-medium text-[var(--text-secondary)]">
                        Reference URL or Career Vault Path
                        <input
                          type="text"
                          value={evidenceForm.reference_url_or_path}
                          onChange={(e) =>
                            setEvidenceForm((prev) => ({
                              ...prev,
                              reference_url_or_path: e.target.value,
                            }))
                          }
                          placeholder="https://github.com/... or Career_Vault/Certificates/cert.pdf"
                          className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                        />
                      </label>

                      <label className="block text-xs font-medium text-[var(--text-secondary)]">
                        Excerpt / Verification Notes
                        <textarea
                          rows={2}
                          value={evidenceForm.source_excerpt}
                          onChange={(e) =>
                            setEvidenceForm((prev) => ({ ...prev, source_excerpt: e.target.value }))
                          }
                          placeholder="Concrete metrics, endpoints, commit ref, or credential ID..."
                          className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                        />
                      </label>

                      <div className="flex justify-end">
                        <button
                          type="submit"
                          disabled={savingEvidence}
                          className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
                        >
                          {savingEvidence ? "Saving..." : "Attach Evidence"}
                        </button>
                      </div>
                    </form>
                  )}

                  {selectedDetail.evidence.length === 0 ? (
                    <p className="rounded border border-dashed border-[var(--border-subtle)] p-3 text-xs text-[var(--text-secondary)]">
                      No evidence linked yet. This skill remains marked <strong>Unverified</strong>{" "}
                      until backed by project, certification, or assessment proof.
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {selectedDetail.evidence.map((ev) => {
                        const evBadge = verificationBadgeProps(ev.verification_status);
                        return (
                          <li
                            key={ev.id}
                            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div>
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className="font-semibold text-[var(--text-primary)]">
                                    {ev.title}
                                  </span>
                                  <StatusBadge label={evBadge.label} tone={evBadge.tone} />
                                </div>
                                <p className="mt-0.5 text-[var(--text-secondary)]">
                                  {EVIDENCE_TYPE_LABELS[ev.evidence_type]}
                                  {ev.reference_url_or_path ? ` · ${ev.reference_url_or_path}` : ""}
                                </p>
                                {ev.source_excerpt && (
                                  <p className="mt-1 text-[var(--text-secondary)]">
                                    {ev.source_excerpt}
                                  </p>
                                )}
                              </div>
                              <button
                                type="button"
                                aria-label={`Delete evidence ${ev.title}`}
                                onClick={() => setDeleteEvidenceTargetId(ev.id)}
                                className="rounded p-1 text-[#754B39] hover:bg-[#754B39]/10"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>

                {/* Proficiency Audit History */}
                <div className="space-y-2 border-t border-[var(--border-subtle)] pt-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                    Proficiency Audit History
                  </h3>
                  <ul className="space-y-1.5 text-xs text-[var(--text-secondary)]">
                    {selectedDetail.history.map((h) => (
                      <li key={h.id} className="flex flex-wrap items-center justify-between gap-2">
                        <span>
                          <strong className="font-mono-tabular text-[var(--text-primary)]">
                            {h.previous_level ? `${h.previous_level} -> ${h.new_level}` : h.new_level}
                          </strong>{" "}
                          {h.change_reason ? `· ${h.change_reason}` : ""}
                        </span>
                        <span className="font-mono-tabular">{h.changed_at.slice(0, 10)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      )}

      <ConfirmDialog
        open={deleteSkillTarget !== null}
        title="Delete Skill?"
        description={`Remove "${deleteSkillTarget?.display_name ?? ""}" and all of its linked evidence and proficiency audit history?`}
        confirmLabel="Delete Skill"
        onConfirm={() => void handleConfirmDeleteSkill()}
        onCancel={() => setDeleteSkillTarget(null)}
      />

      <ConfirmDialog
        open={deleteEvidenceTargetId !== null}
        title="Remove Evidence Link?"
        description="Removing verified evidence may downgrade this skill's verification badge."
        confirmLabel="Remove Evidence"
        onConfirm={() => void handleConfirmDeleteEvidence()}
        onCancel={() => setDeleteEvidenceTargetId(null)}
      />
    </div>
  );
}
