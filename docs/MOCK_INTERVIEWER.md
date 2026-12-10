# Interactive Mock Interviewer (`P9.02`)

> **Phase 9 Milestone `P9.02`:** Strict 1-question-at-a-time text-based mock interview simulator across Technical Fundamentals, DSA, Python, SQL, Machine Learning, HR/Behavioral, Mixed Technical, and P9.01 Project Deep-Dive modes.

---

## 1. Interview Modes

| Mode Key | Focus | External Requirement |
| :--- | :--- | :--- |
| `technical_fundamentals` | OOP, DBMS, OS, Computer Networks, REST APIs, caching, debugging | Standalone offline |
| `dsa` | Arrays, hashing, stacks, sliding window, BFS/DFS, binary search, LRU, topo-sort | Standalone offline |
| `python` | Mutability, copy semantics, hashing, generators, decorators, context managers, GIL | Standalone offline |
| `sql` | Joins (`ON` vs `WHERE`), execution order, `NULL` 3-valued logic, windows, composite indexes, fan-out | Standalone offline |
| `ml` | Leakage, imbalanced metrics, L1/L2, bias-variance, feature engineering, RAG eval, drift | Standalone offline |
| `hr_behavioral` | Introduction, ownership/mistakes, conflict, ambiguity, rapid learning, strengths/weaknesses, role fit | Standalone offline |
| `mixed_technical` | Balanced round-robin distribution across selected technical domains (optional project defense) | Standalone offline |
| `project_deep_dive` | Reuses approved/reviewed P9.01 `project_deep_dives` & `project_deep_dive_questions` | Requires P9.01 project deep-dive |

---

## 2. Strict 1-Question-at-a-Time State Machine

The backend (`mock_interview_service.py`) enforces session progression strictly — **never merely hiding upcoming questions with CSS**:

1. **Session Start (`POST /api/v1/interviews/sessions/start`):**
   - Freezes selected question snapshots into `mock_interview_session_questions` so later bank updates never mutate historical interviews.
   - Question `#1` gets `state = 'active'` and `presented_at`; Questions `2..N` stay `state = 'pending'` with `presented_at = NULL`.
   - Response returns strictly `current_question` (Question #1) and `completed_questions = []`. Zero pending rows or reference/ideal answers are serialized.
2. **Answering (`POST /api/v1/interviews/sessions/{id}/answer`):**
   - Validates `session.status == 'in_progress'`, `state == 'active'`, and non-empty `answer_text`.
   - Rejects (`409 Conflict`) any out-of-order submission targeting pending or wrong question IDs.
   - Inserts an immutable `original_answer_text` record in `mock_interview_answers` (guarded by `trg_mock_int_answer_orig_immutable` SQLite trigger) plus initial `mock_interview_answer_revisions` (`revision_number = 1`).
   - Supports `advance=True` (default immediate advance to Question `K+1` or `completed` on final question) or `advance=False` followed by explicit `POST /api/v1/interviews/sessions/{id}/next`.
3. **Auditable Revisions (`POST /api/v1/interviews/sessions/{id}/questions/{sq_id}/revise`):**
   - Preserves `original_answer_text` untouched while appending a new `mock_interview_answer_revisions` row and updating `current_answer_text` + `mock_interview_audit_logs`.
4. **Pause / Resume / Skip / Early Finish / Abandon:**
   - Dedicated endpoints (`pause`, `resume`, `skip`, `complete`, `abandon`) validate transitions cleanly and log append-only events (`mock_interview_audit_logs`, trigger-protected against update/delete).
   - Unpresented (`presented_at IS NULL`) questions in early-finished or abandoned sessions never leak into `completed_questions`.

---

## 3. Question Selection & Privacy Guarantees

- **Curated Seed Bank (`interview_question_bank`):** ~42 nuanced conceptual, coding, debugging, query-reasoning, case-scenario, and STAR behavioral questions across `beginner`, `intermediate`, and `advanced`.
- **Job & Gap Prioritization:** Passing `job_id` prioritizes bank questions whose `canonical_skill_key` / tags match `job_requirements` or Phase 8 `skill_gap_items`.
- **Zero Cost (`₹0`):** Complete offline workflow using local SQLite persistence.
