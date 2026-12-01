# Testing Strategy — JOB OS

## 1. Core Rule

Code compiling or starting up is **never** sufficient proof of completion. Every milestone must pass automated and real-workflow verification before its status advances from `Implemented` → `Tested` → `Verified`.

---

## 2. Verification Pyramid

### A. Documentation & Configuration Checks (Phase 0+)
- Verify required files exist, markdown relative links resolve, `.gitignore` excludes `.env`/`.db`/`*.pdf`/`*.tex`/`data/`, zero secrets or personal emails appear in tracked files, and status checklists match across `README.md`, `CHANGELOG.md`, `ROADMAP.md`, and `IMPLEMENTATION_STATUS.md`.

### B. Backend Unit & Integration Tests (`pytest`)
- **Database & Migrations:** Apply all sequential migrations on an empty temp SQLite DB; test `PRAGMA foreign_keys = ON`, `PRAGMA integrity_check`, uniqueness constraints, and `FTS5` triggers.
- **Deterministic Business Logic:** Exhaustive boundary tests for eligibility rules (batch year, Civil branch vs CS-only restriction, CGPA cutoffs, YOE bands), explainable fit score factor breakdowns, 16-state application transition rules, and multi-signal job deduplication.
- **Security & Path Traversal:** Verify `PathGuard` rejects `../`, symlink escapes, and absolute paths outside `JOBOS_DATA_DIR`; verify untrusted JD payloads containing prompt-injection strings or HTML scripts are sanitized and cannot trigger protected mutations.
- **AI Privacy & Fallback:** Mock Gemini `429`/offline errors and verify graceful fallback to Ollama/Deterministic; assert PII consent gate blocks sensitive payloads when `GEMINI_ALLOW_SENSITIVE_DATA=false`.

### C. API Contract Tests (`FastAPI TestClient`)
- Validate response status codes, Pydantic schema enforcement (`422` on malformed input), transactional rollback on failure, and SSE stream events.

### D. PDF & LaTeX Integrity Tests (Phase 5 & 7)
- Verify `.tex` compiles cleanly with portable LaTeX without error exit codes.
- Inspect generated PDF via `pdfplumber` / `pypdfium2`: confirm readable selectable text (ATS readability), zero broken hyperlinks, expected page count (no accidental spill onto page 2), spelling verification, and zero ungrounded keywords outside `evidence_trace_json`.

### E. Frontend Tests (`Vitest` + React Testing Library)
- Component tests for navigation, filter/sort state, form validation, loading/empty/error states, confirmation modals, and zero dead controls.

### F. End-to-End & Backup/Restore Drills (Phase 3, 7, 11, 12)
- **Playwright E2E:** Real local backend + frontend smoke workflows (Profile edit → Manual JD import → Auto company folder → Eligibility/Fit check → Application state update → Follow-up creation → Dashboard KPI update).
- **Backup & Recovery Drill:** Create backup archive → delete/corrupt temp DB → restore from backup → verify SHA-256 checksum and row-count equality.
