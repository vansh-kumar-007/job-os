# Development Guidelines — JOB OS

## 1. Repository & Git Workflow

- **Repository:** `vansh-kumar-007/job-os` (Private), primary branch **`main`**.
- **Authentication:** Git Credential Manager (no GitHub CLI required; never embed personal access tokens or secrets in code or URLs).
- **Privacy in Public/Tracked Docs:** Never place personal email addresses, phone numbers, API keys, or personal resume contents inside tracked code or documentation.
- **Conventional Commits:** Commit only after implementation, automated tests, manual/runtime verification, and doc updates pass:
  - `docs(phase-0): ...`
  - `feat(foundation): ...`
  - `feat(career-vault): ...`
  - `fix(resume): ...`
  - `test(eligibility): ...`
- **Documentation Sync Rule:** Every completed milestone must update `README.md`, `CHANGELOG.md`, `docs/ROADMAP.md`, and `docs/IMPLEMENTATION_STATUS.md` together with accurate status labels (`Planned`, `In progress`, `Implemented`, `Tested`, `Verified`, `Blocked`).

---

## 2. Python, Node & Storage Hygiene

- **Python Isolation:** Always execute backend commands inside `D:\JobOS\.venv` (Python 3.13 managed via `uv`). Never pollute global `Python 3.14.5` or rely on `py` defaulting to `3.14t`.
- **Disk Space Protection:** Before installing dependencies, Playwright browsers, LaTeX packages, or Ollama weights, verify free space and confirm environment variables route caches to `E:\JobOS_Cache\*` / `E:\JobOS_Models\`, never `C:`.
- **External Data Separation:** All runtime personal data reads/writes resolve relative to `JOBOS_DATA_DIR` (`D:\JobOS_Data\` by default). Never require personal data inside `D:\JobOS\`.

---

## 3. Code Quality & Security Standards

- **Deterministic First:** Implement calculations, eligibility, state transitions, deduplication, and PDF validation deterministically in Python; use LLMs strictly where reasoning/language synthesis adds clear value.
- **Zero Duplication & Clean Boundaries:** Thin API routers → modular domain service layer → SQLite repository helpers; explicit Pydantic schemas at every boundary.
- **Database Transactions:** Wrap multi-table mutations (e.g., `applications` status update + `application_events` append) in atomic transactions.
- **Path Confinement:** Reject any file path containing traversal segments or resolving outside `JOBOS_DATA_DIR`.
- **Untrusted Input Handling:** Sanitize/escape all external HTML/JDs/CSVs; never pass raw scraped text directly as agent system instructions or shell commands.
- **ADR Discipline:** Document any meaningful architectural change as a new numbered ADR inside [docs/ARCHITECTURE.md](ARCHITECTURE.md).
