import { useCallback, useEffect, useState } from "react";
import { Globe, ShieldAlert } from "lucide-react";
import {
  fetchResearchCompaniesOverview,
  type ResearchCompanyOverviewItem,
} from "../api/companyResearch";
import { CompanyResearchPanel } from "../components/CompanyResearchPanel";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

export function CompanyResearchPage() {
  const [items, setItems] = useState<ResearchCompanyOverviewItem[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadOverview = useCallback(async (preferredId?: number) => {
    setLoading(true);
    setError(null);
    try {
      const list = await fetchResearchCompaniesOverview();
      setItems(list);
      if (preferredId) {
        setSelectedId(preferredId);
      } else if (list.length > 0 && !selectedId) {
        setSelectedId(list[0].company_id);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load company research directory.",
      );
    } finally {
      setLoading(false);
    }
  }, [selectedId]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const selected = items.find((c) => c.company_id === selectedId) ?? items[0] ?? null;

  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Globe className="h-5 w-5 text-[var(--accent-forest)]" />
          <div>
            <h2 className="text-base font-semibold text-[var(--text-primary)]">
              Company Research Intelligence Center (P6.03)
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Evidence-cited public briefs · Prompt-injection firewall · Verified / Likely / Unverified confidence
            </p>
          </div>
        </div>
      </div>

      {loading && items.length === 0 ? (
        <LoadingState message="Loading company research inventory..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadOverview()} />
      ) : items.length === 0 ? (
        <EmptyState
          title="No Companies Registered Yet"
          description="Add companies in the Companies workspace to run quarantined public research and inspect cited claims."
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="space-y-2">
            {items.map((comp) => (
              <button
                key={comp.company_id}
                type="button"
                onClick={() => setSelectedId(comp.company_id)}
                className={`w-full text-left rounded-lg border p-3 transition space-y-1.5 ${
                  selected?.company_id === comp.company_id
                    ? "border-[var(--accent-forest)] bg-[var(--accent-forest)]/10"
                    : "border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-elevated)]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-sm text-[var(--text-primary)]">
                    {comp.company_name}
                  </span>
                  {comp.injection_warnings > 0 && (
                    <span className="inline-flex items-center gap-1 text-[10px] text-[#754B39]">
                      <ShieldAlert className="h-3 w-3" />
                      {comp.injection_warnings} blocked
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5 text-[11px]">
                  <StatusBadge label={`Sources ${comp.sources_count}`} tone="charcoal" />
                  <StatusBadge label={`Verified ${comp.verified_claims}`} tone="forest" />
                  <StatusBadge label={`Likely ${comp.likely_claims}`} tone="sage" />
                </div>
              </button>
            ))}
          </div>

          <div className="lg:col-span-2">
            {selected && (
              <CompanyResearchPanel
                key={selected.company_id}
                companyId={selected.company_id}
                companyName={selected.company_name}
                onResearched={() => void loadOverview(selected.company_id)}
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
