# Professional Contact Manager & Interaction History (`P10.01`)

> **Phase 10 Milestone `P10.01`:** Central contact directory for recruiters, hiring managers, alumni, employees, referral contacts, and mentors with multi-opportunity linking, careful duplicate review, immutable status history, audit-logged interaction timelines, and P2.09 follow-up synchronization.

---

## 1. Core Architecture & Data Integrity

1. **Multi-Opportunity Linking (`contact_opportunity_links`):**
   - A single contact record links cleanly across multiple `companies`, `jobs`, and `applications` without duplicating the person.
   - Removing an opportunity link sets `is_active = 0` without deleting any recorded `contact_interactions`.
2. **Conservative Relationship Lifecycle (`contact_status_history`):**
   - Supported statuses: `new`, `not_contacted`, `contacted`, `connected`, `responded`, `in_conversation`, `referral_discussed`, `not_interested`, `do_not_contact`, `archived`.
   - Status changes write immutable entries into trigger-protected `contact_status_history` (`BEFORE UPDATE` & `BEFORE DELETE` abort).
   - Incoming replies transition `new`/`not_contacted`/`contacted` to `responded` only — **never** automatically inferring `referral_discussed`.
   - Marking `do_not_contact` blocks logging new outgoing interactions (`409 Conflict`) and scheduling follow-ups (`409 Conflict`).
3. **Careful Duplicate Detection & Manual Resolution (`contact_dedup_decisions`):**
   - Matches normalized email (`lowercase/trimmed`), normalized LinkedIn URL slugs (`/in/<slug>`), and normalized name + company overlap.
   - Flags duplicates openly on `ContactDetailResponse` (`never` merges silently).
   - Confirmed merges (`POST /api/v1/contacts/{id}/merge`) transfer ALL `contact_interactions`, active `contact_opportunity_links`, `follow_ups`, and merge non-empty `private_notes` cleanly before archiving the merged duplicate (`merged_into_contact_id`).
4. **Confirmed Interaction Log & Shared Follow-Up Queue (`contact_interactions`, `follow_ups`):**
   - Drafts (`P10.02`) never create outgoing interactions automatically; every entry requires explicit confirmation.
   - Note edits record before/after JSON snapshots in trigger-protected `contact_interaction_audit_logs`.
   - Follow-ups reuse existing `follow_ups` (`contact_id` FK added via `0037`) so `/follow-ups`, `/networking`, Overview action queues, and `Asia/Kolkata` buckets share one source of truth.
