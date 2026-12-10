# Free-Services & Model License Register — JOB OS

> **Non-Negotiable Rule:** **₹0 forever.** No credit card, no billing account, no paid subscriptions, and no undisclosed trial dependencies.  
> Every external API, tool, and AI model must be verified against official documentation before integration.

---

## 1. Core Local Stack & Tools (₹0, Offline)

| Dependency | License | Cost & Card Req | Storage / Path Rule | Notes & Limits |
| :--- | :--- | :--- | :--- | :--- |
| **Python 3.13 + `uv`** | PSF / MIT+Apache-2.0 | ₹0, no card | `.venv` in `D:\JobOS\.venv`; cache in `E:\JobOS_Cache\uv\` | Isolated from global Python 3.14.5 |
| **FastAPI + Pydantic v2** | MIT | ₹0, no card | Installed in `D:\JobOS\.venv` | Local server bound to `127.0.0.1` |
| **SQLite 3.50.4 (stdlib)** | Public Domain | ₹0, no card | `D:\JobOS_Data\System\job_os.db` | Built into Python; WAL + FTS5 |
| **React + Vite + TypeScript + Tailwind + Recharts** | MIT | ₹0, no card | `pnpm` store in `E:\JobOS_Cache\pnpm\` | Local frontend bundle |
| **Playwright + Chrome/Edge/Chromium** | Apache 2.0 | ₹0, no card | `playwright==1.65.3` in `D:\JobOS\.venv`; reuses local Windows Chrome/Edge without browser download, or optional cache in `E:\JobOS_Cache\playwright\` | Strictly read-only `P11.01` form schema analyzer; `P11.02` `approval_gated` planned; respects login/CAPTCHAs |
| **MiKTeX Portable or Tectonic** | FOSS / MIT | ₹0, no card | Cache in `E:\JobOS_Cache\latex\` | ~50 MB (Tectonic) or ~140 MB (MiKTeX Portable); engine chosen after inspecting user `.tex` |
| **`pypdf` / `poppler`** | BSD-3-Clause / GPL | ₹0, no card | Pure-Python `pypdf==7.2.0` in `D:\JobOS\.venv`; `poppler-26.02.0` in `E:\Win_Softwares\poppler-26.02.0` | PDF text, `/URI` links & PNG visual preview (`pdftoppm`) |
| **`pyspellchecker`** | MIT | ₹0, no card | `D:\JobOS\backend\.venv` (`pyspellchecker==0.9.1`, zero transitive deps) | Offline English dictionary for P7.04 PDF QA (no cloud spelling calls) |
| **Git + Git Credential Manager** | GPLv2 / MIT | ₹0, no card | Configured locally (`vansh-kumar-007`) | Private GitHub repo hosting is free for individuals |

---

## 2. External APIs & Job Sources Register

| Service | Official Doc / Portal | Cost & Card Req | Verified Rate Limits & Quotas | Usage Restrictions / Terms | Fallback When Exhausted / Blocked |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **GitHub REST API** | [docs.github.com/rest](https://docs.github.com/en/rest) | ₹0, no card | **60 req/hr** unauthenticated (per IP); **5,000 req/hr** with free read-only PAT | Track `x-ratelimit-remaining` & `x-ratelimit-reset`; do not send private code to cloud LLMs | Shallow local `git clone` / `git fetch` into `D:\JobOS_Data\Career_Vault\GitHub_Projects\` |
| **Greenhouse Job Board API** | [developers.greenhouse.io/job-board.html](https://developers.greenhouse.io/job-board.html) | ₹0, no card | Public keyless GET endpoint (`boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true`) | Published job boards only; HTTPS allowlisted + polite retries (`429` `Retry-After`) | Manual URL/JD import |
| **Lever Postings API** | [github.com/lever/postings-api](https://github.com/lever/postings-api) | ₹0, no card | Public keyless GET endpoints (Global `api.lever.co/v0/postings/{site}` & EU `api.eu.lever.co/v0/postings/{site}`) with `skip`/`limit` pagination | Published postings only; HTTPS allowlisted + polite retries | Manual URL/JD import |
| **Ashby Public Job Posting API** | [developers.ashbyhq.com/docs/public-job-posting-api](https://developers.ashbyhq.com/docs/public-job-posting-api) | ₹0, no card | Public keyless GET (`api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true`); filters strictly to `isListed == true` | Listed public roles only; authenticated `jobPosting.list` is never used | Manual URL/JD import |
| **Himalayas Remote Jobs API** | [himalayas.app/api](https://himalayas.app/api) | ₹0, no card | Public cursor feed (`himalayas.app/jobs/api` & `/jobs/api/search`); optional key raises quota to **60 RPM / 10,000 RPD** | Must use exact `applicationLink` unchanged, visibly credit Himalayas, mark expired listings inactive, and not republish to external boards | Skip source for cycle; manual import |
| **Remotive API** | [remotive.com/remote-jobs/api](https://remotive.com/remote-jobs/api) | ₹0, no card | No key (`remotive.com/api/remote-jobs`); **24-hour listing delay**; max **4 fetches/day** advised; **>2 RPM blocked** | Must attribute Remotive & preserve original URL; preserves `candidate_required_location`; republishing prohibited | Skip source for cycle; manual import |
| **Jobicy Public Jobs API** | [jobicy.com/jobs-rss-feed](https://jobicy.com/jobs-rss-feed) | ₹0, no card | Public keyless cursor endpoint (`jobicy.com/api/jobs` + `/api/jobs/status`); 7-day rolling window; poll ≤1/hr | Requires Jobicy attribution & public `url` apply link; strictly **no Commercial API / wallet key** | Skip source for cycle |
| **The Muse API v2** | [themuse.com/developers/api/v2](https://www.themuse.com/developers/api/v2) | ₹0 (currently blocked) | Verified `2026-12-02`: **HTTP 403 Cloudflare anti-bot challenge** on `/developers/api/v2/terms` & `/api/public/jobs` | **Blocked / Disabled** cleanly in `P4.02`; JOB OS never bypasses anti-bot gates or scrapes HTML | Rely on Remotive / Himalayas / Jobicy / CSV import |
| **Adzuna API (India `in`)** | [developer.adzuna.com](https://developer.adzuna.com/) | ₹0, no card (App ID + Key) | Personal `in` evaluation quota via local `ADZUNA_APP_ID` + `ADZUNA_APP_KEY` in `.env` | **Strict Condition:** Free tier permitted for personal job search/evaluation (`14-day trial` applies to org/commercial use). **Disabled by default**; flags `salary_is_predicted` as unverified estimate | Keep disabled unless user supplies personal `.env` keys |
| **Gemini API Free Tier** | [ai.google.dev](https://ai.google.dev/) | ₹0, **no billing account attached** | Evaluated per project: ~**5–15 RPM**, ~**250k TPM**, ~**20–250 RPD** (varies by active Flash/Lite model, resets midnight PT; check AI Studio Rate Limits Dashboard) | **Current models verified 2026-12-02 (`P6.01`):** `gemini-3.5-flash-lite` (default), `gemini-3.1-flash-lite`, legacy `gemini-2.5-flash-lite`/`gemini-2.5-flash`. **Privacy:** Free-tier inputs/outputs may be human-reviewed & used for model training. **Billing Risk:** **Grounding with Google Search is NOT free on Developer API Free Tier** (`$14/1k` queries on Paid Tier after 5k/mo) — **STRICTLY DISABLED** (`GEMINI_DISABLE_GROUNDING=true`). Paid models strictly rejected in `validate_free_gemini_model()`. See [MODEL_LICENSES.md](MODEL_LICENSES.md). | Automatic safe fallback ONLY to Local Ollama (if permitted) or Deterministic Engine; HTTP `429` sets `quota_exhausted` immediately |

### Indian Job Portals — Individual Verification Summary
> **Policy:** Never bypass authentication, WAFs, CAPTCHAs, or Terms of Service.

| Platform | Public Candidate Search API? | ToS / Technical Restrictions | JOB OS Supported Workflow |
| :--- | :--- | :--- | :--- |
| **Naukri** (`naukri.com`) | No (B2B recruiter APIs only) | Prohibits automated bots/scrapers; Cloudflare/IP blocking | Permanent Manual URL / JD / CSV import |
| **LinkedIn** | No open candidate job-search API | User Agreement explicitly prohibits scraping/bots; active enforcement | Permanent Manual URL / JD / CSV import |
| **Indeed India** | No (Employer/ATS partner APIs only) | Prohibits automated scraping outside partner APIs; rate-limit/CAPTCHA defenses | Permanent Manual URL / JD / CSV import |
| **Foundit** (`foundit.in`) | No public search API | Terms prohibit bots/crawlers, anti-bot bypass & automated DB extraction | Permanent Manual URL / JD / CSV import |
| **Wellfound** | No open search API | Prohibits unauthorized automated data harvesting | Permanent Manual URL / JD / CSV import |
| **Internshala** | No public API | Prohibits automated access & scraping | Permanent Manual URL / JD / CSV import |
| **Unstop** | No public API | Prohibits automated scraping/bots | Permanent Manual URL / JD / CSV import |
| **Cutshort** | No open API | Auth-gated profiles/jobs; scraping violates ToS | Permanent Manual URL / JD / CSV import |

---

## 3. AI Provider & Local Model Weight License Register

> **Important Distinction:** The **Ollama runtime** is **MIT-licensed**, **but individual downloaded model weights carry their own separate licenses and restrictions.**

| Model Family | Typical Size (Q4) | Fit on Local Hardware (RTX 3050 6GB + 15.71 GB RAM) | Model Weight License | Key License Obligations / Restrictions |
| :--- | :--- | :--- | :--- | :--- |
| **Qwen 2.5** (`3B` / `7B` Instruct) | ~2.0 GB (`3B`), ~4.7 GB (`7B`) | `3B`: Comfortable in 6GB VRAM · `7B`: Tight fit (benchmark in `P6.02`) | **Apache 2.0** (most Qwen 2.5 weights; verify tag before pull) | Permissive; preserve copyright/license notices if redistributed |
| **DeepSeek-R1 / V3** (Distill `1.5B`/`7B`/`8B`) | ~1.1–5.0 GB | `1.5B`/`7B`: Benchmark in `P6.02` | **MIT License** | Permissive; preserve copyright & license notice |
| **Llama 3.2** (`1B` / `3B`) | ~1.3–2.0 GB | `3B`: Comfortable in 6GB VRAM | **Llama Community License** (Custom Conditional) | 700M MAU commercial cap; must display `"Built with Llama"` if redistributing/UI-publishing; cannot train competing LLMs |
| **Gemma** (`Gemma 2/3` `2B`/`4B`) | ~1.6–3.0 GB | `4B`: Fits 6GB VRAM (benchmark in `P6.02`) | **Google Gemma Terms of Use** (newer Gemma 4 shifting to Apache 2.0; verify exact tag) | Custom acceptable-use policy & redistribution terms |

*Before locking a default Ollama model, the `P6.02` benchmark harness verifies the installed model tag's license and measures latency, VRAM peak, and structured JSON adherence on this machine.*

---

## 4. Shared Learning Tracks Zero-Cost Invariant (`P8.02`)

- **Strict ₹0 Policy:** `learning_track_resources` rejects `paid`, `freemium`, and `unknown` resources at both API validation and SQLite `CHECK(access_verified_free = 1)` levels. Only user-submitted or locally reviewed resources marked `free` or `free_course_paid_certificate` (with free audit access) may be linked to a learning track or module.
- **Zero Fabricated URLs:** Starter tracks generate authored structural study guidance (`is_starter_authored = true`) cleanly distinguished from attached external documentation/course URLs and never invent or scrape paid educational platforms.
