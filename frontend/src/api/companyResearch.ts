import { apiFetch } from "./client";

export type ConfidenceLevel = "Verified" | "Likely" | "Unverified";
export type ResearchMode = "deterministic" | "ollama" | "gemini_free";

export interface DiscoveredPublicLink {
  url: string;
  label: string;
  suggested_type: string;
  domain: string;
}

export interface ResearchSourceItem {
  id: number;
  company_id: number;
  research_run_id: number | null;
  url: string;
  canonical_url: string;
  domain: string;
  source_kind: string;
  source_tier: "tier1_official" | "tier2_secondary" | "tier3_unverified";
  fetch_status: string;
  http_status: number | null;
  content_type: string | null;
  page_title: string | null;
  content_hash: string | null;
  content_bytes: number | null;
  quarantined_excerpt: string | null;
  discovered_links: DiscoveredPublicLink[];
  injection_detected: boolean;
  injection_signals: string[];
  freshness_status: string;
  published_date: string | null;
  fetched_at: string;
  last_checked_at: string;
  is_archived: boolean;
}

export interface ResearchClaimItem {
  id: number;
  company_id: number;
  source_id: number;
  research_run_id: number | null;
  claim_category: string;
  claim_text: string;
  evidence_excerpt: string | null;
  source_url: string;
  source_tier: string | null;
  confidence_level: ConfidenceLevel;
  verification_status: string;
  extracted_by: string;
  injection_quarantined: boolean;
  freshness_status: string;
  user_note: string | null;
  created_at: string;
  updated_at: string;
}

export interface ResearchRunSummary {
  id: number;
  company_id: number;
  agent_run_id: number | null;
  execution_mode: string;
  status: string;
  requested_urls: string[];
  summary_text: string | null;
  brief_md_rel_path: string | null;
  injection_signals_count: number;
  sources_attempted: number;
  sources_succeeded: number;
  claims_extracted: number;
  safe_error_summary: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface CompanyResearchDossier {
  company_id: number;
  company_name: string;
  company_slug: string;
  website_url: string | null;
  careers_url: string | null;
  brief_md_rel_path: string | null;
  confidence_counts: Record<string, number>;
  freshness_counts: Record<string, number>;
  injection_warnings_total: number;
  latest_run: ResearchRunSummary | null;
  runs: ResearchRunSummary[];
  sources: ResearchSourceItem[];
  claims: ResearchClaimItem[];
  suggested_links: DiscoveredPublicLink[];
  history: Array<{
    id: number;
    action_type: string;
    summary: string;
    created_at: string;
  }>;
}

export interface ResearchCompanyOverviewItem {
  company_id: number;
  company_name: string;
  company_slug: string;
  website_url: string | null;
  careers_url: string | null;
  sources_count: number;
  verified_claims: number;
  likely_claims: number;
  unverified_claims: number;
  injection_warnings: number;
  last_researched_at: string | null;
  latest_run_status: string | null;
}

export function fetchResearchCompaniesOverview(): Promise<ResearchCompanyOverviewItem[]> {
  return apiFetch<ResearchCompanyOverviewItem[]>("/research/companies");
}

export function fetchCompanyResearchDossier(
  companyId: number,
): Promise<CompanyResearchDossier> {
  return apiFetch<CompanyResearchDossier>(`/companies/${companyId}/research`);
}

export function runCompanyResearch(
  companyId: number,
  payload: {
    urls?: string[];
    execution_mode?: ResearchMode;
    discover_subpages?: boolean;
  },
): Promise<ResearchRunSummary> {
  return apiFetch<ResearchRunSummary>(`/companies/${companyId}/research/run`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function refreshCompanyResearch(companyId: number): Promise<ResearchRunSummary> {
  return apiFetch<ResearchRunSummary>(`/companies/${companyId}/research/refresh`, {
    method: "POST",
  });
}

export function addManualResearchSource(
  companyId: number,
  payload: {
    url: string;
    source_kind?: string;
    page_title?: string;
    public_excerpt?: string;
    claim_category?: string;
    claim_text?: string;
    confidence_level?: ConfidenceLevel;
    fetch_live?: boolean;
  },
): Promise<CompanyResearchDossier> {
  return apiFetch<CompanyResearchDossier>(`/companies/${companyId}/research/sources`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateResearchClaim(
  companyId: number,
  claimId: number,
  payload: {
    claim_text?: string;
    confidence_level?: ConfidenceLevel;
    verification_status?: string;
    user_note?: string;
  },
): Promise<ResearchClaimItem> {
  return apiFetch<ResearchClaimItem>(
    `/companies/${companyId}/research/claims/${claimId}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}
