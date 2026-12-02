# Free Job Feed Providers & Compliance Register — JOB OS (`P4.02`)

> **Last Verified:** 2026-12-02  
> **Strict Rule:** ₹0 forever. Every external job feed connector operates exclusively through backend endpoints using verified official public APIs. API keys/credentials (if optionally configured) never appear in browser code, logs, exports, or Git history.

---

## 1. Remotive Public Remote Jobs API (`remotive`)

- **Official Documentation:** `https://remotive.com/remote-jobs/api`
- **Official Endpoint:** `GET https://remotive.com/api/remote-jobs`
- **Authentication:** None (public keyless JSON API). Paid/private Remotive APIs are never used.
- **Free/Paid Status:** Free public tier (₹0, no card).
- **Verified Rate Limits & Delays:**
  - Listings are intentionally delayed **24 hours** on the public feed.
  - Maximum **4 synchronization runs per day** recommended; exceeding **2 requests per minute** triggers automatic IP blocking.
  - JOB OS enforces a **30-second minimum sync interval** (`<= 2 RPM`) and **4 syncs/day cap** cleanly inside `feeds_service.py`.
- **Attribution & Application-Link Rules:**
  - Displays `"Remotive"` as source attribution (`https://remotive.com/`) alongside each listing's original `url`.
- **Data Retention & Permitted Use Restrictions:**
  - Personal local-first use inside JOB OS only; never redistributes listings to third-party job boards, external feeds, Google Jobs, or LinkedIn.
- **Geographic Honesty (`India` vs `Remote`):**
  - Preserves `candidate_required_location` verbatim; `"USA Only"` / non-India restrictions are marked `india_eligible = False` cleanly.

---

## 2. Himalayas Remote Jobs API (`himalayas`)

- **Official Documentation:** `https://himalayas.app/api`
- **Official Endpoints:**
  - Browse: `GET https://himalayas.app/jobs/api?limit=20&cursor=...`
  - Search: `GET https://himalayas.app/jobs/api/search?keyword=...&country=...&company=...&seniority=...&employmentType=...&timezone=...&cursor=...`
- **Authentication:** Keyless public access works immediately without registration. Optional free key (`HIMALAYAS_API_KEY` in `D:\JobOS\.env`) is sent strictly server-side (`Authorization: Bearer ...`) to raise rate allowance.
- **Free/Paid Status:** Free public API (₹0, no card).
- **Pagination & Rate Limits:**
  - Uses **`nextCursor` cursor-based pagination** (never deprecated offset paging; bounded to 5 pages max per manual request).
  - Documented keyed tier up to **60 RPM / 10,000 RPD**; unkeyed requests are kept polite (`>= 15s` cooldown, manual user-triggered only).
- **Mandatory Contractual Compliance:**
  - Preserves the **exact `applicationLink`** returned by Himalayas character-for-character (`preserve_exact_apply_url=True`) for all Apply buttons.
  - Displays visible **Himalayas** source attribution linking back to `https://himalayas.app/`.
  - Marks expired listings (`expiryDate < today`) inactive so expired roles do not appear in active discovery.
  - No external syndication/republication.

---

## 3. Jobicy Public Jobs API (`jobicy`)

- **Official Documentation:** `https://jobicy.com/jobs-rss-feed` / `https://jobicy.com/api/jobs`
- **Official Endpoints:**
  - Public Feed: `GET https://jobicy.com/api/jobs?count=...&geo=...&industry=...&tag=...&level=...&type=...&cursor=...`
  - Listing Status Verification: `GET https://jobicy.com/api/jobs/status?ids=...`
- **Authentication:** **Strictly keyless public Jobs API only.** Commercial Jobs API / Bearer keys / wallet-backed endpoints are **never implemented or invoked**.
- **Free/Paid Status:** Free public API (₹0, no card).
- **Verified Limits & Window Rules:**
  - Cursor pagination (`nextCursor`, `hasMore`).
  - Rolling **7-day publication window** on `/api/jobs`. **Disappearance from `/api/jobs` does not mean a job closed.** Stored active Jobicy jobs are only marked closed when `expiryDate` passes or explicit `/api/jobs/status` confirms closure.
  - JOB OS enforces a **3600s (1-hour) automated cooldown** rule in source metadata and never runs background polling.
- **Attribution & Application-Link Rules:**
  - Preserves public Jobicy listing `url` as the Apply destination and visibly credits **Jobicy** (`https://jobicy.com/`).

---

## 4. The Muse API v2 (`the_muse`) — Blocked / Disabled

- **Official Documentation & Terms:** `https://www.themuse.com/developers/api/v2` · `https://www.themuse.com/developers/api/v2/terms`
- **Observed Status (`2026-12-02`):** **BLOCKED / DISABLED (`HTTP 403 Cloudflare Anti-Bot Challenge`)**
- **Verification Evidence:**
  - Direct automated `httpx` GET inspection of both `https://www.themuse.com/developers/api/v2/terms` and `https://www.themuse.com/api/public/jobs?page=1` returned **HTTP `403` Cloudflare `"Just a moment..."` JS challenge**.
- **Compliance Decision:**
  - Because current Terms of Service and keyless endpoint availability cannot be verified without bypassing anti-bot protections — and JOB OS strictly prohibits scraping, Cloudflare bypasses, or unofficial endpoints — **The Muse connector is marked `blocked` and permanently disabled** (`enabled = 0`) unless official unprotected access is verified later.

---

## 5. Adzuna India (`adzuna_in`) — Optional / Disabled by Default

- **Official Portal & Terms:** `https://developer.adzuna.com/` · `https://developer.adzuna.com/docs/terms_of_service`
- **Official Endpoint (`in`):** `GET https://api.adzuna.com/v1/api/jobs/in/search/1?app_id=...&app_key=...`
- **Authentication:** Requires free developer account (`ADZUNA_APP_ID`, `ADZUNA_APP_KEY` stored exclusively in local `D:\JobOS\.env`; no payment card required).
- **Current Terms Assessment (`2026-12-02`):**
  - Adzuna's free tier permits personal job searching and personal/academic evaluation (whereas commercial/organizational evaluation has a 14-day trial restriction).
  - Kept **disabled by default (`optional_credentials_required`, `enabled = 0`)**; activates only when the user configures personal credentials locally in `.env` AND explicitly enables the source in Job Discovery.
- **Guardrails When Enabled:**
  - Strips `app_id` and `app_key` from stored URLs, logs, `feed_sync_runs`, and UI responses (`redact_url_secrets`).
  - Uses `redirect_url` as the Apply destination with `"Adzuna India"` attribution.
  - Treats `salary_is_predicted == 1` honestly (`salary_disclosed = False`, `salary_is_estimated = True`) so algorithmic estimates are never displayed as confirmed employer pay.

---

## 6. Unsupported Portals (Permanently Blocked From Automated Adapters)

- **Naukri, LinkedIn, Indeed India, Foundit, Wellfound, Internshala, Unstop, Cutshort** do not offer open candidate job-search APIs and prohibit scraping/automation. Use Manual URL/JD Import or Bulk CSV Import (`P4.03`) for roles discovered there.
