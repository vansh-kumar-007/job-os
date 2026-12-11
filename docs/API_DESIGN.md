# API Design — JOB OS

## 1. Conventions & Security

- **Base URL:** `http://127.0.0.1:8000/api/v1`
- **Transport:** JSON over HTTP + Server-Sent Events (`text/event-stream`) for long-running orchestrator tasks (GitHub cloning/scanning, LaTeX compilation, mock interviews, Playwright runs).
- **Validation:** Strict Pydantic v2 request/response schemas; invalid inputs fail with `422 Unprocessable Entity`.
- **Error Envelope:**
  ```json
  {
    "error": {
      "code": "VALIDATION_ERROR",
      "message": "Human-readable explanation",
      "details": {}
    }
  }
  ```
- **CORS:** Restricted exclusively to configured local frontend origin (`http://127.0.0.1:5173` / `http://localhost:5173`).

---

## 2. Endpoint Catalog by Domain

### System & Settings (Phase 1)
- `GET /health` — DB status, `JOBOS_DATA_DIR` writability, active AI provider availability (Ollama / Gemini quota status), disk headroom (`C:`, `D:`, `E:`).
- `GET /settings` · `PATCH /settings` — Read/update non-secret preferences (`JOBOS_AI_DEFAULT_PROVIDER`, `JOBOS_AUTOMATION_MODE`, follow-up intervals, privacy consent flags). Never returns raw API keys.

### Career Vault & Skills (Phase 2 & 5)
- `GET /profile` · `PUT /profile` — Candidate profile bundle read/upsert (`candidate_profile` + `education_records`).
- `GET /profile/education` · `POST /profile/education` · `PATCH /profile/education/{id}` · `DELETE /profile/education/{id}` — Education CRUD.
- `GET /skills` · `POST /skills` · `GET /skills/{id}` · `PATCH /skills/{id}` · `DELETE /skills/{id}` — Skills matrix (`L0`–`L5`) & proficiency audit history.
- `POST /skills/{id}/evidence` · `PATCH /skills/{id}/evidence/{eid}` · `DELETE /skills/{id}/evidence/{eid}` — Verified vs user-declared vs unverified proof linking.
- `POST /skills/{id}/assessments` *(Planned Phase 8)* · `POST /vault/master-resume` *(Planned Phase 5)* · `GET /certifications` *(Planned Phase 5)*.

### Jobs, Eligibility & Fit Scoring (Phase 2 & 4)
- `POST /jobs/import/preview-url` — SSRF/robots-guarded URL fetch preview (switches gracefully to paste on blocks).
- `POST /jobs/import/parse` — Deterministic raw JD paste parsing into review draft with duplicate detection & company matching.
- `POST /jobs` · `GET /jobs` · `GET /jobs/{id}` · `PATCH /jobs/{id}` · `DELETE /jobs/{id}` — Save reviewed jobs, auto-link company workspace & archive JD snapshot cleanly.
- `GET /jobs/{id}/requirements` · `POST /jobs/{id}/requirements/extract` · `POST /jobs/{id}/requirements` · `PATCH /jobs/{id}/requirements/{req_id}` · `DELETE /jobs/{id}/requirements/{req_id}` — Structured requirements management & provenance (`P2.05`).
- `GET /jobs/{id}/eligibility` · `POST /jobs/{id}/eligibility/evaluate` — Rule-based deterministic eligibility evaluation & snapshot history (`P2.06`).
- `GET /jobs/{id}/fit` · `POST /jobs/{id}/fit/evaluate` — Explainable `fit_v1.0` scoring breakdown, data coverage & priority (`P2.07`).
- `/api/v1/jobs/import/csv/*` *(Implemented Phase 4 — `P4.03`)* · `/api/v1/feeds/*` *(Implemented Phase 4 — `P4.02`)* · `/api/v1/dedup/*` *(Implemented Phase 4 — `P4.04`)*.

