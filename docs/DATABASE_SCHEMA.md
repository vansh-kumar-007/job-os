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
1. **`user_profile`** — `id` (PK), `full_name`, `headline`, `email`, `phone`, `location`, `target_locations_json`, `target_roles_json`, `work_modes_json`, `preferred_yoe_max`, `github_username`, `linkedin_url`, `portfolio_url`, `master_resume_pdf_path`, `master_resume_tex_path`, `created_at`, `updated_at`.
2. **`education`** — `id` (PK), `profile_id` (FK → `user_profile`), `institution`, `degree`, `branch`, `graduation_year`, `cgpa`, `cgpa_scale`, `is_current`, `created_at`, `updated_at`.
3. **`skills`** — `id` (PK), `canonical_name` (UNIQUE, normalized lowercase), `display_name`, `category` (`language`, `framework`, `ml_ai`, `database`, `tool`, `cs_fundamental`, `soft_skill`), `proficiency_level` (`L0`–`L5`), `confidence_score`, `last_assessed_at`, `created_at`, `updated_at`.
4. **`skill_evidence`** — `id` (PK), `skill_id` (FK → `skills`), `source_type` (`project`, `certification`, `internship`, `assessment`, `resume`), `source_ref_id`, `description`, `artifact_path_or_url`, `verified` (BOOLEAN), `verified_at`.
5. **`skill_assessments`** — `id` (PK), `skill_id` (FK → `skills`), `assessment_type` (`quiz`, `coding`, `project_review`, `mock_eval`), `score_pct`, `previous_level`, `new_level`, `notes`, `assessed_at`.
6. **`projects`** — `id` (PK), `slug` (UNIQUE), `name`, `source` (`github`, `manual`, `resume`), `repo_name`, `repo_url`, `primary_category` (`AI/ML`, `LLM/Applied AI`, `Backend`, `Frontend`, `Full-stack`, `Data Science`, `Automation`, `Other`), `summary_verified`, `readme_vs_code_notes`, `tech_stack_json`, `has_tests` (BOOLEAN), `deployment_url`, `stars`, `forks`, `last_commit_at`, `status` (`active`, `archived`, `draft`), `local_clone_path`, `verified_at`, `created_at`, `updated_at`.
7. **`project_skills`** — Composite PK `(project_id, skill_id)` with `evidence_excerpt`, `detected_from` (`ast`, `dependency_file`, `manual`).
8. **`certifications`** — `id` (PK), `name`, `provider`, `official_url`, `credential_id`, `credential_url`, `cost_type` (`free_course_free_cert`, `free_course_paid_exam`, `paid`), `course_cost_inr`, `exam_cost_inr`, `status` (`planned`, `in_progress`, `completed`, `expired`), `issued_at`, `expires_at`, `relevant_skills_json`.
9. **`achievements`** — `id` (PK), `category` (`hackathon`, `award`, `internship`, `work_experience`, `publication`), `title`, `organization`, `date_start`, `date_end`, `verified_bullets_json`, `proof_url_or_path`.

