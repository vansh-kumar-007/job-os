import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { FolderGit2, MessageSquareCode, RefreshCw, Sparkles } from "lucide-react";
import { fetchJobs, type JobItem } from "../api/jobs";
import {
  fetchPortfolioProjectsForDeepDive,
  fetchProjectDeepDiveDetail,
  generateProjectDeepDive,
  type PortfolioProjectOverview,
  type ProjectDeepDiveDetail,
} from "../api/projectDeepDives";
import { MockInterviewRunner, type MockInterviewView } from "../components/MockInterviewRunner";
import { ProjectDeepDiveEditor } from "../components/ProjectDeepDiveEditor";
import { WeakTopicsPanel } from "../components/WeakTopicsPanel";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

type InterviewTab = "deep_dives" | MockInterviewView | "weak_topics";

export function InterviewsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialRepoParam = searchParams.get("repo");
  const initialRepoId = initialRepoParam ? Number(initialRepoParam) || null : null;
  const initialTabParam = searchParams.get("tab");
  const initialTab: InterviewTab =
    initialTabParam === "setup" ||
    initialTabParam === "active" ||
    initialTabParam === "history" ||
    initialTabParam === "weak_topics"
      ? initialTabParam
      : "deep_dives";

  const [activeTab, setActiveTab] = useState<InterviewTab>(initialTab);

  const [projects, setProjects] = useState<PortfolioProjectOverview[]>([]);
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<number | null>(initialRepoId);
  const [selectedJobId, setSelectedJobId] = useState<string>("");
  const [useLocalOllama, setUseLocalOllama] = useState(false);

  const [activeDeepDive, setActiveDeepDive] = useState<ProjectDeepDiveDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projRows, jobRows] = await Promise.all([
        fetchPortfolioProjectsForDeepDive(),
        fetchJobs().catch(() => [] as JobItem[]),
      ]);
      const safeProjects = Array.isArray(projRows) ? projRows : [];
      setProjects(safeProjects);
      setJobs(Array.isArray(jobRows) ? jobRows : []);
      if (safeProjects.length > 0) {
        setSelectedRepoId((prev) => {
          if (initialRepoId && safeProjects.some((p) => p.repository_id === initialRepoId)) {
            return initialRepoId;
          }
          if (prev && safeProjects.some((p) => p.repository_id === prev)) {
            return prev;
          }
          return safeProjects[0].repository_id;
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load portfolio projects.");
    } finally {
      setLoading(false);
    }
  }, [initialRepoId]);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  const selectedProject = useMemo(
    () =>
      projects.find((p) => p.repository_id === selectedRepoId) ?? projects[0] ?? null,
    [projects, selectedRepoId],
  );

  // Auto-load latest deep-dive whenever selected project changes
  useEffect(() => {
    if (!selectedProject?.latest_deep_dive_id) {
      setActiveDeepDive(null);
      return;
    }
    const ddId = selectedProject.latest_deep_dive_id;
    let cancelled = false;
    fetchProjectDeepDiveDetail(ddId)
      .then((detail) => {
        if (!cancelled) setActiveDeepDive(detail);
      })
      .catch(() => {
        if (!cancelled) setActiveDeepDive(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedProject?.latest_deep_dive_id]);

  const handleSelectProject = (repoId: number) => {
    setSelectedRepoId(repoId);
    const next = new URLSearchParams(searchParams);
    next.set("repo", String(repoId));
    setSearchParams(next, { replace: true });
  };

  const handleGenerate = async () => {
    if (!selectedProject) return;
    setGenerating(true);
    setError(null);
    try {
      const created = await generateProjectDeepDive({
        repository_id: selectedProject.repository_id,
        job_id: selectedJobId ? Number(selectedJobId) : null,
        use_local_ollama: useLocalOllama,
        supersede_existing_approved: true,
      });
      setActiveDeepDive(created);
      await loadProjects();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate project deep-dive.");
    } finally {
      setGenerating(false);
    }
  };

  if (loading) return <LoadingState message="Loading portfolio projects for interview prep..." />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <MessageSquareCode className="h-5 w-5 text-[var(--accent-forest)]" />
            <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
              Interview Center — Project Deep-Dive Builder &amp; Mock Interviewer
            </h1>
          </div>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Generate evidence-backed 30s/2m project walkthroughs and practice strict
            1-question-at-a-time mock interviews across DSA, Python, SQL, ML, Technical, HR, and Project modes.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadProjects()}
          className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)]"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Projects
        </button>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-[var(--border-subtle)] pb-2.5">
        {(
          [
            { id: "deep_dives", label: "Project Deep-Dives" },
            { id: "setup", label: "Start Mock Interview" },
            { id: "active", label: "Active Interview" },
            { id: "history", label: "Interview History" },
            { id: "weak_topics", label: "Performance & Weak Topics" },
          ] as { id: InterviewTab; label: string }[]
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === tab.id
                ? "bg-[var(--accent-forest)] text-white"
                : "border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)]"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {error && <ErrorState message={error} />}

      {activeTab === "weak_topics" ? (
        <WeakTopicsPanel />
      ) : activeTab !== "deep_dives" ? (
        <MockInterviewRunner
          view={activeTab}
          onChangeView={(next) => setActiveTab(next)}
          jobs={jobs}
          projects={projects}
        />
      ) : projects.length === 0 ? (
        <div className="space-y-3">
          <EmptyState
            title="No GitHub portfolio projects imported yet"
            description="Discover and analyze repositories in the GitHub Projects view before creating interview deep-dives."
          />
          <Link
            to="/projects"
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
          >
            <FolderGit2 className="h-3.5 w-3.5" />
            Go to GitHub Projects
          </Link>
        </div>
      ) : (
        <div className="grid gap-5 xl:grid-cols-12">
          {/* Left Portfolio Project Selector */}
          <div className="xl:col-span-4 space-y-3">
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
              <div className="text-xs font-semibold text-[var(--text-primary)]">
                Deep-Dive Generation Options
              </div>
              <div>
                <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                  Optional Job / Role Emphasis (adjusts question focus without inventing facts)
                </label>
                <select
                  aria-label="Optional Job Emphasis Selector"
                  value={selectedJobId}
                  onChange={(e) => setSelectedJobId(e.target.value)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
                >
                  <option value="">General Reusable Deep-Dive</option>
                  {jobs.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.title} ({j.company_name ?? "Unknown"})
                    </option>
                  ))}
                </select>
              </div>

              <label className="flex items-center gap-2 text-xs text-[var(--text-secondary)]">
                <input
                  type="checkbox"
                  checked={useLocalOllama}
                  onChange={(e) => setUseLocalOllama(e.target.checked)}
                />
                Optional local Ollama speech polish (fallback deterministic if unavailable)
              </label>

              <button
                type="button"
                disabled={generating || !selectedProject}
                onClick={() => void handleGenerate()}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-2 text-xs font-medium text-white disabled:opacity-60"
              >
                <Sparkles className="h-3.5 w-3.5" />
                {generating
                  ? "Building Verified Deep-Dive..."
                  : activeDeepDive
                    ? "Generate New Deep-Dive Version"
                    : "Generate Project Deep-Dive"}
              </button>
            </div>

            <div className="space-y-2">
              {projects.map((p) => {
                const isSelected = selectedProject?.repository_id === p.repository_id;
                return (
                  <button
                    key={p.repository_id}
                    type="button"
                    onClick={() => handleSelectProject(p.repository_id)}
                    className={`w-full text-left rounded-lg border p-3.5 space-y-1.5 transition-colors ${
                      isSelected
                        ? "border-[var(--accent-forest)] bg-[#354C3C]/5"
                        : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                        {p.name}
                      </span>
                      <div className="flex flex-wrap gap-1">
                        <StatusBadge
                          label={p.has_analysis_snapshot ? `Snap v${p.snapshot_version}` : "Unanalyzed"}
                          tone={p.has_analysis_snapshot ? "forest" : "earth"}
                        />
                        {p.latest_deep_dive_status && (
                          <StatusBadge
                            label={`DD v${p.latest_deep_dive_version}`}
                            tone={p.latest_deep_dive_is_stale ? "earth" : "sage"}
                          />
                        )}
                      </div>
                    </div>
                    <div className="text-[11px] text-[var(--text-secondary)]">
                      {p.primary_language ?? "Mixed"} · Clone: {p.clone_status} · Ownership:{" "}
                      {p.ownership_type} · {p.verified_skills_count} verified skill(s)
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right Deep-Dive Editor */}
          <div className="xl:col-span-8">
            {activeDeepDive ? (
              <ProjectDeepDiveEditor
                detail={activeDeepDive}
                onUpdated={(next) => {
                  setActiveDeepDive(next);
                  void loadProjects();
                }}
                onSelectVersion={(ddId) =>
                  void fetchProjectDeepDiveDetail(ddId).then(setActiveDeepDive)
                }
                onRegenerateConfirmed={handleGenerate}
              />
            ) : (
              <EmptyState
                title={`No deep-dive generated yet for ${selectedProject?.name ?? "project"}`}
                description="Click 'Generate Project Deep-Dive' on the left to build a strictly evidence-backed 30s pitch, 2m walkthrough, Mermaid architecture, and technical trade-off Q&As."
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
