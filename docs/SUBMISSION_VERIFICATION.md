# P11.03 — Submission Verification, Confirmation ID Capture & Screenshot Proof

> **Status:** Complete & Verified · **Scope:** Human-Submitted Verification Only (`P11.03`) · **Migration:** [`0041_submission_verification.sql`](../backend/app/db/migrations/0041_submission_verification.sql)

## Strict Human Submission Guarantee

JOB OS never clicks **Submit**, calls employer submission APIs directly, replays failed requests, or submits a duplicate attempt:

1. **Pre-Submission Checklist & Duplicate Guard (`POST /pre-submit-review` & `/handoff`):** Displays job, company, ATS platform, redacted URL, approved resume/document hashes, populated fields, manual fields, and legal/sensitive items requiring human completion. Blocks duplicate attempts when a job/application already has `verified_submitted`, `likely_submitted`, or post-`'applied'` state (`409 Conflict` unless explicitly overridden with a reason).
2. **Authorized Single-POST Status Observation (No Body Capture):** Only if explicitly checked by the candidate during handoff does `AutofillBrowserRegistry` allow ONE same-origin `POST` strictly matching the ATS form origin/action path, logging the HTTP status code only—never capturing or storing POST bodies, headers, cookies, or personal values.

## Verification States & Anti-False-Positive Classification

Five mutually exclusive outcomes track reality cleanly in `submission_verifications`:

- `verified_submitted` — Explicit employer confirmation copy on non-active form plus extracted confirmation ID, ATS confirmation container DOM, or same-origin `2xx`/`3xx` POST signal.
- `likely_submitted` — Clear confirmation text on closed form without a detected reference ID or ATS container selector.
- `submission_status_unknown` — URL changed or HTTP response occurred WITHOUT explicit employer confirmation copy, or browser crashed/disconnected; emits an explicit warning **not to resubmit** until portal/email confirmation is verified manually.
- `submission_failed` — Error alert/banner or `4xx`/`5xx` POST failure detected.
- `not_submitted` — Application form remains active/visible with zero confirmation signals.

Provenance flags (`user_confirmed_submitted`, `submission_observed_flag`, `employer_confirmation_detected`, `user_manually_verified`) are kept strictly separate, and `applications.current_status` transitions cleanly at most to `'applied'` (never to interviewing stages).

## Confirmation ID Provenance & Targeted Screenshot Proof

- **No Fabricated IDs:** `extract_confirmation_id` extracts labeled `Confirmation` / `Reference` / `Application` IDs solely from visible confirmation-page copy (or records `not_detected` cleanly without inventing IDs from URLs or timestamps). Manual portal/email IDs are labeled `user_entered`.
- **Approval-Gated Vault Archival:** Post-submit verification captures a **targeted, PII-minimized confirmation screenshot preview** (hiding `<input>`/`<textarea>`/`[data-pii]` elements temporarily and cropping to `#application_confirmation` / `[data-qa="confirmation"]` / receipt region). The image stays in temporary staging (`user_approved = 0`) until the user inspects the preview (`GET /proofs/{id}/image`) and explicitly chooses **Approve & Save** (archiving with verified SHA-256 inside `Companies/<Slug>/07_Application/` or `Applications/Application_History/`) or **Reject** (deleting the staging file cleanly). Manual image/PDF upload fallback (`POST /{id}/proofs/manual-upload`) handles non-capturable portals.

## Endpoints (`/api/v1/automation/submissions`)

- `GET /workspace?application_id=...`
- `POST /pre-submit-review`
- `POST /handoff`
- `POST /{verification_id}/verify-browser`
- `POST /{verification_id}/manual-outcome`
- `PATCH /{verification_id}/confirmation-id`
- `POST /proofs/{proof_id}/approve`
- `POST /{verification_id}/proofs/manual-upload`
- `GET /proofs/{proof_id}/image`