### B. Company & Job Discovery Tables
10. **`companies`** — `id` (PK), `slug` (UNIQUE), `name`, `website_url`, `careers_url`, `industry`, `business_model`, `company_size`, `hq_location`, `india_locations_json`, `workspace_dir` (relative slug inside `JOBOS_DATA_DIR\Companies\`), `priority` (`high`, `medium`, `low`), `created_at`, `updated_at`.
11. **`company_research`** — `id` (PK), `company_id` (FK → `companies`), `topic` (`overview`, `products`, `tech_stack`, `culture`, `hiring_process`, `news`, `salary`, `interview_experience`), `claim_text`, `source_url` (**NOT NULL**), `evidence_excerpt`, `confidence_level` (`Verified`, `Likely`, `Unverified`), `researched_at`, `last_verified_at`.
12. **`contacts`** — `id` (PK), `company_id` (FK → `companies`), `full_name`, `role_title`, `contact_type` (`recruiter`, `hiring_manager`, `employee`, `alumni`, `referral`), `linkedin_url`, `email`, `notes`, `last_contacted_at`.
13. **`jobs`** — `id` (PK), `company_id` (FK → `companies`), `dedup_fingerprint` (INDEXED), `title`, `normalized_title`, `external_job_id`, `canonical_url`, `location`, `work_mode` (`remote`, `hybrid`, `onsite`, `unknown`), `employment_type` (`full_time`, `internship`, `intern_to_fte`, `contract`), `yoe_min`, `yoe_max`, `salary_min`, `salary_max`, `salary_currency`, `allowed_branches_json`, `min_cgpa`, `eligible_grad_years_json`, `jd_raw_text`, `jd_parsed_json`, `eligibility_status` (`eligible`, `conditional_review`, `ineligible`), `eligibility_reasons_json`, `fit_score` (0–100 REAL), `fit_breakdown_json`, `posted_at`, `deadline_at`, `discovered_at`, `is_active` (BOOLEAN).
14. **`job_requirements`** — `id` (PK), `job_id` (FK → `jobs` ON DELETE CASCADE), `requirement_type` (`mandatory`, `preferred`), `category` (`language`, `framework`, `tool`, `cs_fundamental`, `ml_ai`, `domain`, `soft`), `skill_name`, `matched_skill_id` (FK → `skills`, nullable), `candidate_gap` (BOOLEAN), `evidence_note`.
15. **`job_sources`** — `id` (PK), `job_id` (FK → `jobs` ON DELETE CASCADE), `source_name` (`manual_url`, `manual_jd`, `csv`, `greenhouse`, `lever`, `ashby`, `remotive`, `himalayas`, `jobicy`, `themuse`, `adzuna`), `source_url`, `external_id`, `raw_payload_json`, `fetched_at`, UNIQUE `(source_name, source_url)`.

### C. Resume, Applications & Follow-Up Tables
16. **`resume_versions`** — `id` (PK), `job_id` (FK → `jobs`, **NOT NULL** for tailored versions), `version_label` (e.g. `v1`, `v2`), `base_template_path`, `tex_file_path`, `pdf_file_path`, `selected_project_ids_json`, `changes_made_json`, `change_reasons_json`, `evidence_trace_json` (maps every claim → `skill_evidence`/`project_id`), `keyword_coverage_json`, `qa_checks_json` (page count, text extract, link checks, spelling), `approval_status` (`draft`, `qa_passed`, `approved`, `rejected`), `approved_at`, `created_at`.
17. **`cover_letters`** — `id` (PK), `job_id` (FK → `jobs`), `company_id` (FK → `companies`), `content_md`, `pdf_file_path`, `evidence_trace_json`, `approval_status`, `created_at`.
18. **`applications`** — `id` (PK), `job_id` (FK → `jobs`, UNIQUE active application constraint), `company_id` (FK → `companies`), `current_status` (16-state enum), `resume_version_id` (FK → `resume_versions`), `cover_letter_id` (FK → `cover_letters`), `referral_contact_id` (FK → `contacts`), `applied_at`, `portal_confirmation_id`, `submission_screenshot_path`, `next_action`, `follow_up_due_at`, `notes`, `created_at`, `updated_at`.
19. **`application_events`** — **Append-only** (`id`, `application_id` FK, `from_status`, `to_status`, `event_type` (`status_change`, `note`, `outreach`, `assessment`, `interview`, `automation_run`), `summary`, `metadata_json`, `occurred_at`, `created_by`).
20. **`follow_ups`** — `id` (PK), `application_id` (FK → `applications`), `due_at`, `rule_source` (`manual`, `default_rule`, `company_schedule`), `action_text`, `status` (`pending`, `completed`, `snoozed`, `cancelled`), `completed_at`.

### D. Learning & Interview Tables
21. **`learning_tracks`** — `id` (PK), `skill_id` (FK → `skills`, UNIQUE — **one shared track per skill**), `title`, `target_level` (`L0`–`L5`), `linked_job_count_cached`, `status` (`active`, `paused`, `completed`), `next_revision_at`, `created_at`, `updated_at`.
22. **`learning_tasks`** — `id` (PK), `track_id` (FK → `learning_tracks`), `job_id` (nullable FK), `title`, `task_type` (`concept`, `practice`, `quiz`, `mini_project`, `revision`), `estimated_minutes`, `time_spent_minutes`, `status` (`todo`, `in_progress`, `done`), `due_date`, `completed_at`.
23. **`resources`** — `id` (PK), `title`, `url`, `resource_type` (`docs`, `course`, `video`, `article`, `practice`, `interview_exp`, `note`), `is_free` (BOOLEAN), `description`, `company_id` (nullable FK), `track_id` (nullable FK), `created_at`.
24. **`interviews`** — `id` (PK), `application_id` (nullable FK), `company_id` (nullable FK), `mode` (`mock_technical`, `mock_hr`, `mock_project`, `real_round`), `focus_topic`, `project_id` (nullable FK), `overall_score`, `weak_topics_json`, `transcript_path`, `started_at`, `ended_at`.
25. **`interview_questions`** — `id` (PK), `interview_id` (FK → `interviews`), `sequence_no`, `question_text`, `user_answer_text`, `ideal_answer_text`, `follow_up_question_text`, `asked_at`, `answered_at`.
26. **`interview_feedback`** — `id` (PK), `question_id` (FK → `interview_questions`), `technical_accuracy`, `communication`, `depth`, `problem_solving`, `gaps_identified_json`, `improvement_suggestions`.

### E. System & Search Tables
27. **`agent_runs`** — `id` (PK), `agent_name`, `task_name`, `provider_used` (`deterministic`, `ollama`, `gemini_free`), `model_name`, `input_refs_json`, `output_summary_json`, `db_mutations_json`, `status` (`running`, `completed`, `failed`, `blocked_approval`), `error_message`, `duration_ms`, `started_at`, `finished_at`.
28. **`notifications`** — `id` (PK), `category`, `title`, `body`, `entity_type`, `entity_id`, `is_read`, `created_at`.
29. **`settings`** — `key` (PK), `value_json`, `updated_at`.
30. **`schema_migrations`** — `version` (PK), `name`, `checksum`, `applied_at`.
31. **FTS5 Virtual Tables:** `jobs_fts` (indexes `title`, `jd_raw_text`, `location`) and `company_research_fts` (indexes `topic`, `claim_text`, `evidence_excerpt`) kept synced via SQL triggers.
