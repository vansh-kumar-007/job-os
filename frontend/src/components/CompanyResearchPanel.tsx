import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Globe, Plus, RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import {
  addManualResearchSource,
  fetchCompanyResearchDossier,
  refreshCompanyResearch,
  runCompanyResearch,
  updateResearchClaim,
  type CompanyResearchDossier,
  type ConfidenceLevel,
  type ResearchMode,
} from "../api/companyResearch";
import { StatusBadge } from "./StatusBadge";

interface CompanyResearchPanelProps {
  companyId: number;
  companyName: string;
  compact?: boolean;
  onResearched?: () => void;
}

const CONF_TONE: Record<ConfidenceLevel, "forest" | "sage" | "earth"> = {
  Verified: "forest",
  Likely: "sage",
  Unverified: "earth",
};

export function CompanyResearchPanel({
  companyId,
  companyName,
  onResearched,
}: CompanyResearchPanelProps) {
  const [dossier, setDossier] = useState<CompanyResearchDossier | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Run controls
  const [urlsInput, setUrlsInput] = useState("");
  const [mode, setMode] = useState<ResearchMode>("deterministic");
  const [discoverSubpages, setDiscoverSubpages] = useState(false);
  const [confFilter, setConfFilter] = useState<"ALL" | ConfidenceLevel>("ALL");
  const [searchTerm, setSearchTerm] = useState("");

  // Manual source form
  const [showManualForm, setShowManualForm] = useState(false);
  const [manualUrl, setManualUrl] = useState("");
  const [manualQuote, setManualQuote] = useState("");
  const [manualClaimText, setManualClaimText] = useState("");
  const [manualConf, setManualConf] = useState<ConfidenceLevel>("Likely");

  // Inline claim editing
  const [editingClaimId, setEditingClaimId] = useState<number | null>(null);
  const [editingText, setEditingText] = useState("");

  const loadDossier = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchCompanyResearchDossier(companyId);
      setDossier(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load company research dossier.",
      );
    } finally {
      setLoading(false);
    }
  }, [companyId]);

  useEffect(() => {
    void loadDossier();
  }, [loadDossier]);

  async function handleRunResearch(e: FormEvent) {
    e.preventDefault();
    setRunning(true);
    setError(null);
    setNotice(null);
    try {
      const urls = urlsInput
        .split(/[\n,]+/)
        .map((u) => u.trim())
        .filter(Boolean);
      const res = await runCompanyResearch(companyId, {
        urls,
        execution_mode: mode,
        discover_subpages: discoverSubpages,
      });
      setNotice(
        res.summary_text ?? `Company research completed (${res.status}).`,
      );
      await loadDossier();
      onResearched?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Company research run failed.");
    } finally {
      setRunning(false);
    }
  }

  async function handleRefreshSources() {
    setRunning(true);
    setError(null);
    setNotice(null);
    try {
      const res = await refreshCompanyResearch(companyId);
      setNotice(res.summary_text ?? `Refreshed sources (${res.status}).`);
      await loadDossier();
      onResearched?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to refresh sources.");
    } finally {
      setRunning(false);
    }
  }

  async function handleAddManualSource(e: FormEvent) {
    e.preventDefault();
    if (!manualUrl.trim()) return;
    setRunning(true);
    setError(null);
    try {
      await addManualResearchSource(companyId, {
        url: manualUrl.trim(),
        public_excerpt: manualQuote.trim() || undefined,
        claim_text: manualClaimText.trim() || undefined,
        confidence_level: manualConf,
      });
      setManualUrl("");
      setManualQuote("");
      setManualClaimText("");
      setShowManualForm(false);
      setNotice("Manual cited source added cleanly.");
      await loadDossier();
      onResearched?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add manual source.");
    } finally {
      setRunning(false);
    }
  }

  async function handleClaimAction(
    claimId: number,
    patch: { claim_text?: string; confidence_level?: ConfidenceLevel; verification_status?: string },
  ) {
    setError(null);
    try {
      await updateResearchClaim(companyId, claimId, patch);
      setEditingClaimId(null);
      await loadDossier();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update claim.");
    }
  }

  const visibleClaims = (dossier?.claims ?? []).filter((c) => {
    if (c.verification_status === "archived") return false;
    if (confFilter !== "ALL" && c.confidence_level !== confFilter) return false;
    if (searchTerm.trim()) {
      const q = searchTerm.toLowerCase();
      return (
        c.claim_text.toLowerCase().includes(q) ||
        c.source_url.toLowerCase().includes(q) ||
        (c.evidence_excerpt ?? "").toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Globe className="h-4 w-4 text-[var(--accent-forest)]" />
          <div>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Quarantined Public Company Intelligence — {companyName}
            </h3>
            <p className="text-[11px] text-[var(--text-secondary)]">
              Zero candidate PII transmitted · Source URL required per claim · Prompt-injection firewall active
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          {dossier && (
            <>
              <StatusBadge
                label={`Verified ${dossier.confidence_counts.Verified ?? 0}`}
                tone="forest"
              />
              <StatusBadge
                label={`Likely ${dossier.confidence_counts.Likely ?? 0}`}
                tone="sage"
              />
              <StatusBadge
                label={`Unverified ${dossier.confidence_counts.Unverified ?? 0}`}
                tone="earth"
              />
            </>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded border border-[#754B39]/40 bg-[#754B39]/10 p-2 text-[#754B39]">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/10 p-2 text-[var(--accent-forest)]">
          {notice}
        </div>
      )}
      {dossier && dossier.injection_warnings_total > 0 && (
        <div className="flex items-start gap-2 rounded border border-[#754B39]/40 bg-[#754B39]/10 p-2.5 text-[#754B39]">
          <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
          <div>
            <p className="font-semibold">
              Prompt-Injection Firewall Triggered ({dossier.injection_warnings_total} marker(s) neutralized)
            </p>
            <p className="text-[11px]">
              Suspicious embedded directives in external web pages were quarantined inside{" "}
              <code>&lt;untrusted_data&gt;</code>, stripped before parsing, and associated claims marked Unverified.
            </p>
          </div>
        </div>
      )}

      {/* Research Trigger Form */}
      <form onSubmit={(e) => void handleRunResearch(e)} className="space-y-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5">
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[var(--text-secondary)]">
              Additional Public URLs (comma/newline separated)
            </span>
            <input
              type="text"
              aria-label="Additional Public URLs"
              value={urlsInput}
              onChange={(e) => setUrlsInput(e.target.value)}
              placeholder="e.g. https://company.example/engineering-blog"
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[var(--text-secondary)]">
              Synthesis Mode
            </span>
            <select
              aria-label="Synthesis Mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as ResearchMode)}
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
            >
              <option value="deterministic">Deterministic Quarantined Parser (₹0 Offline)</option>
              <option value="ollama">Local Ollama Synthesis (Strict Cited Grounding)</option>
              <option value="gemini_free">Gemini Free Opt-In (Public Data Only)</option>
            </select>
          </label>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={discoverSubpages}
              onChange={(e) => setDiscoverSubpages(e.target.checked)}
            />
            Also check official /about &amp; /careers subpages
          </label>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setShowManualForm((v) => !v)}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-medium hover:bg-[var(--bg-elevated)]"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Manual Cited Source
            </button>
            <button
              type="button"
              disabled={running || (dossier?.sources.length ?? 0) === 0}
              onClick={() => void handleRefreshSources()}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-medium hover:bg-[var(--bg-elevated)] disabled:opacity-45"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Sources
            </button>
            <button
              type="submit"
              disabled={running}
              className="rounded bg-[var(--accent-forest)] px-3 py-1 font-medium text-white hover:opacity-90 disabled:opacity-50"
            >
              {running ? "Researching..." : "Run Company Research"}
            </button>
          </div>
        </div>
      </form>

      {showManualForm && (
        <form onSubmit={(e) => void handleAddManualSource(e)} className="space-y-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5">
          <p className="font-semibold text-[var(--text-primary)]">Add Manual Cited Source</p>
          <div className="grid gap-2 sm:grid-cols-2">
            <input
              type="url"
              required
              aria-label="Manual Source URL"
              value={manualUrl}
              onChange={(e) => setManualUrl(e.target.value)}
              placeholder="https://..."
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
            />
            <select
              aria-label="Manual Claim Confidence"
              value={manualConf}
              onChange={(e) => setManualConf(e.target.value as ConfidenceLevel)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
            >
              <option value="Verified">Verified</option>
              <option value="Likely">Likely</option>
              <option value="Unverified">Unverified</option>
            </select>
          </div>
          <input
            type="text"
            aria-label="Manual Claim Statement"
            value={manualClaimText}
            onChange={(e) => setManualClaimText(e.target.value)}
            placeholder="Factual claim (e.g., Uses Go and Kafka for ingestion)"
            className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
          />
          <input
            type="text"
            aria-label="Manual Source Quote"
            value={manualQuote}
            onChange={(e) => setManualQuote(e.target.value)}
            placeholder="Short public excerpt (capped <= 25 words)"
            className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
          />
          <button
            type="submit"
            disabled={running}
            className="rounded bg-[var(--accent-forest)] px-3 py-1 font-medium text-white"
          >
            Save Cited Source
          </button>
        </form>
      )}

      {/* Claims Filter & Evidence List */}
      {loading && !dossier ? (
        <p className="text-[var(--text-secondary)]">Loading quarantined dossier...</p>
      ) : dossier ? (
        <div className="space-y-3">
          {dossier.brief_md_rel_path && (
            <p className="text-[11px] text-[var(--text-secondary)]">
              Workspace Brief: <code className="font-mono">{dossier.brief_md_rel_path}</code>
            </p>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <input
              type="search"
              aria-label="Filter claims"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Filter cited claims..."
              className="flex-1 min-w-[160px] rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1"
            />
            {(["ALL", "Verified", "Likely", "Unverified"] as const).map((tier) => (
              <button
                key={tier}
                type="button"
                onClick={() => setConfFilter(tier)}
                className={`rounded border px-2 py-0.5 text-[11px] ${
                  confFilter === tier
                    ? "border-[var(--accent-forest)] bg-[var(--accent-forest)]/15 font-semibold"
                    : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                }`}
              >
                {tier}
              </button>
            ))}
          </div>

          {visibleClaims.length === 0 ? (
            <p className="rounded border border-dashed border-[var(--border-subtle)] p-3 text-[var(--text-secondary)]">
              No cited research claims yet. Add an official website or public URL above to build an evidence-backed brief.
            </p>
          ) : (
            <div className="space-y-2">
              {visibleClaims.map((claim) => (
                <div
                  key={claim.id}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 space-y-1.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <StatusBadge
                        label={claim.confidence_level}
                        tone={CONF_TONE[claim.confidence_level]}
                      />
                      <span className="rounded bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[10px]">
                        {claim.claim_category}
                      </span>
                      <span className="text-[10px] text-[var(--text-secondary)]">
                        {claim.verification_status}
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5 text-[11px]">
                      {claim.verification_status !== "user_verified" && (
                        <button
                          type="button"
                          onClick={() =>
                            void handleClaimAction(claim.id, {
                              confidence_level: "Verified",
                              verification_status: "user_verified",
                            })
                          }
                          className="inline-flex items-center gap-0.5 rounded border border-[var(--border-subtle)] px-1.5 py-0.5 hover:bg-[var(--bg-elevated)]"
                        >
                          <ShieldCheck className="h-3 w-3 text-[var(--accent-forest)]" />
                          Verify Claim
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setEditingClaimId(claim.id);
                          setEditingText(claim.claim_text);
                        }}
                        className="rounded border border-[var(--border-subtle)] px-1.5 py-0.5 hover:bg-[var(--bg-elevated)]"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void handleClaimAction(claim.id, { verification_status: "archived" })
                        }
                        className="rounded border border-[var(--border-subtle)] px-1.5 py-0.5 text-[#754B39] hover:bg-[#754B39]/10"
                      >
                        Archive
                      </button>
                    </div>
                  </div>

                  {editingClaimId === claim.id ? (
                    <div className="flex gap-2">
                      <input
                        type="text"
                        aria-label="Edit claim text"
                        value={editingText}
                        onChange={(e) => setEditingText(e.target.value)}
                        className="flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          void handleClaimAction(claim.id, {
                            claim_text: editingText,
                            verification_status: "user_edited",
                          })
                        }
                        className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-white"
                      >
                        Save
                      </button>
                    </div>
                  ) : (
                    <p className="text-[var(--text-primary)]">{claim.claim_text}</p>
                  )}

                  {claim.evidence_excerpt && (
                    <p className="text-[11px] italic text-[var(--text-secondary)]">
                      &ldquo;{claim.evidence_excerpt}&rdquo;
                    </p>
                  )}
                  <p className="text-[10px] text-[var(--text-secondary)] break-all">
                    Source URL:{" "}
                    <a
                      href={claim.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="underline text-[var(--accent-forest)]"
                    >
                      {claim.source_url}
                    </a>
                  </p>
                </div>
              ))}
            </div>
          )}

          {dossier.sources.length > 0 && (
            <div className="space-y-1 border-t border-[var(--border-subtle)] pt-2">
              <p className="font-semibold text-[var(--text-primary)]">
                Inspected Public Sources ({dossier.sources.length})
              </p>
              <div className="space-y-1">
                {dossier.sources.map((s) => (
                  <div
                    key={s.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--bg-surface)] px-2 py-1 text-[11px]"
                  >
                    <span className="truncate font-mono max-w-[360px]">{s.canonical_url}</span>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge
                        label={s.fetch_status}
                        tone={s.fetch_status === "fetched" ? "forest" : "earth"}
                      />
                      <span>{s.source_tier}</span>
                      <span>{s.freshness_status}</span>
                      {s.injection_detected && (
                        <StatusBadge label="Injection Flag" tone="earth" />
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : null}
    </section>
  );
}
