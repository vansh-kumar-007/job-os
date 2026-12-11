# Analytics & Transparent Readiness Indicators (`P12.01`–`P12.02`)

> **Status:** `P12.01` & `P12.02` Complete & Verified · **Database Migrations:** [`0042_career_analytics.sql`](../backend/app/db/migrations/0042_career_analytics.sql), [`0043_readiness_indicators.sql`](../backend/app/db/migrations/0043_readiness_indicators.sql)

## 1. P12.01 Career & Pipeline Analytics (`/api/v1/analytics/career/*`)

All metrics in [`career_analytics_service.py`](../backend/app/services/career_analytics_service.py) are deterministically calculated from live SQLite tables in `D:\JobOS_Data\System\job_os.db`.

### Timezone & Window Semantics
- **Presets:** `30d` (last 30 calendar days inclusive), `90d`, `6m` (183d), `12m` (365d), `all`, and `custom` (`date_from` / `date_to`).
- **Evaluation Timezone:** Resolved via `?tz=` or `settings.ui_preferences.timezone` (`Asia/Kolkata`, UTC+05:30 default). UTC ISO timestamps are converted into local calendar dates via `parse_utc_iso_to_local_date` before window filtering.

### Conversion Transitions & Numerator/Denominator Integrity
- **Distinct Job vs Distinct Application Separation:**
  - `Discovered -> Shortlisted`: Distinct `jobs` in window that reached `shortlisted` or further application pursuit states.
  - `Shortlisted -> Applied`: Distinct shortlisted jobs reaching confirmed application submission (explicitly excludes pre-submit drafts `discovered`, `shortlisted`, `preparing`, `ready_to_apply`, autofill-paused `filled_pending_review`, and unconfirmed `submission_status_unknown`).
  - `Applied -> Responded`: Distinct confirmed-submitted applications with recorded `recruiter_screening`+ lifecycle stages or genuine incoming `contact_interactions`.
  - `Responded -> Interview`: Distinct responding applications reaching `technical_interview`, `hr_interview`, `final_round`, or `offer` (no double counting across multi-round transitions).
  - `Interview -> Offer` and `Offer -> Accepted` (`outcome_disposition = 'offer_accepted'`).
- Any transition with `denominator = 0` returns `rate_pct = null` and `status = "unavailable_insufficient_data"`.

### Role Categories, Discovery Sources, Resume Versions & Response Times
- **Role Categories:** `Software Engineering`, `Backend Development`, `Python Development`, `AI/ML`, `Data/Analytics`, `Full-Stack / Web`, `Other`, and explicit `Unclassified` (no forced guessing on ambiguous job titles). User overrides store cleanly in `job_role_classifications` (`PUT /api/v1/analytics/career/role-categories/{job_id}`) without modifying `jobs.title`.
- **Job Sources vs ATS Platform:** Tracks feed/import discovery origin (`remotive`, `himalayas`, `jobicy`, `csv_import`, `ats_*`, `url_fetch`, `manual_paste`, `manual_entry`, or `Unknown/Unrecorded`) separately from hosted ATS platform (`greenhouse`, `lever`, `ashby`, `Unknown/Unrecorded`).
- **Resume-Version Associations:** Separates `created`, `approved`, and `released` counts from explicitly linked submitted applications (`linked_application_id` or `resume_version_ref`), grouping unlinked applications strictly as `Unknown/Unlinked` and never inferring usage from workspace folders alone.
- **Recorded Response Times:** Computes `median`, `mean`, `min`, `max`, `observation_count`, `missing_data_count`, and `unanswered_count` from actual occurrence timestamps (`applied_at`, `application_events.occurred_at`, genuine incoming `contact_interactions.interaction_at`). Excludes outgoing messages, unconfirmed drafts, automated reminders, and never treats unanswered applications as `0` days.

---

## 2. P12.02 Transparent Readiness Indicators (`/api/v1/readiness/*`)

JOB OS renders **three strictly separate deterministic indicators** in `/analytics?tab=readiness` (`ReadinessIndicatorsPanel.tsx`) and NEVER collapses them into an opaque composite employability score or hiring probability estimate.

### 2.1 Candidate Preparation Readiness (`formula_version = readiness_v1.0`)
- Formula: `(sum_evaluated_earned / sum_evaluated_max) * 100` across 6 weighted prep criteria (`0.15` Profile/Education, `0.20` Resume Release, `0.15` Resume PDF QA, `0.20` Verified Skills `L2`–`L5`, `0.15` Portfolio Code & Approved Deep-Dives, `0.15` Mock Interview Activity & Open Gaps).
- **Non-Inflation Guards:** Missing sources stay `not_assessed` (excluded cleanly from denominator); filled profile fields represent eligibility records only; unapproved/draft resumes do not count as released; study hours/unverified courses never count as verified skills; checksum-changed PDFs invalidate prior QA (`stale`).

### 2.2 Role & Requirement Competitiveness (`formula_version = competitiveness_v1.0`)
- Formula: Normalized weighted score over assessable requirement classes (`mandatory_coverage=0.50`, `preferred_coverage=0.25`, `proficiency_alignment=0.15`, `resume_keyword_coverage=0.10` omitted/re-normalized when PDF QA unavailable).
- **Explicit Distinctions:** `demonstrated_verified` (`1.0`), `user_confirmed` (`0.75`), `transferable_only` (`0.45`), `insufficient_evidence` (`0.20`), `missing_skill` (`0.0`), plus unknown `unmapped_requirement` and `unextracted_or_stale_jobs`. Returns `Not enough data` (`score_pct = null`) when zero extracted target jobs exist and reports role-by-role comparisons without claiming ATS scoring or peer ranking.

### 2.3 Application Pipeline Health (`formula_version = pipeline_health_v1.0`)
- Formula: `25` pts each across follow-up hygiene, stage freshness (`stale_stage_days` configurable), tracking metadata completeness, and submission verification clarity.
- **Pause/Idle Safety & Response Distinction:** Empty pipelines or `intentionally_paused = true` return neutral `Paused / Idle (No Penalty)` (`score_pct = null`). Explicitly separates `no_response_recorded` (unlogged) from `no_response_received` (flagged/ghosted) and `response_unknown` (`submission_status_unknown`).
