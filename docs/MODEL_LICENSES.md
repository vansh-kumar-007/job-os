# AI Provider Terms & Local Model Weight Licenses Register (`P6.01`)

> Last Verified: **2026-12-02**. Synchronized with [FREE_SERVICES_REGISTER.md](FREE_SERVICES_REGISTER.md) and [AI_PROVIDER_ARCHITECTURE.md](AI_PROVIDER_ARCHITECTURE.md).  
> **Key Principle:** Never equate runtime tool licenses (e.g., Ollama MIT license) with downloaded model weight licenses, and never assume every cloud API model or feature is free.

---

## 1. Local Ollama Hardware Candidates (`RTX 3050 6 GB VRAM`, `15.71 GB RAM`)

*(Informational assessment only — P6.01 NEVER downloads weights or installs Ollama automatically; candidate benchmarks occur in P6.02).*

| Candidate Model | Weight Size (Q4) | Est. VRAM / RAM Fit | Model Weight License | Key Restrictions / Obligations |
| :--- | :---: | :--- | :--- | :--- |
| `qwen2.5:3b` (Q4_K_M) | ~2.0 GB | ~2.4 GB VRAM · Fits comfortably in 6 GB VRAM | **Apache 2.0** | Permissive; retain copyright & notice if redistributed. |
| `gemma3:4b` (Q4_K_M) | ~3.3 GB | ~3.6 GB VRAM · Fits 6 GB VRAM | **Gemma Terms of Use** | Subject to Google Gemma acceptable use terms; verify tag notice. |
| `llama3.2:3b` (Q4_K_M) | ~2.0 GB | ~2.5 GB VRAM · Comfortable fit | **Llama 3.2 Community License** | Must display `"Built with Llama"` if redistributing/UI-publishing; acceptable use terms apply. |
| `qwen2.5:7b` (Q4_K_M) | ~4.7 GB | ~5.4 GB VRAM · Tight on 6 GB VRAM (monitor spill in P6.02) | **Apache 2.0** | Permissive; benchmark latency vs `3B`/`4B` in P6.02 before locking default. |
| `deepseek-r1:7b` | ~4.7 GB | ~5.4 GB VRAM · Tight fit | **MIT License** | Permissive; preserve copyright notice. |

---

## 2. Google Gemini Developer API — Free Tier Verification (`2026-12-02`)

| Model ID | Tier Allowed in JOB OS | Free Input / Output Pricing | Rate Limit Dimensions | Privacy & Billing Caveats |
| :--- | :--- | :---: | :--- | :--- |
| `gemini-3.5-flash-lite` | Free Tier (Default) | **\$0 / ₹0** | Project RPM / TPM / Daily RPD (resets midnight PT; check AI Studio Rate Limit Dashboard) | Inputs/outputs may be human-reviewed & used for training when no billing account is linked. |
| `gemini-3.1-flash-lite` | Free Tier | **\$0 / ₹0** | Same per-project Free Tier structure | Same Free Tier training/review policy. |
| `gemini-2.5-flash-lite` | Legacy Free Tier | **\$0 / ₹0** | Legacy transition quota | Prefer Gemini 3.x Flash-Lite where supported. |
| `gemini-2.5-flash` | Legacy Free Tier | **\$0 / ₹0** | Reduced daily cap | Legacy tier; verify AI Studio deprecation notices periodically. |
| **Paid Models (`gemini-4-*`, `*-pro`, `imagen-*`, `veo-*`)** | **BLOCKED** | Paid only | Cloud Billing required | Rejected unconditionally in `validate_free_gemini_model()`. |
| **Grounding with Google Search** | **BLOCKED** | Not free on Developer API Free Tier (`$14 / 1k` after Paid allowance) | Paid Tier only | `GEMINI_DISABLE_GROUNDING=true` locked OFF in code. |
