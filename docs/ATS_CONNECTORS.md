# Official/Public ATS Connectors — JOB OS (`P4.01`)

> **Scope (`P4.01`):** Keyless, read-only official public job board connectors for **Greenhouse**, **Lever (Global & EU)**, and **Ashby** (`isListed = true`).  
> **Cost:** ₹0 forever. Zero paid APIs, zero API keys required, zero authentication bypass, and zero HTML scraping.

---

## 1. Supported Providers & Verified Public Endpoints

| Provider | Accepted Board URLs | Verified Public Read-Only Endpoint | Key Compliance Rules |
| :--- | :--- | :--- | :--- |
| **Greenhouse** | `boards.greenhouse.io/{token}`<br>`job-boards.greenhouse.io/{token}`<br>`job-boards.eu.greenhouse.io/{token}`<br>`boards-api.greenhouse.io/v1/boards/{token}` | `GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` | Decodes entity-escaped HTML cleanly via stdlib HTML parser (strips `<script>`/`<style>`), preserves departments, offices, `requisition_id`, `internal_job_id`, `first_published`, and `updated_at`. |
| **Lever (Global & EU)** | `jobs.lever.co/{site}`<br>`jobs.eu.lever.co/{site}`<br>`api.lever.co/v0/postings/{site}`<br>`api.eu.lever.co/v0/postings/{site}` | Global: `GET https://api.lever.co/v0/postings/{site}?mode=json&skip={skip}&limit=100`<br>EU: `GET https://api.eu.lever.co/v0/postings/{site}?mode=json&skip={skip}&limit=100` | Multi-page `skip`/`limit` pagination loop (bounded safety cap 20 pages / 2,000 items), renders `lists` bullet sections, preserves `hostedUrl`, `applyUrl`, `workplaceType`, `categories.commitment`, `createdAt`, and raw disclosed `salaryRange` without currency conversion. |
| **Ashby** | `jobs.ashbyhq.com/{board}`<br>`api.ashbyhq.com/posting-api/job-board/{board}` | `GET https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true` | Strictly uses the unauthenticated **Public Job Posting API** (never authenticated `jobPosting.list`) and **strictly filters to `isListed == true`** so unlisted postings are excluded and never persisted. Preserves `location`, `secondaryLocations`, `workplaceType`/`isRemote`, `employmentType`, `publishedAt`, and explicit `compensation` currency/interval without conversion or fabrication. |

---

## 2. Networking & Security Guardrails (`backend/app/services/ats/http_client.py`)

- **HTTPS Only:** Rejects `http://`, credentialed URLs (`user:pass@`), and path traversal tokens.
- **Strict Per-Provider Host Allowlist:**
  - `greenhouse` → `boards-api.greenhouse.io`
  - `lever` → `api.lever.co`, `api.eu.lever.co`
  - `ashby` → `api.ashbyhq.com`
- **Safe Redirect Validation:** Disables arbitrary automatic redirects (`follow_redirects=False`); allows at most `2` hops strictly within the same provider's HTTPS allowlist.
- **Token Sanitization:** Board identifiers must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` (disallows `/`, `\`, `?`, `#`, `..`) and are URL path-encoded (`urllib.parse.quote`).
- **Resource & Rate-Limit Bounds:** `15s` request timeout (`5s` connect), `10 MiB` maximum JSON response body, bounded exponential retries on HTTP `429` (`Retry-After` honored cleanly) and `502`/`503`/`504`, `trust_env=False` proxy isolation, and plain-text untrusted HTML sanitization.

---

## 3. Idempotent Sync, User-Edit Preservation & Lifecycle Rules

- **Database Schema (`0013_ats_connectors.sql`):**
  - `ats_board_sources` — Registered boards attached to `companies` (`Companies/<Slug>/`), tracking `validation_status`, `enabled`, `last_error`, timestamps, and last retrieved counts.
  - `ats_posting_links` — Unique mapping `(source_id, external_posting_id) -> job_id`, storing `content_checksum`, `user_edited_fields_json`, and `is_present_on_board`.
  - `ats_sync_runs` — Persistent audit history across `test`, `preview`, and `import` modes (`completed`, `partial_success`, `failed`).
- **Strict Preview-Before-Import Operator Flow:**
  - Registering a board does not auto-import postings.
  - Users validate connectivity (`Test Connection`), run `Preview Jobs` to inspect `New`, `Updated`, `Already imported`, and `Potential duplicate` statuses, select roles via checkboxes, and click `Import Selected` or `Import All`.
- **User Edit Protection:**
  - Any field edited via `PATCH /api/v1/jobs/{id}` is recorded in `ats_posting_links.user_edited_fields_json` and skipped during provider re-sync updates.
  - Structured requirements confirmed by the user (`user_confirmed = 1` in `job_requirements`) are preserved automatically when fresh requirements are extracted.
- **Removed Posting Handling:**
  - Postings that disappear from the live ATS feed are flagged `ats_posting_links.is_present_on_board = 0` and `jobs.is_active = 0` without deleting the `jobs` row, `applications`, `application_events`, or `Companies/<Slug>/` archival files.
