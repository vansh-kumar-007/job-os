# Database Schema — JOB OS

## 1. Engine & Integrity Rules

- **Database Engine:** SQLite `3.50.4` stored at `${JOBOS_DATA_DIR}\System\job_os.db` (`D:\JobOS_Data\System\job_os.db`).
- **Connection Pragmas (Applied on Every Connection):**
  - `PRAGMA journal_mode = WAL;`
  - `PRAGMA foreign_keys = ON;`
  - `PRAGMA synchronous = NORMAL;`
  - `PRAGMA busy_timeout = 5000;`
- **Migrations:** Forward-only sequential SQL scripts (`backend/app/db/migrations/0001_init.sql`, etc.) tracked in `schema_migrations`.
- **Identifiers:** Stable UUIDv4/TEXT or auto-increment primary keys with immutable audit history where required (`application_events`, `agent_runs`, `resume_versions`).

---

## 2. Entity-Relationship Overview

```text
user_profile (1) ──< education, skills, projects, certifications, achievements
skills (1) ────────< skill_evidence, skill_assessments, learning_tracks (1) ──< learning_tasks
projects (N) ──────< project_skills >── skills (N)

companies (1) ─────< company_research, contacts, jobs
jobs (1) ──────────< job_requirements, job_sources, resume_versions, cover_letters, applications
applications (1) ──< application_events, follow_ups, interviews
interviews (1) ────< interview_questions ──< interview_feedback

resources (N) ─────> (optional company_id / learning_track_id / skill_id)
agent_runs, notifications, settings, schema_migrations
```

---

## 3. Table Specifications

### A. Career Vault Tables
1. **`candidate_profile`** (Phase 2 implemented via `0002`) — `id` (PK=1), `is_initialized`, `full_name`, `email`, `phone`, `linkedin_url`, `github_url`, `portfolio_url`, `current_city`, `preferred_locations_json`, `relocation_preference`, `target_roles_json`, `career_interests_json`, `preferred_employment_types_json`, `availability`, `career_summary`, `preferred_industries_json`, `graduation_year`, `degree`, `branch`, `university`, `cgpa`, `cgpa_scale`, `active_backlogs`, `work_authorization`, `created_at`, `updated_at`.
2. **`education_records`** (Phase 2 implemented via `0002`) — `id` (PK), `profile_id` (FK → `candidate_profile`), `institution`, `degree`, `branch`, `start_year`, `end_year`, `status`, `score_type`, `score_value`, `score_scale`, `notes`, `created_at`, `updated_at`.
3. **`skills`** & **`skill_proficiency_history`** (Phase 2 implemented via `0003`) — `skills` (`id`, `canonical_name` UNIQUE, `display_name`, `category` built-in or custom, `proficiency_level` `L0`–`L5`, `experience_months`, `last_practiced_at`, `is_core_target_skill`, `notes`, `created_at`, `updated_at`) + `skill_proficiency_history` (`id`, `skill_id`, `previous_level`, `new_level`, `change_reason`, `changed_at`).
4. **`skill_evidence`** (Phase 2 implemented via `0003`) — `id` (PK), `skill_id` (FK → `skills`), `evidence_type`, `title`, `reference_url_or_path`, `source_excerpt`, `verification_status` (`verified`, `user_declared`, `unverified`), `evidence_date`, `verified_at`, `created_at`, `updated_at`.
5. **`skill_assessments`** — `id` (PK), `skill_id` (FK → `skills`), `assessment_type` (`quiz`, `coding`, `project_review`, `mock_eval`), `score_pct`, `previous_level`, `new_level`, `notes`, `assessed_at`.
6. **`projects`** — `id` (PK), `slug` (UNIQUE), `name`, `source` (`github`, `manual`, `resume`), `repo_name`, `repo_url`, `primary_category` (`AI/ML`, `LLM/Applied AI`, `Backend`, `Frontend`, `Full-stack`, `Data Science`, `Automation`, `Other`), `summary_verified`, `readme_vs_code_notes`, `tech_stack_json`, `has_tests` (BOOLEAN), `deployment_url`, `stars`, `forks`, `last_commit_at`, `status` (`active`, `archived`, `draft`), `local_clone_path`, `verified_at`, `created_at`, `updated_at`.
   - **Implemented GitHub Inventory (`0018`, `P5.02`):** **`github_accounts`**, **`github_repositories`** (`full_name` UNIQUE, mutable `category` + `category_manual_override`, `selected_for_clone`/`excluded`/`important` flags, languages/topics/recent commits), **`github_clone_records`** (tracks `Career_Vault/GitHub_Projects/<owner>__<repo>`, `clone_depth`, `head_commit_sha`, `is_dirty_tree`), and **`github_scan_runs`** (discovery/clone telemetry).
   - **Implemented Static Code Analysis & Attribution (`0019`, `P5.03`):** **`project_analysis_snapshots`** (versioned AST/architecture/diff snapshots, `test_status_note`, `overall_evidence_confidence`), **`project_languages`**, **`project_dependencies`** (`used_in_code` + import evidence), **`project_test_evidence`** (`not_executed_static_only`), **`project_readme_claims`** (5-state verification against code evidence), **`project_code_evidence`** (exact file & line citations), **`project_commits`**, **`project_skill_links`** (user confirmation gate before adding `skill_evidence`), and **`project_contributions`** (manual ownership/role/features confirmation).
   - **Implemented Project-to-Job Relevance Ranking (`0020`, `P5.04`):** **`job_project_ranking_runs`** (`proj_rank_v1.0`, `ranking_status`, `portfolio_skill_gaps_json`, `tailoring_brief_json`), **`job_project_rankings`** (`rank_position`, `relevance_score`, `tier`, `recommended_for_resume`, verified talking points & caution notes), and **`job_project_ranking_factors`** (6 weighted evidence factors per ranked project).