### Multi-Signal Deduplication & Source Consolidation (Phase 4 — `P4.04`)
- `POST /dedup/scan` — Run deterministic multi-signal comparison across saved jobs (with hard blockers for company, requisition ID, seniority, employment type, specialization, location, and hiring window) and queue review pairs.
- `GET /dedup/candidates` · `GET /dedup/candidates/{id}` — List candidate pairs by status or inspect full side-by-side comparison, matched signals, differences, and breakdown.
- `POST /dedup/candidates/{id}/resolve` · `POST /dedup/merge` — Confirm transactional merge (preserving all `job_sources` / `job_source_links` / `ats_posting_links` / non-colliding `job_requirements` and safeguarding applications via survivor swap or `409`), `keep_separate`, `similar_distinct`, or `dismiss`.
- `GET /dedup/decisions` — Retrieve immutable deduplication merge, auto-link, and review decision history.

### Bulk CSV Job Importer (Phase 4 — `P4.03`)
- `GET /jobs/import/csv/template` — Download sample UTF-8 CSV template with formula-safe escaping.
- `POST /jobs/import/csv/preview` — Upload UTF-8 / UTF-8 BOM CSV (`csv_content` or `csv_base64`, max 5 MiB / 1,000 rows), resolve aliases & remembered mappings cleanly without guessing unknown columns, and run dry-run per-row validation & duplicate checks.
- `GET /jobs/import/csv/{batch_id}` · `POST /jobs/import/csv/{batch_id}/remap` — Inspect staged rows or update column mappings without re-uploading.
- `POST /jobs/import/csv/{batch_id}/commit` — Import valid or selected rows transactionally (with per-row isolation & company dedup) or cancel staged batch cleanly.
- `GET /jobs/import/csv/{batch_id}/summary.csv` — Export spreadsheet formula-injection-neutralized (`'=` / `'+'` / `'-'` / `'@`) summary CSV.

### Free Public Job Feeds (Phase 4 — `P4.02`)
- `GET /feeds/presets` — Target role keywords (`AI Engineer`, `LLM Engineer`, `Python Developer`, etc.) & India location presets.
- `GET /feeds/sources` · `PATCH /feeds/sources/{id}` — Inspect/toggle Remotive, Himalayas, Jobicy, The Muse (blocked), and optional Adzuna India (personal credentials required) with rate-limit status.
- `POST /feeds/sources/{id}/test` — Minimal connectivity & quota validation test (`mode=test`).
- `POST /feeds/sources/{id}/preview` — Live search with explicit upstream vs local filter transparency (`india_remote_only` excludes non-India restricted listings cleanly).
- `POST /feeds/sources/{id}/sync` — Explicit user-confirmed ingestion respecting Remotive `4/day` & `<=2 RPM` rules, Himalayas exact `applicationLink` + expiry removal, and Jobicy 7-day rolling window safety.
- `POST /feeds/sources/{id}/check-expiries` — Batch-check active Jobicy IDs against `/api/jobs/status`.
- `GET /feeds/sources/{id}/runs` — Inspect feed sync run audit history.

### Official Public ATS Connectors (Phase 4 — `P4.01`)
- `POST /ats/extract-identifier` — Parse pasted Greenhouse / Lever (Global or EU) / Ashby public board URL or identifier cleanly with company & existing-board match checks.
- `POST /ats/test-connection` — Validate live connectivity, HTTP allowlist guardrails, and posting count on an unsaved or registered board without persisting jobs.
- `GET /ats/sources` · `POST /ats/sources` · `PATCH /ats/sources/{id}` · `DELETE /ats/sources/{id}` — Register, toggle, edit, and disconnect public ATS boards linked to company workspaces (`DELETE` preserves imported jobs and files).
- `POST /ats/sources/{id}/preview` — Fetch live postings on demand and classify `new`, `updated`, `unchanged`, `potential_duplicate`, and `would_delist_count` before saving.
- `POST /ats/sources/{id}/sync` — Explicit user-triggered import (`selected_external_ids` or `import_all=true`), idempotent upsert preserving user-edited fields, and non-destructive removed-job flagging (`is_present_on_board=0`, `is_active=0`).
- `GET /ats/sources/{id}/runs` — Inspect chronological ATS `test` / `preview` / `import` audit history (`ats_sync_runs`).

