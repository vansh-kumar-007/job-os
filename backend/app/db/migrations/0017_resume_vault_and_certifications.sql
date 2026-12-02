-- P5.01: Original Resume Vault (PDF + LaTeX), Extracted Facts Review & Certifications Manager

CREATE TABLE IF NOT EXISTS resume_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_number INTEGER NOT NULL CHECK(version_number >= 1),
    version_label TEXT NOT NULL,
    file_kind TEXT NOT NULL CHECK(file_kind IN ('pdf', 'tex')),
    original_filename TEXT NOT NULL,
    stored_rel_path TEXT NOT NULL UNIQUE,
    mime_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL CHECK(file_size_bytes > 0),
    sha256_checksum TEXT NOT NULL,
    extraction_status TEXT NOT NULL DEFAULT 'pending' CHECK(
        extraction_status IN ('pending', 'completed', 'scanned_manual_review', 'failed')
    ),
    extraction_error TEXT,
    extracted_text_rel_path TEXT,
    extracted_meta_rel_path TEXT,
    preview_rel_paths_json TEXT NOT NULL DEFAULT '[]',
    page_count INTEGER,
    is_scanned_suspect INTEGER NOT NULL DEFAULT 0 CHECK(is_scanned_suspect IN (0, 1)),
    parsed_metadata_json TEXT NOT NULL DEFAULT '{}',
    security_warnings_json TEXT NOT NULL DEFAULT '[]',
    uploaded_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resume_document_pairs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_number INTEGER NOT NULL UNIQUE CHECK(version_number >= 1),
    version_label TEXT NOT NULL,
    title TEXT NOT NULL,
    pdf_doc_id INTEGER REFERENCES resume_documents(id) ON DELETE SET NULL,
    tex_doc_id INTEGER REFERENCES resume_documents(id) ON DELETE SET NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    consistency_status TEXT NOT NULL DEFAULT 'single_file_only' CHECK(
        consistency_status IN (
            'single_file_only',
            'consistent',
            'minor_differences',
            'discrepancies_found'
        )
    ),
    consistency_report_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resume_extracted_facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pair_id INTEGER NOT NULL REFERENCES resume_document_pairs(id) ON DELETE CASCADE,
    document_id INTEGER NOT NULL REFERENCES resume_documents(id) ON DELETE CASCADE,
    fact_type TEXT NOT NULL CHECK(
        fact_type IN (
            'education',
            'skill',
            'project',
            'internship',
            'experience',
            'certification',
            'award',
            'achievement',
            'portfolio_link'
        )
    ),
    source_kind TEXT NOT NULL CHECK(source_kind IN ('pdf', 'tex')),
    page_number INTEGER,
    section_name TEXT,
    label TEXT NOT NULL,
    fact_payload_json TEXT NOT NULL DEFAULT '{}',
    source_excerpt TEXT,
    confidence TEXT NOT NULL DEFAULT 'medium' CHECK(confidence IN ('high', 'medium', 'low')),
    review_status TEXT NOT NULL DEFAULT 'pending_review' CHECK(
        review_status IN ('pending_review', 'approved', 'edited_approved', 'rejected')
    ),
    promoted_entity_type TEXT,
    promoted_entity_id INTEGER,
    reviewer_notes TEXT,
    reviewed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS certifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    issuing_organization TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'professional_certification' CHECK(
        category IN (
            'professional_certification',
            'course_completion',
            'participation',
            'micro_credential'
        )
    ),
    credential_id TEXT,
    credential_url TEXT,
    issue_date TEXT,
    expiry_date TEXT,
    description TEXT,
    cost_type TEXT NOT NULL DEFAULT 'free' CHECK(
        cost_type IN ('free', 'free_course_paid_exam', 'paid')
    ),
    cost_inr REAL NOT NULL DEFAULT 0 CHECK(cost_inr >= 0),
    is_free INTEGER NOT NULL DEFAULT 1 CHECK(is_free IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'planned' CHECK(
        status IN ('planned', 'in_progress', 'completed', 'verified', 'expired', 'inactive')
    ),
    verification_status TEXT NOT NULL DEFAULT 'unverified' CHECK(
        verification_status IN ('unverified', 'user_declared', 'verified')
    ),
    verified_at TEXT,
    certificate_rel_path TEXT,
    certificate_original_filename TEXT,
    certificate_mime_type TEXT,
    certificate_size_bytes INTEGER,
    certificate_sha256 TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS certification_skills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    certification_id INTEGER NOT NULL REFERENCES certifications(id) ON DELETE CASCADE,
    skill_id INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    skill_evidence_id INTEGER REFERENCES skill_evidence(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    UNIQUE(certification_id, skill_id)
);

CREATE INDEX IF NOT EXISTS idx_resume_docs_version ON resume_documents(version_number DESC, file_kind);
CREATE INDEX IF NOT EXISTS idx_resume_pairs_active ON resume_document_pairs(is_active, version_number DESC);
CREATE INDEX IF NOT EXISTS idx_resume_facts_pair_status ON resume_extracted_facts(pair_id, review_status);
CREATE INDEX IF NOT EXISTS idx_certifications_status ON certifications(status, verification_status);
CREATE INDEX IF NOT EXISTS idx_cert_skills_cert ON certification_skills(certification_id);
CREATE INDEX IF NOT EXISTS idx_cert_skills_skill ON certification_skills(skill_id);
