# AI Provider Architecture — JOB OS (`P6.01`)

> Synchronized with [AGENT_ORCHESTRATION.md](AGENT_ORCHESTRATION.md), [PII_AND_PRIVACY_POLICY.md](PII_AND_PRIVACY_POLICY.md), [MODEL_LICENSES.md](MODEL_LICENSES.md), and [FREE_SERVICES_REGISTER.md](FREE_SERVICES_REGISTER.md).  
> **Non-Negotiable Rule:** **₹0 forever.** JOB OS remains completely usable without an internet connection, Ollama daemon, or Gemini API key.

---

## 1. Three-Tier Provider Design (`AIProvider` Abstraction)

Every execution backend implements the common interface (`backend/app/services/agents/providers/base.py`): `provider_id()`, `health_check()`, `list_available_models()`, `generate_text()`, `generate_structured()`, `supports_streaming()`.

### Tier 0 — Deterministic Python Engine (`deterministic.py`)
- **Capability Posture:** Always active, offline, `₹0`, zero network access, zero hallucination risk.
- **Role:** Delegates directly to JOB OS's existing rule engines (`eligibility_service`, `scoring_service`, `requirements_service`, `project_ranking_service`, `project_analysis_service`, `dedup_service`, `search_service`) without duplicating domain logic.
- **Limitation:** Strictly non-generative; refuses natural-language generation cleanly (`capability_unsupported`) rather than returning fabricated AI prose.

### Tier 1 — Local Ollama (`ollama.py`, `http://127.0.0.1:11434`)
- **Official API Reference:** [docs.ollama.com/api](https://docs.ollama.com/api) (`/api/tags`, `/api/ps`, `/api/chat`, `/api/generate`).
- **Local-Only Lockdown:** Accepts ONLY loopback addresses (`127.0.0.1`, `localhost`, `::1`). Remote or cloud Ollama URLs are strictly blocked (`non_local_endpoint_blocked`).
- **Presence & Zero Auto-Install Policy:** Checks executable (`shutil.which("ollama")`) and live daemon without ever installing Ollama or downloading model weights automatically in P6.01.
- **Hardware Targeting (`RTX 3050 6 GB VRAM`, `~16 GB System RAM`):** Surfaces advisory quantized candidate metadata (`qwen2.5:3b`, `gemma3:4b`, `llama3.2:3b`, `qwen2.5:7b`) for explicit user selection and P6.02 hardware benchmarking.

### Tier 2 — Google Gemini Developer API Free Tier (`gemini.py`)
- **Official Docs Verified (`2026-12-02`):** [ai.google.dev/gemini-api/docs](https://ai.google.dev/gemini-api/docs) & [ai.google.dev/gemini-api/docs/pricing](https://ai.google.dev/gemini-api/docs/pricing).
- **Verified Free-Tier Allowlist (No Billing Account Attached):**
  - `gemini-3.5-flash-lite` *(Default)*
  - `gemini-3.1-flash-lite`
  - `gemini-2.5-flash-lite` *(Legacy transition compatibility)*
  - `gemini-2.5-flash` *(Legacy transition compatibility)*
- **Cost & Grounding Lock:** Paid tiers (`gemini-4-*`, `*-pro`, `imagen-*`, `veo-*`), batch jobs, context caching, and **Grounding with Google Search** (`$14/1k` queries on Paid Tier after monthly allowance; not free on Developer API Free Tier) are strictly disabled and rejected in code (`GEMINI_DISABLE_GROUNDING=true`).
- **Credentials & Quota:** `GEMINI_API_KEY` lives exclusively in local `.env` (`SecretStr`), sent only via `x-goog-api-key` header, and is never persisted in SQLite, logs, error envelopes, or frontend state. HTTP `429` immediately triggers local cooldown (`agent_provider_quotas`) and marks `quota_exhausted` cleanly with zero infinite retry loops.
