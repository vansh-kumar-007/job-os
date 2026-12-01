import { useNavigate } from "react-router-dom";
import type { NavItem } from "../navigation";
import { StatusBadge } from "../components/StatusBadge";

interface ModuleRoadmapPageProps {
  item: NavItem;
}

export function ModuleRoadmapPage({ item }: ModuleRoadmapPageProps) {
  const navigate = useNavigate();

  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            {item.label}
          </h2>
          <StatusBadge label={`Planned · ${item.phaseLabel}`} tone="earth" />
        </div>
        <p className="mt-2 text-sm text-[var(--text-secondary)]">{item.summary}</p>

        <div className="mt-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
            Planned Capabilities
          </h3>
          <ul className="mt-2 space-y-1.5 text-sm text-[var(--text-primary)]">
            {item.plannedCapabilities.map((cap) => (
              <li key={cap} className="flex items-start gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--accent-forest)]" />
                <span>{cap}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="mt-5 flex flex-wrap gap-2 border-t border-[var(--border-subtle)] pt-4">
          <button
            type="button"
            onClick={() => navigate("/")}
            className="rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] transition hover:bg-[var(--accent-forest-hover)]"
          >
            Back to Overview
          </button>
          <button
            type="button"
            onClick={() => navigate("/settings")}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-forest)]"
          >
            View Runtime Settings
          </button>
        </div>
      </div>
    </div>
  );
}
