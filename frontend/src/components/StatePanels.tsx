import { AlertTriangle, FolderOpen, Loader2, RefreshCw } from "lucide-react";

export function LoadingState({ message = "Loading workspace data..." }: { message?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-6 text-sm text-[var(--text-secondary)]"
    >
      <Loader2 className="h-4 w-4 animate-spin text-[var(--accent-forest)]" />
      <span>{message}</span>
    </div>
  );
}

export function DashboardSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading dashboard panels"
      className="space-y-4 animate-pulse"
    >
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-6">
        {Array.from({ length: 6 }).map((_, idx) => (
          <div
            key={idx}
            className="h-24 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4"
          >
            <div className="h-3 w-20 rounded bg-[var(--border-subtle)]" />
            <div className="mt-3 h-6 w-12 rounded bg-[var(--border-subtle)]" />
          </div>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="h-64 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]" />
        <div className="h-64 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]" />
      </div>
    </div>
  );
}

export function ChartLoadingState({ label = "Loading chart..." }: { label?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex h-56 flex-col items-center justify-center gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-xs text-[var(--text-secondary)]"
    >
      <Loader2 className="h-4 w-4 animate-spin text-[var(--accent-forest)]" />
      <span>{label}</span>
    </div>
  );
}

export function TableSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div role="status" aria-label="Loading table rows" className="space-y-2 animate-pulse">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="h-12 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)]"
        />
      ))}
    </div>
  );
}

export type ErrorKind =
  | "backend_offline"
  | "database"
  | "timeout"
  | "validation"
  | "network"
  | "unknown";

export function classifyErrorKind(message: string): ErrorKind {
  const m = message.toLowerCase();
  if (m.includes("timeout") || m.includes("timed out") || m.includes("aborted")) return "timeout";
  if (m.includes("sqlite") || m.includes("database")) return "database";
  if (m.includes("validation") || m.includes("invalid") || m.includes("422") || m.includes("400")) {
    return "validation";
  }
  if (m.includes("failed to fetch") || m.includes("connection refused") || m.includes("network")) {
    return "backend_offline";
  }
  return "unknown";
}

const ERROR_KIND_BADGES: Record<ErrorKind, string> = {
  backend_offline: "Backend Unavailable",
  database: "Database Error",
  timeout: "Request Timeout",
  validation: "Invalid Request / Filter",
  network: "Network Error",
  unknown: "Service Error",
};

interface ErrorStateProps {
  title?: string;
  message: string;
  kind?: ErrorKind;
  onRetry?: () => void;
  onResetFilters?: () => void;
}

export function ErrorState({
  title = "Unable to load data",
  message,
  kind,
  onRetry,
  onResetFilters,
}: ErrorStateProps) {
  const resolvedKind = kind ?? classifyErrorKind(message);
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-lg border border-[#754B39]/40 bg-[#754B39]/10 p-4 text-sm"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#754B39]" />
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-semibold text-[var(--text-primary)]">{title}</p>
            <span className="rounded border border-[#754B39]/35 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-[#754B39]">
              {ERROR_KIND_BADGES[resolvedKind]}
            </span>
          </div>
          <p className="text-[var(--text-secondary)]">{message}</p>
        </div>
      </div>
      {(onRetry || onResetFilters) && (
        <div className="flex flex-wrap gap-2">
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#754B39]/40 bg-[var(--bg-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition hover:bg-[#754B39]/15"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </button>
          )}
          {onResetFilters && (
            <button
              type="button"
              onClick={onResetFilters}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-surface)]"
            >
              Clear Filters
            </button>
          )}
        </div>
      )}
    </div>
  );
}

interface EmptyStateProps {
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
  secondaryActionLabel?: string;
  onSecondaryAction?: () => void;
}

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction,
  secondaryActionLabel,
  onSecondaryAction,
}: EmptyStateProps) {
  return (
    <div className="flex flex-col items-start gap-2 rounded-lg border border-dashed border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6">
      <div className="flex items-center gap-2 text-[var(--accent-forest)]">
        <FolderOpen className="h-4 w-4" />
        <h3 className="text-sm font-semibold text-[var(--text-primary)]">{title}</h3>
      </div>
      <p className="max-w-2xl text-sm text-[var(--text-secondary)]">{description}</p>
      {(actionLabel || secondaryActionLabel) && (
        <div className="mt-2 flex flex-wrap gap-2">
          {actionLabel && onAction && (
            <button
              type="button"
              onClick={onAction}
              className="rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] transition hover:bg-[var(--accent-forest-hover)]"
            >
              {actionLabel}
            </button>
          )}
          {secondaryActionLabel && onSecondaryAction && (
            <button
              type="button"
              onClick={onSecondaryAction}
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
            >
              {secondaryActionLabel}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
