import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  Ban,
  CalendarClock,
  GitMerge,
  Link2,
  Mail,
  MessageSquarePlus,
  Plus,
  Search,
  UserPlus,
  Users,
} from "lucide-react";
import { fetchCompanies, type CompanyItem } from "../api/companies";
import { fetchJobs, type JobItem } from "../api/jobs";
import {
  browseContacts,
  createContact,
  dismissDuplicateCandidate,
  fetchContactDetail,
  linkContactOpportunity,
  logContactInteraction,
  mergeDuplicateContacts,
  scheduleContactFollowUp,
  unlinkContactOpportunity,
  updateContactStatus,
  updateInteractionNotes,
  type ContactCategory,
  type ContactDetail,
  type ContactSummary,
  type InteractionChannel,
  type InteractionDirection,
  type InteractionType,
  type PreferredChannel,
  type RelationshipStatus,
} from "../api/contacts";
import { OutreachDrafterPanel } from "../components/OutreachDrafterPanel";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

const CATEGORY_LABELS: Record<ContactCategory, string> = {
  recruiter: "Recruiter",
  hiring_manager: "Hiring Manager",
  alumni: "Alumni",
  employee: "Employee",
  referral_contact: "Referral Contact",
  mentor: "Mentor",
  other: "Other Contact",
};

const STATUS_LABELS: { value: RelationshipStatus; label: string }[] = [
  { value: "new", label: "New" },
  { value: "not_contacted", label: "Not Contacted" },
  { value: "contacted", label: "Contacted" },
  { value: "connected", label: "Connected" },
  { value: "responded", label: "Responded" },
  { value: "in_conversation", label: "In Conversation" },
  { value: "referral_discussed", label: "Referral Discussed" },
  { value: "not_interested", label: "Not Interested" },
  { value: "do_not_contact", label: "Do Not Contact" },
  { value: "archived", label: "Archived" },
];

function statusTone(status: string): "forest" | "sage" | "earth" | "charcoal" {
  if (status === "responded" || status === "in_conversation" || status === "referral_discussed") {
    return "forest";
  }
  if (status === "contacted" || status === "connected") return "sage";
  if (status === "do_not_contact" || status === "not_interested") return "earth";
  return "charcoal";
}

