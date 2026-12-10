import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { GraduationCap } from "lucide-react";
import { createOrReuseSharedTrack, type TargetLevel } from "../api/learningTracks";
import type { SkillGapItem } from "../api/skillGaps";
import { SharedTracksSection } from "../components/SharedTracksSection";
import { SkillGapAnalysisSection } from "../components/SkillGapAnalysisSection";

type LearningTab = "gaps" | "tracks";

function resolveTargetLevel(expectedLevel: string | null): TargetLevel {
  if (
    expectedLevel === "L1" ||
    expectedLevel === "L2" ||
    expectedLevel === "L3" ||
    expectedLevel === "L4" ||
    expectedLevel === "L5"
  ) {
    return expectedLevel;
  }
  return "L3";
}

export function LearningPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = searchParams.get("tab") === "tracks" ? "tracks" : "gaps";
  const initialTrackParam = searchParams.get("track");
  const initialTrackId = initialTrackParam ? Number(initialTrackParam) || null : null;

  const [activeTab, setActiveTab] = useState<LearningTab>(initialTab);
  const [selectedTrackId, setSelectedTrackId] = useState<number | null>(initialTrackId);
  const [trackBanner, setTrackBanner] = useState<string | null>(null);
  const [trackError, setTrackError] = useState<string | null>(null);
  const [tracksRefreshSignal, setTracksRefreshSignal] = useState(0);

  const selectTab = (tab: LearningTab) => {
    setActiveTab(tab);
    const next = new URLSearchParams(searchParams);
    next.set("tab", tab);
    if (tab !== "tracks") next.delete("track");
    setSearchParams(next, { replace: true });
  };

  const handleCreateTrackFromGap = async (gapItem: SkillGapItem) => {
    setTrackError(null);
    setTrackBanner(null);
    try {
      const detail = await createOrReuseSharedTrack({
        gap_item_id: gapItem.id,
        canonical_key: gapItem.canonical_key,
        display_name: gapItem.display_name,
        target_level: resolveTargetLevel(gapItem.expected_level),
      });
      setSelectedTrackId(detail.id);
      setTracksRefreshSignal((prev) => prev + 1);
      setTrackBanner(
        detail.reused_existing_track
          ? `Reused existing shared track "${detail.title}" and linked ${detail.linked_jobs.length} job(s) without duplicating study material.`
          : `Created shared learning track "${detail.title}" linked to ${detail.linked_jobs.length} matching job(s).`,
      );
      const next = new URLSearchParams(searchParams);
      next.set("tab", "tracks");
      next.set("track", String(detail.id));
      setSearchParams(next, { replace: true });
      setActiveTab("tracks");
    } catch (err) {
      setTrackError(
        err instanceof Error
          ? err.message
          : "Could not create or reuse shared learning track.",
      );
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <GraduationCap className="h-5 w-5 text-[var(--accent-forest)]" />
            <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
              Learning Plans &amp; Skill Gap Center
            </h1>
          </div>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Aggregate recurring skill gaps across your target jobs and convert verified gaps into
            reusable learning plans without duplicating study tracks.
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Learning Hub Views"
          className="inline-flex rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "gaps"}
            onClick={() => selectTab("gaps")}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === "gaps"
                ? "bg-[var(--accent-forest)] text-white"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            Skill Gap Aggregator
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "tracks"}
            onClick={() => selectTab("tracks")}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === "tracks"
                ? "bg-[var(--accent-forest)] text-white"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            Shared Learning Tracks
          </button>
        </div>
      </div>

      {trackError && (
        <div className="rounded-md border border-red-700/35 bg-red-700/10 px-3 py-2 text-xs text-red-700 dark:text-red-300">
          {trackError}
        </div>
      )}

      {activeTab === "gaps" ? (
        <SkillGapAnalysisSection
          onSelectCreateTrack={(gap) => void handleCreateTrackFromGap(gap)}
        />
      ) : (
        <SharedTracksSection
          initialSelectedTrackId={selectedTrackId}
          externalTrackBanner={trackBanner}
          onDismissBanner={() => setTrackBanner(null)}
          refreshSignal={tracksRefreshSignal}
        />
      )}
    </div>
  );
}
