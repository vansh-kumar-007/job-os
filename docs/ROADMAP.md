# Development Roadmap — JOB OS

> Synchronized with [README.md](../README.md), [CHANGELOG.md](../CHANGELOG.md), and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).  
> Every milestone is executed **one at a time**, tested, verified, documented, and committed before starting the next.

---

## Roadmap Design Rationale

Per architectural refinement (ADR-004), the roadmap prioritizes **early daily usability in Phases 2–3** before expanding into automated discovery, GitHub AST scanning, LaTeX tailoring, mock interviews, and Playwright automation.

---

## Phase 0 — Planning & Architecture (Verified)
- **`P0.01` [Verified] — Git Initialization & Phase 0 Blueprint Documentation**
  - *Deliverables:* `.gitignore`, `.env.example`, `README.md`, `CHANGELOG.md`, and all 12 `docs/` specifications.
  - *Acceptance Criteria:* Zero personal emails/secrets in tracked files; 100% consistency across checklists; valid Git repository on `main`.

---

## Phase 1 — Project Foundation (Dependencies: Phase 0) · *Complexity: Medium*
- **`P1.01` [Verified]** — Configure Python 3.13 `uv` `.venv` in `D:\JobOS\.venv` + verify `E:\JobOS_Cache\*` paths & disk headroom (`C:` untouched).
- **`P1.02` [Verified]** — Initialize FastAPI backend skeleton (`backend/app/`), Pydantic config loader, and rotating structured logging into `D:\JobOS_Data\System\Agent_Logs\`.
- **`P1.03` [Verified]** — Initialize SQLite `3.50.4` (`WAL`, `foreign_keys=ON`) + forward SQL migration runner (`schema_migrations`).
- **`P1.04` [Verified]** — Implement `JOBOS_DATA_DIR` (`D:\JobOS_Data\`) directory manager + strict `PathGuard` preventing traversal outside `JOBOS_DATA_DIR`.
- **`P1.05` [Verified]** — Initialize React + Vite + TypeScript + Tailwind frontend (`frontend/`) with Heritage & Forest tokens and full sidebar shell (using `E:\JobOS_Cache\pnpm`).
- **`P1.06` [Verified]** — Implement `/api/v1/health` and `/api/v1/settings` + unit, migration, path-jail, API, and frontend render tests.

---

## Phase 2 — Early Usable Career & Application Core (Dependencies: Phase 1) · *Complexity: High*
> **Goal:** Immediately usable daily job-hunting companion without waiting for later automation phases.
- **`P2.01` [Verified]** — Candidate Profile & Education CRUD (UI + API + DB, zero hardcoded rules).
- **`P2.02` [Verified]** — Skills Matrix (`L0`–`L5`) & `skill_evidence` linking.
- **`P2.03` [Verified]** — Manual Job Import (URL fetch where permitted + raw JD paste + structured extraction).
- **`P2.04` [Verified]** — Company record creation + automatic `D:\JobOS_Data\Companies\<Slug>\` folder tree + `company.json`.
- **`P2.05` [Verified]** — Job requirements parser & storage (mandatory vs preferred skills, degree, batch, CGPA, YOE).
- **`P2.06` [Verified]** — Deterministic Eligibility Checker (evaluates degree, branch, graduation batch, CGPA/scale, backlogs, experience & mandatory gates transparently).
- **`P2.07` [Verified]** — Explainable Job-Fit Scoring Engine (`0`–`100` transparent `+/-` factor ledger, `fit_v1.0`).
- **`P2.08` [Verified]** — Application 16-state lifecycle tracker (`applications` + trigger-protected immutable `application_events` history, list/kanban/table UI).
- **`P2.09` [Verified]** — Follow-up date rules (`Asia/Kolkata` timezone-aware), stage suggestions respecting company notes, stale flagging, due/overdue reminders & live Overview action queue.

---

## Phase 3 — Master Dashboard & Command Center (Dependencies: Phase 2) · *Complexity: Medium*
- **`P3.01` [Verified]** — Real SQL KPI, 10-stage historical funnel, weekly activity (`Asia/Kolkata`), and prioritized eligible job queue endpoints (`/api/v1/analytics/*`, metrics documented in `docs/ANALYTICS_METRICS.md`).
- **`P3.02` [Verified]** — Overview Command Center UI (`FunnelChartPanel`, `WeeklyActivityChart`, 6 KPIs, Daily Action Queue, prioritized Eligible Opportunities queue, partial-error resilience).
- **`P3.03` [Verified]** — Global FTS5 cross-entity search (`Ctrl+K`), multi-field URL-synced filtering, allowlisted sorting (`/browse` pagination), and standardized skeleton/empty/error states.

---

## Phase 4 — Automated Job Discovery & Deduplication (Dependencies: Phase 2) · *Complexity: High*
- **`P4.01` [Verified]** — Official/public ATS integrations: Greenhouse, Lever (Global & EU), Ashby (`isListed=true` public API) with hardened HTTPS allowlisted client, preview-before-import UI, idempotent re-sync preserving user edits, and sync run audit history (`docs/ATS_CONNECTORS.md`).
- **`P4.02` [Verified]** — Free public feed adapters: Remotive, Himalayas (`nextCursor` + exact `applicationLink`), Jobicy (keyless public cursor + status check), The Muse (`blocked` cleanly due to verified HTTP 403 Cloudflare gate), optional personal Adzuna India (`in` disabled by default) with `docs/JOB_FEED_PROVIDERS.md` & attribution compliance.
- **`P4.03` [Verified]** — Bulk CSV job importer + shared normalization pipeline (`0015_csv_imports.sql`, UTF-8/BOM, flexible & remembered column mapping, dry-run per-row errors, partial/rollback transactions, formula-safe CSV summary export).
- **`P4.04` [Verified]** — Multi-signal deduplication engine (`0016_deduplication_engine.sql`, `/api/v1/dedup/*`, hard mismatch blockers, transactional multi-source merge preserving applications & immutable audit logs, side-by-side UI).

---

## Phase 5 — Career Vault Documents & GitHub Portfolio Intelligence (Dependencies: Phase 2) · *Complexity: High*
- **`P5.01` [Verified]** — Original `.pdf` & `.tex` resume ingestion into `D:\JobOS_Data\Career_Vault\Master_Resume\` + Certifications manager (`0017_resume_vault_and_certifications.sql`, static LaTeX/PDF parser, Poppler PNG previews, fact review queue, skill evidence integration).
- **`P5.02` [Verified]** — GitHub REST API repository discovery + shallow local clone manager (`vansh-kumar-007`, `0018_github_discovery_and_clones.sql`, rate-limit telemetry, depth=1 hooks/LFS-safe clones, dirty-tree protection).
- **`P5.03` [Verified]** — Pure static code/dependency/test/commit analyzer (`0019_project_analysis.sql`, zero repo execution, versioned snapshots + diffs, 5-state README reality verification, user-confirmed `skill_evidence` linking, and personal contribution attribution; [docs/PROJECT_ANALYSIS.md](PROJECT_ANALYSIS.md)).
- **`P5.04` [Verified]** — Deterministic project-to-job relevance ranker (`0020_project_relevance_ranking.sql`, `proj_rank_v1.0` 6-factor bounded `0`–`100` model, `ProjectRankingPanel` in `JobDetailPage`, Phase 7 tailoring brief & skill gaps; [docs/PROJECT_RELEVANCE_SCORING.md](PROJECT_RELEVANCE_SCORING.md)).

---

## Phase 6 — Company Intelligence & Orchestrator Core (Dependencies: Phase 2, 5) · *Complexity: High*
- **`P6.01` [Verified]** — Central Agent Orchestrator, immutable `agent_runs`/`agent_run_events` execution ledger (`0021`), Deterministic/Ollama/Gemini Free abstraction, AIProviderRouter (`DETERMINISTIC_ONLY`, `LOCAL_FIRST`, `CLOUD_WITH_EXPLICIT_APPROVAL`), 4-tier PII Privacy Gate with one-time `payload_sha256`-bound approvals, and AI Providers + Agent Activity UI (`/agents`, `/activity`).
- **`P6.02` [Verified]** — Local Ollama hardware benchmark harness on RTX 3050 6 GB VRAM (`0022_ollama_benchmarks.sql`, synthetic-only non-sensitive prompts, real `nvidia-smi`/RAM/disk checks, `keep_alive: 0` model unload, zero auto-downloads, measured task-role recommendations, `OllamaBenchmarkPanel` UI; [docs/OLLAMA_HARDWARE_BENCHMARKS.md](OLLAMA_HARDWARE_BENCHMARKS.md)).
- **`P6.03` [Verified]** — Prompt-injection quarantined public Company Research fetcher (`0023_company_research.sql`, SSRF/redirect/robots/content-type/rate-limit firewall, `<untrusted_data>` quarantine, `<= 25`-word excerpts, `Verified`/`Likely`/`Unverified` confidence, human-edit preservation, `company_research_fts`, `/research` UI; [docs/COMPANY_RESEARCH.md](COMPANY_RESEARCH.md)).
- **`P6.04` [Verified]** — Company Resource Manager (`0024_resources_and_workspace_sync.sql`, global canonical URL dedup, `free`/`freemium`/`paid` tiers, safe SHA-256 file vault, suggestion review queue, bidirectional `06_Resources/` sync with manual-edit conflict preservation & local file import, `/resources` UI; [docs/RESOURCE_MANAGER.md](RESOURCE_MANAGER.md), [docs/WORKSPACE_SYNC.md](WORKSPACE_SYNC.md)).

---

## Phase 7 — Resume Intelligence (Original LaTeX Format Preservation) (Dependencies: Phase 5, 6) · *Complexity: Very High*
- **`P7.01` [Implemented — Manual Bundle Warm-Up & Original Resume Upload Pending]** — Tectonic `0.17.0` binary verified on `E:\JobOS_Tools\Tectonic\tectonic.exe` (`0025_latex_compiler.sql`, `TECTONIC_CACHE_DIR=E:\JobOS_Cache\tectonic`, `LATEX_TEMP_DIR=E:\JobOS_Cache\latex_tmp`, `--untrusted` security scan, C: clean; implementation completed & automated tests pass, while manual TeX bundle warm-up, original `.tex`/`.pdf` upload, and real-user baseline compile verification remain pending; [docs/LATEX_COMPILER_SETUP.md](LATEX_COMPILER_SETUP.md)).
- **`P7.02` [Verified]** — Sanitized JD keyword/concept/responsibility extraction, candidate evidence mapping across verified Skills/Certifications/Analyzed Code/Resume Facts/Profile, non-promotion of sibling technologies, non-ATS weighted coverage formula, human edit preservation & audit log (`0026_resume_evidence_mapping.sql`, `/api/v1/jobs/{job_id}/resume-intelligence*`, `ResumeIntelligencePanel.tsx`, [docs/RESUME_INTELLIGENCE.md](RESUME_INTELLIGENCE.md)).
- **`P7.03` [Verified]** — Evidence-backed `.tex` tailoring preserving original preamble, macros & nested braces byte-for-byte, per-change Approve/Edit/Reject gate, immutable `Companies/<Slug>/02_Resume/v<N>_job_<job_id>/` versions, unified diff & page-overflow detection without margin/font shrinking (`0027_resume_tailoring.sql`, `/api/v1/jobs/{job_id}/resume-tailoring*`, `ResumeTailoringPanel.tsx`, [docs/RESUME_INTELLIGENCE.md](RESUME_INTELLIGENCE.md)).
- **`P7.04` [Verified]** — Offline PDF QA suite (`0028_resume_pdf_qa.sql`, `pypdf` integrity/scanned/encrypted checks, Poppler `pdftotext` fallback, hyperlink structural/SSRF/robots checks, configurable page-limit policy & sparse split warnings, MIT `pyspellchecker` + custom dictionary, non-ATS JD keyword coverage with `evidenced_but_missing_from_pdf` & `in_pdf_without_verified_evidence`, PDF hash invalidation, downloadable JSON/MD reports & `ResumePdfQaPanel.tsx`, [docs/RESUME_PDF_QA.md](RESUME_PDF_QA.md)).
- **`P7.05A` [Verified]** — Traceable resume version lineage (`job_id`, `parent_version_id`, `jd_extraction_run_id`, `diff_summary.json`/`.md`), strict change-review + non-stale PDF QA + SHA-256 release gates, automatic hash-mismatch invalidation, append-only SQLite trigger audit ledger `resume_version_approval_events`, 2-version comparison, & formal approval UI (`0029_resume_version_approval.sql`, [docs/RESUME_VERSION_APPROVAL.md](RESUME_VERSION_APPROVAL.md)).
- **`P7.05B` [Verified]** — Evidence-backed job-specific Cover Letter generator (`0030_cover_letters.sql`, `cover_letter_service.py`, Verified/Likely/Unverified company claim handling, ungrounded-sentence guard, original draft preservation, `.md`/`.txt`/manifest export, `CoverLetterPanel.tsx`, [docs/COVER_LETTER_GENERATOR.md](COVER_LETTER_GENERATOR.md)).

---

## Phase 8 — Skills, Gap Analysis & Shared Learning Tracks (Dependencies: Phase 2, 5) · *Complexity: Medium*
- **`P8.01` [Verified]** — Cross-job recurring skill gap aggregator (`0031_skill_gap_aggregator.sql`, `/api/v1/skills/gaps/*`, controlled synonym/ambiguity normalization, zero per-job double-counting, L0–L5 evidence truth checks, `gap_priority_v1.0` formula, staleness detection, [docs/SKILL_GAP_ANALYSIS.md](SKILL_GAP_ANALYSIS.md)).
- **`P8.02` [Verified]** — Shared learning track engine (`0032_shared_learning_tracks.sql`, `/api/v1/learning/tracks*`, one deduplicated canonical skill track linked across matching jobs, authored starter modules + circular prerequisite check, strict zero-cost verified free resources, no `L0`–`L5` auto-promotion, [docs/LEARNING_TRACKS.md](LEARNING_TRACKS.md)).
- **`P8.03` [Verified]** — Skill quizzes/assessments & adaptive daily/weekly planner (`0033_assessments_and_study_planner.sql`, `/api/v1/learning/assessments*`, `/api/v1/learning/planner*`, `/api/v1/learning/progress`, offline deterministic grading + optional zero-PII Ollama drafts, frozen question snapshots, explicit-only `L0`–`L5` proficiency updates, timezone-aware time-capped planner, preview-before-apply adaptive replanning & multi-signal progress analytics, [docs/ASSESSMENTS_AND_STUDY_PLANNER.md](ASSESSMENTS_AND_STUDY_PLANNER.md)).

---

## Phase 9 — Interview Preparation Center (Dependencies: Phase 5, 6) · *Complexity: High*
- **`P9.01` [Verified]** — Evidence-backed Project Deep-Dive builder (`0034_project_deep_dives.sql`, `/api/v1/interviews*`, `/interviews`, 30s/2m pitches, verified architecture walkthrough + Mermaid, technical trade-offs, claim provenance, injection firewall, optional role emphasis, staleness & preview-before-regenerate, `.md`/`.txt` exports, [docs/PROJECT_DEEP_DIVE.md](PROJECT_DEEP_DIVE.md)).
- **`P9.02` [Verified]** — Interactive 1-question-at-a-time mock interviewer (`0035_mock_interviews.sql`, `/api/v1/interviews/{questions,sessions}*`, 8 modes across Technical/DSA/Python/SQL/ML/HR/Mixed/Project, strict anti-leak backend state machine, immutable original answers + auditable revisions, `MockInterviewRunner.tsx`, [docs/MOCK_INTERVIEWER.md](MOCK_INTERVIEWER.md)).
- **`P9.03` [Verified]** — Category scoring rubrics, post-submission ideal answer reveal & multi-sample weak-topic history integrated with Phase 8 (`0036_interview_scoring_and_weak_topics.sql`, `interview_evaluation_service.py`, `WeakTopicsPanel.tsx`, [docs/INTERVIEW_SCORING_AND_WEAK_TOPICS.md](INTERVIEW_SCORING_AND_WEAK_TOPICS.md)).

---

## Phase 10 — Networking & Recruiter Outreach (Dependencies: Phase 2, 6) · *Complexity: Low–Medium*
- **`P10.01` [Verified]** — Recruiter/hiring manager/alumni/referral contact manager, multi-job linking, deduplication review, audit-logged interaction timeline & P2.09 follow-up integration (`0037_contacts_and_interactions.sql`, `/api/v1/contacts*`, `/networking`, [docs/CONTACT_MANAGER.md](CONTACT_MANAGER.md)).
- **`P10.02` [Verified]** — Truthful personalized outreach & follow-up message drafter (`0038_outreach_drafts.sql`, `/api/v1/outreach*`, `outreach_service.py`, `outreach.draft_message` orchestrator task + PrivacyGate PII redaction, `OutreachDrafterPanel.tsx` inside `/networking`, [docs/OUTREACH_MESSAGE_DRAFTER.md](OUTREACH_MESSAGE_DRAFTER.md)).

---

## Phase 11 — Approval-Gated Application Automation (Dependencies: Phase 7, 9, 10) · *Complexity: Very High*
- **`P11.01` [Verified]** — Strictly read-only Playwright ATS form analyzer (`0039_form_analyzer.sql`, `form_analyzer_browser.py`, `form_dom_extractor.py`, `form_analyzer_service.py`, `/api/v1/automation/form-analyzer*`, `FormAnalyzerPanel.tsx` in `/jobs/:id` & `/applications`, Greenhouse/Lever/Ashby DOM detection, SSRF/redirect guards, Career Vault suggestions, snapshot diffs & user review without filling or submitting, [docs/PLAYWRIGHT_FORM_ANALYZER.md](PLAYWRIGHT_FORM_ANALYZER.md)).
- **`P11.02` [Verified]** — Approval-gated Playwright autofill runner (`0040_autofill_runner.sql`, `autofill_browser_manager.py`, `autofill_service.py`, `/api/v1/automation/autofill*`, `AutofillRunnerPanel.tsx` in `/jobs/:id` & `/applications`, single-use application/hash-bound token, P7.04/P7.05 upload checks, mandatory OTP/CAPTCHA/legal/schema-drift/network-write pauses, never clicks Submit, [docs/APPLICATION_AUTOFILL.md](APPLICATION_AUTOFILL.md)).
- **`P11.03` [Verified]** — Human submission verification, confirmation ID capture & approval-gated screenshot proof (`0041_submission_verification.sql`, `submission_verification_service.py`, `/api/v1/automation/submissions*`, `SubmissionVerificationPanel.tsx` in `/jobs/:id` & `/applications`, 5 verification states, anti-false-positive URL-only rejection, targeted PII-minimized PNG preview -> Vault `07_Application/` archival, duplicate submission blocking & manual verification fallback, [docs/SUBMISSION_VERIFICATION.md](SUBMISSION_VERIFICATION.md)).

---

## Phase 12 — Analytics, Backups & Final Hardening (Dependencies: Phase 3–11) · *Complexity: Medium*
- **`P12.01` [Verified]** — Role, company, location, job-source, resume-version conversion & response-time analytics (`0042_career_analytics.sql`, `career_analytics_service.py`, `/api/v1/analytics/career/*`, `/analytics`, manual role classification overrides without modifying job titles, confirmed vs uncertain submission filtering, observational resume associations & recorded response times keeping unanswered apps separate, [docs/ANALYTICS_AND_READINESS.md](ANALYTICS_AND_READINESS.md)).
- **`P12.02` [Verified]** — Transparent Readiness (`readiness_v1.0`), Competitiveness (`competitiveness_v1.0`) & Pipeline Health (`pipeline_health_v1.0`) indicators (`0043_readiness_indicators.sql`, `readiness_service.py`, `/api/v1/readiness/*`, `ReadinessIndicatorsPanel.tsx`, sample-size/freshness/formula transparency, role comparisons, pause-safe neutral state & recommendation actions, [docs/ANALYTICS_AND_READINESS.md](ANALYTICS_AND_READINESS.md)).
- **`P12.03` [Verified]** — Automated hot WAL-safe SQLite + Career Vault backups (`backup_runs`, `python -m app.cli_backup`), verified non-overwriting restore drills & guarded active replacement (`restore_drills`), formula-safe PII-gated CSV/JSON export (`export_history`), deterministic local security audit (`security_audit_runs`), release readiness verification (`release_verification_runs`), `/backups` UI, and 20-step integrated E2E workflow ([docs/BACKUP_RESTORE_AND_EXPORT.md](BACKUP_RESTORE_AND_EXPORT.md), [docs/SECURITY_AUDIT_AND_RELEASE_VERIFICATION.md](SECURITY_AUDIT_AND_RELEASE_VERIFICATION.md)).