7. **`project_skills`** — Composite PK `(project_id, skill_id)` with `evidence_excerpt`, `detected_from` (`ast`, `dependency_file`, `manual`).
8. **`certifications`** & **`certification_skills`** (Phase 5 implemented via `0017`) — `certifications` (`id`, `name`, `issuing_organization`, `category` `professional_certification|course_completion|participation|micro_credential`, `credential_id`, `credential_url`, `issue_date`, `expiry_date`, `cost_type`, `cost_inr`, `is_free`, `status`, `verification_status` `unverified|user_declared|verified`, `verified_at`, `certificate_rel_path`, `certificate_sha256`, `notes`) + `certification_skills` (composite unique `(certification_id, skill_id)` + linked `skill_evidence_id`).
9. **`resume_documents`**, **`resume_document_pairs`** & **`resume_extracted_facts`** (Phase 5 implemented via `0017`) — Immutable versioned original `.pdf`/`.tex` metadata & SHA-256 ledger (`Career_Vault/Master_Resume/Original/vN`), paired consistency comparisons, and user-reviewed candidate fact promotion queue (`pending_review|approved|edited_approved|rejected`).
9. **`achievements`** — `id` (PK), `category` (`hackathon`, `award`, `internship`, `work_experience`, `publication`), `title`, `organization`, `date_start`, `date_end`, `verified_bullets_json`, `proof_url_or_path`.

