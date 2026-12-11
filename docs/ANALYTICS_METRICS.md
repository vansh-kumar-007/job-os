# Analytics Metrics & Funnel Definitions — JOB OS

Every dashboard KPI, funnel counter, conversion percentage, weekly bar, and priority score in JOB OS is calculated deterministically from live SQLite tables in `D:\JobOS_Data\System\job_os.db`. No LLMs, no placeholder numbers, and no synthetic trend arrows are ever used.

---

## 1. Timezone & Period Semantics

- **Storage Format:** All created/updated/event timestamps are stored as ISO-8601 UTC (`...Z`). Calendar dates (`due_date`, `application_date`) are stored as `YYYY-MM-DD`.
- **Evaluation Timezone:** Configurable per request via `?tz=...` and defaulted from `settings.ui_preferences.timezone` (`Asia/Kolkata`, UTC+05:30). Resolved via `resolve_timezone` and `parse_utc_iso_to_local_date` in `backend/app/core/helpers.py`.
- **Boundary Rule:** An event at `2026-12-06T19:00:00Z` corresponds to `2026-12-07 00:30:00+05:30` (`Asia/Kolkata`) and is always attributed to `2026-12-07` and its ISO week (`2026-12-07`..`2026-12-13`), never shifted back to UTC day `2026-12-06`.
- **Period Comparison Rule:** Percentage trend deltas (`comparisons.*`) are computed only when `has_prior_history` is `true` AND `previous > 0`. Whenever the denominator is `0` or no historical records predate the window, `change_pct = null` and `trend = "insufficient_history"`.

---

## 2. Main KPI Definitions (`/api/v1/analytics/kpis`)

### 2.1 Jobs (`entity = job`, 1 row = 1 `jobs` record)

| Metric | Definition | Source Tables | Calculation Method | Numerator / Denominator | Known Limitations |
| --- | --- | --- | --- | --- | --- |
| `total_jobs` | Total imported or saved jobs | `jobs` | `COUNT(*)` | Count only | Reflects saved records including inactive |
| `active_jobs` | Open postings not expired or archived | `jobs` | `is_active = 1` AND `(deadline_at IS NULL OR local(deadline_at) >= today_local)` | Count only | Deadlines missing in raw JDs stay active unless archived |
| `expired_or_closed_jobs` | Archived or past-deadline postings | `jobs` | `is_active = 0` OR `local(deadline_at) < today_local` | Count only | Depends on user archive toggle or known `deadline_at` |
| `eligible_jobs` | Jobs passing latest deterministic eligibility check | `jobs`, `eligibility_assessments` | Latest `MAX(id)` assessment per `job_id` with `overall_status = 'eligible'` | Count only | Only covers jobs where eligibility check has been run |
| `ineligible_jobs` | Jobs failing >=1 mandatory rule cleanly | `jobs`, `eligibility_assessments` | Latest `overall_status = 'ineligible'` | Count only | Excludes unverified/missing criteria |
| `needs_review_jobs` | Jobs flagged for missing/ambiguous info | `jobs`, `eligibility_assessments` | Latest `overall_status IN ('needs_review', 'unknown')` | Count only | Never silently treated as ineligible |
| `unassessed_jobs` | Jobs with zero eligibility checks yet | `jobs`, `eligibility_assessments` | Jobs with `latest_eligibility IS NULL` | Count only | Run eligibility check per job to resolve |
| `jobs_awaiting_application` | Active eligible jobs without active submitted attempt | `jobs`, `eligibility_assessments`, `applications` | Active job (`is_active=1`, not expired), latest eligibility `'eligible'`, NOT EXISTS non-terminal submitted+ application | Count only | Jobs with pre-apply (`shortlisted`/`preparing`/`ready_to_apply`) attempts remain awaiting submission |

### 2.2 Applications (`entity = application`, 1 row = 1 attempt; 16 canonical states)

| Metric | Definition | Source Tables | Calculation Method | Limitations |
| --- | --- | --- | --- | --- |
| `total_applications` | All tracked application attempts across all states | `applications` | `COUNT(*)` | Multiple re-attempts for one job count distinctly |
| `pre_apply_count` | Tracked opportunities before submission | `applications` | `current_status IN ('discovered','shortlisted','preparing','ready_to_apply')` | Snapshot current state |
| `submitted_count` | Cumulative distinct attempts formally submitted | `applications`, `application_events` | Distinct `application_id` with `applied_at IS NOT NULL` or event `new_state` in submitted+ states | Accurate even if later rejected/ghosted |
| `active_applications` | Open attempts still in motion | `applications` | `current_status` not terminal (`rejected`,`ghosted`,`withdrawn`,`job_closed`) and offer not `offer_accepted`/`offer_declined` | `on_hold` remains active until resolved |
| `recruiter_responses` | Cumulative distinct attempts reaching response+ | `application_events` | Distinct `application_id` reaching `recruiter_screening`, `technical_interview`, `hr_interview`, `final_round`, or `offer` | Pure online `assessment` counted separately below |
| `assessments_current` / `_reached` | Current vs cumulative `assessment` stage | `applications`, `application_events` | Current `current_status = 'assessment'` vs `COUNT(DISTINCT application_id)` with event `new_state = 'assessment'` | Historical reach preserved after moving on |
| `interviews_current` / `_reached` | Current vs cumulative interview rounds | `applications`, `application_events` | Current in `technical_interview`/`hr_interview`/`final_round` vs cumulative reaching those or `offer` | Direct offers without logged round still count via `offer` |
| `final_rounds_current` / `_reached` | Current vs cumulative `final_round`+ | `applications`, `application_events` | Current `'final_round'` vs distinct event history `'final_round'` or `'offer'` | — |
| `offers_current` / `_reached` | Current vs cumulative `'offer'` | `applications`, `application_events` | Current `'offer'` vs distinct event history `'offer'` | Acceptance tracked in `outcome_disposition` |
| `rejections`, `withdrawn`, `ghosted`, `job_closed`, `on_hold` | Exact terminal & paused current state counts | `applications` | `current_status = <state>` | Uses canonical 16 states verbatim |

