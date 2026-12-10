import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { GraduationCap } from "lucide-react";
import {
  fetchLearningTracks,
  type LearningTrackDetail,
} from "../api/learningTracks";
import { StatusBadge } from "./StatusBadge";

export function JobLearningTracksPanel({ jobId }: { jobId: number }) {
  const [tracks, setTracks] = useState<LearningTrackDetail[]>([]);

  const load = useCallback(async () => {
    try {
      const rows = await fetchLearningTracks({ jobId });
      setTracks(Array.isArray(rows) ? rows : []);
    } catch {
      setTracks([]);
    }
  }, [jobId]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <GraduationCap className="h-4 w-4 text-[var(--accent-forest)]" />
          <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
            Shared Learning Tracks Linked to This Job
          </h2>
        </div>
        <Link
          to="/learning?tab=tracks"
          className="rounded border border-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-[var(--accent-forest)] hover:bg-[var(--accent-forest)]/10"
        >
          Open Learning Hub
        </Link>
      </div>

      {tracks.length === 0 ? (
        <p className="text-xs text-[var(--text-secondary)]">
          No shared skill tracks are linked to this job yet. Run Cross-Job Skill Gap Aggregation in
          the Learning Hub to link recurring missing skills to deduplicated study tracks.
        </p>
      ) : (
        <div className="grid gap-2.5 md:grid-cols-2">
          {tracks.map((track) => (
            <div
              key={track.id}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-1.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Link
                  to={`/learning?tab=tracks&track=${track.id}`}
                  className="font-semibold text-[var(--accent-forest)] hover:underline"
                >
                  {track.title}
                </Link>
                <StatusBadge
                  label={track.status.replace("_", " ")}
                  tone={track.status === "completed" ? "forest" : "sage"}
                />
              </div>
              <div className="text-[11px] text-[var(--text-secondary)]">
                Target: {track.target_level} · Progress: {track.completed_modules_count}/
                {track.total_modules_count} modules ({track.progress_pct.toFixed(0)}%) · Shared
                across {track.linked_jobs.length} job(s)
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
