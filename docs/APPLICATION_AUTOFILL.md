# P11.02 — Approval-Gated Playwright Autofill Runner

> **Status:** Complete & Verified · **Scope:** Approval-Gated Pre-Submission Fill Only (`P11.02`) · **Migration:** [`0040_autofill_runner.sql`](../backend/app/db/migrations/0040_autofill_runner.sql)

## Core Approval & Non-Submission Architecture

P11.02 executes strictly on top of P11.01 snapshots while adding a hard, server-enforced human approval wall:

1. **Snapshot Currency & No Carryover Permissions:** Confirming a Career Vault mapping during `P11.01` never authorizes filling an employer form. Each application creates its own `autofill_sessions` checklist where standard fields start `pending` and sensitive/legal/upload/subjective fields start `manual_required`.
2. **Stale & Candidate Drift Invalidation:** Preparing or approving a session verifies the P11.01 snapshot is non-stale (`is_stale = 0`) and binds `candidate_data_fingerprint` across Career Vault records. Any edit to field decisions, candidate data, document hashes, or form schema automatically invalidates prior approval tokens.
3. **Single-Use Application-Bound Token:** `POST /sessions/{id}/approve` generates a 15-minute (configurable `1`–`60`m) single-use token hashed (`SHA-256`) and bound to exact `application_id`, `job_id`, `snapshot_id`, `target_origin`, `schema_sha256`, `candidate_data_fingerprint`, approved values, and approved file hashes. Tokens are consumed atomically BEFORE launching Playwright and cannot be replayed or cross-applied.
4. **Never Auto-Submit:** P11.02 never clicks **Submit**, **Apply**, **Next**, or **Continue**. Every completed fill pauses at `filled_pending_review` while keeping `applications.current_status` cleanly in its pre-submission state until `P11.03` human submission.

## Strict Field & Legal Safety Locks

- **Strictly `manual_required` (Blocked from Auto-Fill Approval):** Work authorization, sponsorship, legal declarations, accuracy attestations, privacy/terms consent checkboxes, electronic signatures, EEOC/demographic prompts, OTP/verification code fields, checkboxes (`checkbox`), and unsupported/custom widgets (`unsupported`, `custom_accessible`).
- **Subjective / Employer Prompts:** Salary expectations, relocation, availability, and open-ended prompts never receive inferred values (`proposed_value = null`); they require explicit user-typed input before approval.
- **Deterministic Locators Only:** Elements are targeted strictly by escaped DOM `id`, `name`, `data-qa`, or exact accessible `<label>` inside inspected frames—never by DOM position or visual similarity—and `<button>`/`[type=submit]`/`password`/`hidden` controls are unconditionally rejected.

## P7.04 PDF QA & P7.05 Document Upload Gates

- File upload fields require explicit per-document approval (`PATCH /sessions/{id}/documents`) choosing an exact Vault artifact:
  - Prefers `P7.05` `approved` or `released` `resume_tailored_versions` verified against exact disk `SHA-256` and exact-hash `P7.04` `pdf_qa_runs` (`passed` or `passed_with_warnings`).
  - Baseline Vault PDFs (`resume_documents`) likewise require matching checksum and exact-hash `P7.04` QA pass before eligibility.
  - Stale, unapproved, failed-QA, or modified-on-disk files are blocked before approval and re-checked again immediately prior to `set_input_files()`.

## Visible Browser & Mandatory Pause Conditions

- Runs inside an isolated incognito Playwright context managed per session on its own thread (`AutofillBrowserRegistry`), keeping Chrome/Edge visible (`visible_browser = true` in runtime, headless in `test` env) for direct manual intervention without touching the user's host profile or cookies.
- Automatically halts at `paused_for_human` on: `login_required`, `captcha_detected`, `otp_detected`, `schema_drift` (live DOM hash differs from snapshot), `network_write_blocked` (aborted unintended `POST`/`PUT`/`PATCH`/`DELETE`), `validation_error`, `multi_step_handoff` (Step 1 populated without clicking Next), `platform_rejected`, `unsafe_redirect`, or `browser_crashed` (also recovered cleanly on backend startup).
- `autofill_session_events` records transitions and metadata via trigger-protected append-only SQLite tables without ever persisting field values, passwords, OTPs, request bodies, or cookies.

## Endpoints (`/api/v1/automation/autofill`)

- `GET /workspace?application_id=...` — Load verified eligible documents, session history & browser availability.
- `POST /sessions/prepare` — Prepare per-application review checklist from current non-stale snapshot.
- `GET /sessions/{session_id}` — Fetch full session, field approvals, document hashes & immutable events.
- `PATCH /sessions/{session_id}/fields` — Save explicit field decisions (`approved`/`leave_blank`/`rejected`/`manual_required`) or edited values.
- `PATCH /sessions/{session_id}/documents` — Bind & verify exact Vault document upload for a file field.
- `POST /sessions/{session_id}/approve` — Issue one-time bound approval token (returned once only).
- `POST /sessions/{session_id}/execute` — Consume token, revalidate schema/hashes, run isolated autofill, stop at `filled_pending_review` or `paused_for_human`.
- `POST /sessions/{session_id}/{pause,resume,cancel}` — Human takeover controls and context cleanup.