### B. Company & Job Discovery Tables
10. **`companies`** (Phase 2 implemented via `0005`) — `id` (PK), `slug` (UNIQUE), `normalized_name` (UNIQUE punctuation/case-normalized key), `name`, `website_url`, `careers_url`, `industry`, `company_size`, `hq_location`, `india_locations_json`, `priority`, `workspace_rel_path` (`Companies/<Slug>`), `workspace_status` (`pending`, `initialized`, `failed`), `workspace_error`, `notes`, `created_at`, `updated_at`.
11. **`company_research`** (Planned Phase 6) — `id` (PK), `company_id` (FK → `companies`), `topic` (`overview`, `products`, `tech_stack`, `culture`, `hiring_process`, `news`, `salary`, `interview_experience`), `claim_text`, `source_url` (**NOT NULL**), `evidence_excerpt`, `confidence_level` (`Verified`, `Likely`, `Unverified`), `researched_at`, `last_verified_at`.
12. **`contacts`** (Planned Phase 10) — `id` (PK), `company_id` (FK → `companies`), `full_name`, `role_title`, `contact_type` (`recruiter`, `hiring_manager`, `employee`, `alumni`, `referral`), `linkedin_url`, `email`, `notes`, `last_contacted_at`.
13. **`jobs`** (Phase 2 import core implemented via `0004` + `0005`; scoring columns extend in `P2.06`–`P2.07`) — `id` (PK), `company_id` (FK → `companies` ON DELETE SET NULL), `dedup_fingerprint`, `title`, `normalized_title`, `company_name`, `normalized_company_name`, `canonical_url`, `location`, `work_mode` (`remote`, `hybrid`, `onsite`, `unknown`), `employment_type` (`full_time`, `internship`, `intern_to_fte`, `contract`, `unknown`), `yoe_min`, `yoe_max`, `salary_disclosed`, `salary_min`, `salary_max`, `salary_currency`, `salary_period`, `min_cgpa`, `eligible_grad_years_json`, `allowed_degrees_json`, `extracted_skills_json`, `jd_raw_text`, `jd_parsed_json`, `import_method`, `posted_at`, `deadline_at`, `workspace_jd_path`, `is_active`, `created_at`, `updated_at`.
14. **`job_requirements`** (Phase 2 implemented via `0006`) — `id` (PK), `job_id` (FK → `jobs` ON DELETE CASCADE), `category_group` (`technical`, `educational`, `experience`, `other`), `subcategory` (33 structured types), `classification` (`mandatory`, `preferred`, `optional`, `needs_review`), `normalized_key`, `display_label`, `value_text`, `value_numeric`, `value_unit_or_scale`, `source_excerpt`, `source_section`, `extraction_confidence`, `user_confirmed`, `matched_skill_id` (FK → `skills` ON DELETE SET NULL), `notes`, `extracted_at`, `updated_at`.
15. **`eligibility_assessments`** & **`eligibility_assessment_items`** (Phase 2 implemented via `0007`) — immutable audit snapshots (`rule_version` `elig_v1.0`, `overall_status` `eligible|ineligible|needs_review|unknown`, `reasons_json`, `missing_profile_fields_json`, `suggested_actions_json`) and per-requirement item verdicts (`pass|fail|unknown|not_applicable`).
16. **`job_fit_assessments`** & **`job_fit_factors`** (Phase 2 implemented via `0008`) — reproducible versioned scoring snapshots (`fit_v1.0`, `fit_score`, `data_confidence_pct`, `eligibility_status_snapshot`, `priority_recommendation`) and factor breakdown rows (`max_weight`, `earned_points`, `normalized_contribution`, `polarity`, `is_unknown`).
17. **`job_sources`** (Phase 2 & 4 implemented via `0004` + `0013` + `0014`) — `id` (PK), `job_id` (FK → `jobs` ON DELETE CASCADE), `source_name` (`manual_jd`, `url_fetch`, `ats_greenhouse`, `ats_lever`, `ats_ashby`, `remotive`, `himalayas`, `jobicy`, `adzuna_in`, `csv_import`), `source_url`, `fetch_status`, `raw_snapshot_text`, `fetched_at`.
18. **`ats_board_sources`**, **`ats_sync_runs`**, **`ats_posting_links`** (Phase 4 implemented via `0013`) — ATS board registrations linked to companies, test/preview/import run logs, and idempotent `(source_id, external_posting_id) -> job_id` provenance tracking (`content_checksum`, `user_edited_fields_json`, `is_present_on_board`).
19. **`job_feed_sources`**, **`feed_sync_runs`**, **`job_source_links`** (Phase 4 implemented via `0014`) — Free public feed registry (`remotive`, `himalayas`, `jobicy`, `the_muse`, `adzuna_in`), rate-limit counters & audit runs, and unified multi-source provenance ledger storing `external_job_id`, `apply_url` (exact provider link), `attribution_text`/`attribution_url`, `source_publication_date`, `source_expiry_date`, `source_payload_hash`, `source_metadata_json`, and `user_edited_fields_json`.
20. **`csv_import_batches`** & **`csv_import_rows`** (Phase 4 implemented via `0015`) — Dry-run staging, column mappings, per-row validation error/duplicate audit logs, and outcome traceability for Bulk CSV Job Imports (plus remembered header mappings in `settings`).
21. **`dedup_candidates`** & **`dedup_decision_logs`** (Phase 4 implemented via `0016`) — Ordered `(job_a_id, job_b_id)` duplicate review queue with `recommended_survivor_job_id`, deterministic confidence tier/score, matched signals, mismatch blockers, signal breakdown, resolution status, and immutable merge/auto-link/keep-separate audit logs with `moved_records_json` and `merged_job_snapshot_json`.

