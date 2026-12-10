# JOB OS — Resume Version Traceability, Diff Summary & Approval Workflow (`P7.05A`)

## Overview

Phase 7.05A turns tailored resume compilation (`P7.03`) and offline PDF quality assurance (`P7.04`) into an auditable version-control and formal release-gate pipeline without ever mutating the original Master Resume (`.pdf` or `.tex`) or overwriting prior versions.

## Key Guarantees

1. **Original Document Immutability:** Every version records `baseline_tex_sha256` and never modifies files inside `D:\JobOS_Data\Career_Vault\Master_Resume\`.
2. **Lineage & Job Traceability:** Each row in `resume_tailored_versions` tracks `job_id`, `tailor_run_id`, `jd_extraction_run_id`, `parent_version_id`, and `superseded_by_version_id`.
3. **Human-Readable Diff Summary:** Deterministically computes `sections_modified`, `bullets_changed` (Before vs Applied + evidence provenance), `skills_added`, `skills_removed`, `proposed_vs_rejected`, `page_count_delta`, and `qa_status`. Persisted as `diff_summary.json` and `diff_summary.md` inside `D:\JobOS_Data\Companies\<Slug>\02_Resume\v<N>_job_<job_id>\`.
4. **Release Gates Before Approval / Release:**
   - Zero unresolved (`pending` / `manual_review_required`) changes remain in `tailor_run_id`.
   - Compiled PDF exists (`compile_status = 'succeeded'`) and `tailored_resume.tex` SHA-256 matches on disk.
   - Latest `pdf_qa_runs` record matches the exact live compiled PDF SHA-256 and finished with `passed` or `passed_with_warnings` (never `failed`, `blocked`, or stale hash).
   - If QA / overflow warnings exist, explicit `acknowledge_warnings = true` confirmation is mandatory.
   - Releasing requires prior `'approved'` status, verifies live PDF hash integrity again, writes `release_manifest.json`, and optionally links `applications.resume_version_ref`.
5. **Hash Tamper Auto-Invalidation:** Whenever workspace/version detail/release endpoints inspect a previously `approved` or `released` version whose PDF or `.tex` SHA-256 changed on disk, JOB OS automatically downgrades `version_status` to `'needs_revision'`, clears `approved_by_user`, and appends an immutable `approval_invalidated_hash_mismatch` event.
6. **Append-Only Approval Audit Ledger:** `resume_version_approval_events` enforces SQLite `BEFORE UPDATE` and `BEFORE DELETE` `ABORT` triggers so approval transitions cannot be silently rewritten or deleted.

## State Machine (`version_status`)

- `draft` -> `changes_reviewed` -> `ready_for_qa` -> `qa_passed` / `qa_warning` -> `approved` -> `released`
- Deviation states: `needs_revision`, `rejected` (reason required), `superseded` (prior versions kept intact on disk when newer version supersedes).

## Endpoints

- `GET /api/v1/jobs/{job_id}/resume-tailoring/versions/{version_id}` — Enriched version status, live SHA-256 verification, readable diff summary & event history.
- `GET /api/v1/jobs/{job_id}/resume-tailoring/versions/{version_id}/events` — Append-only approval audit log.
- `POST /api/v1/jobs/{job_id}/resume-tailoring/versions/{version_id}/diff-summary` — Regenerate `diff_summary.json` & `diff_summary.md` via `AgentOrchestrator` (`resume_versions.generate_diff_summary`).
- `POST /api/v1/jobs/{job_id}/resume-tailoring/versions/{version_id}/transition` — Enforce release gates and record state transitions via `AgentOrchestrator` (`resume_versions.approve_version`).
- `GET /api/v1/jobs/{job_id}/resume-tailoring/compare?version_a_id=...&version_b_id=...` — Side-by-side diff between any two versions for a job.
- `GET /api/v1/jobs/resume-tailoring/versions/{version_id}/files/summary` — Download `diff_summary.md`.