### 2.3 Follow-Ups (`/api/v1/analytics/follow-ups` & `followups_service.get_dashboard_action_queue`)

| Bucket | Source Table | Timezone Rule | Exact Predicate |
| --- | --- | --- | --- |
| `overdue` | `follow_ups` | `today_local` in `prefs.timezone` | `base_status IN ('open','snoozed')` AND `effective_due_date < today_local` |
| `due_today` | `follow_ups` | `today_local` in `prefs.timezone` | `base_status IN ('open','snoozed')` AND `effective_due_date = today_local` |
| `upcoming` | `follow_ups` | `today_local` in `prefs.timezone` | `base_status = 'open'` AND `due_date > today_local` |
| `snoozed` | `follow_ups` | `today_local` in `prefs.timezone` | `base_status = 'snoozed'` AND `snoozed_until > today_local` |
| `completed` / `dismissed` | `follow_ups` | Audit timestamps | Explicit `base_status` (`completed`/`dismissed`) |
| `stale` | `follow_ups` | Flagged on transition | `stale_flag = 1` (retained non-destructively after stage change) |

### 2.4 Career Activity & Unavailable Modules

- **Tracked metrics** (`jobs_imported`, `companies_added`, `applications_created`, `applications_submitted`, `application_transitions`, `interviews_scheduled`, `followups_completed`) filter event UTC timestamps converted to `today_local`'s timezone against optional `[date_from, date_to]`.
- **Unavailable module placeholders (`unavailable_modules`)**: `tailored_resumes` (Phase 7), `github_projects` (Phase 5), and `mock_interviews` (Phase 9) return explicit `status = "unavailable_module"` metadata instead of fabricated counts.

---

## 3. 10-Stage Application Funnel & Conversions (`/api/v1/analytics/funnel`)

To prevent double-counting or cross-entity distortion, stages 1–3 count **distinct jobs (`entity="job"`)** and stages 4–10 count **distinct application attempts (`entity="application"`)** traced across immutable `application_events`:

1. `jobs_discovered` (`job`): distinct `jobs` imported (cohort date = `jobs.created_at` in `tz`).
2. `jobs_shortlisted` (`job`): distinct cohort jobs where >=1 application reached `shortlisted` or later states.
3. `jobs_eligible` (`job`): distinct cohort jobs whose latest `eligibility_assessments.overall_status = 'eligible'`.
4. `applications_created` (`application`): distinct `applications` initiated (no cross-entity division against `jobs_discovered`).
5. `applications_submitted` (`application`): distinct `applications` reaching `applied`+ via `application_events` or non-null `applied_at`.
6. `recruiter_responses` (`application`): distinct `applications` reaching `recruiter_screening`+ via `application_events`.
7. `assessments` (`application`): distinct `applications` entering `assessment` via `application_events`.
8. `interviews` (`application`): distinct `applications` reaching `technical_interview`, `hr_interview`, `final_round`, or `offer`.
9. `final_rounds` (`application`): distinct `applications` reaching `final_round` or `offer`.
10. `offers` (`application`): distinct `applications` reaching `offer`.

### Explicit Conversion Formulas

| Rate Key | Numerator | Denominator | Zero-Denominator Behavior |
| --- | --- | --- | --- |
| `job_to_application` | Distinct `jobs` with >=1 tracked application | `jobs_discovered` | `rate_pct: null`, `status: "zero_denominator"` |
| `application_to_response` | `recruiter_responses` (distinct apps) | `applications_submitted` | `rate_pct: null`, `status: "zero_denominator"` |
| `response_to_interview` | `interviews` (distinct apps) | `recruiter_responses` | `rate_pct: null`, `status: "zero_denominator"` |
| `interview_to_offer` | `offers` (distinct apps) | `interviews` | `rate_pct: null`, `status: "zero_denominator"` |
| `application_to_offer` | `offers` (distinct apps) | `applications_submitted` | `rate_pct: null`, `status: "zero_denominator"` |

---

## 4. Eligible Opportunities Queue Priority Formula (`/api/v1/analytics/eligible-queue`)

Excluded automatically: `is_active = 0`, expired `deadline_at < today_local`, `ineligible`, or jobs having an active non-terminal application in submitted/interview/offer/on_hold states.

```text
priority_rank_score =
    COALESCE(latest_fit.fit_score, 40.0)
  + (15.0 if eligibility_status == 'eligible' else 0.0)
  + (MAX(0.0, (8 - days_until_deadline) * 2.5) if days_until_deadline <= 7 else 0.0)
  + (0.05 * COALESCE(data_confidence_pct, 0.0))
```

Allowed `sort_by` values: `priority` (default), `fit_score`, `deadline`, `imported_at`, `company` (with stable `job_id` secondary tie-breaker).

---

## 5. P12.01 Extended Conversion, Role, Source, Resume & Response-Time Analytics

See [ANALYTICS_AND_READINESS.md](ANALYTICS_AND_READINESS.md) for the complete `P12.01` specification covering `/api/v1/analytics/career/{dashboard,conversion-funnel,role-categories,sources,resume-versions,response-times}` (`0042_career_analytics.sql`), `30d`/`90d`/`6m`/`12m`/`all`/`custom` presets, confirmed vs uncertain submission filtering, manual role classification overrides, feed source vs ATS platform attribution, observational resume-version associations, and genuine recorded response-time distributions.