### C. Resume, Applications & Follow-Up Tables
16. **`resume_versions`** — `id` (PK), `job_id` (FK → `jobs`, **NOT NULL** for tailored versions), `version_label` (e.g. `v1`, `v2`), `base_template_path`, `tex_file_path`, `pdf_file_path`, `selected_project_ids_json`, `changes_made_json`, `change_reasons_json`, `evidence_trace_json` (maps every claim → `skill_evidence`/`project_id`), `keyword_coverage_json`, `qa_checks_json` (page count, text extract, link checks, spelling), `approval_status` (`draft`, `qa_passed`, `approved`, `rejected`), `approved_at`, `created_at`.
17. **`cover_letters`** — `id` (PK), `job_id` (FK → `jobs`), `company_id` (FK → `companies`), `content_md`, `pdf_file_path`, `evidence_trace_json`, `approval_status`, `created_at`.
18. **`applications`** (Phase 2 implemented via `0009`) — `id` (PK), `job_id` (FK → `jobs` ON DELETE RESTRICT), `company_id` (FK → `companies` ON DELETE SET NULL), `attempt_number`, `job_title_snapshot`, `company_name_snapshot`, `application_date`, `applied_at`, `application_url`, `current_status` (16-state enum), `outcome_disposition` (`none`, `offer_pending`, `offer_accepted`, `offer_declined`), `attention_flag` (`none`, `no_response`, `deadline_approaching`), `resume_version_ref`, `cover_letter_ref`, `application_source`, `referral_details`, `recruiter_contact`, `assessment_deadline_at`, `interview_date_at`, `last_activity_at`, `next_action`, `notes`, `created_at`, `updated_at` (with partial unique index enforcing at most one non-terminal active application per `job_id`).
19. **`application_events`** (Phase 2 implemented via `0009`) — **DB-enforced append-only** via `BEFORE UPDATE` & `BEFORE DELETE` SQLite `ABORT` triggers (`id`, `application_id` FK → `applications`, `previous_state`, `new_state`, `event_type`, `occurred_at`, `actor`, `notes`, `metadata_json`).
20. **`follow_ups`** (Phase 2 implemented via `0010`) — `id` (PK), `application_id` (nullable FK → `applications` ON DELETE CASCADE), `company_id` (nullable FK → `companies` ON DELETE SET NULL), `contact_name`, `title`, `description`, `due_date`, `due_time`, `reminder_type` (`application_follow_up`, `assessment_deadline`, `interview_prep`, `recruiter_ping`, `general`), `priority` (`high`, `medium`, `low`), `base_status` (`open`, `completed`, `dismissed`, `snoozed`), `snoozed_until`, `source_event_id` (nullable FK → `application_events` ON DELETE SET NULL), `dedup_key` (with partial unique index on open/snoozed), `stale_flag`, `stale_reason`, `completed_at`, `created_at`, `updated_at`.

