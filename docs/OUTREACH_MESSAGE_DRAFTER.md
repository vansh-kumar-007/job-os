# P10.02 — Truthful Personalized Outreach & Follow-Up Message Drafter

> **Status:** Complete & Verified · **Budget:** Strictly `₹0` · **Migration:** [`0038_outreach_drafts.sql`](../backend/app/db/migrations/0038_outreach_drafts.sql)

## Core Guarantees

1. **Zero Auto-Sending:** JOB OS never sends emails, LinkedIn DMs, WhatsApp messages, or connection requests automatically. All output is strictly for **review, copy-to-clipboard, or `.txt`/`.md` download export** inside `/networking`.
2. **Draft != Sent Interaction:** Generating, saving, editing, or exporting an `outreach_drafts` record **never** inserts a `contact_interactions` row or advances `relationship_status`. An outgoing `contact_interactions` entry is created **only** after the user explicitly calls `POST /api/v1/outreach/drafts/{draft_id}/confirm-sent` (linking `contact_interactions.outreach_draft_id`).
3. **Strict Truthfulness & Non-Fabrication:**
   - **No Invented Relationships:** If a contact has `0` confirmed `contact_interactions`, follow-up/thank-you/reconnect purposes automatically block *"Following up on our conversation"*, *"Great speaking with you"*, and similar fabricated history phrases, switching to honest introductory text plus an explicit `missing_context_warnings` & `safety_notices` explanation.
   - **Evidence-Only Grounding:** Cites only verified `candidate_profile`, `education_records`, verified/evidenced `skills` (`L1`–`L5`), approved `resume_tailored_versions`, verified/user-confirmed `project_deep_dives` claims, and P6.03 `Verified`/`Likely` `company_research_claims`.
   - **Strict Exclusions Logged:** `L0` (*Not started*) skills, `'Unverified'` company research claims, `inferred_needs_confirmation` claims, and `injection_quarantined = 1` records are strictly excluded and recorded in `excluded_claims_json`.
   - **No Assumed Referrals:** Alumni and referral templates include explicit low-pressure opt-out phrasing and forbid *"thanks for agreeing to refer me"* unless backed by a confirmed referral discussion.
   - **Private Notes Isolation:** `contacts.private_notes` are scanned only for injection directives and are **never** injected into generated drafts or sent to any AI provider.
4. **Local-First & Privacy-Gated AI Routing (`P6.01`):**
   - `deterministic` mode runs 100% offline at `₹0` with all 12 message purposes, 4 channel formats (including `<= 300`-char `linkedin_connection` notes), 4 tones, and 3 length modes.
   - `ollama` routes via `outreach.draft_message` (`POLICY_LOCAL_FIRST`), validating outputs and safely falling back to a verified offline deterministic draft if Ollama is unavailable or produces unsupported metrics/relationship phrases.
   - `gemini_free` routes via `POLICY_CLOUD_WITH_EXPLICIT_APPROVAL` and **pauses at `awaiting_approval`**, redacting candidate/contact PII (`Candidate A`, `Recipient A`, `[REDACTED]`, `[GENERALIZED]`) before emitting a single-use SHA-256-bound approval token for explicit user confirmation.
5. **Immutable Original & Version History:** Manual edits (`PATCH /api/v1/outreach/drafts/{id}`) update `edited_subject`/`edited_body` while leaving `generated_subject`, `generated_body`, and `generated_sha256` completely immutable across snapshots in `outreach_draft_versions` and trigger-protected append-only `outreach_draft_audit_logs`.

## API Endpoints (`/api/v1/outreach`)

- `GET /recommendations/{contact_id}` — Suggests purpose/channel from contact category & confirmed timeline + cadence (`recent_contact_warning`) & follow-up warnings.
- `GET /drafts` — Filter/paginate drafts (`contact_id`, `company_id`, `job_id`, `status`, `q`).
- `POST /drafts` — Draft outreach/follow-up deterministically or submit P6.01 Privacy-Gated AI run (blocks `do_not_contact` with `409 Conflict`).
- `POST /drafts/approve-cloud/{run_id}` — Explicit consent confirmation / rejection to complete an `awaiting_approval` Gemini draft run cleanly.
- `GET /drafts/{draft_id}` — Full detail with original vs edited snapshots, evidence citations, warnings, excluded claims, versions & audit trail.
- `PATCH /drafts/{draft_id}` — Save manual edits & status (`draft`/`edited`/`ready_to_send`/`archived`) without creating interactions.
- `GET /drafts/{draft_id}/export/{md,txt}` — Downloadable `.txt` plain text or `.md` Markdown with evidence citations.
- `POST /drafts/{draft_id}/confirm-sent` — Explicit manual confirmation logging an outgoing `contact_interactions` record and optional follow-up reminder.
