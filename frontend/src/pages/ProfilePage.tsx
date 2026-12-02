import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import {
  createEducation,
  deleteEducation,
  fetchProfile,
  saveProfile,
  updateEducation,
  type CandidateProfile,
  type CandidateProfileUpsertPayload,
  type EducationPayload,
  type EducationRecord,
  type EducationStatus,
  type RelocationPreference,
  type ScoreType,
} from "../api/profile";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

interface ProfileFormState {
  full_name: string;
  email: string;
  phone: string;
  linkedin_url: string;
  github_url: string;
  portfolio_url: string;
  current_city: string;
  preferred_locations: string;
  relocation_preference: RelocationPreference;
  target_roles: string;
  career_interests: string;
  preferred_employment_types: string;
  availability: string;
  career_summary: string;
  preferred_industries: string;
  graduation_year: string;
  degree: string;
  branch: string;
  university: string;
  cgpa: string;
  cgpa_scale: string;
  active_backlogs: string;
  work_authorization: string;
}

interface EducationFormState {
  institution: string;
  degree: string;
  branch: string;
  start_year: string;
  end_year: string;
  status: EducationStatus;
  score_type: ScoreType;
  score_value: string;
  score_scale: string;
  notes: string;
}

function profileToForm(profile: CandidateProfile): ProfileFormState {
  return {
    full_name: profile.full_name ?? "",
    email: profile.email ?? "",
    phone: profile.phone ?? "",
    linkedin_url: profile.linkedin_url ?? "",
    github_url: profile.github_url ?? "",
    portfolio_url: profile.portfolio_url ?? "",
    current_city: profile.current_city ?? "",
    preferred_locations: profile.preferred_locations.join(", "),
    relocation_preference: profile.relocation_preference,
    target_roles: profile.target_roles.join(", "),
    career_interests: profile.career_interests.join(", "),
    preferred_employment_types: profile.preferred_employment_types.join(", "),
    availability: profile.availability ?? "",
    career_summary: profile.career_summary ?? "",
    preferred_industries: profile.preferred_industries.join(", "),
    graduation_year: profile.graduation_year ? String(profile.graduation_year) : "",
    degree: profile.degree ?? "",
    branch: profile.branch ?? "",
    university: profile.university ?? "",
    cgpa: profile.cgpa !== null && profile.cgpa !== undefined ? String(profile.cgpa) : "",
    cgpa_scale: String(profile.cgpa_scale ?? 10.0),
    active_backlogs:
      profile.active_backlogs !== null && profile.active_backlogs !== undefined
        ? String(profile.active_backlogs)
        : "",
    work_authorization: profile.work_authorization ?? "",
  };
}

function emptyEduForm(): EducationFormState {
  return {
    institution: "",
    degree: "",
    branch: "",
    start_year: "",
    end_year: "",
    status: "current",
    score_type: "cgpa",
    score_value: "",
    score_scale: "10",
    notes: "",
  };
}

function eduToForm(edu: EducationRecord): EducationFormState {
  return {
    institution: edu.institution,
    degree: edu.degree,
    branch: edu.branch ?? "",
    start_year: String(edu.start_year),
    end_year: edu.end_year !== null ? String(edu.end_year) : "",
    status: edu.status,
    score_type: edu.score_type,
    score_value: edu.score_value !== null ? String(edu.score_value) : "",
    score_scale: edu.score_scale !== null ? String(edu.score_scale) : "10",
    notes: edu.notes ?? "",
  };
}

