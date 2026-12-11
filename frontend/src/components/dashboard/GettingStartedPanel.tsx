import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { DashboardOnboardingChecklistResponse, OnboardingImportance, OnboardingStatus } from "../../api/insights";
import { StatusBadge } from "../StatusBadge";

interface GettingStartedPanelProps {
  onboarding: DashboardOnboardingChecklistResponse | null;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
}

const IMPORTANCE_LABELS: Record<OnboardingImportance, { label: string; tone: "forest" | "sage" | "charcoal" | "earth" }> = {
  essential: { label: "Essential", tone: "forest" },
  essential_when_applying: { label: "Essential When Applying", tone: "earth" },
  recommended: { label: "Recommended", tone: "sage" },
  optional: { label: "Optional", tone: "charcoal" },
  ongoing_maintenance: { label: "Ongoing Maintenance", tone: "sage" },
};

const STATUS_LABELS: Record<OnboardingStatus, { label: string; tone: "forest" | "sage" | "charcoal" | "earth" }> = {
  complete: { label: "Complete", tone: "forest" },
  in_progress: { label: "In Progress", tone: "sage" },
  not_started: { label: "Not Started", tone: "charcoal" },
  blocked_manual: { label: "Manual Prerequisite", tone: "earth" },
  not_applicable: { label: "Not Applicable", tone: "charcoal" },
};

export function GettingStartedPanel({
  onboarding,
  loading,
  error,
  onRetry,
}: GettingStartedPanelProps) {
  const [expanded, setExpanded] = useState(true);
  const [onlyPending, setOnlyPending] = useState(false);

  if (!onboarding && !loading && !error) {
    return null;
  }

  const visibleItems = onboarding
    ? onlyPending
      ? onboarding.items.filter((it) => it.status !== "complete")
      : onboarding.items
    : [];

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((v) => !v)}
          className="flex items-center gap-2 text-left"
        >
          {expanded ? (
            <ChevronDown className="h-4 w-4 text-[var(--text-secondary)]" />
          ) : (
            <ChevronRight className="h-4 w-4 text-[var(--text-secondary)]" />
          )}
          <div>
            <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              Getting Started with JOB OS
            </h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Step-by-step setup in dependency order derived strictly from your local SQLite vault and installed tools.
            </p>
          </div>
        </button>

        {onboarding && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <StatusBadge
              label={`${onboarding.completed_count}/${onboarding.total_steps} Complete`}
              tone={onboarding.completed_count === onboarding.total_steps ? "forest" : "sage"}
            />
            <StatusBadge
              label={`${onboarding.essential_completed_count}/${onboarding.essential_total_count} Essential`}
              tone="forest"
            />
            {!onboarding.p701_bundle_cached && (
              <StatusBadge label="P7.01 TeX Bundle Warm-Up Pending" tone="earth" />
            )}
            <button
              type="button"
              onClick={() => setOnlyPending((v) => !v)}
              className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
            >
              {onlyPending ? "Show All 17 Steps" : "Show Incomplete Only"}
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="flex items-center justify-between rounded border border-[#754B39]/40 bg-[var(--bg-canvas)] px-3 py-2 text-xs">
          <span className="text-[#754B39]">{error}</span>
          {onRetry && (
            <button type="button" onClick={onRetry} className="underline text-[#354C3C]">
              Retry Checklist
            </button>
          )}
        </div>
      )}

      {expanded && onboarding && (
        <div className="space-y-2 pt-1">
          {onboarding.empty_career_vault && (
            <div className="rounded-md border border-[#354C3C]/30 bg-[var(--bg-canvas)] px-3 py-2 text-xs text-[var(--text-primary)]">
              <strong>Fresh Vault Detected:</strong> Metrics below are <code className="font-mono-tabular">0</code> because your database holds zero career records yet. Start with{" "}
              <Link to="/profile" className="font-semibold text-[#354C3C] underline">
                Step 1: Complete Candidate Profile
              </Link>{" "}
              — never worry, nothing is broken!
            </div>
          )}

          <div className="grid gap-2 md:grid-cols-2">
            {visibleItems.map((item) => {
              const imp = IMPORTANCE_LABELS[item.importance];
              const st = STATUS_LABELS[item.status];
              return (
                <div
                  key={item.key}
                  className="flex flex-col justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="font-semibold text-[var(--text-primary)]">
                        {item.step_number}. {item.title}
                      </span>
                      <div className="flex flex-wrap gap-1">
                        <StatusBadge label={imp.label} tone={imp.tone} />
                        <StatusBadge label={st.label} tone={st.tone} />
                      </div>
                    </div>
                    <p className="text-[11px] text-[var(--text-secondary)]">{item.description}</p>
                    <p className="text-[11px] font-medium text-[var(--text-primary)]">{item.status_detail}</p>
                  </div>
                  <div className="flex justify-end">
                    <Link
                      to={item.route_path}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-[11px] font-medium text-[#354C3C] hover:bg-[#354C3C] hover:text-[#E9E2D0] transition"
                    >
                      {item.action_label} →
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}
