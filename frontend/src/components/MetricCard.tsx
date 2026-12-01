import type { ReactNode } from "react";

interface MetricCardProps {
  title: string;
  value: string;
  subtitle?: string;
  badge?: ReactNode;
}

export function MetricCard({ title, value, subtitle, badge }: MetricCardProps) {
  return (
    <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
          {title}
        </span>
        {badge}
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
