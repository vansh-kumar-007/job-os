# Changelog

All notable changes to **JOB OS** are documented in this file.  
Format inspired by [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), synchronized with [README.md](README.md), [docs/ROADMAP.md](docs/ROADMAP.md), and [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

---

## [Unreleased]

### Notes
- All Phase 0–12 milestones & post-release polish are complete (`P7.01` remains `Implemented — Manual Bundle Warm-Up & Original Resume Upload Pending` outside sandbox TLS).

---

## [0.12.3-post-release] — 2026-12-11 (Dashboard, Market Insights & Documentation Consistency)

### Added & Fixed
- **Consistent `P7.01` Status Across Docs:** Updated `README.md` (`[x] P7.01`), `docs/ROADMAP.md`, `docs/IMPLEMENTATION_STATUS.md`, and `docs/LATEX_COMPILER_SETUP.md` to clearly distinguish completed implementation & automated tests from the remaining manual Tectonic TeX bundle warm-up and original resume upload prerequisites.
- **Functional Market Insights (`/insights`):** Activated `NAV_ITEMS.insights` (`status: "active"`), added `backend/app/schemas/insights.py`, `backend/app/services/market_insights_service.py`, `backend/app/api/v1/insights.py` (`GET /api/v1/insights/market`), `frontend/src/api/insights.ts`, and `MarketInsightsPage.tsx` reusing P7.02 extracted requirements, P8.01 alias/evidence checks, P8.02 learning track links, and P12.01 role/source resolution cleanly without duplicating analytics engines or inflating unextracted denominators.
- **Data-Driven Overview Onboarding & Explanations (`/`):** Added `GET /api/v1/analytics/onboarding`, `GettingStartedPanel.tsx` (17 ordered steps across `essential`, `essential_when_applying`, `recommended`, `optional`, and `ongoing_maintenance` strictly derived from live DB & compiler states), Quick Jump shortcuts, empty-vault reassurance, KPI tooltips (`MetricCard.tsx`), and funnel conversion explanation (`FunnelChartPanel.tsx`).
- **Documentation & Handover Cleanup:** Updated root `README.md` (`Phase 0–12` summary & authoritative `D:\JobOS\backend\.venv` startup command), tracked `FINAL_HANDOVER.md`, added `docs/GETTING_STARTED.md`, and updated `docs/API_DESIGN.md`.

### Verified
- `uv lock --check --offline`: resolved 30 packages cleanly.
- Backend `pytest`: **159/159 passed** (including `tests/test_post_release_insights_and_onboarding.py`).
- Frontend `vitest`: **45/45 test files (`55/55` tests) passed**; `tsc -b && vite build` clean (`1749` modules built).
- Isolated `uvicorn` + `pnpm preview` smoke check: `SMOKE_POST_OK ok 17 False False 0 True`.

---

## [0.12.2-p12.03] — 2026-12-11 (Milestone P12.03 — Verified)

### Added
- **Migration `0044_backups_exports_and_hardening.sql`:** Forward-only schema adding `backup_runs`, `restore_drills`, `export_history`, `security_audit_runs`, `security_audit_findings`, and `release_verification_runs`.
- **Atomic Backups & Restore Drills (`backup_service.py`, `cli_backup.py`):**
  - WAL-safe hot SQLite snapshots via `sqlite3.Connection.backup()`, SHA-256 artifact manifests (`manifest.json`), exclusion of `.venv`/`node_modules`/`__pycache__`/`.git`/Playwright caches/`cookies*`/`temp_proof_*`/`.env`, failed & disk-shortage protection preserving prior verified backups, configurable retention, non-overwriting `staging_drill`/`new_directory` restore verification, guarded `active_replacement` requiring confirmation phrase `"REPLACE ACTIVE VAULT"` + pre-restore safety backup + rollback snapshot, and `python -m app.cli_backup`.
- **Formula-Safe PII-Gated CSV/JSON Export (`export_service.py`):**
  - Non-recoverable exports across 12 entity groups (never exporting resume PDF/`.tex`, certificates, API tokens, or cookies), `=/+/-/@/\t/\r` spreadsheet formula prefix neutralization (`sanitize_csv_cell`), preview-first PII confirmation gate, and entity checksum manifests.
- **Deterministic Local Security Audit & Release Verification (`security_audit_service.py`, `release_verification_service.py`):**
  - 10-check static & runtime configuration audit (`sec_audit_v1.0`) with zero external network scans (`0` critical, `0` high findings) plus 5-state (`passed`/`failed`/`blocked`/`not_run`/`manual_verification_required`) release readiness runner.
- **API & Frontend (`api/v1/system_hardening.py`, `systemHardening.ts`, `BackupsPage.tsx`):**
  - Mounted `/api/v1/system/*` endpoints and activated `/backups` sidebar route.

### Verified
- `uv lock --check --offline`: resolved 30 packages cleanly.
- Backend `pytest`: **156/156 passed** (including full 20-step Phase 2–12 Playwright E2E workflow).
- Frontend `vitest`: **44/44 test files (`53/53` tests) passed**; `tsc -b && vite build` clean (`1746` modules transformed, `3.42s`).
- Fresh disposable SQLite migration check (`0001..0044`): `44` applied, `integrity_check = ok`, `FK = []`, `wal`.
- Live SQLite (`D:\JobOS_Data\System\job_os.db`): `44` migrations applied, `integrity_check = ok`, `FK = []`, zero synthetic rows; isolated `uvicorn` + `pnpm preview` HTTP smoke checks passed (`SMOKE_OK ok 0 sec_audit_v1.0 0 0 True`).

---

## [0.12.1-p12.02] — 2026-12-11 (Milestone P12.02 — Verified)

### Added
- **Migration `0043_readiness_indicators.sql`:** Forward-only schema adding `readiness_indicator_snapshots` and `readiness_recommendation_states`.
- **Transparent Readiness Indicators (`P12.02`):**
  - `backend/app/schemas/readiness.py`, `backend/app/services/readiness_service.py`, `backend/app/api/v1/readiness.py` (`/api/v1/readiness/{overview,snapshots/capture,pipeline-config,recommendations/*}`).
  - Three intentionally non-combined indicators: `readiness_v1.0` (6-component prep completeness keeping unassessed/stale items honest without treating unverified courses or drafts as released/verified), `competitiveness_v1.0` (role-specific JD alignment with 7 evidence tiers, `Not enough data` fallback, and explicit non-ATS disclaimer), and `pipeline_health_v1.0` (pause-safe neutral hygiene + `no_response_recorded` vs `no_response_received` vs `response_unknown` distinction).
  - `frontend/src/api/readiness.ts` and `ReadinessIndicatorsPanel.tsx` integrated cleanly under `/analytics?tab=readiness`.

### Verified
- `uv lock --check --offline`: resolved 30 packages cleanly.
- Backend `pytest`: **153/153 passed**; Frontend `vitest`: **43/43 test files (52/52 tests) passed**; `tsc -b && vite build` clean (`1744` modules built).
- Live SQLite (`D:\JobOS_Data\System\job_os.db`): 43 migrations applied cleanly, `PRAGMA integrity_check = ok`, zero FK errors, zero synthetic rows.

---

## [0.12.0-p12.01] — 2026-12-11 (Milestone P12.01 — Verified)

### Added
- **Migration `0042_career_analytics.sql`:** Forward-only schema adding `job_role_classifications` (user category overrides preserving original `jobs.title` intact) plus composite indexes for event, contact-interaction, and verification-state analytics.
- **Career & Pipeline Analytics (`P12.01`):**
  - `backend/app/schemas/career_analytics.py`, `backend/app/services/career_analytics_service.py`, `backend/app/api/v1/career_analytics.py` (`/api/v1/analytics/career/{dashboard,conversion-funnel,role-categories,sources,resume-versions,response-times}` and `PUT /role-categories/{job_id}`).
  - Timezone-aware presets (`30d`, `90d`, `6m`, `12m`, `all`, `custom`) and multi-filters (`company_id`, `role_category`, `source`, `application_status`, `resume_version_id`) preserving P3.01 `/analytics/*` compatibility.
  - Explicit separation of started vs submitted vs confirmed submitted vs uncertain (`submission_status_unknown`) submissions, exact funnel transition numerators/denominators, non-double-counted events, `Unknown/Unclassified` role and `Unknown/Unrecorded` source buckets (feed origin vs hosted ATS), observational resume-version associations (`Unknown/Unlinked` for unassociated apps), and recorded response-time statistics keeping unanswered applications separate.
  - Frontend `frontend/src/api/careerAnalytics.ts`, `AnalyticsPage.tsx`, and activated `/analytics` route/nav item (`docs/ANALYTICS_AND_READINESS.md`, `ANALYTICS_METRICS.md`).

### Verified
- `uv lock --check --offline`: resolved 30 packages cleanly.
- Backend `pytest`: **151/151 passed**; Frontend `vitest`: **42/42 test files (51/51 tests) passed**; `tsc -b && vite build` clean (`1742` modules built).
- Live SQLite (`D:\JobOS_Data\System\job_os.db`): 42 migrations applied cleanly, `PRAGMA integrity_check = ok`, zero foreign-key violations, zero synthetic rows.

---

## [0.11.2-p11.03] — 2026-12-11 (Milestone P11.03 — Verified)

### Added
- **Migration `0041_submission_verification.sql`:** Forward-only schema adding `submission_verifications`, `submission_proof_artifacts`, and trigger-immutable `submission_verification_events`.
- **Submission Verification & Proof Engine (`P11.03`):**
  - `backend/app/schemas/submission.py`, `backend/app/services/submission_verification_service.py`, `backend/app/api/v1/submissions.py` (`/api/v1/automation/submissions*`, 9 routes).
  - Pre-submit human checklist summarizing approved fields, edited/skipped/unverified counts, P7.04/P7.05 approved document hashes, and manual-only reminder (work authorization, legal declarations, consent, e-signature, OTP/CAPTCHA).
  - Human submission handoff (`autofill_handoff`) with single-request external POST observation and visible browser handoff; backend **never** auto-clicks Employer Submit/Apply/Next/Continue.
  - Strict anti-false-positive post-submit verification: positive confirmation phrases/elements paired with ATS confirmation URL patterns and no blocking form/validation errors; conservative `unknown_needs_manual_check` and `submission_failed` outcomes when ambiguous.
  - Explicit-regex confirmation ID extraction (`req-id`, `application id`, `confirmation id`, `reference number`, Greenhouse/Lever/Ashby patterns) without guessing numbers as IDs, plus manual confirmation-ID recording.
  - Privacy-minimized proof screenshots stored only under `D:\JobOS_Data\Companies\<company_slug>\Applications\<app_id>\Proofs\` via Vault path safety; targeted confirmation container capture with temporary field/PII masking, optional unmasked approval gate (`approve`), manual screenshot/receipt upload (`manual-upload` base64 JSON), and gated application transition to `submitted` only with confirmed submission proof or explicit user verification + timestamp/confirmation note.
  - Reusable `SubmissionVerificationPanel.tsx` and `frontend/src/api/submissions.ts` integrated into `JobDetailPage.tsx` and `ApplicationsPage.tsx`, plus `docs/SUBMISSION_VERIFICATION.md`.

### Verified
- `uv lock --check --offline`: resolved 30 packages cleanly.
- Backend `pytest`: **149/149 passed** (including P11.01–P11.03 real Playwright verification E2E and anti-false-positive suites).
- Frontend `vitest`: **41/41 test files (50/50 tests) passed**; `tsc -b && vite build` clean (`1740` modules built).
- Live SQLite (`D:\JobOS_Data\System\job_os.db`) migrated cleanly to 41 migrations (`PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []`, zero synthetic rows).

---

## [0.11.1-p11.02] — 2026-12-11 (Milestone P11.02 — Verified)

### Added
- Forward-only SQLite migration `0040_autofill_runner.sql` creating `autofill_sessions`, `autofill_session_fields`, `autofill_document_approvals`, and trigger-enforced append-only `autofill_session_events`.
- Extended [form_dom_extractor.py](backend/app/services/form_dom_extractor.py) + [form_analyzer_service.py](backend/app/services/form_analyzer_service.py) with deterministic `dom_id`/`dom_name`/`autocomplete` locator metadata and strict detection for `otp_verification`, `legal_declaration`, `consent_terms`, and `electronic_signature`.
- Implemented [autofill_browser_manager.py](backend/app/services/autofill_browser_manager.py), [autofill_service.py](backend/app/services/autofill_service.py), [schemas/autofill.py](backend/app/schemas/autofill.py), and `/api/v1/automation/autofill*` routes in [api/v1/autofill.py](backend/app/api/v1/autofill.py) mounted in [router.py](backend/app/api/v1/router.py) & wired into [main.py](backend/app/main.py) startup recovery / shutdown cleanup:
  - Enforces non-carryover per-application review checklists bound to live `schema_sha256` and `candidate_data_fingerprint`, issuing 15-minute single-use `SHA-256`-hashed tokens invalidated on drift, edits, expiry, or replay.
  - Strictly locks work authorization, sponsorship, consent checkboxes, legal declarations, signatures, OTP, and EEOC fields as `manual_required`, and verifies P7.04 PDF QA (`passed`/`passed_with_warnings`) + P7.05 status + exact disk `SHA-256` before document upload approval.
  - Executes visible/isolated Playwright Chrome/Edge sessions stopping cleanly at `filled_pending_review` or `paused_for_human` (OTP, CAPTCHA, login wall, schema drift, validation errors, multi-step `Next` boundaries, or aborted unintended `POST` writes) without ever clicking Submit.
- Built [AutofillRunnerPanel.tsx](frontend/src/components/AutofillRunnerPanel.tsx), [autofill.ts](frontend/src/api/autofill.ts), [AutofillRunnerPanel.test.tsx](frontend/src/components/AutofillRunnerPanel.test.tsx), integrated into [JobDetailPage.tsx](frontend/src/pages/JobDetailPage.tsx), [ApplicationsPage.tsx](frontend/src/pages/ApplicationsPage.tsx), and [navigation.ts](frontend/src/navigation.ts), authored [docs/APPLICATION_AUTOFILL.md](docs/APPLICATION_AUTOFILL.md), and synchronized project documentation.

### Verified
- Backend `uv lock --check --offline` + `pytest`: `147 passed` (`tests/test_p11_02_autofill.py` real Playwright autofill, OTP/schema-drift/network-POST trap/multi-step pauses + complete Phase 1–11 suite); live `D:\JobOS_Data\System\job_os.db` verified across `40` migrations (`integrity_check: ok`, `foreign_key_check: []`, `0` sessions/applications).
- Frontend `vitest`: `40` test files, `49 passed`; `tsc -b && vite build`: `1,738` modules cleanly built in `3.06s`.

---

## [0.11.0-p11.01] — 2026-12-10 (Milestone P11.01 — Verified)

### Added
- Added Apache-2.0 `playwright==1.65.3` + `greenlet==3.5.6` cleanly to [pyproject.toml](backend/pyproject.toml) / `uv.lock` (`D:\JobOS\.venv`), configured to reuse already-installed local Windows Chrome/Edge (`chrome.exe` / `msedge.exe`) or optional Chromium in `E:\JobOS_Cache\playwright` with zero automatic browser downloads.
- Forward-only SQLite migration `0039_form_analyzer.sql` creating `form_analysis_runs`, `form_analysis_snapshots`, `form_detected_fields`, `form_field_mappings`, and trigger-enforced append-only `form_analysis_audit_logs`.
- Implemented [form_dom_extractor.py](backend/app/services/form_dom_extractor.py), [form_analyzer_browser.py](backend/app/services/form_analyzer_browser.py), [form_analyzer_service.py](backend/app/services/form_analyzer_service.py), [schemas/form_analyzer.py](backend/app/schemas/form_analyzer.py), and `/api/v1/automation/form-analyzer*` endpoints in [api/v1/form_analyzer.py](backend/app/api/v1/form_analyzer.py) mounted in [router.py](backend/app/api/v1/router.py):
  - Strictly read-only DOM/ARIA extraction across Greenhouse, Lever, Ashby, embedded ATS iframes, file upload rules, custom/unsupported controls, and single-step multi-step pauses without clicking, typing, uploading, or submitting.
  - Enforces HTTPS + public DNS/IP SSRF blocking across targets, server redirects (`route.fetch(max_redirects=0)`), and subframes, redacts URL tokens, blocks non-GET mutations, uses ephemeral incognito contexts, and never stores raw HTML, cookies, hidden CSRF values, or existing field values.
  - Produces non-authoritative Career Vault mapping suggestions (excluding `L0` skills and blocking auto-answers on sponsorship/EEOC/salary/work-auth), supports manual mapping confirmation/overrides, preserves reviewed parent snapshots, marks stale baselines cleanly, and computes granular field/label/required/option/validation diffs.
- Built [FormAnalyzerPanel.tsx](frontend/src/components/FormAnalyzerPanel.tsx), [formAnalyzer.ts](frontend/src/api/formAnalyzer.ts), integrated into [JobDetailPage.tsx](frontend/src/pages/JobDetailPage.tsx) and [ApplicationsPage.tsx](frontend/src/pages/ApplicationsPage.tsx), updated [navigation.ts](frontend/src/navigation.ts), added [FormAnalyzerPanel.test.tsx](frontend/src/components/FormAnalyzerPanel.test.tsx), authored [docs/PLAYWRIGHT_FORM_ANALYZER.md](docs/PLAYWRIGHT_FORM_ANALYZER.md), and synchronized project documentation.

### Verified
- Backend `uv lock --check --offline` + `pytest`: `145 passed` (`tests/test_p11_01_form_analyzer.py` executing real headless Playwright HTML fixtures + Phase 1–10 suite); live `D:\JobOS_Data\System\job_os.db` verified across `39` migrations (`integrity_check: ok`, `foreign_key_check: []`, `0` runs/snapshots/applications).
- Frontend `vitest`: `39` test files, `48 passed`; `tsc -b && vite build`: `1,736` modules cleanly built.

---

## [0.10.1-p10.02] — 2026-12-10 (Milestone P10.02 — Complete Phase 10 Verified)

### Added
- Forward-only SQLite migration `0038_outreach_drafts.sql` creating `outreach_drafts`, `outreach_draft_versions`, and trigger-enforced append-only `outreach_draft_audit_logs`.
- Implemented [outreach_service.py](backend/app/services/outreach_service.py), [schemas/outreach.py](backend/app/schemas/outreach.py), `/api/v1/outreach*` endpoints in [api/v1/outreach.py](backend/app/api/v1/outreach.py), mounted in [router.py](backend/app/api/v1/router.py), registered `outreach.draft_message` in [registry.py](backend/app/services/agents/registry.py) + `"outreach"` `TaskCategory` in [schemas/agents.py](backend/app/schemas/agents.py), and extended [privacy_gate.py](backend/app/services/agents/privacy_gate.py) to classify & redact contact PII (`contact_name`, `contact_email`, `recipient_name`, `recipient_email`, `contact_private_notes`):
  - Supports 12 outreach/follow-up purposes, 4 formats (`email`, `linkedin_connection` <= 300 chars, `linkedin_message`, `follow_up`), 4 tones, and 3 lengths grounded strictly from verified profile/education, evidenced `L1`–`L5` skills, approved resumes, verified `project_deep_dives`, and P6.03 `Verified`/`Likely` claims (strictly excluding `L0`, `Unverified`, quarantined claims, and `private_notes`).
  - Forbids fabricating prior conversations when `0` confirmed `contact_interactions` exist, enforces polite non-assumed referral/alumni wording, preserves `generated_*` baselines separately from `edited_*` revisions, exports clean `.txt`/`.md`, and creates an outgoing `contact_interactions` row **only** on explicit `confirm-sent` confirmation (blocks `do_not_contact` with `409 Conflict`).
- Built [OutreachDrafterPanel.tsx](frontend/src/components/OutreachDrafterPanel.tsx), [outreach.ts](frontend/src/api/outreach.ts), integrated into [NetworkingPage.tsx](frontend/src/pages/NetworkingPage.tsx), updated [navigation.ts](frontend/src/navigation.ts), added [OutreachDrafterPanel.test.tsx](frontend/src/components/OutreachDrafterPanel.test.tsx), updated [NetworkingPage.test.tsx](frontend/src/pages/NetworkingPage.test.tsx), authored [docs/OUTREACH_MESSAGE_DRAFTER.md](docs/OUTREACH_MESSAGE_DRAFTER.md), and synchronized all project docs.

### Verified
- Backend `uv lock --check --offline` + `pytest`: `143 passed` (`tests/test_p10_02_outreach.py`, `tests/test_p10_01_contacts.py` + complete Phase 1–9 suite); live `D:\JobOS_Data\System\job_os.db` verified across `38` migrations (`integrity_check: ok`, `foreign_key_check: []`, `0` contacts/interactions/drafts).
- Frontend `vitest`: `38` test files, `47 passed`; `tsc -b && vite build`: `1,734` modules cleanly built.
- Live isolated `uvicorn` + `vite preview` smoke verification passed (`200 ok`, `['outreach.draft_message']`, `200`, HTML `JOB OS`).

---

## [0.10.0-p10.01] — 2026-12-10 (Milestone P10.01 — Verified)

### Added
- Forward-only SQLite migration `0037_contacts_and_interactions.sql` creating `contacts`, `contact_opportunity_links`, trigger-immutable `contact_status_history`, `contact_interactions`, trigger-immutable `contact_interaction_audit_logs`, `contact_dedup_decisions`, and extending `follow_ups.contact_id`.
- Implemented [contacts_service.py](backend/app/services/contacts_service.py), [schemas/contacts.py](backend/app/schemas/contacts.py), `/api/v1/contacts*` endpoints in [api/v1/contacts.py](backend/app/api/v1/contacts.py), contact-linked follow-up support in [followups_service.py](backend/app/services/followups_service.py), and `"contacts"` Global Search indexing in [search_service.py](backend/app/services/search_service.py) & [api/v1/search.py](backend/app/api/v1/search.py):
  - Full CRUD across 7 contact categories, optional contact metadata kept blank when unprovided, multi-opportunity linking across companies/jobs/applications without duplicating contacts, normalized email/LinkedIn deduplication with non-destructive merge/distinct decisions, DNC & recent-contact anti-spam warnings, and audit-logged confirmed interactions.
- Built [NetworkingPage.tsx](frontend/src/pages/NetworkingPage.tsx), [contacts.ts](frontend/src/api/contacts.ts), mounted `/networking` in [App.tsx](frontend/src/App.tsx), [navigation.ts](frontend/src/navigation.ts), [AppShell.tsx](frontend/src/components/AppShell.tsx), updated [search.ts](frontend/src/api/search.ts), added [NetworkingPage.test.tsx](frontend/src/pages/NetworkingPage.test.tsx) and [docs/CONTACT_MANAGER.md](docs/CONTACT_MANAGER.md).

### Verified
- Backend `uv lock --check --offline` + `pytest`: `140 passed` (`tests/test_p10_01_contacts.py`, `tests/test_p3_03_search.py` + complete Phase 1–9 suite); live `D:\JobOS_Data\System\job_os.db` migrated across `37` migrations (`integrity_check: ok`, `foreign_key_check: []`, `0` contacts/interactions).
- Frontend `vitest`: `37` test files, `45 passed`; `tsc -b && vite build`: `1,732` modules cleanly built.

---

## [0.9.2-p9.03] — 2026-12-10 (Milestone P9.03 — Complete Phase 9 Verified)

### Added
- Forward-only SQLite migration `0036_interview_scoring_and_weak_topics.sql` creating `mock_interview_evaluations` and `interview_weak_topic_status`.
- Implemented [interview_evaluation_service.py](backend/app/services/interview_evaluation_service.py), extended [schemas/mock_interviews.py](backend/app/schemas/mock_interviews.py), [mock_interview_service.py](backend/app/services/mock_interview_service.py), [api/v1/interviews.py](backend/app/api/v1/interviews.py), and activated orchestrator tasks `interview_prep.evaluate_answer` + `interview_prep.mock_session` in [registry.py](backend/app/services/agents/registry.py):
  - Category-specific weighted rubrics (`rubric_v1.0`, exact weight sum `1.00`) across all 7 categories (`dsa`, `python`, `sql`, `ml`, `technical`, `hr`, `project_deep_dive`) supporting deterministic offline evaluation, P6.01-orchestrated local Ollama, privacy-gated consented Gemini cloud evaluation, and explicit `self_review` scores.
  - Strict post-submission ideal reference answer unlock (`POST .../ideal-answer`, blocked `409 Conflict` before submission) with usefulness feedback (`PATCH .../ideal-answer/feedback`), HR non-fabrication placeholders, and P9.01 evidence links.
  - Multi-sample weak-topic tracker (`GET /api/v1/interviews/weak-topics`) enforcing `min_attempts >= 2` (`insufficient_samples` below threshold), recency-weighted + unweighted averages, trend detection, source separation, priority/dismiss/resolve actions, and deduplicated Phase 8 Shared Learning Track sync without auto-promoting `L0`–`L5` skills.
- Built [WeakTopicsPanel.tsx](frontend/src/components/WeakTopicsPanel.tsx), upgraded [MockInterviewRunner.tsx](frontend/src/components/MockInterviewRunner.tsx), [mockInterviews.ts](frontend/src/api/mockInterviews.ts), [InterviewsPage.tsx](frontend/src/pages/InterviewsPage.tsx), [navigation.ts](frontend/src/navigation.ts), [WeakTopicsPanel.test.tsx](frontend/src/components/WeakTopicsPanel.test.tsx), and [docs/INTERVIEW_SCORING_AND_WEAK_TOPICS.md](docs/INTERVIEW_SCORING_AND_WEAK_TOPICS.md).

### Verified
- Backend `uv lock --check --offline` + `pytest`: `138 passed` (`tests/test_p9_03_scoring_and_weak_topics.py`, `tests/test_p9_02_mock_interviews.py`, `tests/test_p9_01_project_deep_dive.py` + complete Phase 1–8 suite); live `D:\JobOS_Data\System\job_os.db` migrated across `36` migrations (`integrity_check: ok`, `foreign_key_check: []`, `0` sessions/evaluations).
- Frontend `vitest`: `36` test files, `44 passed`; `tsc -b && vite build`: `1,730` modules cleanly built.
- Live isolated `uvicorn` + `vite preview` smoke verification passed (`200`, `42` seeded questions, active `interview_prep` tasks, `201` session start).

---

## [0.9.1-p9.02] — 2026-12-10 (Milestone P9.02 — Verified)

### Added
- Forward-only SQLite migration `0035_mock_interviews.sql` creating `interview_question_bank`, `mock_interview_sessions`, `mock_interview_session_questions`, `mock_interview_answers` (trigger-immutable `original_answer_text`), `mock_interview_answer_revisions`, and trigger-enforced append-only `mock_interview_audit_logs`.
- Implemented [interview_question_bank.py](backend/app/services/interview_question_bank.py), [mock_interview_service.py](backend/app/services/mock_interview_service.py), [schemas/mock_interviews.py](backend/app/schemas/mock_interviews.py), and P9.02 endpoints in [api/v1/interviews.py](backend/app/api/v1/interviews.py):
  - Curated offline bank across DSA, Python, SQL, ML, Technical Fundamentals, and HR/STAR (`beginner`/`intermediate`/`advanced`) plus dynamic reuse of P9.01 Project Deep-Dives and job/Phase 8 gap prioritization.
  - Strict server-enforced 1-question-at-a-time state machine (never leaking pending questions or reference answers before due), pause/resume/skip/early-complete/abandon lifecycle controls, frozen question snapshots per session, and auditable answer revisions preserving `original_answer_text` immutably.
- Built [MockInterviewRunner.tsx](frontend/src/components/MockInterviewRunner.tsx), [mockInterviews.ts](frontend/src/api/mockInterviews.ts), integrated tabs in [InterviewsPage.tsx](frontend/src/pages/InterviewsPage.tsx), updated [navigation.ts](frontend/src/navigation.ts), [MockInterviewRunner.test.tsx](frontend/src/components/MockInterviewRunner.test.tsx), and [docs/MOCK_INTERVIEWER.md](docs/MOCK_INTERVIEWER.md).

### Verified
- Backend `uv lock --check --offline` + `pytest`: `135 passed` (`tests/test_p9_02_mock_interviews.py` + complete Phase 1–9 suite); live `D:\JobOS_Data\System\job_os.db` migrated cleanly across `35` migrations (`integrity_check: ok`, `foreign_key_check: []`, `0` sessions).
- Frontend `vitest`: `35` test files, `43 passed`; `tsc -b && vite build`: `1,729` modules cleanly built.

---

## [0.9.0-p9.01] — 2026-12-10 (Milestone P9.01 — Verified)

### Added
- Forward-only SQLite migration `0034_project_deep_dives.sql` creating `project_deep_dives`, `project_deep_dive_claims`, `project_deep_dive_questions`, and trigger-enforced append-only `project_deep_dive_audit_logs`.
- Implemented [project_deep_dive_service.py](backend/app/services/project_deep_dive_service.py), [schemas/project_deep_dives.py](backend/app/schemas/project_deep_dives.py), `/api/v1/interviews*` routes in [api/v1/interviews.py](backend/app/api/v1/interviews.py) mounted in [router.py](backend/app/api/v1/router.py), and orchestrator task `project_deep_dive.generate` in [registry.py](backend/app/services/agents/registry.py):
  - Generates evidence-backed 30s pitches (~55–75w target), 2m explanations (~200–260w target), verified architecture walkthroughs + code-grounded Mermaid diagrams, tailored trade-off answers, and interview Q&As strictly from `github_repositories`, `project_analysis_snapshots`, `project_contributions`, `project_skill_links`, `skill_evidence`, and optional `job_id` requirements.
  - Enforces prompt-injection sanitization on repository descriptions/READMEs/commits, excludes manifest-only dependencies (`used_in_code = 0`) and unverified metrics/README claims, protects ownership scope (`unconfirmed` / `team_project`), marks missing-evidence answers `needs_user_confirmation` without fabrication, tracks `source_fingerprint` staleness, previews regenerations safely before creating successor versions, supports optional zero-new-number Ollama polish, and exports `.md` / `.txt`.
- Activated `/interviews` ([InterviewsPage.tsx](frontend/src/pages/InterviewsPage.tsx), [ProjectDeepDiveEditor.tsx](frontend/src/components/ProjectDeepDiveEditor.tsx), [projectDeepDives.ts](frontend/src/api/projectDeepDives.ts), [navigation.ts](frontend/src/navigation.ts), [App.tsx](frontend/src/App.tsx)) plus `"Prepare Deep-Dive"` shortcut on [GitHubProjectsPage.tsx](frontend/src/pages/GitHubProjectsPage.tsx), [InterviewsPage.test.tsx](frontend/src/pages/InterviewsPage.test.tsx), and [docs/PROJECT_DEEP_DIVE.md](docs/PROJECT_DEEP_DIVE.md).

### Verified
- Backend `uv lock --check --offline` + `pytest`: `132 passed` (`tests/test_p9_01_project_deep_dive.py` + complete Phase 1–9 suite); live `D:\JobOS_Data\System\job_os.db` migrated cleanly across `34` migrations (`integrity_check: ok`, `foreign_key_check: []`, `0` synthetic rows).
- Frontend `vitest`: `34` test files, `42 passed`; `tsc -b && vite build`: `1,727` modules cleanly built.
- Live isolated `uvicorn` + `vite preview` smoke test passed (`/api/v1/health`, `/`, `/api/v1/interviews/projects`, `/api/v1/interviews/deep-dives`).

---

## [0.8.0-p8.03] — 2026-12-10 (Milestone P8.03 — Complete Phase 8 Verified)

### Added
- Forward-only SQLite migration `0033_assessments_and_study_planner.sql` creating `skill_assessments`, `skill_assessment_questions`, `skill_assessment_attempts` (`CHECK(skill_level_auto_promoted = 0)`), `study_planner_preferences`, `study_plan_sessions`, and trigger-enforced append-only `study_planner_audit_logs`.
- Implemented [assessments_service.py](backend/app/services/assessments_service.py), [study_planner_service.py](backend/app/services/study_planner_service.py), [schemas/assessments_planner.py](backend/app/schemas/assessments_planner.py), P8.03 routes in [api/v1/learning.py](backend/app/api/v1/learning.py), and orchestrator tasks `assessments.evaluate_attempt`, `assessments.draft_questions_ollama`, `study_planner.generate_plan`, and `study_planner.rebalance_plan` in [registry.py](backend/app/services/agents/registry.py):
  - Curated offline & custom objective question banks (`mcq`, `multi_select`, `true_false`) separated cleanly from rubric-guided `self_eval_short` checks, immutable frozen question snapshots (`version_tag`), weak-subtopic detection, optional zero-PII Ollama question drafting tagged `ai_draft` & `user_reviewed=false`, and explicit-only `L0`–`L5` Skills Matrix updates.
  - Deterministic timezone-aware study scheduler (`Asia/Kolkata` default) honoring daily target/max caps, weekly caps, preferred days, unavailable dates, prerequisite order, explicit budget shortfall warnings, and preview-before-apply adaptive replanning that protects completed history and `is_manually_edited` slots.
  - Honest 4-signal `GET /api/v1/learning/progress` distinguishing track module progress, study time, objective quiz scores, and verified `skills` proficiency.
- Built [AssessmentsSection.tsx](frontend/src/components/AssessmentsSection.tsx), [StudyPlannerSection.tsx](frontend/src/components/StudyPlannerSection.tsx), [LearningProgressSection.tsx](frontend/src/components/LearningProgressSection.tsx), [assessmentsPlanner.ts](frontend/src/api/assessmentsPlanner.ts), full tabbed [LearningPage.tsx](frontend/src/pages/LearningPage.tsx), updated [SkillsPage.tsx](frontend/src/pages/SkillsPage.tsx) & [navigation.ts](frontend/src/navigation.ts), [AssessmentsAndPlanner.test.tsx](frontend/src/components/AssessmentsAndPlanner.test.tsx), and [docs/ASSESSMENTS_AND_STUDY_PLANNER.md](docs/ASSESSMENTS_AND_STUDY_PLANNER.md).

### Verified
- Backend `uv lock --check --offline` + `pytest`: `130 passed` (`tests/test_p8_03_assessments_planner_e2e.py` + complete Phase 1–8 suite); live `D:\JobOS_Data\System\job_os.db` migrated cleanly across `33` migrations (`integrity_check: ok`, `foreign_key_check: []`, zero synthetic test rows).
- Frontend `vitest`: `33` test files, `41 passed`; `tsc -b && vite build`: `1,724` modules cleanly built.
- Live simultaneous `uvicorn` + `vite preview` HTTP smoke check passed cleanly (`Asia/Kolkata` timezone verified).

---

## [0.8.0-p8.02] — 2026-12-10 (Milestone P8.02 — Verified)

### Added
- Forward-only SQLite migration `0032_shared_learning_tracks.sql` creating `learning_tracks` (`UNIQUE(canonical_key, track_scope)`), `learning_track_job_links`, `learning_track_modules`, `learning_track_resources` (`CHECK(access_verified_free = 1)`), and trigger-protected append-only `learning_track_audit_logs`.
- Implemented [learning_tracks_service.py](backend/app/services/learning_tracks_service.py), [schemas/learning_tracks.py](backend/app/schemas/learning_tracks.py), `/api/v1/learning/tracks*` endpoints in [api/v1/learning.py](backend/app/api/v1/learning.py), and orchestrator task `learning_tracks.generate_starter_track` (+ implemented `learning_plan.generate_shared_track`) in [registry.py](backend/app/services/agents/registry.py):
  - Guarantees **one canonical skill -> one active shared track -> many linked jobs** via alias normalization across `"Postgres"`, `"PostgreSQL"`, `"psql"`, etc., preserving all study progress if an individual job is unlinked and freezing `archived` track history cleanly.
  - Generates 4 authored starter modules with cycle-checked prerequisite DAGs, strict completion ordering (overrideable explicitly only), strict `₹0` verified free resource attachment rejecting `paid`/`freemium`/`unknown` items, SSRF-checked URL validation, and zero auto-promotion of official `L0`–`L5` `skills.proficiency_level`.
- Added [SharedTracksSection.tsx](frontend/src/components/SharedTracksSection.tsx), [learningTracks.ts](frontend/src/api/learningTracks.ts), [JobLearningTracksPanel.tsx](frontend/src/components/JobLearningTracksPanel.tsx), tabbed gap-to-track flow on [LearningPage.tsx](frontend/src/pages/LearningPage.tsx), and [SharedTracksSection.test.tsx](frontend/src/components/SharedTracksSection.test.tsx); documented in [docs/LEARNING_TRACKS.md](docs/LEARNING_TRACKS.md).

### Verified
- Backend `uv lock --check --offline` + `pytest`: `128 passed` (`tests/test_p8_02_shared_learning_tracks.py` + full Phase 1–8 suite); live `D:\JobOS_Data\System\job_os.db` migrated cleanly across `32` migrations (`integrity_check: ok`, `foreign_key_check: []`).
- Frontend `vitest`: `32` test files, `40 passed`; `tsc -b && vite build`: `1,720` modules cleanly built.

---

## [0.8.0-p8.01] — 2026-12-10 (Milestone P8.01 — Verified)

### Added
- Forward-only SQLite migration `0031_skill_gap_aggregator.sql` creating `skill_normalization_aliases`, `skill_gap_aggregation_runs`, and `skill_gap_items`.
- Implemented [skill_gap_service.py](backend/app/services/skill_gap_service.py), [schemas/skill_gaps.py](backend/app/schemas/skill_gaps.py), and P8.01 routes in [api/v1/learning.py](backend/app/api/v1/learning.py) (`/api/v1/skills/gaps/*`), and registered `skills.aggregate_cross_job_gaps` in [registry.py](backend/app/services/agents/registry.py):
  - Configurable job scopes (`active`, `all`, `shortlisted`, `applied`, `saved`, `custom`) excluding terminal `rejected`/`withdrawn`/`job_closed` roles by default and surfacing incomplete or stale-JD jobs explicitly without fabricating requirements.
  - Controlled canonical synonym normalization (`Machine Learning`/`ML`, `NLP`, `LLMs`/`GenAI`, `RAG`, `PostgreSQL`/`Postgres`, `RESTful APIs`) strictly isolating distinct tech (`Java` vs `JavaScript`, `C` vs `C++` vs `C#`, `React` vs `React Native`, `SQL` vs `SQLite` vs `PostgreSQL`), with persistent manual review for slash/ambiguous phrases.
  - Zero per-job double-counting, honest L0–L5 readiness & verified-evidence separation (`already_demonstrated` vs `insufficient_evidence` vs `insufficient_proficiency` vs `missing_skill`), explainable `gap_priority_v1.0` scoring (`NOT an ATS score`), and automatic `source_fingerprint` staleness alerts.
- Activated `/learning` route ([LearningPage.tsx](frontend/src/pages/LearningPage.tsx), [SkillGapAnalysisSection.tsx](frontend/src/components/SkillGapAnalysisSection.tsx), [skillGaps.ts](frontend/src/api/skillGaps.ts)) with shortcuts from `SkillsPage` and `JobDetailPage`; documented in [docs/SKILL_GAP_ANALYSIS.md](docs/SKILL_GAP_ANALYSIS.md).

### Verified
- Backend `uv lock --check --offline` + `pytest`: `127 passed` (`tests/test_p8_01_skill_gap_aggregator.py` + full Phase 1–8 suite); `D:\JobOS_Data\System\job_os.db` migrated cleanly across `31` migrations (`integrity_check: ok`, `foreign_key_check: []`).
- Frontend `vitest`: `31` test files, `38 passed`; `tsc -b && vite build`: `1,717` modules cleanly built.

---

## [0.7.0-p7.05b] — 2026-12-10 (Milestone P7.05B — Phase 7 Complete)

### Added
- Forward-only SQLite migration `0030_cover_letters.sql` creating `cover_letters` and **trigger-enforced append-only** `cover_letter_audit_logs` (`BEFORE UPDATE`/`DELETE` `ABORT` triggers).
- Implemented [cover_letter_service.py](backend/app/services/cover_letter_service.py), [schemas/cover_letters.py](backend/app/schemas/cover_letters.py), and [api/v1/cover_letters.py](backend/app/api/v1/cover_letters.py) mounted on `/api/v1/jobs/{job_id}/cover-letters*`, and registered `cover_letters.generate_draft` & `cover_letters.review_evidence` in [registry.py](backend/app/services/agents/registry.py):
  - Generates job-specific cover letters grounded strictly in verified Career Vault evidence, approved tailored resume versions, source-attributed P6.03 company claims (`Verified` included with URL, `Likely` explicitly hedged, `Unverified` automatically excluded from prose), and optional explicit `user_motivation` without inventing facts or auto-sending.
  - Supports `professional_direct`, `confident_natural`, and `concise` tones offline (`deterministic`) plus optional privacy-gated local Ollama refinement wrapped in `<untrusted_data>` tags with clean deterministic fallback.
  - Saves candidate manual edits in `user_edited_content_md` & active exports inside `Companies/<Slug>/03_Cover_Letter/v<N>_job_<job_id>/` while leaving `generated_content_md` and `generated_original.md` untouched byte-for-byte; runs `detect_ungrounded_sentences` cleanly and optionally binds `applications.cover_letter_ref`.
- Built [coverLetters.ts](frontend/src/api/coverLetters.ts) and [CoverLetterPanel.tsx](frontend/src/components/CoverLetterPanel.tsx) (+ Vitest suite) integrated into [JobDetailPage.tsx](frontend/src/pages/JobDetailPage.tsx); documented in [docs/COVER_LETTER_GENERATOR.md](docs/COVER_LETTER_GENERATOR.md).

### Verified
- Backend `uv lock --check --offline` + `pytest`: `126 passed` (`tests/test_p7_05_cover_letters_and_e2e.py` including Full Phase 7 Integrated E2E + full Phase 1–7 suite); `D:\JobOS_Data\System\job_os.db` migrated cleanly across `30` migrations (`integrity_check: ok`, `foreign_key_check: []`).
- Frontend `vitest`: `30` test files, `37 passed`; `tsc -b && vite build`: `1,714` modules cleanly built.

---

## [0.7.0-p7.05a] — 2026-12-10 (Milestone P7.05A — Verified)

### Added
- Forward-only SQLite migration `0029_resume_version_approval.sql` extending `resume_tailored_versions` (`parent_version_id`, `jd_extraction_run_id`, `latest_qa_run_id`, `latest_qa_status`, `version_status` state machine, `approved_pdf_sha256`, `approved_by`, `approved_at`, `released_at`, `linked_application_id`, `acknowledged_warnings_json`, `diff_summary_json`, `decision_reason`, `superseded_by_version_id`) and creating **trigger-enforced append-only** `resume_version_approval_events` (`BEFORE UPDATE` / `BEFORE DELETE` SQLite `ABORT` triggers).
- Implemented [resume_version_service.py](backend/app/services/resume_version_service.py), extended [latex_tailoring_service.py](backend/app/services/latex_tailoring_service.py), [resume_qa_service.py](backend/app/services/resume_qa_service.py), [schemas/resume_tailoring.py](backend/app/schemas/resume_tailoring.py), and [api/v1/resume_intelligence.py](backend/app/api/v1/resume_intelligence.py), and registered `resume_versions.generate_diff_summary` & `resume_versions.approve_version` in [registry.py](backend/app/services/agents/registry.py):
  - Generates deterministic human-readable diff summaries (`sections_modified`, `bullets_changed`, `skills_added`/`skills_removed`, `proposed_vs_rejected`, `evidence_links`, `page_count_delta`) persisted to `diff_summary.json` & `diff_summary.md` inside `Companies/<Slug>/02_Resume/v<N>_job_<job_id>/`.
  - Enforces strict release gates blocking approval if tailor changes are unreviewed, PDF QA is missing/stale/failed, or warnings lack explicit user acknowledgement; prevents `release` before formal `approved` state; writes `release_manifest.json` and optionally binds `applications.resume_version_ref`.
  - Automatically invalidates `approved`/`released` status (`-> needs_revision` + `approval_invalidated_hash_mismatch` event) whenever compiled PDF or tailored `.tex` SHA-256 changes on disk; preserves prior versions on disk when newer versions supersede.
  - Supports side-by-side two-version comparison (`GET /api/v1/jobs/{job_id}/resume-tailoring/compare`).
- Extended [resumeTailoring.ts](frontend/src/api/resumeTailoring.ts) and [ResumeTailoringPanel.tsx](frontend/src/components/ResumeTailoringPanel.tsx) (+ Vitest tests) with distinct draft/approved/invalidated badges, diff summary inspector, warning acknowledgement checkbox, transition controls, append-only audit timeline, and 2-version diff viewer; documented in [docs/RESUME_VERSION_APPROVAL.md](docs/RESUME_VERSION_APPROVAL.md).

### Verified
- Backend `pytest`: `124 passed` (`tests/test_p7_05_versions_and_approval.py` + full Phase 1–7 suite); `D:\JobOS_Data\System\job_os.db` migrated cleanly across `29` migrations (`integrity_check: ok`, `foreign_key_check: []`).
- Frontend `vitest`: `29` test files, `36 passed`; `tsc -b && vite build`: `1,712` modules cleanly built.

---

## [0.7.0-p7.04] — 2026-12-10 (Milestone P7.04 — Verified)

### Added
- Installed MIT-licensed offline `pyspellchecker==0.9.1` (zero transitive dependencies) inside `backend/.venv`.
- Forward-only SQLite migration `0028_resume_pdf_qa.sql` creating `pdf_qa_runs` and `pdf_qa_custom_dictionary`.
- Implemented [resume_qa_service.py](backend/app/services/resume_qa_service.py), [schemas/resume_qa.py](backend/app/schemas/resume_qa.py), and [api/v1/resume_qa.py](backend/app/api/v1/resume_qa.py) (`/api/v1/resumes/qa/*`), registering `resume_qa.run_pdf_quality_checks` and `resume_qa.generate_keyword_coverage_report` in [registry.py](backend/app/services/agents/registry.py):
  - Validates `%PDF-` signature, encryption/password locks, extractable text vs scanned/image-only PDFs (without fabricating OCR), and reading-order fragmentation.
  - Audits `/URI`, internal `/GoTo`, and visible inline hyperlinks cleanly with optional SSRF/robots-guarded external HTTP checks.
  - Supports configurable page limits (`exact_one_page`, `max_one_page`, `max_two_pages`, `no_strict_limit`) and sparse spillover page warnings without shrinking margins/fonts.
  - Runs offline spelling checking preserving technical/candidate vocabulary plus user custom dictionary CRUD.
  - Generates traceable Non-ATS JD keyword coverage (`evidenced_but_missing_from_pdf` vs `in_pdf_without_verified_evidence`), enforces PDF hash staleness invalidation without overwriting prior passing runs, and writes JSON/Markdown/text reports.
- Built [resumeQa.ts](frontend/src/api/resumeQa.ts) and [ResumePdfQaPanel.tsx](frontend/src/components/ResumePdfQaPanel.tsx) (+ Vitest suite) integrated into `ResumeVaultPage` and `ResumeTailoringPanel`; documented in [docs/RESUME_PDF_QA.md](docs/RESUME_PDF_QA.md).

### Verified
- Backend `pytest`: `122 passed` (`tests/test_p7_04_pdf_qa.py` + full Phase 1–7 suite).
- Frontend `vitest`: `29` test files, `35 passed`; `tsc -b && vite build`: `1,712` modules cleanly built.

---

## [0.7.0-p7.03] — 2026-12-03 (Milestone P7.03 — Verified)

### Added
- Forward-only SQLite migration `0027_resume_tailoring.sql` creating `resume_tailor_runs`, `resume_tailor_changes`, `resume_tailored_versions` (`baseline_tex_unmodified = 1`, `preamble_preserved = 1` invariants), and `resume_tailor_audit_logs`.
- Implemented [latex_tailoring_service.py](backend/app/services/latex_tailoring_service.py) & [schemas/resume_tailoring.py](backend/app/schemas/resume_tailoring.py), exposed on `/api/v1/jobs/{job_id}/resume-tailoring*` and `/api/v1/jobs/resume-tailoring/versions/{version_id}/files/{kind}`, and registered `resume_intelligence.tailor_latex_resume` in [registry.py](backend/app/services/agents/registry.py):
  - Comment-aware, balanced-brace LaTeX parser locking exact preamble & footer byte-for-byte, preserving nested macros (`\textbf{...}`, `\href{...}{...}`), and excluding complex structural blocks (`\begin{tabular*}`, etc.).
  - Generates deterministic offline evidence-backed Change Plans grounded strictly in P7.02 verified records (plus optional privacy-gated local Ollama refinement rejecting ungrounded metrics).
  - Enforces explicit human review (`approved` / `edited_approved` / `rejected`), separating AI proposals from user edits and rejecting unsafe TeX primitives or unbalanced braces.
  - Compiles approved edits via P7.01 isolated E: compilation inside immutable `Companies/<Company_Slug>/02_Resume/v<N>_job_<job_id>/` folders (`tailored_resume.tex`, `tailored_resume.pdf`, `diff.patch`, `change_plan.json`, `evidence_manifest.json`, `build_metadata.json`), flagging page overflow without shrinking margins/fonts.
- Built `frontend/src/api/resumeTailoring.ts` and `ResumeTailoringPanel.tsx` (+ Vitest suite) inside `JobDetailPage.tsx` with unified diff viewer, inline edit review, version history, and side-by-side baseline vs tailored PDF preview; synchronized [docs/RESUME_INTELLIGENCE.md](docs/RESUME_INTELLIGENCE.md).

### Verified
- Backend `pytest`: `119 passed` (`tests/test_p7_03_tailoring_and_e2e.py` + full Phase 1–7 suite).
- Frontend `vitest`: `28` test files, `34 passed`; `tsc -b && vite build`: `1710` modules cleanly built.

---

## [0.7.0-p7.02] — 2026-12-03 (Milestone P7.02 — Verified)

### Added
- Forward-only SQLite migration `0026_resume_evidence_mapping.sql` creating `jd_extraction_runs`, `jd_requirement_annotations`, `jd_requirement_evidence_maps`, `jd_coverage_snapshots` (`is_ats_score = 0` DB invariant), and `jd_mapping_audit_logs`.
- Implemented [resume_intelligence_service.py](backend/app/services/resume_intelligence_service.py), [schemas/resume_intelligence.py](backend/app/schemas/resume_intelligence.py), and [api/v1/resume_intelligence.py](backend/app/api/v1/resume_intelligence.py):
  - Sanitizes prompt-injection directives out of JD working copies without mutating raw stored JD (`jobs.jd_raw_text`), preserves multi-word engineering concepts cleanly, and deduplicates synonym clusters (`Postgres`/`PostgreSQL`, `K8s`/`Kubernetes`, `CI/CD`, etc.).
  - Discovers local evidence across Skills Matrix (`L0`–`L5`), verified `skill_evidence`, active/verified `certifications`, analyzed GitHub `project_analysis_snapshots` / `project_code_evidence` / `project_dependencies` / `project_test_evidence`, approved `resume_extracted_facts`, and `candidate_profile`/`education_records`.
  - Enforces non-inflation: sibling technologies map strictly to `transferable_evidence` (never promoted to `direct_evidence`), `L0` awareness skills & un-analyzed repo metadata stay `needs_review`, rejected resume facts stay excluded, and ungrounded manual claims return HTTP `400`/`404`.
  - Preserves human-confirmed, edited, and rejected evidence mappings across re-extraction runs and logs executions deterministically through `AgentOrchestrator` (`resume_intelligence.extract_jd_requirements`, `resume_intelligence.map_candidate_evidence`).
- Added `frontend/src/api/resumeIntelligence.ts`, `ResumeIntelligencePanel.tsx` (+ Vitest suite) inside `JobDetailPage.tsx` with transparent weighted non-ATS coverage disclaimer, classification filters, evidence source navigation, gap list, and Confirm/Reject controls; documented in [docs/RESUME_INTELLIGENCE.md](docs/RESUME_INTELLIGENCE.md).

### Verified
- Backend `pytest`: `116 passed` (`tests/test_p7_02_evidence_mapping.py` + full Phase 1–7 suite).
- Frontend `vitest`: `27` test files, `33 passed`; `tsc -b && vite build`: `1708` modules cleanly built.

---

## [0.7.0-p7.01] — 2026-12-03 (Milestone P7.01 — Implemented · Awaiting Manual Bundle Warm-Up & Original `.tex`)

### Added
- Installed official Tectonic `0.17.0` (`tectonic@0.17.0`) on `E:\JobOS_Tools\Tectonic\tectonic.exe` (`sha256: 99ffcfdbf1ebf8bdda9e791942e3d06aedb12463fddc33f07de6f5211c8bf08d`) from SHA-256-verified archive, configuring `TECTONIC_CACHE_DIR=E:\JobOS_Cache\tectonic` and `LATEX_TEMP_DIR=E:\JobOS_Cache\latex_tmp` in [config.py](backend/app/core/config.py) & [.env.example](.env.example).
- Added forward-only migration `0025_latex_compiler.sql` creating `latex_compiler_runs`.
- Implemented `backend/app/services/latex_compiler_service.py`, `schemas/latex_compiler.py`, `api/v1/latex.py`:
  - Security pre-scan rejecting `\write18`, `shell-escape`, `\openout`, `\openin`, absolute file includes, traversal (`..`), and escaping symlinks before compiler invocation.
  - Compiles strictly inside disposable `E:` working copies using `--untrusted --keep-logs`, strips secret env vars, verifies `%PDF-` magic header + `pypdf` page dimensions/text + Poppler previews, preserves original source checksums, and classifies missing bundles (`BUNDLE_NOT_CACHED`) or unuploaded resumes (`awaiting_original_resume`) honestly.
- Embedded `LatexCompilerStatusPanel.tsx` in `SettingsPage` and `ResumeVaultPage` + documented [docs/LATEX_COMPILER_SETUP.md](docs/LATEX_COMPILER_SETUP.md).

### Verified
- Backend `pytest`: **`113 passed`** (real `E:\JobOS_Tools\Tectonic\tectonic.exe --version` probe, C: clean check, honest `BUNDLE_NOT_CACHED` check, plus isolated compile/security/timeout/PDF checks); `D:\JobOS_Data\System\job_os.db` cleanly migrated (`25` migrations, `integrity: ok`, `fk: []`).
- Frontend `vitest run`: **`32 passed` across 26 files** + `tsc -b && vite build` (`1706 modules`).

---

## [0.6.3-p6.04] — 2026-12-03 (Milestone P6.04 — Verified)

### Added
- Added forward-only migration `0024_resources_and_workspace_sync.sql` creating `resources`, `resource_company_links`, `resource_job_links`, `resource_skill_links`, `resource_certification_links`, `resource_suggestions`, `resource_file_records`, `workspace_sync_runs`, and `workspace_sync_items`.
- Implemented `backend/app/services/resources_service.py` + `schemas/resources.py` + `api/v1/resources.py`:
  - Global deduplicated resource catalog classifying `free`, `free_course_paid_certificate`, `freemium`, `paid`, and `unknown`; links cleanly across companies, jobs, skills, and certifications without URL duplication.
  - Safe local file vault uploads (`ALLOWED_RESOURCE_EXTENSIONS`, empty/traversal/Windows-reserved validation, SHA-256 verification) and non-destructive DB deletion (`deleted_db_preserved_disk`).
  - Staged company research suggestions queue (`collect-suggestions` + `approve`/`reject` review) integrated with `AgentOrchestrator` (`resource_manager.suggest_resources`).
  - Controlled bidirectional `Companies/<Slug>/06_Resources/` synchronization (`resource_manager.sync_company_workspace`) supporting preview-before-apply, category subfolders, `Resources_Index.md`, `resource_manifest.json`, SHA-256 conflict detection preserving manual disk edits, broken tree repair, explicit import of discovered local files, and batch `POST /api/v1/companies/sync-all`.
- Added `/resources` (`ResourcesPage.tsx`) and embedded `CompanyResourcesSyncPanel.tsx` inside `CompaniesPage.tsx`.

### Verified
- Backend `pytest`: **`108 passed`** (including full Phase 6 Batch 2 integrated E2E); `D:\JobOS_Data\System\job_os.db` cleanly migrated across all `24` migrations (`integrity: ok`, `fk: []`).
- Frontend `vitest run`: **`31 passed` across 25 files** + `tsc -b && vite build` (`1704 modules`).

---

## [0.6.2-p6.03] — 2026-12-03 (Milestone P6.03 — Verified)

### Added
- Added forward-only migration `0023_company_research.sql` creating `company_research_runs`, `company_research_sources`, `company_research_claims`, `company_research_history`, and synchronized `company_research_fts`.
- Implemented `backend/app/services/company_research_service.py` + `schemas/company_research.py` + `api/v1/company_research.py`:
  - Reuses SSRF, private-IP/link-local/DNS-rebinding locks, hop-by-hop redirect checks, `robots.txt` enforcement, `2 MiB` cap, per-domain rate budget, binary/PDF content-type rejection, and login/anti-bot detection.
  - Multi-layer prompt-injection firewall strips `<script>`/`<style>`/comments, scans visible DOM + `<meta>` + JSON-LD payloads, wraps sanitized text in `<untrusted_data>`, strips directive lines, downgrades tainted claims to `Unverified`, enforces `<= 25`-word factual quotes and mandatory `source_url` citations, and preserves `user_verified`/`user_edited`/`archived` claims across refreshes.
  - Integrated into `AgentOrchestrator` (`company_research.gather_public_brief`, `company_research.refresh_sources`), exports clean Markdown briefs into `Companies/<Slug>/00_Company_Intelligence/research_brief.md`, and adds `CompanyResearchPanel` + `/research` UI.

### Verified
- Backend `pytest`: **`105 passed`**; `D:\JobOS_Data\System\job_os.db` cleanly migrated to `23` migrations (`integrity: ok`, `fk: []`).
- Frontend `vitest run`: **`29 passed` across 23 files** + `tsc -b && vite build` (`1701 modules`).

---

## [0.6.1-p6.02] — 2026-12-03 (Milestone P6.02 — Verified)

### Added
- Added forward-only migration `0022_ollama_benchmarks.sql` creating `ollama_hardware_snapshots`, `ollama_benchmark_runs`, and `ollama_model_benchmark_results`.
- Implemented `backend/app/services/agents/benchmark_service.py` + `schemas/benchmarks.py` + `api/v1/benchmarks.py`:
  - Probes host OS, CPU, RAM (`GlobalMemoryStatusEx`), NVIDIA GPU/VRAM (`nvidia-smi`), disk free space (`C:`, `D:`, `E:`, `JOBOS_DATA_DIR`, `OLLAMA_MODELS`), and local Ollama reachability without ever installing Ollama or pulling weights automatically.
  - Refuses execution cleanly on low RAM or disk headroom, runs strictly non-sensitive synthetic prompts (`bench_v1.0`) sequentially, clears VRAM between models via `keep_alive: 0`, leaves unavailable/zero telemetry as `None`, and computes measured-only per-role recommendations (`company_research`, `jd_analysis`, `resume_assistance`, `interview_preparation`, `general_reasoning`).
  - Integrated into `AgentOrchestrator` (`ollama_benchmark.run_model_benchmark`), writes non-sensitive JSON reports under `System/AI_Benchmarks/`, and added `OllamaBenchmarkPanel.tsx` in frontend `AI & Agents` and `Settings`.

### Verified
- Backend `pytest`: **`100 passed`** (including `7` comprehensive P6.02 benchmark unit/API tests); `D:\JobOS_Data\System\job_os.db` cleanly migrated to `22` migrations (`integrity: ok`, `fk: []`).
- Frontend `vitest run`: **`28 passed` across 22 files** + `tsc -b && vite build` (`1698 modules`).

---

## [0.6.0-p6.01] — 2026-12-02 (Milestone P6.01 — Verified)

### Added
- Added forward-only migration `0021_agent_orchestrator_and_ledger.sql` creating `agent_runs`, SQLite-trigger-protected append-only `agent_run_events`, payload-hash-bound `agent_approval_requests`, and `agent_provider_quotas`.
- Implemented modular Central Agent Orchestrator (`backend/app/services/agents/`):
  - `registry.py` / `task_definition.py`: Centralized registry delegating cleanly to existing deterministic services alongside explicit `implemented=False` future phase stubs.
  - `run_manager.py` / `event_ledger.py` / `task_queue.py`: Bounded concurrency (`max_workers=2`), strict 10-state transition machine, secret scrubbing, cooperative cancellation, timeout handling, and startup crash recovery (`interrupted` status).
  - `execution_context.py` / `permissions.py` / `result_validator.py`: Per-task read/write permission checks, `<untrusted_data>` XML prompt-injection quarantine, Pydantic validation, and DB ID grounding checks.
- Implemented Three-Tier AI Provider Abstraction (`providers/base.py`, `deterministic.py`, `ollama.py`, `gemini.py`):
  - **Deterministic Engine:** 100% offline rule engine; refuses generative prose cleanly rather than fabricating AI responses.
  - **Local Ollama:** Official REST client (`127.0.0.1:11434` loop-back locked; non-local endpoints blocked), CLI & daemon inspection without auto-installing/pulling weights, RTX 3050 6 GB VRAM hardware candidates register.
  - **Google Gemini Free Tier:** Verified free Flash-Lite allowlist (`gemini-3.5-flash-lite` default as of `2026-12-02`), strict paid-model & Search Grounding (`$14/1k`) billing lock, `x-goog-api-key` header hygiene, zero-retry `429` quota exhaustion tracking, and explicit Google Free Tier privacy notice.
- Implemented Real Classification, PII Gate & Single-Use Consent (`privacy_gate.py`, `provider_router.py`):
  - `PUBLIC`/`PERSONAL`/`CONFIDENTIAL`/`SECRET` classification combining structured profile/key awareness + patterns; blocks `SECRET` everywhere and blocks uncertain classifications (`blocked_uncertain`).
  - One-time `payload_sha256`-bound approval tokens invalidating immediately if payloads change or are consumed.
  - Policy router enforcing `DETERMINISTIC_ONLY`, `LOCAL_FIRST` (zero silent cloud fallback), and `CLOUD_WITH_EXPLICIT_APPROVAL`.
- Built Frontend `/agents` (`AiAgentsPage`), `/activity` (`AgentActivityPage`), `AiProvidersDashboard` inside `SettingsPage`, REST endpoints (`/api/v1/agents/*`), and updated documentation (`AI_PROVIDER_ARCHITECTURE.md`, `AGENT_ORCHESTRATION.md`, `PII_AND_PRIVACY_POLICY.md`, `MODEL_LICENSES.md`).

### Verified
- Backend `pytest`: **`93 passed`** (orchestrator/ledger, deterministic/Ollama, Gemini/privacy gate, router & full 18-step restart E2E).
- Frontend `vitest run`: **`26 passed` across 21 test files** + `tsc -b && vite build` cleanly built (`1696 modules`).

---

## [0.5.0-p5.04] — 2026-12-02 (Milestone P5.04 — Verified)

### Added
- Added forward-only migration `0020_project_relevance_ranking.sql` creating `job_project_ranking_runs`, `job_project_rankings`, and `job_project_ranking_factors`.
- Implemented deterministic Project-to-Job Relevance Ranker (`proj_rank_v1.0` in `backend/app/schemas/project_ranking.py`, `backend/app/services/project_ranking_service.py`, `backend/app/api/v1/project_ranking.py`):
  - Scores statically analyzed GitHub projects (`0`–`100` bounded) across 6 reproducible weighted factors without double counting, distinguishing verified code usage (`1.0x`) from manifest-only declarations (`0.45x`) and preventing false substring collisions via whole-token boundary matching.
  - Produces explicit `unavailable_no_analyzed_projects` and `no_strong_match` states when prerequisites or alignment thresholds (`35.0+`) are not met.
  - Generates resume-tailoring-ready `verified_talking_points`, `caution_notes`, `portfolio_skill_gaps`, and `tailoring_brief` grounded strictly in static code evidence while leaving original `.pdf`/`.tex` resume files untouched.
- Integrated `ProjectRankingPanel` into `JobDetailPage` (`/jobs/:jobId`) and documented the formula in [docs/PROJECT_RELEVANCE_SCORING.md](docs/PROJECT_RELEVANCE_SCORING.md).

### Verified
- Backend `pytest`: **`83 passed`** (unit ranking precision + full Phase 5 `P5.01`–`P5.04` E2E pipeline).
- Frontend `vitest run`: **`24 passed` across 19 test files** + `tsc -b && vite build` cleanly built.

---

## [0.5.0-p5.03] — 2026-12-02 (Milestone P5.03 — Verified)

### Added
- Added forward-only migration `0019_project_analysis.sql` creating `project_analysis_snapshots`, `project_languages`, `project_dependencies`, `project_test_evidence`, `project_readme_claims`, `project_code_evidence`, `project_commits`, `project_skill_links`, and `project_contributions`.
- Implemented pure static, strictly non-executing Project Code & README Reality Analyzer (`backend/app/schemas/project_analysis.py`, `backend/app/services/project_analyzer.py`, `backend/app/services/project_analysis_service.py`, `backend/app/api/v1/project_analysis.py`):
  - Walks local shallow clones safely (never follows escaping symlinks, never imports/executes repo scripts, tests, builds, or binaries).
  - Extracts Python `ast` imports/entry points/HTTP routes, JS/TS imports/routes, SQL schemas, Docker/CI presence, manifest packages vs `used_in_code` import evidence, versioned snapshot diffs (`diff_from_previous`), and static test evidence (`not_executed_static_only`).
  - Verifies README claims against code evidence across 5 states (`supported_by_code`, `partially_supported`, `no_evidence_found`, `potentially_inconsistent`, `requires_manual_review`) with `file:line` citations.
  - Requires explicit user confirmation (`POST /api/v1/github/repositories/{id}/skills/{link_id}/confirm`) before linking detected skills into `skill_evidence`, plus manual contribution attribution (`PUT /api/v1/github/repositories/{id}/contribution`).
- Added `ProjectAnalysisPanel` UI module integrated into `GitHubProjectsPage` (`/projects`) and [docs/PROJECT_ANALYSIS.md](docs/PROJECT_ANALYSIS.md).

### Verified
- Backend `pytest`: **`81 passed`** (`test_p5_03_analysis.py` + regression suite).
- Frontend `vitest run`: **`23 passed` across 18 test files** + `tsc -b && vite build` cleanly built.

---

## [0.5.0-p5.02] — 2026-12-02 (Milestone P5.02 — Verified)

### Added
- Added forward-only migration `0018_github_discovery_and_clones.sql` creating `github_accounts`, `github_repositories`, `github_clone_records`, and `github_scan_runs`.
- Implemented Read-Only Official GitHub REST Client & Shallow Clone Manager (`backend/app/schemas/github.py`, `backend/app/services/github/client.py`, `backend/app/services/github_service.py`, `backend/app/api/v1/github.py`):
  - Queries official `https://api.github.com/users/{username}/repos` with `Link` pagination, `X-RateLimit-*` telemetry tracking, HTTP 403/429 handling, and optional read-only `GITHUB_TOKEN` (never persisted to SQLite or returned in logs/responses).
  - Performs `--depth 1 --single-branch --no-tags` shallow local clones strictly inside `D:\JobOS_Data\Career_Vault\GitHub_Projects\` with empty `core.hooksPath`, `core.symlinks=false`, `submodule.recurse=false`, `GIT_LFS_SKIP_SMUDGE=1`, disk headroom/size checks, dirty working tree protection (`409 Conflict`), and Windows read-only `.git/objects` cleanup support.
- Built `GitHubProjectsPage` (`/projects`) UI and [docs/GITHUB_INTEGRATION.md](docs/GITHUB_INTEGRATION.md).

### Verified
- Backend `pytest`: **`79 passed`** (`test_p5_02_github.py`).
- Frontend `vitest run`: **`22 passed` across 17 test files** + `tsc -b && vite build` cleanly built.

---

## [0.5.0-p5.01] — 2026-12-02 (Milestone P5.01 — Verified)

### Added
- Added forward-only migration `0017_resume_vault_and_certifications.sql` (`resume_documents`, `resume_document_pairs`, `resume_extracted_facts`, `certifications`, `certification_skills`).
- Implemented immutable Original Resume Vault (`backend/app/schemas/resumes.py`, `backend/app/services/resume_parser.py`, `backend/app/services/resume_vault_service.py`, `backend/app/api/v1/resumes.py`):
  - Stores uploaded `.pdf` & `.tex` files immutably inside `D:\JobOS_Data\Career_Vault\Master_Resume\Original\vN\` with exact SHA-256 checksums, MIME/magic-header checks (`%PDF-`), and size limits.
  - Extracts PDF metadata, page counts, hyperlinks (`/Annots` URIs), and readable text via lightweight pure-Python `pypdf==7.2.0`; flags blank/scanned PDFs (`scanned_manual_review`) without guessing OCR text; renders PNG visual preview pages via local Poppler `pdftoppm` (`E:\Win_Softwares\poppler-26.02.0`).
  - Performs static, strictly non-executing LaTeX inspection (`\documentclass`, packages, layout macros, sections, hyperlinks, `\write18`/`\openout` security alerts) and PDF vs `.tex` token/section consistency comparison.
  - Queues extracted candidate facts with source provenance for explicit user approval/editing before promoting `user_declared` skills or empty profile links.
- Implemented Certifications & Credentials Manager (`backend/app/schemas/certifications.py`, `backend/app/services/certifications_service.py`, `backend/app/api/v1/certifications.py`) with free/paid cost tracking, certificate file upload into `Career_Vault/Certificates`, explicit verification proof gating, and `skill_evidence` linking without auto-inflating L4/L5 proficiency.
- Built `ResumeVaultPage` (`/resumes`) and `CertificationsPage` (`/certifications`) frontend modules with API clients & Vitest coverage.

### Verified
- Backend `pytest`: **`77 passed`** (`test_p5_01_resume_certifications.py`).
- Frontend `vitest run`: **`21 passed` across 16 test files** + `tsc -b && vite build` cleanly built.

---

## [0.4.0-p4.04] — 2026-12-02 (Milestone P4.04 — Verified)

### Added
- Added forward-only migration `0016_deduplication_engine.sql` creating `dedup_candidates` (ordered `(job_a_id, job_b_id)` review queue with `recommended_survivor_job_id`, confidence score & tier, matched signals, blockers, differences, signal breakdown) and immutable `dedup_decision_logs`.
- Implemented Multi-Signal Job Deduplication Engine (`backend/app/schemas/dedup.py`, `backend/app/services/dedup_service.py`, `backend/app/api/v1/dedup.py`):
  - Deterministic weighted signal scorer across normalized tracking-stripped URLs (`+55`), legal-suffix-stripped company matching (`+20`), requisition IDs (`+45`), role title similarity (`+28`), JD fingerprint & 4-gram shingle Jaccard (`+40`/`+32`), location/work-mode (`+8`), skills (`+7`), salary range (`+5`), and posting window (`+5`).
  - Hard mismatch protections preventing false merges across `different_company`, `different_requisition_id`, `different_seniority` (e.g. Senior vs Junior, Intern vs Full-Time), `different_employment_type`, `different_role_specialization` (Frontend vs Backend), `materially_different_location`, and `separate_hiring_window` (`>=90d`).
  - Transactional merge engine (`resolve_dedup_candidate`, `merge_jobs_directly`) reassigning `job_sources`, `job_source_links`, `ats_posting_links`, non-colliding `job_requirements`, `eligibility_assessments`, `job_fit_assessments`, and `csv_import_rows`; automatically swapping survivor when only the duplicate has `applications`, blocking (`409`) when both have independent applications, updating FTS5 via SQLite triggers, and recording immutable `dedup_decision_logs`.
  - Upgraded `ingestion/persistence.py` (with opt-in `auto_link_exact` on feed syncs), `jobs_service.py`, `ats_service.py`, and `csv_import_service.py` to share unified multi-signal matching and incremental queue population.
- Built `frontend/src/api/dedup.ts` and `DedupReviewPanel.tsx` integrated into `JobDiscoveryPage.tsx` (`Multi-Signal Deduplication & Merge Review` with side-by-side cards, signal/blocker chips, canonical selection, Merge / Keep Separate / Similar Distinct / Dismiss actions, and audit Decision Log).

### Verified
- Backend `pytest`: **`75 passed`** (`tests/test_p4_04_dedup.py` covering multi-signal tiers, all 7 hard mismatch blockers, application-swap & conflict merge guards, `kept_separate` persistence across scans, and a full 18-step integrated Batch 2 E2E pipeline).
- Frontend `tsc -b && vite build` (`1682` modules) + `vitest run`: **`19 passed` across 14 test files** (`DedupReviewPanel.test.tsx`).

---

## [0.4.0-p4.03] — 2026-12-02 (Milestone P4.03 — Verified)

### Added
- Added forward-only migration `0015_csv_imports.sql` creating `csv_import_batches` and `csv_import_rows` staging & audit tables.
- Implemented Bulk CSV Importer (`backend/app/schemas/csv_import.py`, `backend/app/services/csv_import_service.py`, `backend/app/api/v1/csv_import.py`):
  - Decodes UTF-8 & UTF-8 BOM (`utf-8-sig`) up to 5 MiB / 1,000 rows cleanly with `csv.reader` handling embedded commas, escaped quotes, and multiline descriptions.
  - Supports flexible header aliases, persistent remembered custom mappings (`settings.csv_column_mappings`), strict non-guessing on `unknown_headers`, within-CSV & cross-DB duplicate detection, and detailed per-row validation errors (`row_number`, `field_name`, `problem`, `suggested_correction`).
  - Reuses unified `build_normalized_candidate` + `upsert_normalized_candidate` + `companies_service` normalization cleanly with per-row transaction rollback isolation and spreadsheet formula-injection neutralization (`neutralize_csv_cell`) on exports.
  - Fixed shared range suffix scaling in `ingestion/normalizer.py` so ranges like `INR 18-24 LPA` scale both lower and upper bounds cleanly (`1800000.0`–`2400000.0`).
- Built `frontend/src/api/csvImport.ts` and `CsvImportPanel.tsx` integrated into `JobDiscoveryPage.tsx` (`Method E: Bulk CSV Import`).

### Verified
- Backend `pytest`: **`72 passed`** (`tests/test_p4_03_csv_import.py` covering UTF-8 BOM, quotes/multiline, manual & remembered mappings, invalid date/missing title errors, cancel cleanly, 122-row batch & partial failure rollback, repeated import idempotency, and formula-injection escaping).
- Frontend `tsc -b && vite build` (`1680` modules) + `vitest run`: **`18 passed` across 13 test files** (`CsvImportPanel.test.tsx`).

---

## [0.4.0-p4.02] — 2026-12-02 (Milestone P4.02 — Verified)

### Added
- Added forward-only migration `0014_job_feed_sources_and_provenance.sql` (`job_feed_sources`, `feed_sync_runs`, `job_source_links`) providing unified source registry metadata, compliance rate-limit counters, audit logs, and rich multi-source provenance links.
- Built shared normalization & persistence pipeline (`backend/app/services/ingestion/`): `models.py`, `normalizer.py` (India remote geographic eligibility verifier preventing false assumptions on generic `"Remote"` / `"USA Only"`, seniority detection, currency-preserving salary parsing, HTML sanitization), and `persistence.py` (reusing `create_job`, `get_or_create_company_for_job`, `job_sources`, requirements extraction, and user-edit protection).
- Built permitted free public feed adapters (`backend/app/services/feeds/`):
  - **Remotive** (`remotive.py`): keyless public endpoint obeying 24h delay notice, `<=2 RPM` cooldown, 4 syncs/day cap, original URL, and Remotive attribution.
  - **Himalayas** (`himalayas.py`): browse + search endpoints using `nextCursor` cursor pagination (optional server-only `HIMALAYAS_API_KEY`), preserving exact `applicationLink` character-for-character and expiring stale listings cleanly.
  - **Jobicy** (`jobicy.py`): keyless public `api/jobs` cursor pagination + `/api/jobs/status` batch check (zero Commercial API/wallet), preserving Jobicy `url` apply link & attribution without deleting older 7-day-aged active roles.
  - **The Muse** (`the_muse.py`): verified live HTTP `403` Cloudflare anti-bot challenge on `/developers/api/v2/terms` and `/api/public/jobs`; marked `blocked` & disabled cleanly without scraping.
  - **Adzuna India** (`adzuna.py`): strictly optional personal `in` adapter disabled by default unless local `.env` credentials (`ADZUNA_APP_ID` / `ADZUNA_APP_KEY`) are configured and enabled by user; redacts URL secrets (`redact_url_secrets`) and flags `salary_is_predicted` as non-verified estimate.
- Implemented `/api/v1/feeds/*` routes (`feeds_service.py`, `schemas/feeds.py`, `api/v1/feeds.py`), `source_provider` filter on `/api/v1/jobs`, and `FeedSourcesPanel.tsx` UI + consolidated source attribution & Apply link display in `JobDiscoveryPage.tsx` and `JobDetailPage.tsx`.
- Documented provider terms, verification results, and compliance limits in [docs/JOB_FEED_PROVIDERS.md](docs/JOB_FEED_PROVIDERS.md) and synchronized [docs/FREE_SERVICES_REGISTER.md](docs/FREE_SERVICES_REGISTER.md).

### Verified
- Backend `pytest`: **`70 passed`** (`tests/test_p4_02_feeds.py` covering Remotive geo/rate/attribution, Himalayas cursor & exact `applicationLink`, Jobicy non-destructive rolling window & `/api/jobs/status`, The Muse blocked state, Adzuna secret redaction & predicted salary isolation).
- Frontend `tsc -b && vite build` (`1678` modules) + `vitest run`: **`17 passed` across 12 test files** (including `FeedSourcesPanel.test.tsx`).

---

## [0.4.0-p4.01] — 2026-12-02 (Milestone P4.01 — Verified)

### Added
- Added forward-only migration `0013_ats_connectors.sql` creating `ats_board_sources`, `ats_sync_runs`, and `ats_posting_links` for registered ATS job boards, preview/import audit trails, checksum comparison, and user-edit protection.
- Built modular public ATS connector package (`backend/app/services/ats/`):
  - Hardened HTTPS JSON client (`http_client.py`) with strict per-provider host allowlists (`boards-api.greenhouse.io`, `api.lever.co`, `api.eu.lever.co`, `api.ashbyhq.com`), validated redirects, token sanitization, `15s` timeouts, `10 MiB` payload caps, and bounded `429 Retry-After` / transient retries.
  - Unified base normalization & script-safe HTML-to-text converter (`base.py`) integrating deterministic JD extraction (`job_parser.py`).
  - Official read-only keyless connectors: `greenhouse.py`, `lever.py` (Global + EU endpoints + multi-page `skip`/`limit` pagination + `lists` extraction + raw disclosed `salaryRange`), and `ashby.py` (Public Job Posting API `?includeCompensation=true` filtered strictly to `isListed == true`, preserving original currency/intervals honestly).
- Implemented ATS board registry, connection testing, live preview classification (`new`, `updated`, `unchanged`, `potential_duplicate`, `would_delist_count`), idempotent sync, user-edit preservation (`update_job` tracking `user_edited_fields_json` + `user_confirmed` requirement preservation), and non-destructive removed-job flagging (`is_present_on_board = 0`, `is_active = 0`) in `backend/app/services/ats_service.py`, `backend/app/schemas/ats.py`, and `backend/app/api/v1/ats.py`.
- Built typed frontend client `frontend/src/api/ats.ts` and shared `AtsBoardPanel.tsx` UI integrated into `CompaniesPage.tsx` and `JobDiscoveryPage.tsx` ("Method C: Official Public ATS Boards") with strict Preview-Before-Import confirmation, selective checkboxes, `Import Selected` / `Import All`, connection validation diagnostics, and sync run history tables.
- Added [docs/ATS_CONNECTORS.md](docs/ATS_CONNECTORS.md) and synchronized [docs/FREE_SERVICES_REGISTER.md](docs/FREE_SERVICES_REGISTER.md), [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md), and [docs/API_DESIGN.md](docs/API_DESIGN.md).

### Verified
- Backend `pytest`: **`66 passed`** (`tests/test_p4_01_ats.py` covering URL/token validation, SSRF/allowlist/redirect/size/429 guardrails, Greenhouse HTML unescaping/dedup/re-sync/user-edit preservation/delisting, Lever Global+EU multi-page pagination, Ashby `isListed` strict filtering + USD compensation preservation, partial-failure SQLite rollback safety, and FastAPI route integration).
- Frontend `tsc -b && vite build` (`1676` modules) + `vitest run`: **`16 passed` across 11 test files** (including `AtsBoardPanel.test.tsx`).
- `uv lock --check --offline`: resolved 26 packages cleanly (`0` errors).
- Verified `0013_ats_connectors` against disposable copy of `job_os_pre_p4_01.db` and applied cleanly to live `D:\JobOS_Data\System\job_os.db` (`total_applied = 13`, `integrity = ok`, `0` sample rows).
- Live simultaneous `uvicorn` + `vite preview` smoke verification (`smoke_p4_01.py`): **`P4_01_LIVE_SMOKE_OK`**.

---

## [0.3.0-p3.03] — 2026-12-02 (Milestone P3.03 — Verified)

### Added
- Added forward-only migration `0012_search_fts5.sql` creating SQLite FTS5 `jobs_fts` (`unicode61` tokenizer) kept synchronized with `jobs` via `AFTER INSERT`/`UPDATE`/`DELETE` triggers plus industry/location and deadline indexes.
- Implemented cross-entity Global Search (`backend/app/services/search_service.py`, `backend/app/schemas/search.py`, `backend/app/api/v1/search.py`: `GET /api/v1/search`) searching strictly across implemented SQLite entities (`jobs`, `companies`, `applications`, `skills`, `follow_ups`) with safe FTS5 quoting + parameterized `LIKE ESCAPE '\\'` fallback for special characters (`C++`, colons, SQL/FTS syntax).
- Added consistent allowlisted sorting (`sort_by`, `sort_order`), multi-field filtering, and server-side paginated `/browse` endpoints (`/jobs/browse`, `/companies/browse`, `/applications/browse`, `/follow-ups/browse`) using shared `sort_and_paginate_items` (`backend/app/core/helpers.py`) with stable secondary tie-breaking.
- Upgraded `AppShell.tsx` (`Ctrl+K`) into a debounced grouped Global Search + Quick Jump palette with `HighlightedText` JSX highlighting, keyboard navigation (`ArrowUp`/`ArrowDown`/`Enter`), Clear Search, spinner, and error/empty fallbacks.
- Upgraded `JobDiscoveryPage.tsx`, `CompaniesPage.tsx`, `ApplicationsPage.tsx`, and `FollowUpsPage.tsx` with URL query-param filter/sort/page synchronization (`useSearchParams`), `PaginationBar`, `TableSkeleton`, and explicit filter-clear recovery actions.

### Verified
- Backend `pytest`: `59 passed` (including `test_p3_03_search.py` covering FTS5 trigger sync, special character safety, SQL sort-column allowlist rejection `400`, pagination determinism, and the 18-step full Phase 3 integration flow).
- Frontend `tsc -b && vite build` (`1674` modules) + `vitest run`: **`15 passed` across 10 test files** (including `GlobalSearchAndFilters.test.tsx`).
- Verified `0012_search_fts5` against disposable copy of `job_os_pre_p3.db` and applied cleanly to live `D:\JobOS_Data\System\job_os.db` (`total_applied = 12`, `integrity = ok`).
- Live simultaneous `uvicorn` (`8093`) + `vite preview` (`5193`) smoke test (`smoke_p3_e2e.py`): **`PHASE3_E2E_LIVE_OK`** (`migrations_applied=12`, `frontend_ok=True`, live KPI/funnel/queue/search/pagination assertions verified).

---

## [0.3.0-p3.02] — 2026-12-02 (Milestone P3.02 — Verified)

### Added
- Added `GET /api/v1/analytics/recent-activity` in `backend/app/api/v1/analytics.py` to feed chronological immutable transition cards on the Overview Command Center.
- Upgraded `frontend/src/components/StatePanels.tsx` with standardized `DashboardSkeleton`, `ChartLoadingState`, `TableSkeleton`, and categorized `ErrorState` labels (`backend_offline`, `database`, `timeout`, `validation`, `network`) plus reset/retry controls.
- Created `frontend/src/api/analytics.ts` and shared Heritage & Forest visualization components `frontend/src/components/dashboard/FunnelChartPanel.tsx` (10-stage funnel, entity separation badges, hover tooltips, click-through filter routes, conversion cards) and `frontend/src/components/dashboard/WeeklyActivityChart.tsx` (weekly bar chart with selectable activity series, marker keys beyond color, and week-window selector).
- Transformed `frontend/src/pages/OverviewPage.tsx` into the Daily Career Command Center with 6 top KPI cards (honest `"Baseline building"` fallback on insufficient baseline), Interactive Funnel & Weekly Chart, Daily Action Queue, Eligible & Needs-Review Opportunities Queue with priority sorting & closing-soon filters, Recent Application Activity, lightweight timeframe/density personalization, data-freshness timestamp, and independent per-section error isolation.

### Verified
- Backend `pytest` (`test_p3_01_analytics.py`): `3 passed` (full suite passes with added `/recent-activity` route).
- Frontend `tsc -b && vite build` (`1671` modules) + `vitest run`: **`13 passed` across 9 test files** (`OverviewPage.test.tsx` verifying live SQL data, partial API error isolation & retry, eligible/needs-review filter switching, and empty-database positive states).

---

## [0.3.0-p3.01] — 2026-12-02 (Milestone P3.01 — Verified)

### Added
- Added forward-only migration `0011_analytics_indexes.sql` (`idx_jobs_active_created`, `idx_apps_status_activity`, `idx_app_events_app_state`, `idx_app_events_occurred`, `idx_follow_ups_completed_at`) for fast local KPI & funnel queries.
- Added memoized timezone-aware UTC-to-local date helper `parse_utc_iso_to_local_date` and `@lru_cache` on `resolve_timezone` in `backend/app/core/helpers.py`.
- Implemented deterministic SQL/Python analytics engine (`backend/app/services/analytics_service.py`, `backend/app/schemas/analytics.py`, `backend/app/api/v1/analytics.py`) providing `/api/v1/analytics/overview`, `/kpis`, `/funnel`, `/activity`, `/eligible-queue`, and `/follow-ups`:
  - Separates distinct job counts from distinct application attempts and preserves cumulative stage reach across immutable `application_events`.
  - Returns `null` with `status="zero_denominator"` on empty conversion denominators and `trend="insufficient_history"` when prior baselines do not exist.
  - Groups weekly activity in configurable timezones (`Asia/Kolkata` default) across an 8-week default window.
  - Excludes expired/closed/ineligible and actively applied jobs from the prioritized eligible queue while surfacing `needs_review` opportunities separately.
- Documented exact metric names, numerators, denominators, timezone behavior, and priority formulas in `docs/ANALYTICS_METRICS.md`.

### Verified
- Backend `pytest`: `57 passed` (including `test_p3_01_analytics.py` validating empty-DB null conversion safety, cumulative `application_events` traversal, multi-attempt job/app separation, `Asia/Kolkata` Sunday-midnight rollover, `EXPLAIN QUERY PLAN` index usage, and `<500ms` runtime over 120 jobs).
- Tested `0011_analytics_indexes` on disposable backup copy of `job_os_pre_p3.db` and applied cleanly to live `D:\JobOS_Data\System\job_os.db` (`total_applied = 11`, `integrity = ok`).

---

## [0.2.0-p2.09] — 2026-12-02 (Milestone P2.09 — Verified)

### Added
- Added offline-safe IANA & offset timezone resolution (`resolve_timezone`, `today_in_timezone` defaulting to `Asia/Kolkata` UTC+05:30 cleanly without external network `tzdata`) in `backend/app/core/helpers.py`, exposed as configurable preference `timezone` in `UserPreferences` (`backend/app/schemas/system.py`) and `SettingsPage.tsx`.
- Added sequential migration `0010_follow_ups.sql` (`follow_ups` table with optional application/company/event links, `reminder_type`, `priority`, `base_status`, `snoozed_until`, non-destructive `stale_flag` & `stale_reason`, and partial unique active index `idx_follow_ups_active_dedup`).
- Implemented timezone-aware follow-up rules, suggestions (honoring `default_follow_up_days` and company no-follow-up notes), duplicate prevention (`409 Conflict`), snooze/resurface, reschedule, complete, dismiss, reopen, delete, non-destructive stale flagging when applications transition (`applications_service.py`), and dashboard Daily Action Queue (`backend/app/services/followups_service.py`, `backend/app/schemas/followups.py`, `backend/app/api/v1/followups.py`).
- Built `/follow-ups` UI (`frontend/src/pages/FollowUpsPage.tsx`, `frontend/src/api/followups.ts`, `frontend/src/pages/FollowUpsPage.test.tsx`), added application stage suggestions & inline completion inside `ApplicationsPage.tsx`, and upgraded `OverviewPage.tsx` from placeholder copy to a live SQLite-backed **Daily Action Queue & Due Follow-Ups** panel.

### Verified
- Backend `pytest`: `54 passed` (including `test_p2_09_followups.py` covering `Asia/Kolkata` UTC midnight boundary, bucket classification, snooze resurfacing, duplicate prevention, non-destructive stale flagging, and the complete Part 9 integrated Phase 2 E2E workflow).
- Frontend `tsc -b && vite build` (`1668` modules) + `vitest run`: `11 passed` across 8 test files (`FollowUpsPage.test.tsx`, `App.test.tsx`, etc.).
- Verified `0010_follow_ups` against disposable backup copy (`integrity = ok`) and applied cleanly to live `D:\JobOS_Data\System\job_os.db` (`total_applied = 10`, `19` tables).

---

## [0.2.0-p2.08] — 2026-12-02 (Milestone P2.08 — Verified)

### Added
- Added sequential migration `0009_applications.sql` (`applications` and `application_events` tables, supporting attempt tracking `attempt_number`, separate `outcome_disposition`, `attention_flag`, partial unique index preventing duplicate active non-terminal applications per job, and SQLite triggers preventing `UPDATE`/`DELETE` on `application_events`).
- Implemented strict 16-state lifecycle state machine (`backend/app/services/application_states.py`: `discovered`, `shortlisted`, `preparing`, `ready_to_apply`, `applied`, `assessment`, `recruiter_screening`, `technical_interview`, `hr_interview`, `final_round`, `offer`, `rejected`, `ghosted`, `withdrawn`, `job_closed`, `on_hold`), atomic service (`backend/app/services/applications_service.py`), Pydantic schemas (`backend/app/schemas/applications.py`), and REST routes (`GET /api/v1/applications/states`, `GET/POST /api/v1/applications`, `GET/PATCH /api/v1/applications/{id}`, `POST /api/v1/applications/{id}/transition`, `POST /api/v1/applications/{id}/events`).
- Activated `/applications` frontend route (`frontend/src/pages/ApplicationsPage.tsx`, `frontend/src/api/applications.ts`, `frontend/src/navigation.ts`, `frontend/src/App.tsx`) with List, Kanban-by-stage, and Table views, strict state transition controls, offer disposition actions, and immutable event timeline, plus direct Application creation/status panel inside `JobDetailPage.tsx`.

### Verified
- Backend `pytest`: `52 passed` (including `test_p2_08_applications.py` verifying all 16 canonical states, saved-job vs application separation, active-application duplicate blocking, invalid/terminal transition rejection, offer disposition enforcement, SQLite immutability trigger aborts on `UPDATE`/`DELETE`, and atomic rollback when event persistence fails).
- Frontend `tsc -b && vite build` (`1666` modules) + `vitest run`: `10 passed` across 7 test files (`ApplicationsPage.test.tsx`, `JobDetailPage.test.tsx`, `App.test.tsx`, etc.).
- Verified `0009_applications` on disposable backup copy and applied cleanly to live `D:\JobOS_Data\System\job_os.db` (`integrity = ok`, `18` tables).

---

## [0.2.0-p2.07] — 2026-12-02 (Milestone P2.07 — Verified)

### Added
- Added sequential migration `0008_job_fit_assessments.sql` (`job_fit_assessments` & `job_fit_factors`).
- Implemented deterministic explainable Job-Fit Scoring Engine (`fit_v1.0` in `backend/app/services/scoring_service.py`, `backend/app/schemas/scoring.py`, `backend/app/api/v1/scoring.py`) with 7 non-overlapping weighted factors totaling 100 nominal points (`mandatory_skills` 35, `preferred_skills` 15, `proficiency_alignment` 15, `evidence_strength` 15, `target_role_alignment` 10, `location_work_mode_alignment` 5, `experience_compatibility` 5), missing-data coverage normalization, strict Eligibility separation, and deadline-aware priority recommendations.
- Added Explainable Job-Fit Score & Readiness panel inside `JobDetailPage.tsx` (`frontend/src/api/scoring.ts`, `frontend/src/pages/JobDetailPage.test.tsx`).

### Verified
- Backend `pytest`: `49 passed` (including `test_p2_07_scoring.py`: deterministic reproducibility, normalized mathematical sum check, evidence-strength delta, unknown-factor normalization, and high-fit-while-ineligible separation).
- Frontend `tsc -b && vite build` (`1664` modules) + `vitest run`: `9 passed` across 6 test files.
- Verified `0008_job_fit_assessments` on disposable backup copy and applied cleanly to live `D:\JobOS_Data\System\job_os.db` (`integrity = ok`).

---

## [0.2.0-p2.06] — 2026-12-02 (Milestone P2.06 — Verified)

### Added
- Added sequential migration `0007_eligibility_assessments.sql` (`eligibility_assessments` & `eligibility_assessment_items` immutable snapshot tables).
- Implemented rule-based deterministic Eligibility Checker (`elig_v1.0` in `backend/app/services/eligibility_service.py`, `backend/app/schemas/eligibility.py`, `backend/app/api/v1/eligibility.py`) enforcing zero LLM usage, strict missing-info preservation (`unknown`/`needs_review`, never silent rejection), unverified CGPA scale protection, branch ambiguity flagging, and automatic staleness detection when profile/requirements change.
- Added color-coded Eligibility Report & Recalculate panel inside `JobDetailPage.tsx` (`frontend/src/api/eligibility.ts`, `frontend/src/pages/JobDetailPage.test.tsx`).

### Verified
- Backend `pytest`: `47 passed` (including `test_p2_06_eligibility.py` covering eligible, definite CGPA/branch ineligibility, missing fields, scale ambiguity, and stale snapshot audit history).
- Frontend `tsc -b && vite build` (`1663` modules) + `vitest run`: `9 passed` across 6 test files.
- Verified `0007_eligibility_assessments` against disposable backup copy and applied cleanly to live `D:\JobOS_Data\System\job_os.db` (`integrity = ok`).

---

## [0.2.0-p2.05] — 2026-12-02 (Milestone P2.05 — Verified)

### Added
- Enhanced SQL migration splitter in `backend/app/db/migrator.py` using `sqlite3.complete_statement` to support multi-statement triggers safely alongside forward migrations.
- Added sequential migration `0006_job_requirements.sql` (`job_requirements` across 4 category groups, 33 structured subcategories, 4 classifications, provenance excerpts, confidence, user confirmation, and `matched_skill_id` link).
- Implemented deterministic requirements extraction, skills linking, and CRUD service (`backend/app/services/requirements_service.py`, `backend/app/schemas/requirements.py`, `backend/app/api/v1/requirements.py`) preserving original `jd_raw_text` and protecting user-confirmed edits on re-extraction.
- Created React `JobDetailPage` workbench at `/jobs/:jobId` (`frontend/src/pages/JobDetailPage.tsx`, `frontend/src/api/requirements.ts`, `frontend/src/pages/JobDetailPage.test.tsx`) and linked it from `JobDiscoveryPage`.

### Verified
- Backend `pytest`: `43 passed` (including `test_p2_05_requirements.py`: mandatory/preferred/educational/experience separation, missing CGPA scale honesty, provenance retention, confirmed-edit protection, original JD preservation).
- Frontend `tsc -b && vite build` (`1662` modules) + `vitest run`: `9 passed` across 6 test files.
- Verified `0006_job_requirements` on a disposable copy of the pre-Batch-2 SQLite backup and applied cleanly to live `D:\JobOS_Data\System\job_os.db` (`integrity = ok`).

---

## [0.2.0-p2.04] — 2026-12-02 (Milestone P2.04 — Verified)

### Added
- Added sequential migration `0005_companies_and_workspaces.sql` (`companies` table with `workspace_status` `'pending'|'initialized'|'failed'`, `workspace_error`, and `jobs.company_id` FK).
- Implemented normalized company deduplication (`normalize_company_lookup_key`), automatic `D:\JobOS_Data\Companies\<Slug>\` (`00_Company_Intelligence`..`10_Notes` + `company.json`) generation via `WorkspaceVaultManager`, workspace failure tracking + `POST /api/v1/companies/{id}/workspace/sync` recovery, and verbatim JD archival into `01_Job_Description/` (`backend/app/services/companies_service.py`, `backend/app/api/v1/companies.py`).
- Integrated automatic company matching/creation and JD archival into `POST /api/v1/jobs` (`backend/app/services/jobs_service.py`).
- Implemented React `CompaniesPage` (`frontend/src/pages/CompaniesPage.tsx`, `frontend/src/api/companies.ts`, `frontend/src/pages/CompaniesPage.test.tsx`) with normalized duplicate warnings, live 11-folder inspector, repair sync button, and linked jobs panel; enhanced `JobDiscoveryPage` with matched company preview & archived JD indicator.
- Synchronized `docs/DATABASE_SCHEMA.md`, `docs/API_DESIGN.md`, `docs/ROADMAP.md`, `docs/IMPLEMENTATION_STATUS.md`, and `README.md`.

### Verified
- Backend `pytest`: `41 passed` including `test_p2_04_companies.py` (workspace creation, case/punctuation dedup, traversal/reserved rejection, simulated disk failure + recovery sync, full Section 6 E2E workflow).
- Frontend `tsc -b && vite build` (`1660` modules) + `vitest run`: `8 passed` across 5 test files.
- Applied `0005_companies_and_workspaces` cleanly to live `D:\JobOS_Data\System\job_os.db` (`integrity = ok`) and verified live simultaneous `uvicorn` + `vite preview` E2E flow end-to-end (`migrations=5`, `company_subdirs=11`, JD snapshot export).

---

## [0.2.0-p2.03] — 2026-12-02 (Milestone P2.03 — Verified)

### Added
- Promoted `httpx` to runtime `dependencies` in `backend/pyproject.toml` and synced `backend/uv.lock` offline.
- Added sequential migration `0004_jobs_import.sql` (`jobs` and `job_sources` tables).
- Implemented SSRF-safe public URL job fetcher and deterministic HTML/JSON-LD + plain-text JD parser (`backend/app/services/job_parser.py`) enforcing private/loopback/metadata IP blocking, hop-by-hop redirect validation, `robots.txt` compliance, anti-bot/login fallback without bypassing, timeout/2 MiB bounds, zero field fabrication (`salary_disclosed = False` when absent), and verbatim `jd_raw_text` preservation.
- Implemented Job CRUD + URL/title deduplication (`backend/app/services/jobs_service.py`) and endpoints under `/api/v1/jobs` (`backend/app/api/v1/jobs.py`).
- Implemented React `JobDiscoveryPage` (`frontend/src/pages/JobDiscoveryPage.tsx`, `frontend/src/api/jobs.ts`, `frontend/src/pages/JobDiscoveryPage.test.tsx`) with URL fetch preview, raw JD paste fallback, editable pre-save review draft, duplicate warnings, and verbatim raw JD viewer; updated `frontend/src/App.test.tsx`.

### Verified
- Backend `uv lock --check --offline` + `pytest`: `38 passed` (9 parameterized SSRF cases, DNS-rebinding & redirect-to-metadata blocking, `robots.txt`/403/size/timeout fallbacks, JSON-LD parsing, raw JD preservation, and dedup).
- Frontend `tsc -b && vite build` (`1658` modules) + `vitest run`: `7 passed` across 4 test files.
- Applied `0004_jobs_import` cleanly to live `D:\JobOS_Data\System\job_os.db` (`integrity = ok`).

---

## [0.2.0-p2.02] — 2026-12-02 (Milestone P2.02 — Verified)

### Added
- Added shared backend validation/normalization helpers (`backend/app/core/helpers.py`).
- Added sequential migration `0003_skills_and_evidence.sql` (`skills`, `skill_evidence`, `skill_proficiency_history` audit history).
- Implemented Pydantic schemas (`backend/app/schemas/skills.py`), SQLite service (`backend/app/services/skills_service.py`), and REST endpoints under `/api/v1/skills` (`backend/app/api/v1/skills.py`) with case-insensitive duplicate protection (`409`), custom category support, proficiency history logging, and strict `verified` vs `user_declared` vs `unverified` separation.
- Implemented React `SkillsPage` (`frontend/src/pages/SkillsPage.tsx`, `frontend/src/api/skills.ts`, `frontend/src/pages/SkillsPage.test.tsx`) with summary metrics, filters, custom category input, evidence drawer, and proficiency audit history.

### Verified
- Backend `pytest`: `25 passed` including `test_p2_02_skills.py` (custom category, dedup, verified-evidence proof requirement, honest verification state derivation, audit history, cascade deletes).
- Frontend `tsc -b && vite build` (`1656` modules) + `vitest run`: `6 passed`.
- Applied `0003_skills_and_evidence` cleanly to live `D:\JobOS_Data\System\job_os.db` (`integrity = ok`).

---

## [0.2.0-p2.01] — 2026-12-02 (Milestone P2.01 — Verified)

### Added / Fixed
- Added sequential migration `0002_profile_and_education.sql` (`candidate_profile` and `education_records` tables with FK cascade and integer constraints).
- Added Pydantic schemas (`backend/app/schemas/profile.py`), SQLite service (`backend/app/services/profile_service.py`), and REST endpoints (`GET`/`PUT /api/v1/profile`, `POST`/`GET`/`PATCH`/`DELETE /api/v1/profile/education`) under `backend/app/api/v1/profile.py`.
- Updated `backend/app/core/exceptions.py` (`jsonable_encoder` with `BaseException: str`) so field-validator `ValueError` details serialize cleanly in HTTP `422` validation envelopes.
- Updated `backend/tests/test_p1_03_database.py` to compare against `discover_migrations(DEFAULT_MIGRATIONS_DIR)` cleanly as sequential migrations advance.
- Added React Profile UI (`frontend/src/pages/ProfilePage.tsx`, `frontend/src/api/profile.ts`) with empty/onboarding, edit, validation, and confirmed delete flows, plus `204 No Content` support in `frontend/src/api/client.ts`.

### Verified
- Backend `pytest`: `23 passed` across Phase 1 foundation + `test_p2_01_profile.py` (empty state, upsert, validation `422`s, education CRUD & cascade).
- Frontend `tsc -b && vite build` (`1654` modules) + `vitest run`: `5 passed` (`App.test.tsx` `4` + `ProfilePage.test.tsx` `1`).
- Applied `0002_profile_and_education` cleanly to live `D:\JobOS_Data\System\job_os.db` (`integrity = ok`).

---

## [0.1.0-p1.06] — 2026-12-02 (Milestone P1.06 — Phase 1 Foundation Complete & Verified)

### Added / Fixed
- Implemented SQLite-persisted preference service (`backend/app/services/settings_service.py`) and `GET`/`PATCH /api/v1/settings` endpoints (`backend/app/api/v1/settings.py`) with strict Pydantic validation and zero secret exposure.
- Fixed Windows `os.access` false-positive writability check in `backend/app/api/v1/health.py` (`_probe_data_dir`) so unwritable directories accurately report `writable: false`.
- Added `*.tsbuildinfo` to `.gitignore` and untracked `frontend/tsconfig.tsbuildinfo`.

### Verified
- Backend `pytest`: `20 passed` across `test_p1_02_foundation.py`, `test_p1_03_database.py`, `test_p1_04_vault.py`, and `test_p1_06_integration.py`.
- Frontend `tsc -b && vite build` + `vitest run`: `4 passed` covering live health render, route navigation, offline fallback, Charcoal/Parchment theme switch, `Ctrl+K` quick jump, and `PATCH /api/v1/settings`.
- Live Simultaneous Smoke Test (`uvicorn` on `127.0.0.1:8000` + `vite` on `127.0.0.1:5173`): verified `/api/v1/health` (`status=ok`, `D:\JobOS_Data\System\job_os.db`, WAL + FK ON), Vite `/api` proxy, live `PATCH /api/v1/settings` persistence, CORS allow/reject rules, and JSON startup logs in `D:\JobOS_Data\System\Agent_Logs\job_os.log`.

---

## [0.1.0-p1.05] — 2026-12-02 (Milestone P1.05 — Verified)

### Added
- Initialized React 19 + Vite + TypeScript + Tailwind CSS v4 frontend (`frontend/`) with `pnpm` store on `E:\JobOS_Cache\pnpm\`.
- Implemented **Heritage & Forest** design tokens (`#292D28`, `#354C3C`, `#879078`, `#E9E2D0`, `#754B39`) with Warm Parchment light mode and Charcoal dark mode toggle.
- Built responsive `AppShell` (`frontend/src/components/AppShell.tsx`) with 18 grouped sidebar routes, `Ctrl+K` quick navigation modal, reusable loading/error/empty/confirmation components, typed `/api/v1` client (`frontend/src/api/`), live `OverviewPage`, `SettingsPage`, and honest `Planned` module views (`ModuleRoadmapPage`).

### Verified
- `tsc -b && vite build` succeeded cleanly (`1651` modules bundled).
- `vitest run` (`frontend/src/App.test.tsx`): `3 passed` covering Overview health render, route navigation, backend-offline error state, Charcoal/Parchment theme switch, and `Ctrl+K` quick navigation.

---

## [0.1.0-p1.04] — 2026-12-02 (Milestone P1.04 — Verified)

### Added
- Implemented `WorkspaceVaultManager` (`backend/app/services/vault.py`) confined strictly to `JOBOS_DATA_DIR` (`D:\JobOS_Data\`).
- Enforced path normalization, null-byte/UNC/cross-drive/traversal rejection (`PathSecurityError`), Windows reserved device name checks, extension allowlists, byte-size limits, atomic file writes, on-demand company workspace folder generation (`ensure_company_workspace`), and Career Vault section helpers.
- Wired automatic base skeleton initialization into FastAPI startup (`backend/app/main.py`).

### Verified
- `pytest` (`test_p1_02` + `test_p1_03` + `test_p1_04_vault.py`): `19 passed` including 7 parameterized path-traversal/escape cases, reserved filenames, unsafe extensions, company workspace generation, and controlled file CRUD.
- Initialized external `D:\JobOS_Data\` workspace skeleton (`Companies/`, `Career_Vault/`, `Skills/`, `Applications/`, `Interview_Records/`, `Certifications/`, `Analytics/`, `System/`) with zero dummy company folders.

---

## [0.1.0-p1.03] — 2026-12-02 (Milestone P1.03 — Verified)

### Added
- Implemented `DatabaseManager` (`backend/app/db/connection.py`) enforcing `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, `PRAGMA synchronous=NORMAL`, `PRAGMA busy_timeout=5000`, and atomic `BEGIN IMMEDIATE` transactions.
- Implemented forward-only SQL migration runner (`backend/app/db/migrator.py`) with SHA-256 tamper detection and `0001_foundation.sql` (`settings` table + `schema_migrations` registry).
- Integrated SQLite migration startup and live DB integrity diagnostics into `create_app` lifespan and `/api/v1/health`.

### Verified
- `pytest` (`test_p1_02_foundation.py` + `test_p1_03_database.py`): `8 passed` covering WAL/FK pragmas, transaction rollback on FK failure, migration idempotency, checksum tamper rejection, and `/api/v1/health` DB status.
- Initialized and verified `D:\JobOS_Data\System\job_os.db` (`integrity = ok`, `journal_mode = wal`, `foreign_keys_enabled = True`), outside the Git repository.

---

## [0.1.0-p1.02] — 2026-12-02 (Milestone P1.02 — Verified)

### Added
- Created `backend/pyproject.toml` and `backend/uv.lock` with Python 3.13 dependencies (`fastapi`, `uvicorn`, `pydantic-settings`, dev: `pytest`, `httpx`).
- Implemented typed Pydantic `Settings` (`backend/app/core/config.py`) loading `.env` / environment variables with `SecretStr` masking and `safe_public_summary()`.
- Implemented structured JSON logging (`backend/app/core/logging.py`) with secret redaction filter and rotating log file output under `${JOBOS_DATA_DIR}\System\Agent_Logs\`.
- Implemented uniform error envelopes and exception handlers (`backend/app/core/exceptions.py`), localhost-restricted CORS, lifespan lifecycle (`backend/app/main.py`), and `/api/v1/health` (`backend/app/api/v1/health.py`).

### Verified
- `pytest` (`test_p1_02_foundation.py`): `4 passed` covering env/secret masking, JSON log redaction, `/api/v1/health` + CORS policy, and `400`/`404`/`422`/`500` error envelopes.

---

## [0.1.0-p1.01] — 2026-12-02 (Milestone P1.01 — Verified)

### Added / Configured
- Created `E:\JobOS_Cache\{uv,uv\python,uv\tools,pnpm,pnpm\cache,pnpm\state,playwright,latex}` and `E:\JobOS_Models` directories.
- Configured persistent Windows User environment variables (`HKCU\Environment`) and local gitignored `.env` for `JOBOS_DATA_DIR`, `UV_CACHE_DIR`, `UV_PYTHON_INSTALL_DIR`, `UV_TOOL_DIR`, `pnpm_config_store_dir`, `pnpm_config_cache_dir`, `pnpm_config_state_dir`, `PLAYWRIGHT_BROWSERS_PATH`, `OLLAMA_MODELS`, and `JOBOS_LATEX_CACHE_DIR`.
- Updated `.env.example`, `docs/ARCHITECTURE.md`, and `docs/DEVELOPMENT_GUIDELINES.md` with empirically verified `pnpm 11` (`pnpm_config_*`) and `uv` (`UV_PYTHON_INSTALL_DIR`, `UV_TOOL_DIR`) variables.
- Created isolated virtual environment `D:\JobOS\.venv` via `uv` using Python `3.13.13` (`SQLite 3.51.2`), verified activation (`D:\JobOS\.venv\Scripts\Activate.ps1`), empty `site-packages`, zero global Python `3.14.5` modification, and zero cache writes to `C:`.

---

## [0.0.1-phase0] — 2026-12-02 (Milestone P0.01 — Verified)

### Added
- Initialized Git repository on `main` branch in `D:\JobOS\`.
- Added strict `.gitignore` protecting secrets, `.env`, `.venv`, `node_modules`, databases, and personal PDF/LaTeX files.
- Added `.env.example` configuring external `JOBOS_DATA_DIR=D:\JobOS_Data`, `E:\JobOS_Cache\*` caches, `E:\JobOS_Models`, Ollama default AI, and guarded Gemini Free Tier settings.
- Created living [README.md](README.md) with explicit milestone status taxonomy (`Planned`, `In progress`, `Implemented`, `Tested`, `Verified`, `Blocked`) and synchronized Phase 0–12 checklist.
- Authored full Phase 0 `docs/` specification suite:
  - `docs/PROJECT_VISION.md`
  - `docs/PRODUCT_REQUIREMENTS.md`
  - `docs/ARCHITECTURE.md` (including Architecture Decision Records ADR-001 through ADR-008)
  - `docs/DATABASE_SCHEMA.md`
  - `docs/AGENT_DESIGN.md`
  - `docs/API_DESIGN.md`
  - `docs/UI_DESIGN.md`
  - `docs/ROADMAP.md` (reorganized to bring an early usable job-hunting workflow forward into Phase 2–3)
  - `docs/IMPLEMENTATION_STATUS.md`
  - `docs/FREE_SERVICES_REGISTER.md` (including per-source API verification, Gemini Search Grounding paid-tier block, and individual Ollama model weight licenses)
  - `docs/DEVELOPMENT_GUIDELINES.md`
  - `docs/TESTING_STRATEGY.md`
