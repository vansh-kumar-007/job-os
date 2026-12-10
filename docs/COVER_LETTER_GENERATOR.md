# JOB OS — Evidence-Backed Job-Specific Cover Letter Generator (`P7.05B`)

## Overview

Phase 7.05B generates traceable, honest, job-specific cover letters saved inside `D:\JobOS_Data\Companies\<Company_Slug>\03_Cover_Letter\v<N>_job_<job_id>\` without inventing metrics, elevating `Unverified` claims, or sending applications automatically.

## Grounding & Truthfulness Architecture

1. **Candidate Evidence Sources Only:** Pulls solely from verified local records:
   - `resume_tailored_versions` (preferring formally `approved` / `released` versions for `job_id`),
   - P7.02 `jd_requirement_evidence_maps` (`direct_evidence` / `confirmed` / `edited` mappings, excluding `rejected` & `unsupported`),
   - Verified `skills` (`L2`–`L5`, strictly excluding `L0`), analyzed `project_analysis_snapshots`, verified `certifications`, and `candidate_profile`/`education_records`,
   - Optional explicit `user_motivation` text supplied by the candidate (prompt-injection scanned; omitted if blank).
2. **Company Research Attribution (`P6.03`):**
   - `Verified` claims: included cleanly with public `source_url` citation.
   - `Likely` claims: included only when opted in and explicitly hedged (`"Based on available public information (marked Likely, <url>)..."`).
   - `Unverified` claims: **excluded automatically** from generated prose (`included_in_draft = false`, exclusion reason recorded).
3. **Offline-First & Privacy-Gated AI Option:**
   - Default mode is pure `deterministic` offline generation (`₹0`, zero network calls).
   - Optional Local `Ollama` mode wraps grounded facts inside `<untrusted_data>` tags via `AgentOrchestrator` (`cover_letters.generate_draft`) and falls back gracefully if local Ollama is offline. Never sends candidate data to Gemini or paid APIs silently.
4. **Ungrounded Sentence Guard & Immutable History:**
   - Every generated or edited draft runs `detect_ungrounded_sentences` to flag introduced numeric metrics/percentages, echoed unverified company claims, or `L0`/rejected skills. Approval is blocked (`400`) unless the flagged text is edited or explicitly acknowledged (`allow_ungrounded_ack = true`).
   - Manual edits save to `user_edited_content_md` and update `cover_letter.md`/`cover_letter.txt` while preserving `generated_content_md` and `generated_original.md` byte-for-byte.
   - All approval/edit/generation actions append to trigger-protected `cover_letter_audit_logs` (`BEFORE UPDATE`/`DELETE` `ABORT`).

## Endpoints

- `GET /api/v1/jobs/{job_id}/cover-letters` — Cover letter versions, company claim counts, & audit logs.
- `POST /api/v1/jobs/{job_id}/cover-letters/generate` — Generate versioned draft via `AgentOrchestrator` (`cover_letters.generate_draft`).
- `PATCH /api/v1/jobs/{job_id}/cover-letters/{cover_letter_id}` — Save manual edit separately & re-run grounding check.
- `POST /api/v1/jobs/{job_id}/cover-letters/{cover_letter_id}/approve` — Approve or reject cleanly (never auto-sends; optionally sets `applications.cover_letter_ref`).
- `GET /api/v1/jobs/cover-letters/{cover_letter_id}/files/{fmt}` — Download `.md`, `.txt`, or `evidence_manifest.json`.