### D. Learning & Interview Tables
21. **`learning_tracks`** — `id` (PK), `skill_id` (FK → `skills`, UNIQUE — **one shared track per skill**), `title`, `target_level` (`L0`–`L5`), `linked_job_count_cached`, `status` (`active`, `paused`, `completed`), `next_revision_at`, `created_at`, `updated_at`.
22. **`learning_tasks`** — `id` (PK), `track_id` (FK → `learning_tracks`), `job_id` (nullable FK), `title`, `task_type` (`concept`, `practice`, `quiz`, `mini_project`, `revision`), `estimated_minutes`, `time_spent_minutes`, `status` (`todo`, `in_progress`, `done`), `due_date`, `completed_at`.
23. **`resources`** — `id` (PK), `title`, `url`, `resource_type` (`docs`, `course`, `video`, `article`, `practice`, `interview_exp`, `note`), `is_free` (BOOLEAN), `description`, `company_id` (nullable FK), `track_id` (nullable FK), `created_at`.
24. **`interviews`** — `id` (PK), `application_id` (nullable FK), `company_id` (nullable FK), `mode` (`mock_technical`, `mock_hr`, `mock_project`, `real_round`), `focus_topic`, `project_id` (nullable FK), `overall_score`, `weak_topics_json`, `transcript_path`, `started_at`, `ended_at`.
25. **`interview_questions`** — `id` (PK), `interview_id` (FK → `interviews`), `sequence_no`, `question_text`, `user_answer_text`, `ideal_answer_text`, `follow_up_question_text`, `asked_at`, `answered_at`.
26. **`interview_feedback`** — `id` (PK), `question_id` (FK → `interview_questions`), `technical_accuracy`, `communication`, `depth`, `problem_solving`, `gaps_identified_json`, `improvement_suggestions`.

### E. System & Search Tables
27. **`agent_runs`**, **`agent_run_events`**, **`agent_approval_requests`**, & **`agent_provider_quotas`** (Phase 6 implemented via `0021`) — Central execution ledger (`queued`, `running`, `awaiting_approval`, `succeeded`, `failed`, `cancelled`, `interrupted`, `blocked_by_privacy`, `provider_unavailable`, `quota_exhausted`), **trigger-enforced append-only** `agent_run_events` audit timeline (`trg_agent_run_events_immutable_update` / `delete`), single-use `payload_sha256`-bound approval tokens (`agent_approval_requests`), and free-tier quota tracking (`agent_provider_quotas`), with zero raw secrets or raw PII in ledger entries.
28. **`ollama_hardware_snapshots`**, **`ollama_benchmark_runs`**, & **`ollama_model_benchmark_results`** (Phase 6 implemented via `0022`) — Live CPU/RAM/GPU/disk/Ollama probes, historical benchmark run headers & non-sensitive JSON report references, and per-trial nanosecond timings, tok/s speeds, VRAM peak, RAM delta, JSON/schema validity, and quality scores.
28. **`notifications`** — `id` (PK), `category`, `title`, `body`, `entity_type`, `entity_id`, `is_read`, `created_at`.
29. **`settings`** — `key` (PK), `value_json`, `updated_at`.
30. **`schema_migrations`** — `version` (PK), `name`, `checksum`, `applied_at`.
31. **Analytics Covering Indexes (Phase 3 implemented via `0011`)** — `idx_jobs_active_created`, `idx_apps_status_activity`, `idx_app_events_app_state`, `idx_app_events_occurred`, `idx_follow_ups_completed_at`.
32. **FTS5 Virtual Tables (Phase 3 implemented via `0012`):** `jobs_fts` (indexes `title`, `company_name`, `location`, `extracted_skills`, `jd_raw_text` using `unicode61`, synchronized via `AFTER INSERT`/`UPDATE`/`DELETE` SQL triggers, plus `idx_companies_industry_loc` & `idx_jobs_deadline_active`); `company_research_fts` (Planned Phase 6).