export function NetworkingPage() {
  const [searchParams] = useSearchParams();
  const initialContactParam = searchParams.get("contact");
  const initialContactId = initialContactParam ? Number(initialContactParam) || null : null;

  const [contacts, setContacts] = useState<ContactSummary[]>([]);
  const [totalContacts, setTotalContacts] = useState(0);
  const [selectedId, setSelectedId] = useState<number | null>(initialContactId);
  const [detail, setDetail] = useState<ContactDetail | null>(null);
  const [companies, setCompanies] = useState<CompanyItem[]>([]);
  const [jobs, setJobs] = useState<JobItem[]>([]);

  // Filters & search
  const [q, setQ] = useState("");
  const [catFilter, setCatFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [companyFilter, setCompanyFilter] = useState("");
  const [fuFilter, setFuFilter] = useState("");
  const [recentOnly, setRecentOnly] = useState(false);
  const [dncOnly, setDncOnly] = useState(false);
  const [sortBy, setSortBy] = useState("updated_at");
  const [offset, setOffset] = useState(0);

  // Add contact form
  const [showAddForm, setShowAddForm] = useState(false);
  const [fullName, setFullName] = useState("");
  const [currentTitle, setCurrentTitle] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [primaryCompanyId, setPrimaryCompanyId] = useState("");
  const [category, setCategory] = useState<ContactCategory>("recruiter");
  const [email, setEmail] = useState("");
  const [linkedinUrl, setLinkedinUrl] = useState("");
  const [discoverySource, setDiscoverySource] = useState("");
  const [relContext, setRelContext] = useState("");
  const [preferredChannel, setPreferredChannel] = useState<PreferredChannel>("email");

  // Detail interactive forms
  const [linkJobId, setLinkJobId] = useState("");
  const [linkRole, setLinkRole] = useState("");
  const [intChannel, setIntChannel] = useState<InteractionChannel>("email");
  const [intDirection, setIntDirection] = useState<InteractionDirection>("outgoing");
  const [intType, setIntType] = useState<InteractionType>("email_sent");
  const [intSummary, setIntSummary] = useState("");
  const [intNotes, setIntNotes] = useState("");
  const [editingIntId, setEditingIntId] = useState<number | null>(null);
  const [editIntSummary, setEditIntSummary] = useState("");
  const [editIntNotes, setEditIntNotes] = useState("");

  // Follow-up scheduling form
  const [fuTitle, setFuTitle] = useState("");
  const [fuDueDate, setFuDueDate] = useState("");
  const [fuReason, setFuReason] = useState("");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cPage, comps, jobRows] = await Promise.all([
        browseContacts({
          q: q.trim() || undefined,
          category: catFilter || undefined,
          relationship_status: statusFilter || undefined,
          company_id: companyFilter ? Number(companyFilter) : undefined,
          follow_up_filter: fuFilter || undefined,
          recently_contacted_days: recentOnly ? 14 : undefined,
          do_not_contact: dncOnly ? true : undefined,
          sort_by: sortBy,
          sort_order: sortBy === "full_name" || sortBy === "next_follow_up_date" ? "asc" : "desc",
          limit: 15,
          offset,
        }),
        fetchCompanies().catch(() => [] as CompanyItem[]),
        fetchJobs().catch(() => [] as JobItem[]),
      ]);
      setContacts(cPage.items ?? []);
      setTotalContacts(cPage.total ?? 0);
      setCompanies(Array.isArray(comps) ? comps : []);
      setJobs(Array.isArray(jobRows) ? jobRows : []);
      setSelectedId((prev) => {
        if (initialContactId && cPage.items.some((x) => x.id === initialContactId)) {
          return initialContactId;
        }
        if (prev && cPage.items.some((x) => x.id === prev)) return prev;
        return cPage.items[0]?.id ?? null;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load contacts.");
    } finally {
      setLoading(false);
    }
  }, [
    catFilter,
    companyFilter,
    dncOnly,
    fuFilter,
    initialContactId,
    offset,
    q,
    recentOnly,
    sortBy,
    statusFilter,
  ]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  const loadDetail = useCallback(async (cid: number) => {
    try {
      const d = await fetchContactDetail(cid);
      setDetail(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load contact detail.");
    }
  }, []);

  useEffect(() => {
    if (selectedId !== null) {
      void loadDetail(selectedId);
    } else {
      setDetail(null);
    }
  }, [selectedId, loadDetail]);

  const handleCreateContact = async () => {
    if (!fullName.trim()) {
      setError("Contact full name is required.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createContact({
        full_name: fullName.trim(),
        current_title: currentTitle.trim() || null,
        organization_name: organizationName.trim() || null,
        primary_company_id: primaryCompanyId ? Number(primaryCompanyId) : null,
        category,
        email: email.trim() || null,
        linkedin_url: linkedinUrl.trim() || null,
        discovery_source: discoverySource.trim() || null,
        relationship_context: relContext.trim() || null,
        preferred_channel: preferredChannel,
      });
      setShowAddForm(false);
      setFullName("");
      setCurrentTitle("");
      setOrganizationName("");
      setEmail("");
      setLinkedinUrl("");
      setDiscoverySource("");
      setRelContext("");
      setSelectedId(created.id);
      setDetail(created);
      setNotice(
        created.duplicate_candidates.length > 0
          ? `Added '${created.full_name}'. ${created.duplicate_candidates.length} possible duplicate(s) flagged for manual review.`
          : `Added contact '${created.full_name}'.`,
      );
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create contact.");
    } finally {
      setBusy(false);
    }
  };

  const handleStatusChange = async (nextStatus: RelationshipStatus) => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await updateContactStatus(detail.id, { to_status: nextStatus });
      setDetail(updated);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update status.");
    } finally {
      setBusy(false);
    }
  };

  const handleLinkJob = async () => {
    if (!detail || !linkJobId) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await linkContactOpportunity(detail.id, {
        job_id: Number(linkJobId),
        relationship_role: linkRole.trim() || null,
      });
      setDetail(updated);
      setLinkJobId("");
      setLinkRole("");
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not link job.");
    } finally {
      setBusy(false);
    }
  };

  const handleUnlink = async (linkId: number) => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await unlinkContactOpportunity(detail.id, linkId);
      setDetail(updated);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove link.");
    } finally {
      setBusy(false);
    }
  };

  const handleLogInteraction = async () => {
    if (!detail || !intSummary.trim()) {
      setError("Enter a concise summary of the actual interaction.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await logContactInteraction(detail.id, {
        channel: intChannel,
        direction: intDirection,
        interaction_type: intType,
        summary: intSummary.trim(),
        private_notes: intNotes.trim() || null,
      });
      setDetail(updated);
      setIntSummary("");
      setIntNotes("");
      setNotice("Confirmed interaction recorded in timeline.");
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not log interaction.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveIntNotes = async (iid: number) => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await updateInteractionNotes(detail.id, iid, {
        summary: editIntSummary.trim(),
        private_notes: editIntNotes.trim() || null,
        reason: "User edited interaction notes",
      });
      setDetail(updated);
      setEditingIntId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update notes.");
    } finally {
      setBusy(false);
    }
  };

  const handleScheduleFollowUp = async () => {
    if (!detail || !fuTitle.trim() || !fuDueDate) {
      setError("Enter follow-up title and due date.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await scheduleContactFollowUp(detail.id, {
        title: fuTitle.trim(),
        due_date: fuDueDate,
        reason: fuReason.trim() || null,
      });
      setFuTitle("");
      setFuDueDate("");
      setFuReason("");
      await loadDetail(detail.id);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not schedule follow-up.");
    } finally {
      setBusy(false);
    }
  };

  const handleMerge = async (dupId: number) => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const merged = await mergeDuplicateContacts(detail.id, {
        duplicate_contact_id: dupId,
        notes: "Merged manually after reviewing duplicate warning.",
      });
      setDetail(merged);
      setNotice(`Merged Contact #${dupId} into '${merged.full_name}' preserving all history.`);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Merge failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Users className="h-5 w-5 text-[var(--accent-forest)]" />
            <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
              Networking &amp; Recruiter Outreach
            </h1>
          </div>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Manage recruiters, hiring managers, alumni, and referral contacts with chronological
            interaction logs, duplicate review, and shared follow-up tracking.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowAddForm((prev) => !prev)}
          className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3.5 py-2 text-xs font-medium text-white"
        >
          <UserPlus className="h-3.5 w-3.5" />
          {showAddForm ? "Close Form" : "Add Contact"}
        </button>
      </div>

      {error && <ErrorState message={error} />}
      {notice && (
        <div className="rounded border border-emerald-600/30 bg-emerald-500/10 px-3 py-2 text-xs text-[var(--text-primary)]">
          {notice}
        </div>
      )}

      {/* Create Contact Form */}
      {showAddForm && (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
          <h2 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
            New Professional Contact
          </h2>
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Full Name *
              </label>
              <input
                aria-label="Contact Full Name"
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="e.g., Priya Sharma"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Category
              </label>
              <select
                aria-label="Contact Category"
                value={category}
                onChange={(e) => setCategory(e.target.value as ContactCategory)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              >
                {Object.entries(CATEGORY_LABELS).map(([k, lbl]) => (
                  <option key={k} value={k}>
                    {lbl}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Current Title / Role
              </label>
              <input
                aria-label="Contact Title"
                type="text"
                value={currentTitle}
                onChange={(e) => setCurrentTitle(e.target.value)}
                placeholder="e.g., Technical Recruiter"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              />
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Linked Company (Optional)
              </label>
              <select
                aria-label="Linked Company"
                value={primaryCompanyId}
                onChange={(e) => setPrimaryCompanyId(e.target.value)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              >
                <option value="">No company link yet</option>
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Organization Name
              </label>
              <input
                aria-label="Organization Name"
                type="text"
                value={organizationName}
                onChange={(e) => setOrganizationName(e.target.value)}
                placeholder="If not in Companies yet"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Preferred Channel
              </label>
              <select
                aria-label="Preferred Channel"
                value={preferredChannel}
                onChange={(e) => setPreferredChannel(e.target.value as PreferredChannel)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              >
                <option value="email">Email</option>
                <option value="linkedin_message">LinkedIn Message</option>
                <option value="linkedin_connection">LinkedIn Connection</option>
                <option value="phone">Phone</option>
                <option value="in_person">In Person</option>
                <option value="other">Other</option>
              </select>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                Email Address (Optional)
              </label>
              <input
                aria-label="Contact Email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="recruiter@company.com"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                LinkedIn Profile URL (Optional)
              </label>
              <input
                aria-label="LinkedIn URL"
                type="url"
                value={linkedinUrl}
                onChange={(e) => setLinkedinUrl(e.target.value)}
                placeholder="https://www.linkedin.com/in/..."
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                How Discovered (Optional)
              </label>
              <input
                type="text"
                value={discoverySource}
                onChange={(e) => setDiscoverySource(e.target.value)}
                placeholder="e.g., University alumni network"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
              />
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Relationship Context (Factual background only)
            </label>
            <input
              type="text"
              value={relContext}
              onChange={(e) => setRelContext(e.target.value)}
              placeholder="e.g., Recruiting lead for Backend Intern posting — no prior direct conversation"
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            />
          </div>

          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleCreateContact()}
              className="rounded bg-[var(--accent-forest)] px-4 py-1.5 text-xs font-medium text-white"
            >
              Save Contact
            </button>
            <button
              type="button"
              onClick={() => setShowAddForm(false)}
              className="rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs text-[var(--text-secondary)]"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Search & Filter Strip */}
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5 grid gap-2.5 sm:grid-cols-7">
        <div className="sm:col-span-2 relative">
          <Search className="h-3.5 w-3.5 absolute left-2.5 top-2.5 text-[var(--text-secondary)]" />
          <input
            aria-label="Search contacts"
            type="text"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setOffset(0);
            }}
            placeholder="Search name, company, email, notes..."
            className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pl-8 pr-2.5 py-1.5 text-xs"
          />
        </div>
        <select
          aria-label="Filter by Category"
          value={catFilter}
          onChange={(e) => {
            setCatFilter(e.target.value);
            setOffset(0);
          }}
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
        >
          <option value="">All Categories</option>
          {Object.entries(CATEGORY_LABELS).map(([k, lbl]) => (
            <option key={k} value={k}>
              {lbl}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by Company"
          value={companyFilter}
          onChange={(e) => {
            setCompanyFilter(e.target.value);
            setOffset(0);
          }}
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
        >
          <option value="">All Companies</option>
          {companies.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by Status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setOffset(0);
          }}
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
        >
          <option value="">All Statuses</option>
          {STATUS_LABELS.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by Follow-Up"
          value={fuFilter}
          onChange={(e) => {
            setFuFilter(e.target.value);
            setOffset(0);
          }}
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
        >
          <option value="">All Follow-Ups</option>
          <option value="due_or_overdue">Due Today / Overdue</option>
          <option value="overdue">Overdue Only</option>
          <option value="upcoming">Upcoming Only</option>
        </select>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <select
            aria-label="Sort contacts"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
          >
            <option value="updated_at">Recently Updated</option>
            <option value="last_interaction_at">Last Interaction</option>
            <option value="next_follow_up_date">Next Follow-Up</option>
            <option value="full_name">Name (A-Z)</option>
          </select>
          <label className="inline-flex items-center gap-1 text-[11px] whitespace-nowrap text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={recentOnly}
              onChange={(e) => {
                setRecentOnly(e.target.checked);
                setOffset(0);
              }}
            />
            Recent 14d
          </label>
          <label className="inline-flex items-center gap-1 text-[11px] whitespace-nowrap text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={dncOnly}
              onChange={(e) => {
                setDncOnly(e.target.checked);
                setOffset(0);
              }}
            />
            DNC
          </label>
        </div>
      </div>

      {/* Main Split View: Contact List + Detail */}
      {loading && contacts.length === 0 ? (
        <LoadingState message="Loading networking contacts..." />
      ) : contacts.length === 0 ? (
        <EmptyState
          title="No networking contacts match right now"
          description="Add recruiters, hiring managers, alumni, or referral contacts cleanly without fabricating conversations or sending messages automatically."
          actionLabel="Add First Contact"
          onAction={() => setShowAddForm(true)}
        />
      ) : (
        <div className="grid gap-5 xl:grid-cols-12">
          {/* Left Contact List */}
          <div className="xl:col-span-4 space-y-2.5">
            <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
              <span>{totalContacts} contact(s)</span>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - 15))}
                  className="rounded border border-[var(--border-subtle)] px-2 py-0.5 disabled:opacity-50"
                >
                  Prev
                </button>
                <button
                  type="button"
                  disabled={offset + 15 >= totalContacts}
                  onClick={() => setOffset(offset + 15)}
                  className="rounded border border-[var(--border-subtle)] px-2 py-0.5 disabled:opacity-50"
                >
                  Next
                </button>
              </div>
            </div>

            {contacts.map((c) => {
              const active = selectedId === c.id;
              return (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setSelectedId(c.id)}
                  className={`w-full text-left rounded-lg border p-3.5 space-y-1.5 transition-colors ${
                    active
                      ? "border-[var(--accent-forest)] bg-[#354C3C]/5"
                      : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                      {c.full_name}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      <StatusBadge label={CATEGORY_LABELS[c.category]} tone="charcoal" />
                      <StatusBadge
                        label={c.relationship_status.replace(/_/g, " ")}
                        tone={statusTone(c.relationship_status)}
                      />
                    </div>
                  </div>
                  <div className="text-xs text-[var(--text-secondary)]">
                    {c.current_title ?? "Role unspecified"}
                    {c.organization_name ? ` @ ${c.organization_name}` : ""}
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--text-secondary)]">
                    <span>{c.interactions_count} interaction(s)</span>
                    <span>· {c.linked_jobs_count} job(s)</span>
                    {c.next_follow_up_date && <span>· Next FU: {c.next_follow_up_date}</span>}
                    {c.duplicate_candidates_count > 0 && (
                      <span className="text-amber-700 font-medium">
                        · {c.duplicate_candidates_count} dup alert
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Right Contact Detail */}
          <div className="xl:col-span-8">
            {!detail ? (
              <EmptyState
                title="Select a contact"
                description="Choose a contact on the left to view timeline, linked roles, and follow-up controls."
              />
            ) : (
              <div className="space-y-4">
                {/* Summary Header + Lifecycle Controls */}
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
                          {detail.full_name}
                        </h2>
                        <StatusBadge label={CATEGORY_LABELS[detail.category]} tone="charcoal" />
                        <StatusBadge
                          label={detail.relationship_status.replace(/_/g, " ")}
                          tone={statusTone(detail.relationship_status)}
                        />
                        {detail.do_not_contact && <StatusBadge label="DO NOT CONTACT" tone="earth" />}
                      </div>
                      <div className="mt-1 text-xs text-[var(--text-secondary)]">
                        {detail.current_title ?? "Role unspecified"}
                        {detail.organization_name ? ` · ${detail.organization_name}` : ""}
                        {detail.location_or_timezone ? ` · ${detail.location_or_timezone}` : ""}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-3 text-xs text-[var(--text-secondary)]">
                        {detail.email && (
                          <span className="inline-flex items-center gap-1">
                            <Mail className="h-3.5 w-3.5" />
                            {detail.email}
                          </span>
                        )}
                        {detail.linkedin_url && (
                          <span className="inline-flex items-center gap-1">
                            <Link2 className="h-3.5 w-3.5" />
                            {detail.linkedin_url}
                          </span>
                        )}
                      </div>
                    </div>

                    <div>
                      <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                        Relationship Lifecycle
                      </label>
                      <select
                        aria-label="Contact Relationship Status"
                        value={detail.relationship_status}
                        onChange={(e) =>
                          void handleStatusChange(e.target.value as RelationshipStatus)
                        }
                        className="mt-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
                      >
                        {STATUS_LABELS.map((s) => (
                          <option key={s.value} value={s.value}>
                            {s.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {detail.relationship_context && (
                    <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-xs text-[var(--text-primary)]">
                      <strong>Relationship Context:</strong> {detail.relationship_context}
                    </div>
                  )}

                  {detail.do_not_contact && (
                    <div className="flex items-center gap-2 rounded border border-[#A25C43]/40 bg-[#A25C43]/10 p-2.5 text-xs text-[#A25C43]">
                      <Ban className="h-4 w-4 shrink-0" />
                      <span>
                        <strong>Do Not Contact active:</strong> Outgoing follow-ups and outreach logging
                        are blocked until status is manually changed.
                      </span>
                    </div>
                  )}

                  {detail.recent_contact_warning && (
                    <div className="flex items-center gap-2 rounded border border-amber-600/40 bg-amber-500/10 p-2.5 text-xs text-[var(--text-primary)]">
                      <AlertTriangle className="h-4 w-4 shrink-0 text-amber-700" />
                      <span>{detail.recent_contact_warning}</span>
                    </div>
                  )}
                </div>

                {/* Duplicate Review Panel */}
                {detail.duplicate_candidates.length > 0 && (
                  <div className="rounded-lg border-2 border-amber-600/40 bg-amber-500/10 p-4 space-y-2.5">
                    <div className="flex items-center gap-2 text-xs font-semibold text-[var(--text-primary)]">
                      <GitMerge className="h-4 w-4 text-amber-700" />
                      Possible Duplicate Contact(s) Flagged (Never Silently Merged)
                    </div>
                    {detail.duplicate_candidates.map((dc) => (
                      <div
                        key={dc.contact_id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 text-xs"
                      >
                        <div>
                          <div className="font-medium text-[var(--text-primary)]">
                            #{dc.contact_id} {dc.full_name} ({dc.organization_name ?? "No org"})
                          </div>
                          <div className="text-[11px] text-[var(--text-secondary)]">
                            {dc.match_reasons.join(" · ")}
                          </div>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleMerge(dc.contact_id)}
                            className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-[11px] font-medium text-white"
                          >
                            Merge Into #{detail.id}
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              void dismissDuplicateCandidate(detail.id, dc.contact_id).then(() =>
                                loadDetail(detail.id),
                              )
                            }
                            className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-secondary)]"
                          >
                            Different Person
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Linked Opportunities */}
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                  <div className="text-xs font-semibold text-[var(--text-primary)]">
                    Linked Companies &amp; Jobs ({detail.opportunity_links.length})
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {detail.opportunity_links.map((lk) => (
                      <div
                        key={lk.id}
                        className="inline-flex items-center gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
                      >
                        <span>
                          {lk.job_title ? `${lk.job_title}` : ""}
                          {lk.company_name ? ` (${lk.company_name})` : ""}
                          {lk.relationship_role ? ` · ${lk.relationship_role}` : ""}
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleUnlink(lk.id)}
                          className="text-[11px] text-[#A25C43] hover:underline"
                        >
                          Remove
                        </button>
                      </div>
                    ))}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <select
                      aria-label="Link Job to Contact"
                      value={linkJobId}
                      onChange={(e) => setLinkJobId(e.target.value)}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
                    >
                      <option value="">Select job to associate...</option>
                      {jobs.map((j) => (
                        <option key={j.id} value={j.id}>
                          {j.title} ({j.company_name ?? "Unknown"})
                        </option>
                      ))}
                    </select>
                    <input
                      type="text"
                      value={linkRole}
                      onChange={(e) => setLinkRole(e.target.value)}
                      placeholder="Role (e.g., Recruiter for team)"
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
                    />
                    <button
                      type="button"
                      disabled={!linkJobId || busy}
                      onClick={() => void handleLinkJob()}
                      className="inline-flex items-center gap-1 rounded border border-[var(--accent-forest)] px-2.5 py-1 text-xs text-[var(--accent-forest)]"
                    >
                      <Plus className="h-3 w-3" />
                      Link Job
                    </button>
                  </div>
                </div>

                {/* Log Confirmed Interaction + Timeline */}
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[var(--text-primary)]">
                    <MessageSquarePlus className="h-4 w-4 text-[var(--accent-forest)]" />
                    Log Confirmed Interaction (Never Auto-Logged from Drafts)
                  </div>
                  <div className="grid gap-2 sm:grid-cols-3">
                    <select
                      aria-label="Interaction Channel"
                      value={intChannel}
                      onChange={(e) => setIntChannel(e.target.value as InteractionChannel)}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
                    >
                      <option value="email">Email</option>
                      <option value="linkedin_message">LinkedIn Message</option>
                      <option value="linkedin_connection">LinkedIn Connection</option>
                      <option value="phone">Phone</option>
                      <option value="meeting">Meeting</option>
                      <option value="other">Other</option>
                    </select>
                    <select
                      aria-label="Interaction Direction"
                      value={intDirection}
                      onChange={(e) => setIntDirection(e.target.value as InteractionDirection)}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
                    >
                      <option value="outgoing">Outgoing (I sent / reached out)</option>
                      <option value="incoming">Incoming (They replied)</option>
                      <option value="bidirectional">Two-Way Conversation</option>
                    </select>
                    <select
                      aria-label="Interaction Type"
                      value={intType}
                      onChange={(e) => setIntType(e.target.value as InteractionType)}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
                    >
                      <option value="email_sent">Email Sent</option>
                      <option value="email_received">Email Received</option>
                      <option value="linkedin_message_sent">LinkedIn Message Sent</option>
                      <option value="linkedin_response_received">LinkedIn Response</option>
                      <option value="connection_request">Connection Request</option>
                      <option value="phone_call">Phone Call</option>
                      <option value="meeting">Meeting</option>
                      <option value="referral_discussion">Referral Discussion</option>
                      <option value="interview_conversation">Interview Conversation</option>
                      <option value="follow_up">Follow-Up</option>
                    </select>
                  </div>
                  <input
                    aria-label="Interaction Summary"
                    type="text"
                    value={intSummary}
                    onChange={(e) => setIntSummary(e.target.value)}
                    placeholder="Concise summary of actual conversation or message..."
                    className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
                  />
                  <textarea
                    aria-label="Interaction Private Notes"
                    rows={2}
                    value={intNotes}
                    onChange={(e) => setIntNotes(e.target.value)}
                    placeholder="Private notes / key takeaways..."
                    className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2 text-xs"
                  />
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleLogInteraction()}
                    className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
                  >
                    Record Interaction
                  </button>

                  {/* Timeline List */}
                  <div className="space-y-2 pt-2 border-t border-[var(--border-subtle)]">
                    <div className="text-xs font-semibold text-[var(--text-primary)]">
                      Chronological Interaction Timeline ({detail.interactions.length})
                    </div>
                    {detail.interactions.length === 0 ? (
                      <div className="text-xs text-[var(--text-secondary)] italic">
                        No confirmed interactions logged yet.
                      </div>
                    ) : (
                      detail.interactions.map((it) => (
                        <div
                          key={it.id}
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-1 text-xs"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <StatusBadge label={it.direction} tone="sage" />
                              <StatusBadge label={it.interaction_type.replace(/_/g, " ")} tone="charcoal" />
                              <span className="font-medium text-[var(--text-primary)]">
                                {it.summary}
                              </span>
                            </div>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingIntId(it.id);
                                setEditIntSummary(it.summary);
                                setEditIntNotes(it.private_notes ?? "");
                              }}
                              className="text-[11px] text-[var(--accent-forest)] underline"
                            >
                              Edit Notes
                            </button>
                          </div>
                          {it.private_notes && (
                            <div className="text-[11px] text-[var(--text-secondary)] whitespace-pre-wrap">
                              {it.private_notes}
                            </div>
                          )}
                          <div className="text-[11px] text-[var(--text-secondary)]">
                            {it.interaction_at.slice(0, 16).replace("T", " ")} UTC
                            {it.is_edited ? ` · edited (${it.audit_logs.length} audit entry)` : ""}
                          </div>
                          {editingIntId === it.id && (
                            <div className="mt-2 space-y-1.5 rounded border border-[var(--accent-forest)]/40 bg-[var(--bg-surface)] p-2">
                              <input
                                type="text"
                                value={editIntSummary}
                                onChange={(e) => setEditIntSummary(e.target.value)}
                                className="w-full rounded border border-[var(--border-subtle)] px-2 py-1 text-xs"
                              />
                              <textarea
                                rows={2}
                                value={editIntNotes}
                                onChange={(e) => setEditIntNotes(e.target.value)}
                                className="w-full rounded border border-[var(--border-subtle)] px-2 py-1 text-xs"
                              />
                              <div className="flex gap-2">
                                <button
                                  type="button"
                                  onClick={() => void handleSaveIntNotes(it.id)}
                                  className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-[11px] text-white"
                                >
                                  Save Audit Edit
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setEditingIntId(null)}
                                  className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px]"
                                >
                                  Cancel
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                </div>

                {/* Follow-Up Scheduler Integrated With P2.09 follow_ups */}
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[var(--text-primary)]">
                    <CalendarClock className="h-4 w-4 text-[var(--accent-forest)]" />
                    Contact Follow-Ups (Synced with /follow-ups Queue)
                  </div>
                  <div className="grid gap-2 sm:grid-cols-3">
                    <input
                      aria-label="Follow-up Title"
                      type="text"
                      value={fuTitle}
                      onChange={(e) => setFuTitle(e.target.value)}
                      placeholder="Follow-up reminder title..."
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
                    />
                    <input
                      aria-label="Follow-up Due Date"
                      type="date"
                      value={fuDueDate}
                      onChange={(e) => setFuDueDate(e.target.value)}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
                    />
                    <button
                      type="button"
                      disabled={busy || detail.do_not_contact}
                      onClick={() => void handleScheduleFollowUp()}
                      className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                    >
                      Schedule Follow-Up
                    </button>
                  </div>
                  <input
                    type="text"
                    value={fuReason}
                    onChange={(e) => setFuReason(e.target.value)}
                    placeholder="Reason / context for follow-up..."
                    className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
                  />
                  {detail.follow_ups.length > 0 && (
                    <div className="space-y-1.5">
                      {detail.follow_ups.map((fu) => (
                        <div
                          key={fu.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs"
                        >
                          <span>
                            <strong>{fu.title}</strong> · Due {fu.effective_due_date}
                          </span>
                          <StatusBadge
                            label={fu.display_bucket.replace(/_/g, " ")}
                            tone={fu.display_bucket === "overdue" ? "earth" : fu.display_bucket === "completed" ? "forest" : "sage"}
                          />
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* P10.02 Truthful Personalized Outreach & Follow-Up Drafter */}
                <OutreachDrafterPanel
                  contact={detail}
                  jobs={jobs}
                  onContactUpdated={(updated) => {
                    setDetail(updated);
                    void loadList();
                  }}
                />
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
