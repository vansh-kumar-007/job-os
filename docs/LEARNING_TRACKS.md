# JOB OS — Shared Learning Tracks Engine (`P8.02`)

> **Module Status:** Verified (`0032_shared_learning_tracks.sql`)  
> **Service:** `backend/app/services/learning_tracks_service.py` · **Router:** `/api/v1/learning/tracks*` · **Orchestrator Tasks:** `learning_tracks.generate_starter_track`, `learning_plan.generate_shared_track`

---

## 1. Core Design: One Canonical Skill -> One Track -> Many Jobs

JOB OS strictly separates **cross-job skill deduplication** from per-job wishlists:

1. **Canonical Deduplication:** Every canonical skill (`canonical_key`, resolved via `skill_gap_service._CANONICAL_TECH_RULES` and confirmed overrides in `skill_normalization_aliases`) maps to **at most one non-archived shared track** (`UNIQUE(canonical_key, track_scope)` in `learning_tracks`).
2. **Idempotent Reuse Across Jobs:** Calling `POST /api/v1/learning/tracks/starter` with `"Postgres"`, `"PostgreSQL"`, `"psql"`, or a `gap_item_id` for PostgreSQL returns the existing active/paused/completed track (`reused_existing_track: true`) and attaches newly matching jobs via `learning_track_job_links` (`UNIQUE(track_id, job_id)`), without duplicating modules, notes, or resources.
3. **Unlinking Without Data Loss:** Removing a job via `DELETE /api/v1/learning/tracks/{track_id}/jobs/{job_id}` removes only that `learning_track_job_links` row and writes `job_unlinked_progress_preserved` to `learning_track_audit_logs`. All module completions, personal notes, and attached free resources remain intact.
4. **Archived History Preservation:** Transitioning a track to `archived` freezes that track in history (`archived_at` populated). Starting a fresh track for the same `canonical_key` creates a scoped successor (`core_v2`, etc.) without overwriting the archived record.

---

## 2. Module Ordering & Cycle Prevention

- Every track starts with **4 authored starter modules** (`is_starter_authored = 1`) chained sequentially via `prerequisite_module_id`:
  1. Core Mental Models & Syntax
  2. Guided Hands-On Exercises
  3. Mini Project / Portfolio Proof
  4. Assessment Readiness & Review
- Custom modules (`POST /api/v1/learning/tracks/{track_id}/modules`) and prerequisite edits (`PATCH .../modules/{module_id}`) run graph cycle detection (`_check_circular_prereq`) that rejects self-loops, cross-track references, and multi-hop circular prerequisite cycles (`HTTP 400`).
- Marking a module `completed` requires its `prerequisite_module_id` to be `completed` or `skipped` unless the user explicitly sends `bypass_prerequisite: true`.
- `POST /api/v1/learning/tracks/{track_id}/modules/reorder` validates the complete permutation of module IDs and persists updated `module_order`.

---

## 3. Strict ₹0 Free-Only Resource Policy

- All learning track materials remain strictly **₹0**:
  - `learning_track_resources` enforces `CHECK(access_verified_free = 1)`.
  - `attach_free_resource_to_track` accepts **only** `cost_classification IN ('free', 'free_course_paid_certificate')` (`paid`, `freemium`, and `unknown` are rejected with `HTTP 400`).
  - Newly added URLs flow through `resources_service.create_resource`, enforcing SSRF blocking (rejecting loopback/private IPs and unsafe schemes) and unified deduplication inside `resources`.
- **No Fabricated Course Links:** Starter track generation attaches only already-stored verified free resources from the local `resources` table and never fabricates third-party URLs or claims. Authored syllabus guidance is explicitly labeled `Authored Guidance` (`is_starter_authored = true`).

---

## 4. Truthful Readiness Guard (No Auto-Promotion)

- Completing individual modules or transitioning a track to `completed` updates `progress_pct` and `completed_modules_count / total_modules_count` from live SQL counts.
- **Official Skills Matrix levels (`skills.proficiency_level`, `L0`–`L5`) are NEVER silently auto-promoted.** Every track response explicitly sets `skill_level_auto_promoted: false` and leaves `candidate_proficiency` anchored to verified `skills` + `skill_evidence` records until explicit assessment (`P8.03`) or user confirmation.

---

## 5. Append-Only Audit Trail

- All track lifecycle and edit actions (`starter_track_created`, `reused_and_linked_jobs`, `status_*`, `module_added`, `module_updated`, `modules_reordered`, `job_linked`, `job_unlinked_progress_preserved`, `free_resource_attached`) append to `learning_track_audit_logs`.
- Database triggers (`trg_learning_track_audit_logs_immutable_update`, `trg_learning_track_audit_logs_immutable_delete`) abort any SQL `UPDATE` or `DELETE` attempt on audit rows.
