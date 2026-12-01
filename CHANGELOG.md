# Changelog

All notable changes to **JOB OS** are documented in this file.  
Format inspired by [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), synchronized with [README.md](README.md), [docs/ROADMAP.md](docs/ROADMAP.md), and [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

---

## [Unreleased]

### Planned Next
- **Phase 1 (`P1.01`–`P1.06`):** Python 3.13 `uv` environment setup, FastAPI backend skeleton, SQLite WAL migrations, `JOBOS_DATA_DIR` file vault manager, React/Vite/Tailwind Heritage & Forest UI shell, health/settings endpoints, and initial test suite.

---

## [0.0.1-phase0] — 2026-12-02 (Milestone P0.01 — Verified)

### Added
- Initialized Git repository on `main` branch in `D:\JobOS\`.
- Added strict `.gitignore` protecting secrets, `.env`, `.venv`, `node_modules`, databases, and personal PDF/LaTeX files.
- Added `.env.example` configuring external `JOBOS_DATA_DIR=D:\JobOS_Data`, `E:\JobOS_Cache\*` caches, `E:\JobOS_Models`, Ollama default AI, and guarded Gemini Free Tier settings.
- Created living [README.md](README.md) with explicit milestone status taxonomy (`Planned`, `In progress`, `Implemented`, `Tested`, `Verified`, `Blocked`) and synchronized Phase 0–12 checklist.
- Authored full Phase 0 `docs/` specification suite:
  - `docs/PROJECT_VISION.md`
  - `docs/PRODUCT_REQUIREMENTS.md`
  - `docs/ARCHITECTURE.md` (including Architecture Decision Records ADR-001 through ADR-008)
  - `docs/DATABASE_SCHEMA.md`
  - `docs/AGENT_DESIGN.md`
  - `docs/API_DESIGN.md`
  - `docs/UI_DESIGN.md`
  - `docs/ROADMAP.md` (reorganized to bring an early usable job-hunting workflow forward into Phase 2–3)
  - `docs/IMPLEMENTATION_STATUS.md`
  - `docs/FREE_SERVICES_REGISTER.md` (including per-source API verification, Gemini Search Grounding paid-tier block, and individual Ollama model weight licenses)
  - `docs/DEVELOPMENT_GUIDELINES.md`
  - `docs/TESTING_STRATEGY.md`
