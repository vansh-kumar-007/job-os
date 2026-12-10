# Interview Scoring Rubrics, Ideal Answer Reveal & Weak-Topic Tracking (`P9.03`)

> **Phase 9 Milestone `P9.03`:** Deterministic and privacy-gated AI category scoring rubrics (`rubric_v1.0`), strict post-submission ideal reference reveal, multi-sample weak-topic analytics, and deduplicated Phase 8 Shared Learning Track integration.

---

## 1. Category-Specific Scoring Rubrics (`rubric_v1.0`)

Every question category evaluates responses across explicit rubric dimensions whose weights sum strictly to `1.00`, graded `0.0–5.0` per dimension and converted to `0–100%` deterministically on the backend:

- **DSA (`dsa`):** Problem Understanding & Invariants (`0.20`), Correctness & Algorithm Logic (`0.30`), Time & Space Complexity Analysis (`0.25`), Edge Cases & Constraint Handling (`0.15`), Communication & Code Clarity (`0.10`).
- **Python (`python`):** Python Semantics & Runtime Accuracy (`0.35`), Code Quality & Bug Avoidance (`0.25`), Memory, Complexity & Pythonic Idioms (`0.20`), Edge Cases & Exception Safety (`0.10`), Explanation Clarity (`0.10`).
- **SQL (`sql`):** Relational Logic & Output Correctness (`0.35`), NULL, Ties & Fan-Out Edge Handling (`0.25`), Clause Order, Joins, CTEs & Windows (`0.25`), Index Sargability & Efficiency (`0.15`).
- **Machine Learning (`ml`):** Core ML Theory & Mechanism (`0.30`), Data Leakage & Validation Rigor (`0.30`), Metrics, Regularization & Trade-Offs (`0.25`), Production Constraints & Monitoring (`0.15`).
- **Technical Fundamentals (`technical`):** Technical & Architectural Accuracy (`0.35`), Design Trade-Offs & Alternatives (`0.25`), Failure Modes, Reliability & Scale (`0.25`), Structured Communication Clarity (`0.15`).
- **HR & Behavioral (`hr`):** STAR Structure & Conciseness (`0.30`), Personal Action & Accountability (`0.30`), Honest Reflection & Growth Signal (`0.25`), Factual Grounding & Clarity (`0.15`).
- **Project Deep-Dive (`project_deep_dive`):** Verified Architecture & Data Flow (`0.30`), Honest Contribution Scope (`0.25`), Engineering Decisions & Trade-Offs (`0.25`), Evidence Fidelity & Limitations (`0.20`).

---

## 2. Evaluation Modes & Privacy Guardrails

| Mode | Stored Source Label | Privacy / Fallback Behavior |
| :--- | :--- | :--- |
| Deterministic Offline (`mode="deterministic"`) | `deterministic` | Runs offline heuristic checks on key concepts, Big-O/SQL/Python signals & pitfalls at ₹0 |
| Local Ollama (`mode="ollama"`) | `local_llm` | Routed via P6.01 `AgentOrchestrator` (`POLICY_LOCAL_FIRST`, `<untrusted_data>` quarantine); never auto-switches to cloud if offline |
| Consented Cloud Gemini (`mode="gemini_free"`) | `cloud_llm_with_consent` | Strictly pauses at `PrivacyGate` (`awaiting_approval`); strips PII/secrets and requires explicit one-time approval token |
| Candidate Self-Review (`POST .../self-review`) | `self_review` | Candidate self-ratings and notes stored explicitly separately from automated checks |

Every persisted evaluation (`mock_interview_evaluations`) displays `is_estimate_disclaimer` and `limitation_note` clearly.

---

## 3. Strict Post-Submission Ideal Answer Reveal

- `POST /api/v1/interviews/sessions/{id}/questions/{sq_id}/ideal-answer` rejects (`409 Conflict`) whenever a question has not yet been answered (`state IN ('pending', 'active', 'skipped')`).
- Only after submission does the reveal unlock the summary, structure, reference code/query, edge cases, key concepts, common pitfalls, and usefulness rating (`PATCH .../ideal-answer/feedback`).
- **HR & Project Safeguards:** HR reveals NEVER invent experiences or numeric outcomes — they provide STAR scaffolding with `[Insert Verified Example]` cues. Project Deep-Dive reveals attach verified P9.01 `evidence_refs`.

---

## 4. Multi-Sample Weak-Topic Tracking & Phase 8 Integration

- **`GET /api/v1/interviews/weak-topics`** aggregates across evaluated questions grouped by `canonical_skill_key` (or normalized category+topic):
  - Enforces a minimum sample threshold (`min_attempts = 2` default): a single poor answer classifies as **`insufficient_samples`**, NEVER prematurely flagged `"weak"`.
  - Computes both **recency-weighted average** (`0.85` decay) and **unweighted mean**, plus trend direction (`improving` / `stable` / `declining` / `insufficient_data` when `< 3` attempts).
  - Keeps explicit `source_breakdown` and source filters (`deterministic`, `local_llm`, `cloud_llm_with_consent`, `self_review`).
- **Phase 8 Integration (`POST /api/v1/interviews/weak-topics/{topic_key}/add-to-learning-track`):**
  - Invokes P8.02 `create_or_get_shared_track` to link directly into existing deduplicated canonical `learning_tracks` without duplicating tracks or **ever** auto-promoting `L0`–`L5` skills proficiency.
