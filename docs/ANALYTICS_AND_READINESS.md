# Analytics & Transparent Readiness Indicators (`P12.01`–`P12.02`)

> **Status:** `P12.01` Complete & Verified · `P12.02` Next · **Database Migration:** [`0042_career_analytics.sql`](../backend/app/db/migrations/0042_career_analytics.sql)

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
