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

interface ErrorStateProps {
  title?: string;
  message: string;
  onRetry?: () => void;
}

export function ErrorState({
  title = "Unable to load data",
  message,
  onRetry,
}: ErrorStateProps) {
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-lg border border-[#754B39]/40 bg-[#754B39]/10 p-4 text-sm"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#754B39]" />
        <div>
          <p className="font-semibold text-[var(--text-primary)]">{title}</p>
          <p className="mt-1 text-[var(--text-secondary)]">{message}</p>
        </div>
      </div>
      {onRetry && (
        <div>
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#754B39]/40 bg-[var(--bg-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition hover:bg-[#754B39]/15"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry
          </button>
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
}

export function EmptyState({ title, description, actionLabel, onAction }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-start gap-2 rounded-lg border border-dashed border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6">
      <div className="flex items-center gap-2 text-[var(--accent-forest)]">
        <FolderOpen className="h-4 w-4" />
        <h3 className="text-sm font-semibold text-[var(--text-primary)]">{title}</h3>
      </div>
      <p className="max-w-2xl text-sm text-[var(--text-secondary)]">{description}</p>
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-2 rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] transition hover:bg-[var(--accent-forest-hover)]"
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}
