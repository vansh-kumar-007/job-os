-- P6.03: Quarantined Public Company Research Intelligence, Sources, Claims, History & FTS5 Search

CREATE TABLE IF NOT EXISTS company_research_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    agent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    execution_mode TEXT NOT NULL DEFAULT 'deterministic' CHECK(
        execution_mode IN ('deterministic', 'ollama', 'gemini_free')
    ),
    status TEXT NOT NULL CHECK(
        status IN ('running', 'succeeded', 'partial_success', 'failed', 'blocked_all_sources', 'no_public_sources')
    ),
    requested_urls_json TEXT NOT NULL DEFAULT '[]',
    summary_text TEXT,
    brief_md_rel_path TEXT,
    injection_signals_count INTEGER NOT NULL DEFAULT 0,
    sources_attempted INTEGER NOT NULL DEFAULT 0,
    sources_succeeded INTEGER NOT NULL DEFAULT 0,
    claims_extracted INTEGER NOT NULL DEFAULT 0,
    safe_error_summary TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS company_research_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    research_run_id INTEGER REFERENCES company_research_runs(id) ON DELETE SET NULL,
    url TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    domain TEXT NOT NULL,
    source_kind TEXT NOT NULL DEFAULT 'official_website' CHECK(
        source_kind IN (
            'official_website',
            'careers_page',
            'about_page',
            'engineering_blog',
            'docs_page',
            'github_org',
            'news_release',
            'user_added',
            'other_public'
        )
    ),
    source_tier TEXT NOT NULL DEFAULT 'tier3_unverified' CHECK(
        source_tier IN ('tier1_official', 'tier2_secondary', 'tier3_unverified')
    ),
    fetch_status TEXT NOT NULL CHECK(
        fetch_status IN (
            'fetched',
            'robots_blocked',
            'login_wall_blocked',
            'anti_bot_blocked',
            'ssrf_blocked',
            'unsupported_content_type',
            'http_error',
            'timeout',
            'redirect_blocked',
            'rate_limited',
            'manual_source'
        )
    ),
    http_status INTEGER,
    content_type TEXT,
    page_title TEXT,
    content_hash TEXT,
    content_bytes INTEGER,
    quarantined_excerpt TEXT,
    discovered_links_json TEXT NOT NULL DEFAULT '[]',
    injection_detected INTEGER NOT NULL DEFAULT 0,
    injection_signals_json TEXT NOT NULL DEFAULT '[]',
    freshness_status TEXT NOT NULL DEFAULT 'fresh' CHECK(
        freshness_status IN ('fresh', 'aging', 'outdated', 'inaccessible', 'manual')
    ),
    published_date TEXT,
    fetched_at TEXT NOT NULL,
    last_checked_at TEXT NOT NULL,
    is_archived INTEGER NOT NULL DEFAULT 0,
    UNIQUE(company_id, canonical_url)
);

CREATE TABLE IF NOT EXISTS company_research_claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    source_id INTEGER NOT NULL REFERENCES company_research_sources(id) ON DELETE CASCADE,
    research_run_id INTEGER REFERENCES company_research_runs(id) ON DELETE SET NULL,
    claim_category TEXT NOT NULL CHECK(
        claim_category IN (
            'product_overview',
            'business_model',
            'tech_stack',
            'engineering_culture',
            'hiring_signal',
            'interview_process',
            'leadership',
            'recent_news',
            'suggested_resource',
            'other'
        )
    ),
    claim_text TEXT NOT NULL,
    evidence_excerpt TEXT,
    source_url TEXT NOT NULL,
    confidence_level TEXT NOT NULL CHECK(
        confidence_level IN ('Verified', 'Likely', 'Unverified')
    ),
    verification_status TEXT NOT NULL DEFAULT 'auto' CHECK(
        verification_status IN ('auto', 'user_verified', 'user_edited', 'archived', 'flagged_stale')
    ),
    extracted_by TEXT NOT NULL DEFAULT 'deterministic' CHECK(
        extracted_by IN ('deterministic', 'ollama', 'gemini_free', 'manual')
    ),
    injection_quarantined INTEGER NOT NULL DEFAULT 1,
    freshness_status TEXT NOT NULL DEFAULT 'fresh',
    user_note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_research_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    research_run_id INTEGER REFERENCES company_research_runs(id) ON DELETE SET NULL,
    action_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    snapshot_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS company_research_fts USING fts5(
    claim_id UNINDEXED,
    company_id UNINDEXED,
    claim_category,
    claim_text,
    evidence_excerpt,
    source_url,
    tokenize = 'unicode61'
);

CREATE TRIGGER IF NOT EXISTS trg_cr_claims_fts_insert
AFTER INSERT ON company_research_claims
BEGIN
    INSERT INTO company_research_fts (claim_id, company_id, claim_category, claim_text, evidence_excerpt, source_url)
    VALUES (NEW.id, NEW.company_id, NEW.claim_category, NEW.claim_text, COALESCE(NEW.evidence_excerpt, ''), NEW.source_url);
END;

CREATE TRIGGER IF NOT EXISTS trg_cr_claims_fts_update
AFTER UPDATE ON company_research_claims
BEGIN
    DELETE FROM company_research_fts WHERE claim_id = OLD.id;
    INSERT INTO company_research_fts (claim_id, company_id, claim_category, claim_text, evidence_excerpt, source_url)
    VALUES (NEW.id, NEW.company_id, NEW.claim_category, NEW.claim_text, COALESCE(NEW.evidence_excerpt, ''), NEW.source_url);
END;

CREATE TRIGGER IF NOT EXISTS trg_cr_claims_fts_delete
AFTER DELETE ON company_research_claims
BEGIN
    DELETE FROM company_research_fts WHERE claim_id = OLD.id;
END;

CREATE INDEX IF NOT EXISTS idx_cr_runs_company ON company_research_runs(company_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_cr_sources_company ON company_research_sources(company_id, is_archived, fetch_status);
CREATE INDEX IF NOT EXISTS idx_cr_claims_company ON company_research_claims(company_id, verification_status, confidence_level);
CREATE INDEX IF NOT EXISTS idx_cr_history_company ON company_research_history(company_id, id DESC);
