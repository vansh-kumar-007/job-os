import type { ReactNode } from "react";

interface MetricCardProps {
  title: string;
  value: string;
  subtitle?: string;
  tooltip?: string;
  badge?: ReactNode;
}

export function MetricCard({ title, value, subtitle, tooltip, badge }: MetricCardProps) {
  return (
    <div
      title={tooltip}
      className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
          {title}
        </span>
        <div className="flex items-center gap-1">
          {tooltip && (
            <span
              aria-label={`About ${title}`}
              title={tooltip}
              className="inline-flex h-4 w-4 items-center justify-center rounded-full border border-[var(--border-subtle)] text-[10px] font-bold text-[var(--text-secondary)] cursor-help"
            >
              ?
            </span>
          )}
          {badge}
        </div>
      </div>
      <p className="font-mono-tabular mt-2 text-xl font-semibold text-[var(--text-primary)]">
        {value}
      </p>
      {subtitle && (
        <p className="mt-1 text-xs text-[var(--text-secondary)]">{subtitle}</p>
      )}
    </div>
  );
}