function splitCsv(raw: string): string[] {
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

function optStr(raw: string): string | null {
  const trimmed = raw.trim();
  return trimmed ? trimmed : null;
}

export function ProfilePage() {
  const [profile, setProfile] = useState<CandidateProfile | null>(null);
  const [education, setEducation] = useState<EducationRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [editingProfile, setEditingProfile] = useState(false);
  const [profileForm, setProfileForm] = useState<ProfileFormState | null>(null);
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);
  const [profileNotice, setProfileNotice] = useState<string | null>(null);

  const [eduModalOpen, setEduModalOpen] = useState(false);
  const [editingEduId, setEditingEduId] = useState<number | null>(null);
  const [eduForm, setEduForm] = useState<EducationFormState>(emptyEduForm());
  const [savingEdu, setSavingEdu] = useState(false);
  const [eduError, setEduError] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<EducationRecord | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const bundle = await fetchProfile();
      setProfile(bundle.profile);
      setEducation(bundle.education);
      setProfileForm(profileToForm(bundle.profile));
      if (!bundle.profile.is_initialized) {
        setEditingProfile(true);
      }
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load candidate profile.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleSaveProfile(e: FormEvent) {
    e.preventDefault();
    if (!profileForm) return;
    setProfileError(null);
    setProfileNotice(null);

    if (!profileForm.full_name.trim()) {
      setProfileError("Full name is required.");
      return;
    }

    const gradYear = profileForm.graduation_year.trim()
      ? Number(profileForm.graduation_year)
      : null;
    const cgpa = profileForm.cgpa.trim() ? Number(profileForm.cgpa) : null;
    const cgpaScale = profileForm.cgpa_scale.trim() ? Number(profileForm.cgpa_scale) : 10.0;
    const backlogs = profileForm.active_backlogs.trim()
      ? Number(profileForm.active_backlogs)
      : null;

    if (gradYear !== null && (Number.isNaN(gradYear) || gradYear < 1980 || gradYear > 2040)) {
      setProfileError("Graduation year must be between 1980 and 2040.");
      return;
    }
    if (cgpa !== null && (Number.isNaN(cgpa) || cgpa < 0 || cgpa > cgpaScale)) {
      setProfileError("CGPA must be between 0 and CGPA scale.");
      return;
    }

    const payload: CandidateProfileUpsertPayload = {
      full_name: profileForm.full_name.trim(),
      email: optStr(profileForm.email),
      phone: optStr(profileForm.phone),
      linkedin_url: optStr(profileForm.linkedin_url),
      github_url: optStr(profileForm.github_url),
      portfolio_url: optStr(profileForm.portfolio_url),
      current_city: optStr(profileForm.current_city),
      preferred_locations: splitCsv(profileForm.preferred_locations),
      relocation_preference: profileForm.relocation_preference,
      target_roles: splitCsv(profileForm.target_roles),
      career_interests: splitCsv(profileForm.career_interests),
      preferred_employment_types: splitCsv(profileForm.preferred_employment_types),
      availability: optStr(profileForm.availability),
      career_summary: optStr(profileForm.career_summary),
      preferred_industries: splitCsv(profileForm.preferred_industries),
      graduation_year: gradYear,
      degree: optStr(profileForm.degree),
      branch: optStr(profileForm.branch),
      university: optStr(profileForm.university),
      cgpa,
      cgpa_scale: cgpaScale,
      active_backlogs: backlogs,
      work_authorization: optStr(profileForm.work_authorization),
    };

    setSavingProfile(true);
    try {
      const updated = await saveProfile(payload);
      setProfile(updated.profile);
      setEducation(updated.education);
      setProfileForm(profileToForm(updated.profile));
      setEditingProfile(false);
      setProfileNotice("Candidate profile saved to SQLite Career Vault.");
    } catch (err) {
      setProfileError(err instanceof Error ? err.message : "Failed to save profile.");
    } finally {
      setSavingProfile(false);
    }
  }

  function openNewEdu() {
    setEditingEduId(null);
    setEduForm(emptyEduForm());
    setEduError(null);
    setEduModalOpen(true);
  }

  function openEditEdu(rec: EducationRecord) {
    setEditingEduId(rec.id);
    setEduForm(eduToForm(rec));
    setEduError(null);
    setEduModalOpen(true);
  }

  async function handleSaveEdu(e: FormEvent) {
    e.preventDefault();
    setEduError(null);

    const startYear = Number(eduForm.start_year);
    const endYear = eduForm.end_year.trim() ? Number(eduForm.end_year) : null;
    if (!eduForm.institution.trim() || !eduForm.degree.trim()) {
      setEduError("Institution and degree are required.");
      return;
    }
    if (Number.isNaN(startYear) || startYear < 1980 || startYear > 2040) {
      setEduError("Start year must be between 1980 and 2040.");
      return;
    }
    if (endYear !== null && (Number.isNaN(endYear) || endYear < startYear)) {
      setEduError("End year cannot be earlier than start year.");
      return;
    }

    const scoreVal = eduForm.score_value.trim() ? Number(eduForm.score_value) : null;
    const scoreScale = eduForm.score_scale.trim() ? Number(eduForm.score_scale) : null;

    const payload: EducationPayload = {
      institution: eduForm.institution.trim(),
      degree: eduForm.degree.trim(),
      branch: optStr(eduForm.branch),
      start_year: startYear,
      end_year: endYear,
      status: eduForm.status,
      score_type: eduForm.score_type,
      score_value: eduForm.score_type === "none" ? null : scoreVal,
      score_scale: eduForm.score_type === "cgpa" ? (scoreScale ?? 10.0) : null,
      notes: optStr(eduForm.notes),
    };

    setSavingEdu(true);
    try {
      if (editingEduId === null) {
        await createEducation(payload);
      } else {
        await updateEducation(editingEduId, payload);
      }
      setEduModalOpen(false);
      await load();
    } catch (err) {
      setEduError(err instanceof Error ? err.message : "Failed to save education record.");
    } finally {
      setSavingEdu(false);
    }
  }

  async function handleConfirmDeleteEdu() {
    if (!deleteTarget) return;
    try {
      await deleteEducation(deleteTarget.id);
      setDeleteTarget(null);
      await load();
    } catch (err) {
      setProfileError(err instanceof Error ? err.message : "Failed to delete education record.");
      setDeleteTarget(null);
    }
  }

  if (loading) return <LoadingState message="Loading Candidate Profile & Education..." />;
  if (loadError) {
    return (
      <ErrorState
        title="Profile Load Failed"
        message={loadError}
        onRetry={() => void load()}
      />
    );
  }
  if (!profile || !profileForm) return null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[var(--text-primary)]">
            Candidate Profile &amp; Career Vault
          </h2>
          <p className="text-sm text-[var(--text-secondary)]">
            Editable source of truth for personal info, career targets, and academic eligibility.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge
            label={profile.is_initialized ? "Profile Saved" : "Onboarding Needed"}
            tone={profile.is_initialized ? "forest" : "earth"}
          />
          {!editingProfile && (
            <button
              type="button"
              onClick={() => {
                setProfileForm(profileToForm(profile));
                setProfileError(null);
                setEditingProfile(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:bg-[var(--accent-forest-hover)]"
            >
              <Pencil className="h-3.5 w-3.5" />
              Edit Profile
            </button>
          )}
        </div>
      </div>

      {profileNotice && (
        <div
          role="status"
          className="rounded-md border border-[#354C3C]/35 bg-[#354C3C]/12 px-3 py-2 text-xs font-medium text-[var(--text-primary)]"
        >
          {profileNotice}
        </div>
      )}

      {profileError && <ErrorState title="Validation / Save Error" message={profileError} />}

      {!profile.is_initialized && !editingProfile && (
        <EmptyState
          title="No candidate profile configured yet"
          description="Complete your profile to record verified education, graduation batch, target roles, and location preferences without hardcoding."
          actionLabel="Set Up Profile"
          onAction={() => setEditingProfile(true)}
        />
      )}

      {editingProfile ? (
        <form
          onSubmit={(e) => void handleSaveProfile(e)}
          className="space-y-5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
        >
          <div>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Personal Information
            </h3>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <FieldInput
                label="Full Name *"
                id="full_name"
                value={profileForm.full_name}
                onChange={(v) => setProfileForm({ ...profileForm, full_name: v })}
                required
              />
              <FieldInput
                label="Email"
                id="email"
                type="email"
                value={profileForm.email}
                onChange={(v) => setProfileForm({ ...profileForm, email: v })}
              />
              <FieldInput
                label="Phone"
                id="phone"
                value={profileForm.phone}
                onChange={(v) => setProfileForm({ ...profileForm, phone: v })}
              />
              <FieldInput
                label="LinkedIn URL"
                id="linkedin_url"
                value={profileForm.linkedin_url}
                onChange={(v) => setProfileForm({ ...profileForm, linkedin_url: v })}
                placeholder="https://linkedin.com/in/..."
              />
              <FieldInput
                label="GitHub URL"
                id="github_url"
                value={profileForm.github_url}
                onChange={(v) => setProfileForm({ ...profileForm, github_url: v })}
                placeholder="https://github.com/..."
              />
              <FieldInput
                label="Portfolio URL"
                id="portfolio_url"
                value={profileForm.portfolio_url}
                onChange={(v) => setProfileForm({ ...profileForm, portfolio_url: v })}
                placeholder="https://..."
              />
              <FieldInput
                label="Current City"
                id="current_city"
                value={profileForm.current_city}
                onChange={(v) => setProfileForm({ ...profileForm, current_city: v })}
              />
              <FieldInput
                label="Preferred Locations (comma-separated)"
                id="preferred_locations"
                value={profileForm.preferred_locations}
                onChange={(v) => setProfileForm({ ...profileForm, preferred_locations: v })}
                placeholder="Delhi NCR, Bengaluru, Remote"
              />
              <div>
                <label
                  htmlFor="relocation_preference"
                  className="block text-xs font-medium text-[var(--text-secondary)]"
                >
                  Relocation Preference
                </label>
                <select
                  id="relocation_preference"
                  value={profileForm.relocation_preference}
                  onChange={(e) =>
                    setProfileForm({
                      ...profileForm,
                      relocation_preference: e.target.value as RelocationPreference,
                    })
                  }
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-sm text-[var(--text-primary)]"
                >
                  <option value="unspecified">Unspecified</option>
                  <option value="open">Open to relocate</option>
                  <option value="flexible">Flexible</option>
                  <option value="no">Not open to relocate</option>
                </select>
              </div>
            </div>
          </div>

          <div className="border-t border-[var(--border-subtle)] pt-4">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Career Targets &amp; Preferences
            </h3>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <FieldInput
                label="Target Roles (comma-separated)"
                id="target_roles"
                value={profileForm.target_roles}
                onChange={(v) => setProfileForm({ ...profileForm, target_roles: v })}
                placeholder="AI/ML Engineer, Backend Developer"
              />
              <FieldInput
                label="Career Interests (comma-separated)"
                id="career_interests"
                value={profileForm.career_interests}
                onChange={(v) => setProfileForm({ ...profileForm, career_interests: v })}
              />
              <FieldInput
                label="Employment Types (comma-separated)"
                id="preferred_employment_types"
                value={profileForm.preferred_employment_types}
                onChange={(v) =>
                  setProfileForm({ ...profileForm, preferred_employment_types: v })
                }
                placeholder="Full-time, Internship"
              />
              <FieldInput
                label="Preferred Industries (comma-separated)"
                id="preferred_industries"
                value={profileForm.preferred_industries}
                onChange={(v) => setProfileForm({ ...profileForm, preferred_industries: v })}
              />
              <FieldInput
                label="Availability"
                id="availability"
                value={profileForm.availability}
                onChange={(v) => setProfileForm({ ...profileForm, availability: v })}
                placeholder="e.g., Immediate Internship / 2027 Full-time"
              />
            </div>
            <div className="mt-3">
              <label
                htmlFor="career_summary"
                className="block text-xs font-medium text-[var(--text-secondary)]"
              >
                Career Summary
              </label>
              <textarea
                id="career_summary"
                rows={3}
                value={profileForm.career_summary}
                onChange={(e) =>
                  setProfileForm({ ...profileForm, career_summary: e.target.value })
                }
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </div>
          </div>

          <div className="border-t border-[var(--border-subtle)] pt-4">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Eligibility Information
            </h3>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <FieldInput
                label="University"
                id="university"
                value={profileForm.university}
                onChange={(v) => setProfileForm({ ...profileForm, university: v })}
              />
              <FieldInput
                label="Degree"
                id="degree"
                value={profileForm.degree}
                onChange={(v) => setProfileForm({ ...profileForm, degree: v })}
                placeholder="B.Tech"
              />
              <FieldInput
                label="Branch / Discipline"
                id="branch"
                value={profileForm.branch}
                onChange={(v) => setProfileForm({ ...profileForm, branch: v })}
              />
              <FieldInput
                label="Graduation Year"
                id="graduation_year"
                type="number"
                value={profileForm.graduation_year}
                onChange={(v) => setProfileForm({ ...profileForm, graduation_year: v })}
              />
              <FieldInput
                label="CGPA"
                id="cgpa"
                type="number"
                step="0.01"
                value={profileForm.cgpa}
                onChange={(v) => setProfileForm({ ...profileForm, cgpa: v })}
              />
              <FieldInput
                label="CGPA Scale"
                id="cgpa_scale"
                type="number"
                step="0.1"
                value={profileForm.cgpa_scale}
                onChange={(v) => setProfileForm({ ...profileForm, cgpa_scale: v })}
              />
              <FieldInput
                label="Active Backlogs"
                id="active_backlogs"
                type="number"
                value={profileForm.active_backlogs}
                onChange={(v) => setProfileForm({ ...profileForm, active_backlogs: v })}
              />
              <FieldInput
                label="Work Authorization"
                id="work_authorization"
                value={profileForm.work_authorization}
                onChange={(v) => setProfileForm({ ...profileForm, work_authorization: v })}
              />
            </div>
          </div>

          <div className="flex justify-end gap-2 border-t border-[var(--border-subtle)] pt-4">
            {profile.is_initialized && (
              <button
                type="button"
                onClick={() => {
                  setProfileForm(profileToForm(profile));
                  setProfileError(null);
                  setEditingProfile(false);
                }}
                className="rounded-md border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)]"
              >
                Cancel
              </button>
            )}
            <button
              type="submit"
              disabled={savingProfile}
              className="rounded-md bg-[var(--accent-forest)] px-4 py-1.5 text-xs font-medium text-[#E9E2D0] hover:bg-[var(--accent-forest-hover)] disabled:opacity-60"
            >
              {savingProfile ? "Saving..." : "Save Profile"}
            </button>
          </div>
        </form>
      ) : (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Personal
            </h3>
            <p className="mt-2 text-base font-semibold text-[var(--text-primary)]">
              {profile.full_name}
            </p>
            <dl className="mt-3 space-y-1.5 text-xs">
              <InfoRow label="Email" value={profile.email} />
              <InfoRow label="City" value={profile.current_city} />
              <InfoRow
                label="Preferred Locations"
                value={profile.preferred_locations.join(", ")}
              />
              <InfoRow label="Relocation" value={profile.relocation_preference} />
            </dl>
          </div>

          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Career Targets
            </h3>
            <dl className="mt-2 space-y-1.5 text-xs">
              <InfoRow label="Target Roles" value={profile.target_roles.join(", ")} />
              <InfoRow label="Interests" value={profile.career_interests.join(", ")} />
              <InfoRow
                label="Employment"
                value={profile.preferred_employment_types.join(", ")}
              />
              <InfoRow label="Availability" value={profile.availability} />
            </dl>
            {profile.career_summary && (
              <p className="mt-3 border-t border-[var(--border-subtle)] pt-2 text-xs text-[var(--text-secondary)]">
                {profile.career_summary}
              </p>
            )}
          </div>

          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Academic Eligibility
            </h3>
            <dl className="mt-2 space-y-1.5 text-xs">
              <InfoRow label="University" value={profile.university} />
              <InfoRow
                label="Degree"
                value={[profile.degree, profile.branch].filter(Boolean).join(" — ")}
              />
              <InfoRow
                label="Graduation Year"
                value={profile.graduation_year ? String(profile.graduation_year) : null}
              />
              <InfoRow
                label="CGPA"
                value={
                  profile.cgpa !== null
                    ? `${profile.cgpa} / ${profile.cgpa_scale}`
                    : null
                }
              />
              <InfoRow
                label="Active Backlogs"
                value={
                  profile.active_backlogs !== null
                    ? String(profile.active_backlogs)
                    : null
                }
              />
              <InfoRow label="Authorization" value={profile.work_authorization} />
            </dl>
          </div>
        </div>
      )}

      {/* Education Section */}
      <section className="space-y-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Education Qualifications ({education.length})
            </h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Maintain all verified degrees and academic records.
            </p>
          </div>
          <button
            type="button"
            onClick={openNewEdu}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:bg-[var(--accent-forest-hover)]"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Education
          </button>
        </div>

        {eduModalOpen && (
          <form
            onSubmit={(e) => void handleSaveEdu(e)}
            className="space-y-3 rounded-md border border-[var(--accent-forest)]/40 bg-[var(--bg-elevated)] p-4"
          >
            <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              {editingEduId === null ? "New Education Record" : "Edit Education Record"}
            </h4>
            {eduError && <ErrorState title="Invalid Education Entry" message={eduError} />}
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <FieldInput
                label="Institution *"
                id="edu_institution"
                value={eduForm.institution}
                onChange={(v) => setEduForm({ ...eduForm, institution: v })}
                required
              />
              <FieldInput
                label="Degree *"
                id="edu_degree"
                value={eduForm.degree}
                onChange={(v) => setEduForm({ ...eduForm, degree: v })}
                required
              />
              <FieldInput
                label="Branch / Department"
                id="edu_branch"
                value={eduForm.branch}
                onChange={(v) => setEduForm({ ...eduForm, branch: v })}
              />
              <FieldInput
                label="Start Year *"
                id="edu_start_year"
                type="number"
                value={eduForm.start_year}
                onChange={(v) => setEduForm({ ...eduForm, start_year: v })}
                required
              />
              <FieldInput
                label="End Year"
                id="edu_end_year"
                type="number"
                value={eduForm.end_year}
                onChange={(v) => setEduForm({ ...eduForm, end_year: v })}
              />
              <div>
                <label
                  htmlFor="edu_status"
                  className="block text-xs font-medium text-[var(--text-secondary)]"
                >
                  Status
                </label>
                <select
                  id="edu_status"
                  value={eduForm.status}
                  onChange={(e) =>
                    setEduForm({ ...eduForm, status: e.target.value as EducationStatus })
                  }
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-sm text-[var(--text-primary)]"
                >
                  <option value="current">Current</option>
                  <option value="completed">Completed</option>
                  <option value="dropped">Dropped</option>
                </select>
              </div>
              <div>
                <label
                  htmlFor="edu_score_type"
                  className="block text-xs font-medium text-[var(--text-secondary)]"
                >
                  Score Type
                </label>
                <select
                  id="edu_score_type"
                  value={eduForm.score_type}
                  onChange={(e) =>
                    setEduForm({ ...eduForm, score_type: e.target.value as ScoreType })
                  }
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-sm text-[var(--text-primary)]"
                >
                  <option value="cgpa">CGPA</option>
                  <option value="percentage">Percentage</option>
                  <option value="none">Not Disclosed</option>
                </select>
              </div>
              {eduForm.score_type !== "none" && (
                <FieldInput
                  label="Score Value"
                  id="edu_score_value"
                  type="number"
                  step="0.01"
                  value={eduForm.score_value}
                  onChange={(v) => setEduForm({ ...eduForm, score_value: v })}
                />
              )}
              {eduForm.score_type === "cgpa" && (
                <FieldInput
                  label="CGPA Scale"
                  id="edu_score_scale"
                  type="number"
                  step="0.1"
                  value={eduForm.score_scale}
                  onChange={(v) => setEduForm({ ...eduForm, score_scale: v })}
                />
              )}
            </div>
            <FieldInput
              label="Notes"
              id="edu_notes"
              value={eduForm.notes}
              onChange={(v) => setEduForm({ ...eduForm, notes: v })}
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEduModalOpen(false)}
                className="rounded-md border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingEdu}
                className="rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:bg-[var(--accent-forest-hover)]"
              >
                {savingEdu ? "Saving..." : "Save Education"}
              </button>
            </div>
          </form>
        )}

        {education.length === 0 ? (
          <EmptyState
            title="No education records yet"
            description="Add your university degree and previous academic qualifications."
          />
        ) : (
          <div className="space-y-2.5">
            {education.map((edu) => (
              <div
                key={edu.id}
                className="flex flex-wrap items-start justify-between gap-3 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3.5"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-[var(--text-primary)]">
                      {edu.degree}
                      {edu.branch ? ` — ${edu.branch}` : ""}
                    </span>
                    <StatusBadge
                      label={edu.status}
                      tone={edu.status === "current" ? "forest" : "sage"}
                    />
                  </div>
                  <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
                    {edu.institution} ·{" "}
                    <span className="font-mono-tabular">
                      {edu.start_year}–{edu.end_year ?? "Present"}
                    </span>
                    {edu.score_value !== null && (
                      <>
                        {" · "}
                        <span className="font-mono-tabular">
                          {edu.score_type === "percentage"
                            ? `${edu.score_value}%`
                            : `${edu.score_value} / ${edu.score_scale ?? 10}`}
                        </span>
                      </>
                    )}
                  </p>
                  {edu.notes && (
                    <p className="mt-1 text-xs text-[var(--text-secondary)]">{edu.notes}</p>
                  )}
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    aria-label={`Edit ${edu.degree}`}
                    onClick={() => openEditEdu(edu)}
                    className="rounded border border-[var(--border-subtle)] p-1.5 text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${edu.degree}`}
                    onClick={() => setDeleteTarget(edu)}
                    className="rounded border border-[#754B39]/40 p-1.5 text-[#754B39] hover:bg-[#754B39]/10"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete Education Record"
        description={`Remove "${deleteTarget?.degree ?? ""}" at "${deleteTarget?.institution ?? ""}"?`}
        confirmLabel="Delete"
        onConfirm={() => void handleConfirmDeleteEdu()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}

interface FieldInputProps {
  label: string;
  id: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  step?: string;
  placeholder?: string;
  required?: boolean;
}

function FieldInput({
  label,
  id,
  value,
  onChange,
  type = "text",
  step,
  placeholder,
  required,
}: FieldInputProps) {
  return (
    <div>
      <label
        htmlFor={id}
        className="block text-xs font-medium text-[var(--text-secondary)]"
      >
        {label}
      </label>
      <input
        id={id}
        type={type}
        step={step}
        value={value}
        required={required}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-sm text-[var(--text-primary)]"
      />
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div className="flex justify-between gap-2">
      <dt className="text-[var(--text-secondary)]">{label}</dt>
      <dd className="text-right font-medium text-[var(--text-primary)]">
        {value && value.trim() ? value : "Not provided"}
      </dd>
    </div>
  );
}
