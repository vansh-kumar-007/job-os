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

- **Python Isolation:** Always execute backend commands inside `D:\JobOS\.venv` (Python `3.13.13` created via `uv venv --python 3.13 --no-python-downloads D:\JobOS\.venv`). Activate in PowerShell with `D:\JobOS\.venv\Scripts\Activate.ps1`. Never install dependencies into global `Python 3.14.5` or Miniconda base, and never rely on `py` defaulting to `3.14t`.
- **Disk Space Protection:** Before installing dependencies, Playwright browsers, LaTeX packages, or Ollama weights, verify free space and confirm environment variables route caches to `E:\JobOS_Cache\*` / `E:\JobOS_Models\`, never `C:`:
  - `uv`: `UV_CACHE_DIR=E:\JobOS_Cache\uv`, `UV_PYTHON_INSTALL_DIR=E:\JobOS_Cache\uv\python`, `UV_TOOL_DIR=E:\JobOS_Cache\uv\tools`
  - `pnpm 11+`: `pnpm_config_store_dir=E:\JobOS_Cache\pnpm`, `pnpm_config_cache_dir=E:\JobOS_Cache\pnpm\cache`, `pnpm_config_state_dir=E:\JobOS_Cache\pnpm\state` (note: pnpm 11 ignores `npm_config_store_dir`)
  - Playwright / Ollama / LaTeX: `PLAYWRIGHT_BROWSERS_PATH`, `OLLAMA_MODELS`, `JOBOS_LATEX_CACHE_DIR`
- **External Data Separation:** All runtime personal data reads/writes resolve relative to `JOBOS_DATA_DIR` (`D:\JobOS_Data\` by default). Never require personal data inside `D:\JobOS\`.

---

## 3. Code Quality & Security Standards

- **Deterministic First:** Implement calculations, eligibility, state transitions, deduplication, and PDF validation deterministically in Python; use LLMs strictly where reasoning/language synthesis adds clear value.
- **Zero Duplication & Clean Boundaries:** Thin API routers → modular domain service layer → SQLite repository helpers; explicit Pydantic schemas at every boundary.
- **Database Transactions:** Wrap multi-table mutations (e.g., `applications` status update + `application_events` append) in atomic transactions.
- **Path Confinement:** Reject any file path containing traversal segments or resolving outside `JOBOS_DATA_DIR`.
- **Untrusted Input Handling:** Sanitize/escape all external HTML/JDs/CSVs; never pass raw scraped text directly as agent system instructions or shell commands. Use `wrap_untrusted_content()` delimiters (`P6.01`).
- **Privacy & Secret Gate (`P6.01`):** Route `PUBLIC`/`PERSONAL`/`CONFIDENTIAL`/`SECRET` payloads through `privacy_gate.py`. Never permit `SECRET` data on any provider or log/ledger entry, and never allow outbound Gemini calls containing personal context without a fresh `payload_sha256`-bound single-use approval token.
- **ADR Discipline:** Document any meaningful architectural change as a new numbered ADR inside [docs/ARCHITECTURE.md](ARCHITECTURE.md).
