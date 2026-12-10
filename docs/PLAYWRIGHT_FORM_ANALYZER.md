# P11.01 — Strictly Read-Only Playwright ATS Form Analyzer

> **Status:** Complete & Verified · **Scope:** Read-Only Inspection Only (`P11.01`) · **Migration:** [`0039_form_analyzer.sql`](../backend/app/db/migrations/0039_form_analyzer.sql)

## Strictly Read-Only Guarantee

P11.01 inspects external ATS application forms to extract schema metadata and propose Career Vault mappings **without ever performing form actions**:
- **Never** types into inputs or textareas (`fill` / `type` never called).
- **Never** changes dropdowns, radios, or checkboxes.
- **Never** selects or uploads files.
- **Never** clicks **Next**, **Continue**, **Apply**, or **Submit**.
- **Never** bypasses login gates, MFA, or CAPTCHAs (`login_required` / `blocked_captcha` stop immediately).
- **Never** submits an application (`POST`/`PUT`/`PATCH`/`DELETE` blocked inside browser route interception).

## Supported Platforms & Honest Detection

- **Platforms:** Greenhouse, Lever, and Ashby (hosted forms, recognized custom domains, and inspectable embedded iframes).
- **Detection Rules:** Combines host/embed patterns (`boards.greenhouse.io`, `jobs.lever.co`, `jobs.ashbyhq.com`, `gh_jid=`) with concrete DOM structural selectors (`#application_form`, `job_application[...]`, `.application-form`, `[data-qa="application-form"]`, `#ashby-app`).
- **No False Confidence:** If a URL mentions an ATS domain without real DOM signatures or form controls, P11.01 classifies it honestly as `unsupported` / `requires_manual_inspection` rather than guessing.

## Field Extraction & Candidate-Data Mapping

- Extracts `label` (with provenance), `field_group` (11 canonical groups), `control_type` (`text`, `email`, `tel`, `url`, `number`, `date`, `textarea`, `select`, `multi_select`, `checkbox`, `radio_group`, `file`, `custom_accessible`, `unsupported`), `required_status` (`required` / `optional` / `uncertain`), constraints (`min_length`, `max_length`, numeric ranges, regex `pattern`), `accepted_file_types`, file size hints, option labels, conditional hints, and iframe markers.
- Maps strictly as non-authoritative suggestions against verified `candidate_profile`, `education_records`, evidenced `L1`–`L5` `skills` (excluding `L0`), `certifications`, approved `resume_tailored_versions`, `resume_documents`, approved `cover_letters`, and approved `project_deep_dives`.
- **Sensitive Guardrails:** Sponsorship, work authorization, EEOC/demographic, salary, relocation, and availability prompts always retain `requires_user_confirmation = true` (`sensitive_manual_only` unless explicitly verified in profile) and are never inferred.

## Browser & Security Prerequisites

- **Runtime:** Python `playwright` package (`1.65.3`) in `D:\JobOS\.venv` driving already-installed **Google Chrome** or **Microsoft Edge** (zero browser binaries downloaded unless user manually caches Chromium in `E:\JobOS_Cache\playwright`).
- **SSRF & Context Isolation:** Requires HTTPS, blocks loopback/private/link-local/metadata IPs & unsafe schemes (`file:`, `data:`, `javascript:`), validates redirects and child frames, redacts sensitive query tokens, disables downloads, uses isolated ephemeral contexts without cookies/profile reuse, and never persists raw HTML, `.value`, hidden CSRF tokens, or network dumps.
- **Snapshots & Change Detection:** Versioned snapshots preserve existing `reviewed` records intact, mark outdated schemas `is_stale = true` on change, compute added/removed/label/required/option/validation diffs, and enforce append-only `form_analysis_audit_logs` via SQLite triggers.

## Endpoints (`/api/v1/automation/form-analyzer`)

- `GET /browser-status` — Inspect local Playwright + Chrome/Edge/Chromium availability.
- `GET /preview-target` — List redacted job/application/ATS target URLs before navigation.
- `GET /workspace` — Fetch runs, snapshots, latest diff, and mapping source options.
- `POST /analyze` — Require explicit `confirm_target_navigation: true`, inspect page read-only, save snapshot + suggestions.
- `GET /snapshots/{snapshot_id}` — Retrieve full grouped schema, warnings, mappings, and diff.
- `PATCH /snapshots/{snapshot_id}/fields/{field_id}/mapping` — Confirm, correct, reject, or flag manual-only per field.
- `POST /snapshots/{snapshot_id}/review` — Record explicit candidate review status.
