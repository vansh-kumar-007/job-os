# GitHub REST Discovery & Shallow Local Clone Manager — JOB OS (`P5.02`)

> **Strictly Read-Only & ₹0:** Discovers public metadata from `https://api.github.com` without authentication by default (`vansh-kumar-007`) and creates depth-1 shallow local clones strictly inside `D:\JobOS_Data\Career_Vault\GitHub_Projects\`.

---

## 1. Official GitHub REST Endpoints & Rate-Limit Rules

- `GET https://api.github.com/users/{username}`
- `GET https://api.github.com/users/{username}/repos?type=owner&sort=pushed&direction=desc&per_page=100&page=N` (follows `Link: <...>; rel="next"` headers cleanly)
- `GET https://api.github.com/repos/{owner}/{repo}/languages` & `/commits?per_page=10`
- Headers tracked into `github_accounts` and `github_scan_runs`: `x-ratelimit-limit`, `x-ratelimit-remaining`, `x-ratelimit-reset`.
- Unauthenticated limit: 60 req/hr per IP; optional read-only `GITHUB_TOKEN` in local `.env` raises limit to 5,000 req/hr and is never saved to SQLite, returned to frontend, or logged.

---

## 2. Shallow Local Clone Security Controls

- **Target confinement:** Clones strictly into `D:\JobOS_Data\Career_Vault\GitHub_Projects\<owner>__<repo>`.
- **Clone flags:** `--depth 1 --single-branch --no-tags`, `GIT_TERMINAL_PROMPT=0`, `GIT_LFS_SKIP_SMUDGE=1`, empty `-c core.hooksPath=...`, `-c core.symlinks=false`, `-c submodule.recurse=false`.
- **Update safety:** Runs `git status --porcelain` first; any local modifications mark the clone `dirty` (`409 Conflict`) and abort updates instead of discarding changes. Clean mirrors advance safely via `git fetch --depth 1` + `git reset --hard FETCH_HEAD`.
- **Guardrails:** Enforces `max_repo_size_kb` and minimum free disk space (`250 MiB` floor + safety margin) prior to cloning.