### Companies & Workspaces (Phase 2 & 6)
- `GET /companies/match` — Case-insensitive & punctuation-normalized duplicate lookup.
- `GET /companies` · `POST /companies` · `GET /companies/{id}` · `PATCH /companies/{id}` · `DELETE /companies/{id}` — Company CRUD & live `D:\JobOS_Data\Companies\<Slug>\` subfolder verification.
- `POST /companies/{id}/workspace/sync` — Create/repair `Companies/<Slug>/` folders and archive unexported job JDs.
- `POST /companies/{id}/research` · `GET /companies/{id}/files` · `GET /companies/{id}/contacts` *(Planned Phase 6 / 10)*.

### Applications & Follow-Ups (Phase 2 & 10)
- `GET /applications/states` — Canonical 16 lifecycle state specifications and allowed transitions (`P2.08`).
- `GET /applications` · `POST /applications` — List, search/filter, & create tracked applications bound to `job_id` (supports explicit re-application `attempt_number` only after terminal prior attempt).
- `GET /applications/{id}` · `PATCH /applications/{id}` — Inspect application detail with chronological event history or edit mutable metadata fields (`next_action`, `notes`, contacts, dates, `attention_flag`).
- `POST /applications/{id}/transition` — Validate state transition across the 16-state lifecycle and atomically append `application_events` (`P2.08`).
- `POST /applications/{id}/events` — Append explicit note, correction, outreach, assessment, interview, or offer `outcome_disposition` decision event without overwriting history (`P2.08`).
- `GET /follow-ups/queue` — Daily Action Queue (`overdue`, `due_today`, `upcoming`, `completed_recently`, `applications_awaiting_action`) evaluated in user's configured timezone (`Asia/Kolkata` default) (`P2.09`).
- `GET /follow-ups/suggestions/{application_id}` · `POST /follow-ups/suggestions/{application_id}/apply` — Deterministic stage-aware reminder suggestions respecting company notes & duplicate locks (`P2.09`).
- `GET /follow-ups` · `POST /follow-ups` · `GET /follow-ups/{id}` · `PATCH /follow-ups/{id}` · `DELETE /follow-ups/{id}` — Full follow-up CRUD with duplicate guards (`409`) and reschedule support (`P2.09`).
- `POST /follow-ups/{id}/complete` · `POST /follow-ups/{id}/dismiss` · `POST /follow-ups/{id}/snooze` · `POST /follow-ups/{id}/reopen` — Reminder lifecycle transitions (`P2.09`).

### Career Vault: Master Resume & Certifications (Phase 5 — `P5.01`)
- `GET /resumes/pairs` · `POST /resumes/upload` · `POST /resumes/pairs/associate` · `GET /resumes/pairs/{pair_id}` — Immutable `.pdf`/`.tex` original uploads (`<=15 MiB`/`<=2 MiB`), static parsing, Poppler previews, and consistency diff reports.
- `POST /resumes/facts/{fact_id}/review` — Explicit user approval/edit/rejection before promoting extracted resume facts to Career Vault.
- `GET /resumes/documents/{doc_id}/download` · `GET /resumes/documents/{doc_id}/preview/{page_number}` — Download original resume files or view rendered PNG previews.
- `GET /certifications` · `POST /certifications` · `GET /certifications/{id}` · `PATCH /certifications/{id}` · `DELETE /certifications/{id}` — Credential tracker with free/paid classification & explicit verification gating.
- `POST /certifications/{id}/document` · `GET /certifications/{id}/document` · `POST /certifications/{id}/skills` · `DELETE /certifications/{id}/skills/{skill_id}` — Safe proof archival and `skill_evidence` linking.

### GitHub Portfolio Intelligence, Static Analysis & Job Ranking (Phase 5 — `P5.02`–`P5.04`)
- `GET /github/account` · `POST /github/account/discover` — Read-only REST discovery (`vansh-kumar-007` default) with `Link` pagination and `X-RateLimit-*` tracking.
- `GET /github/repositories` · `PATCH /github/repositories/{id}` · `POST /github/repositories/bulk-select` · `POST /github/repositories/{id}/refresh-meta` — Repository inventory management, manual category overrides, and per-repo metadata enrichment.
- `POST /github/repositories/{id}/clone` · `POST /github/clones/sync-selected` · `DELETE /github/repositories/{id}/clone` · `GET /github/runs` — Hooks/LFS-safe `--depth 1` shallow clones in `Career_Vault/GitHub_Projects/`, dirty-tree protection, and run history.
- `POST /github/repositories/{id}/analyze` · `GET /github/repositories/{id}/analysis` · `POST /github/repositories/{id}/skills/{link_id}/confirm` · `PUT /github/repositories/{id}/contribution` — Pure static non-executing code/dependency/test/diff analyzer, README claim verification, user-confirmed `skill_evidence` linking, and manual ownership attribution (`P5.03`).
- `POST /jobs/{job_id}/projects/rank` · `GET /jobs/{job_id}/projects/ranking` — Deterministic `proj_rank_v1.0` project-to-job scoring, 6-factor breakdown, verified talking points, skill gaps, and Phase 7 tailoring brief (`P5.04`).

### Resume Intelligence (Phase 7)
- `GET /resumes/compiler/status` · `POST /resumes/compiler/smoke-test` · `POST /resumes/compiler/baseline-original` · `GET /resumes/compiler/runs` — Portable E:-drive Tectonic/MiKTeX diagnostics, security-scanned isolated `.tex` compilation, and baseline template check (`P7.01`).
- `GET /jobs/{job_id}/resume-intelligence` · `POST /jobs/{job_id}/resume-intelligence/analyze` · `PATCH /jobs/{job_id}/resume-intelligence/mappings/{mapping_id}` · `POST /jobs/{job_id}/resume-intelligence/mappings` — Sanitized JD extraction, candidate evidence mapping (`direct_evidence` / `partial_evidence` / `transferable_evidence` / `needs_review` / `unsupported`), explicit non-ATS coverage formula, and human review persistence (`P7.02`).
- `GET /jobs/{job_id}/resume-tailoring` · `POST /jobs/{job_id}/resume-tailoring/draft` · `POST /jobs/{job_id}/resume-tailoring/runs/{run_id}/changes/{change_id}/review` · `POST /jobs/{job_id}/resume-tailoring/runs/{run_id}/compile` · `GET /jobs/resume-tailoring/versions/{version_id}/files/{kind}` — Format-preserving LaTeX Change Plan drafts, preamble SHA-256 lock, per-change Approve/Edit/Reject review, immutable `Companies/<Slug>/02_Resume/v<N>_job_<id>/` compilation & side-by-side PDF/diff preview serving (`P7.03`).
- `POST /resumes/qa/run` · `GET /resumes/qa/history` · `GET /resumes/qa/runs/{qa_run_id}/report/{json,markdown}` · `GET/POST/DELETE /resumes/qa/dictionary` — Offline PDF integrity, hyperlink validation, configurable page limit, offline spelling + custom dictionary, hash invalidation, and non-ATS JD keyword coverage (`P7.04`).
- `GET /jobs/{job_id}/resume-tailoring/versions/{version_id}` · `GET /jobs/{job_id}/resume-tailoring/versions/{version_id}/events` · `POST /jobs/{job_id}/resume-tailoring/versions/{version_id}/diff-summary` · `POST /jobs/{job_id}/resume-tailoring/versions/{version_id}/transition` · `GET /jobs/{job_id}/resume-tailoring/compare` · `GET /jobs/resume-tailoring/versions/{version_id}/files/summary` — Version lineage, readable diff summary, PDF hash + QA release gates, append-only approval ledger, and 2-version comparison (`P7.05A`).
- `GET /jobs/{job_id}/cover-letters` · `POST /jobs/{job_id}/cover-letters/generate` · `PATCH /jobs/{job_id}/cover-letters/{cover_letter_id}` · `POST /jobs/{job_id}/cover-letters/{cover_letter_id}/approve` · `GET /jobs/cover-letters/{cover_letter_id}/files/{fmt}` — Evidence-backed job-specific cover letters preserving original drafts, Verified/Likely/Unverified claim attribution, ungrounded-claim warnings & `.md`/`.txt`/manifest downloads (`P7.05B`).

### Learning, Interviews, Automation & Analytics (Phase 8–12)
- `POST /skills/gaps/aggregate` · `GET /skills/gaps/latest` · `GET /skills/gaps/{gap_item_id}` · `GET /skills/gaps/aliases` · `POST /skills/gaps/aliases/review` — Cross-job recurring skill gap aggregator, priority factor breakdown, ambiguous alias resolution & live snapshot staleness check (`P8.01`).
- `POST /learning/tracks/starter` · `GET /learning/tracks` · `GET/PATCH /learning/tracks/{track_id}` · `POST/PATCH /learning/tracks/{track_id}/modules*` · `POST /learning/tracks/{track_id}/modules/reorder` · `POST/DELETE /learning/tracks/{track_id}/jobs*` · `POST /learning/tracks/{track_id}/resources` — Deduplicated shared skill learning tracks across jobs, cycle-guarded prerequisite modules, strictly `₹0` verified free resource attachment & append-only track audit logs (`P8.02`).
- `POST /learning/assessments*` · `POST /learning/assessments/{id}/attempts*` · `POST /learning/assessments/attempts/{attempt_id}/confirm-proficiency` · `GET/PUT /learning/planner/preferences` · `POST /learning/planner/{generate,replan}` · `GET/PATCH /learning/planner/sessions*` · `GET /learning/progress` — Offline deterministic skill quizzes, optional zero-PII Ollama draft questions, explicit proficiency confirmation, timezone-aware budgeted study scheduling, preview-before-apply adaptive replanning & honest multi-signal progress summary (`P8.03`).
- `GET /interviews/projects` · `POST /interviews/deep-dives` · `POST /interviews/deep-dives/preview-regenerate` · `GET /interviews/deep-dives` · `GET /interviews/deep-dives/{id}` · `PATCH /interviews/deep-dives/{id}/{sections,claims/*,questions/*}` · `POST /interviews/deep-dives/{id}/approve` · `GET /interviews/deep-dives/{id}/export/{md,txt}` — Evidence-backed project deep-dive builder (`P9.01`), 30s/2m spoken pitches, verified Mermaid architecture, trade-offs, claim confirmation, staleness detection, and regeneration previews.
- `GET/POST /interviews/questions` · `PATCH /interviews/questions/{id}` · `GET /interviews/sessions` · `POST /interviews/sessions/start` · `GET /interviews/sessions/{id}` · `POST /interviews/sessions/{id}/{answer,next,skip,pause,resume,complete,abandon}` · `POST /interviews/sessions/{id}/questions/{sq_id}/revise` — Strict 1-question-at-a-time mock interviewer (`P9.02`) across Technical, DSA, Python, SQL, ML, HR, Mixed Technical & P9.01 Project Deep-Dive modes with frozen snapshots, anti-leak serialization, and trigger-immutable original submissions.
- `POST /interviews/sessions/{id}/questions/{sq_id}/{evaluate,evaluate/approve/{run_id},self-review,ideal-answer}` · `PATCH .../ideal-answer/feedback` · `GET /interviews/weak-topics` · `PATCH /interviews/weak-topics/{topic_key}/status` · `POST /interviews/weak-topics/{topic_key}/add-to-learning-track` — Category rubric scoring (`P9.03`, deterministic/local Ollama/consented Gemini/self-review), strict post-submit ideal answer reveal & usefulness rating, multi-sample weak-topic analytics, and deduplicated Phase 8 Shared Learning Track sync.
- `GET/POST /contacts` · `GET/PATCH /contacts/{id}` · `PATCH /contacts/{id}/status` · `POST/DELETE /contacts/{id}/opportunities*` · `POST /contacts/{id}/interactions` · `PATCH /contacts/{id}/interactions/{iid}/notes` · `POST /contacts/{id}/follow-ups` · `GET /contacts/{id}/duplicates` · `POST /contacts/{id}/{merge,duplicates/dismiss}` — Contact manager, multi-job linking, deduplication review, audit-logged interaction timeline & P2.09 follow-up integration (`P10.01`).
- `GET /outreach/recommendations/{contact_id}` · `GET/POST /outreach/drafts` · `POST /outreach/drafts/approve-cloud/{run_id}` · `GET/PATCH /outreach/drafts/{id}` · `GET /outreach/drafts/{id}/export/{md,txt}` · `POST /outreach/drafts/{id}/confirm-sent` — Truthful grounded personalized outreach & follow-up drafter (`P10.02`, offline default + optional P6.01 Privacy-Gated AI, original vs edited versions, copy/export & explicit manual send confirmation only).
- `GET /automation/form-analyzer/{browser-status,preview-target,workspace}` · `POST /automation/form-analyzer/analyze` · `GET /automation/form-analyzer/snapshots/{id}` · `PATCH /automation/form-analyzer/snapshots/{id}/fields/{fid}/mapping` · `POST /automation/form-analyzer/snapshots/{id}/review` — Strictly read-only Playwright ATS form schema & Career Vault mapping analyzer (`P11.01`, zero fills/uploads/submissions).
- `GET /automation/autofill/workspace` · `POST /automation/autofill/sessions/prepare` · `GET /automation/autofill/sessions/{id}` · `PATCH /automation/autofill/sessions/{id}/{fields,documents}` · `POST /automation/autofill/sessions/{id}/{approve,execute,pause,resume,cancel}` — Approval-gated Playwright autofill runner (`P11.02`, single-use hash-bound token, P7.04/P7.05 verified uploads, mandatory human intervention pauses, stops cleanly before Submit).
- `GET /automation/submissions/workspace` · `POST /automation/submissions/{pre-submit-review,handoff}` · `POST /automation/submissions/{id}/{verify-browser,manual-outcome}` · `PATCH /automation/submissions/{id}/confirmation-id` · `GET/POST /automation/submissions/proofs/{pid}/image|approve` · `POST /automation/submissions/{id}/proofs/manual-upload` — Human-controlled submission handoff, confirmation ID extraction (`detected`/`not_detected`/`user_entered`), anti-false-positive verification states & targeted screenshot proof preview/archival (`P11.03`).
- `GET /jobs/browse` · `GET /companies/browse` · `GET /applications/browse` · `GET /follow-ups/browse` — Paginated (`limit`/`offset`), multi-filtered, and allowlist-sorted domain listings (`P3.03`).
- `GET /search?q=...&types=...&limit_per_group=6` — Cross-entity Global Search across SQLite FTS5 (`jobs_fts`) and indexed tables (`companies`, `applications`, `skills`, `follow_ups`, `contacts`) (`P3.03`, extended in `P10.01`).
- `GET /analytics/overview` · `GET /analytics/kpis` · `GET /analytics/funnel` · `GET /analytics/activity` · `GET /analytics/eligible-queue` · `GET /analytics/follow-ups` · `GET /analytics/recent-activity` · `GET /analytics/onboarding` — Real SQL-backed KPIs, historical `application_events` funnel, timezone-bucketed weekly trends, recent transitions, prioritized eligible job queue, and data-driven onboarding checklist (`P3.01`–`P3.02` + post-release onboarding).
- `GET /insights/market` — Read-only Market Insights across tracked jobs with extracted JDs: canonical skill frequency (no per-job double counting, mandatory vs preferred separation), role demand keeping `Unclassified` distinct, Career Vault gaps + learning track links, and structured requirement patterns.
- `GET /analytics/conversion` · `GET /analytics/readiness` *(Legacy placeholder alias; see concrete routes below)*
- `GET /analytics/career/{dashboard,conversion-funnel,role-categories,sources,resume-versions,response-times}` · `PUT /analytics/career/role-categories/{job_id}` — Explainable conversion funnel rates, distinct started/submitted/confirmed/uncertain tracking, role classification & manual override without changing titles, feed source vs ATS platform attribution, P7.05 resume-version associations, recorded response-time distributions & data coverage warnings (`P12.01`).
- `GET /readiness/overview` · `POST /readiness/snapshots/capture` · `GET/PATCH /readiness/pipeline-config` · `PATCH /readiness/recommendations/{recommendation_key}` — Three separate transparent Readiness, Role Competitiveness & Pipeline Health indicators (`readiness_v1.0`, `competitiveness_v1.0`, `pipeline_health_v1.0`) with formula/denominator audit, configurable idle/pause rules, and persistent recommendation actions (`P12.02`).
- `GET /agents/providers` · `GET /agents/providers/status` · `POST /agents/providers/{provider}/test` · `GET/PATCH /agents/providers/preferences` — Live Deterministic / Local Ollama / Gemini Free provider health, license metadata & validated non-secret preferences (`P6.01`).
- `GET /agents/benchmarks/hardware` · `POST /agents/benchmarks/run` · `GET /agents/benchmarks/runs` · `GET /agents/benchmarks/runs/{run_id}` · `POST /agents/benchmarks/runs/{run_id}/cancel` · `GET /agents/benchmarks/recommendations` — Live RTX 3050 6 GB / RAM / disk / Ollama probe, synthetic orchestrator-tracked benchmark runs, historical medians & measured task recommendations (`P6.02`).
- `GET /research/companies` · `GET /companies/{id}/research` · `POST /companies/{id}/research/run` · `POST /companies/{id}/research/refresh` · `POST /companies/{id}/research/sources` · `PATCH /companies/{id}/research/claims/{claim_id}` · `GET /companies/{id}/research/search` — Quarantined public company intelligence, injection warnings, cited claims (`Verified`/`Likely`/`Unverified`), FTS5 search & workspace briefs (`P6.03`).
- `GET/POST /resources` · `POST /resources/upload` · `PATCH/DELETE /resources/{id}` · `POST /resources/{id}/link` · `POST/GET /companies/{id}/resources/*suggest*` · `POST /resources/suggestions/{id}/review` · `POST /companies/{id}/workspace-sync` · `POST /companies/{id}/workspace-sync/import-file` · `POST /companies/sync-all` — Global deduplicated resources (`free`/`freemium`/`paid`), safe vault uploads, and SHA-256 conflict-guarded `06_Resources/` workspace sync (`P6.04`).
- `GET /agents/tasks` · `POST /agents/runs` · `GET /agents/runs` · `GET /agents/runs/{run_id}` · `GET /agents/runs/{run_id}/events` · `POST /agents/runs/{run_id}/cancel` — Central task registry, controlled sync/async execution & immutable `agent_run_events` inspection (`P6.01`).
- `POST /agents/privacy/preview` · `GET /agents/privacy/policies` · `POST /agents/runs/{run_id}/approve` · `POST /agents/runs/{run_id}/reject` — 4-tier PII classification (`PUBLIC`/`PERSONAL`/`CONFIDENTIAL`/`SECRET`), honest redaction preview, Google Free Tier consent gate, and one-time payload-hash-bound approval tokens (`P6.01`).
- `GET /system/workspace` · `PATCH /system/backups/policy` · `POST /system/backups/run` · `POST /system/backups/restore` · `POST /system/exports/run` · `GET /system/exports/{export_id}/download` · `POST /system/security-audit/run` · `POST /system/release-verification/run` — WAL-safe hot SQLite + Career Vault backups, isolated/guarded restore drills, formula-safe PII-gated CSV/JSON exports, deterministic local security audit, and release readiness checks (`P12.03`).
