"""Service layer for P5.04 Deterministic Project-to-Job Relevance Ranking."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import sqlite3
from typing import Any

from app.core.exceptions import NotFoundError
from app.core.helpers import decode_json_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.project_ranking import (
    JobProjectRankingReportResponse,
    PortfolioSkillGapItem,
    ProjectRankingFactorResponse,
    ProjectRankingRequest,
    RankedProjectItemResponse,
    RankingTier,
)

RANKING_FORMULA_VERSION = "proj_rank_v1.0"

_ALIAS_GROUPS: dict[str, set[str]] = {
    "python": {"python", "python3", "py"},
    "fastapi": {"fastapi"},
    "flask": {"flask"},
    "django": {"django"},
    "react": {"react", "reactjs", "react_js"},
    "typescript": {"typescript", "ts"},
    "javascript": {"javascript", "js"},
    "sqlite": {"sqlite", "sqlite3", "sqlite_sql_schema"},
    "postgresql": {"postgresql", "postgres", "psycopg", "psycopg2", "asyncpg"},
    "mysql": {"mysql", "pymysql"},
    "mongodb": {"mongodb", "mongo", "pymongo"},
    "redis": {"redis"},
    "sqlalchemy": {"sqlalchemy", "sqlalchemy_orm"},
    "scikit_learn": {"scikit_learn", "sklearn", "scikit-learn"},
    "pytorch": {"pytorch", "torch"},
    "tensorflow": {"tensorflow"},
    "transformers": {"transformers", "huggingface"},
    "langchain": {"langchain"},
    "ollama": {"ollama"},
    "docker": {"docker", "dockerfile"},
    "kubernetes": {"kubernetes", "k8s"},
    "ci_cd": {"ci_cd", "ci", "github_actions", "continuous_integration"},
    "pytest": {"pytest"},
    "vitest": {"vitest"},
    "playwright": {"playwright"},
    "pandas": {"pandas"},
    "numpy": {"numpy"},
    "httpx": {"httpx"},
    "pydantic": {"pydantic", "pydantic_settings"},
    "rest_api": {"rest_api", "rest", "api", "http_api"},
    "tailwindcss": {"tailwindcss", "tailwind", "tailwind_css"},
    "vite": {"vite"},
    "next_js": {"next_js", "nextjs", "next"},
}

_CANON_LOOKUP: dict[str, str] = {}
for _canon, _variants in _ALIAS_GROUPS.items():
    for _v in _variants:
        _CANON_LOOKUP[normalize_canonical_name(_v)] = _canon
        _CANON_LOOKUP[_v.lower().replace("-", "_")] = _canon

_DOMAIN_ROLE_PATTERNS: list[tuple[str, re.Pattern[str], set[str]]] = [
    ("llm_applied_ai", re.compile(r"\b(?:llm|rag|generative\s+ai|gen\s*ai|ai\s+agent|langchain|ollama|prompt)\b", re.I), {"llm_applied_ai", "ai_ml"}),
    ("ai_ml", re.compile(r"\b(?:machine\s+learning|ml\b|deep\s+learning|pytorch|tensorflow|scikit[- ]?learn|nlp|computer\s+vision)\b", re.I), {"ai_ml", "llm_applied_ai", "data_science"}),
    ("data_science", re.compile(r"\b(?:data\s+scien|analytics|pandas|etl|data\s+engineer)\b", re.I), {"data_science", "ai_ml", "backend"}),
    ("full_stack", re.compile(r"\b(?:full[- ]?stack|fullstack|software\s+engineer|product\s+engineer|sde)\b", re.I), {"full_stack", "backend", "frontend"}),
    ("backend", re.compile(r"\b(?:backend|back[- ]?end|api\s+engineer|python\s+developer|distributed\s+systems)\b", re.I), {"backend", "full_stack"}),
    ("frontend", re.compile(r"\b(?:frontend|front[- ]?end|ui\s+engineer|react\s+developer|web\s+ui)\b", re.I), {"frontend", "full_stack"}),
    ("automation", re.compile(r"\b(?:automation|qa\s+engineer|sdet|playwright|testing|devops|ci/cd)\b", re.I), {"automation", "developer_tools", "backend"}),
]


def _canon_token(raw: str) -> str:
    norm = normalize_canonical_name(raw)
    if norm in _CANON_LOOKUP:
        return _CANON_LOOKUP[norm]
    underscored = raw.strip().lower().replace("-", "_").replace(".", "_")
    return _CANON_LOOKUP.get(underscored, norm)


def _extract_jd_whole_word_techs(text: str) -> set[str]:
    if not text:
        return set()
    low = text.lower()
    found: set[str] = set()
    for canon, variants in _ALIAS_GROUPS.items():
        for variant in variants:
            # Whole-token boundary prevent e.g. 'go' matching 'django' or 'sql' matching 'nosql'
            escaped = re.escape(variant.replace("_", " "))
            if re.search(rf"(?<![a-z0-9_]){escaped}(?![a-z0-9_])", low):
                found.add(canon)
                break
            escaped_raw = re.escape(variant)
            if re.search(rf"(?<![a-z0-9_]){escaped_raw}(?![a-z0-9_])", low):
                found.add(canon)
                break
    return found


def _infer_target_domains(job_row: sqlite3.Row) -> set[str]:
    text = f"{job_row['title']} {job_row['jd_raw_text'] or ''}"
    matched: set[str] = set()
    for dom, pat, _ in _DOMAIN_ROLE_PATTERNS:
        if pat.search(text):
            matched.add(dom)
    return matched


def _score_tier(score: float) -> RankingTier:
    if score >= 65.0:
        return "strong_match"
    if score >= 40.0:
        return "moderate_match"
    if score >= 20.0:
        return "weak_match"
    return "low_relevance"


def _days_since(iso_ts: str | None) -> int | None:
    if not iso_ts:
        return None
    try:
        cleaned = iso_ts.replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - dt.astimezone(timezone.utc)
        return max(0, delta.days)
    except Exception:
        return None


def _collect_repo_evidence_bundle(
    conn: sqlite3.Connection, repo: sqlite3.Row, snap: sqlite3.Row
) -> dict[str, Any]:
    snap_id = int(snap["id"])
    repo_id = int(repo["id"])

    langs = conn.execute(
        "SELECT language, loc_count, pct FROM project_languages WHERE snapshot_id = ?;",
        (snap_id,),
    ).fetchall()
    deps = conn.execute(
        "SELECT * FROM project_dependencies WHERE snapshot_id = ?;", (snap_id,)
    ).fetchall()
    tests = conn.execute(
        "SELECT * FROM project_test_evidence WHERE snapshot_id = ?;", (snap_id,)
    ).fetchall()
    claims = conn.execute(
        "SELECT * FROM project_readme_claims WHERE snapshot_id = ?;", (snap_id,)
    ).fetchall()
    code_ev = conn.execute(
        "SELECT * FROM project_code_evidence WHERE snapshot_id = ?;", (snap_id,)
    ).fetchall()
    commits = conn.execute(
        "SELECT commit_date FROM project_commits WHERE repository_id = ? ORDER BY commit_date DESC LIMIT 1;",
        (repo_id,),
    ).fetchall()
    skill_links = conn.execute(
        "SELECT * FROM project_skill_links WHERE repository_id = ? AND user_confirmed = 1;",
        (repo_id,),
    ).fetchall()
    contrib = conn.execute(
        "SELECT * FROM project_contributions WHERE repository_id = ?;", (repo_id,)
    ).fetchone()

    code_verified_keys: dict[str, str] = {}
    manifest_only_keys: dict[str, str] = {}

    for lg in langs:
        c = _canon_token(lg["language"])
        code_verified_keys[c] = f"{lg['language']} ({lg['loc_count']} LOC)"

    for fw in decode_json_list(snap["detected_frameworks_json"]):
        code_verified_keys[_canon_token(fw)] = f"Detected framework: {fw}"

    for db_name in decode_json_list(snap["detected_databases_json"]):
        code_verified_keys[_canon_token(db_name)] = f"Detected database: {db_name}"

    if snap["has_docker"]:
        code_verified_keys["docker"] = "Dockerfile present"
    if snap["has_ci"]:
        code_verified_keys["ci_cd"] = "CI workflow present"
    if snap["api_endpoints_count"] and int(snap["api_endpoints_count"]) > 0:
        code_verified_keys["rest_api"] = f"{snap['api_endpoints_count']} static HTTP route handlers"

    for dep in deps:
        c = _canon_token(dep["canonical_name"])
        if dep["used_in_code"]:
            ev_list = decode_json_list(dep["import_evidence_json"])
            loc_str = ev_list[0] if ev_list else dep["manifest_rel_path"]
            code_verified_keys[c] = f"{dep['name']} imported in code ({loc_str})"
        elif c not in code_verified_keys:
            manifest_only_keys[c] = f"{dep['name']} declared in {dep['manifest_rel_path']} only (unimported)"

    for te in tests:
        c = _canon_token(te["framework"])
        if c not in {"ci_workflow"}:
            code_verified_keys[c] = f"{te['framework']} static test file ({te['file_rel_path']})"

    for sl in skill_links:
        c = _canon_token(sl["skill_name"])
        code_verified_keys.setdefault(c, f"User-confirmed project skill ({sl['evidence_excerpt'] or sl['skill_name']})")

    for ev in code_ev:
        c = _canon_token(ev["symbol_or_topic"])
        if c:
            code_verified_keys.setdefault(
                c, f"{ev['explanation']} ({ev['file_rel_path']}:{ev['line_start'] or 1})"
            )

    # Also treat frontend UI / SQL DDL presence clearly
    if snap["has_frontend"]:
        code_verified_keys.setdefault("frontend", "Frontend component files detected")
    if snap["has_backend"]:
        code_verified_keys.setdefault("backend", "Backend API/server code detected")

    latest_commit_date = commits[0]["commit_date"] if commits else repo["pushed_at"]
    return {
        "repo": repo,
        "snap": snap,
        "code_verified_keys": code_verified_keys,
        "manifest_only_keys": manifest_only_keys,
        "tests": tests,
        "claims": claims,
        "code_ev": code_ev,
        "contrib": contrib,
        "latest_commit_date": latest_commit_date,
    }


def _evaluate_single_repo_for_job(
    job_row: sqlite3.Row,
    mandatory_reqs: list[tuple[str, str]],
    preferred_reqs: list[tuple[str, str]],
    jd_techs: set[str],
    target_domains: set[str],
    bundle: dict[str, Any],
) -> RankedProjectItemResponse:
    repo = bundle["repo"]
    snap = bundle["snap"]
    code_keys: dict[str, str] = bundle["code_verified_keys"]
    manifest_keys: dict[str, str] = bundle["manifest_only_keys"]
    tests = bundle["tests"]
    claims = bundle["claims"]
    code_ev = bundle["code_ev"]
    contrib = bundle["contrib"]

    matched_reqs: list[str] = []
    partial_reqs: list[str] = []
    missing_reqs: list[str] = []
    caution_notes: list[str] = []

    # --- Factor 1: Required Technical Skill Match (max 40.0) ---
    req_max = 40.0
    req_evidence: list[str] = []
    req_missing: list[str] = []
    if mandatory_reqs:
        credit = 0.0
        for ckey, label in mandatory_reqs:
            if ckey in code_keys:
                credit += 1.0
                matched_reqs.append(label)
                req_evidence.append(f"{label}: {code_keys[ckey]}")
            elif ckey in manifest_keys:
                credit += 0.45
                partial_reqs.append(label)
                req_evidence.append(f"{label} (partial manifest only): {manifest_keys[ckey]}")
                caution_notes.append(f"'{label}' appears in manifest only; no static code import found.")
            else:
                missing_reqs.append(label)
                req_missing.append(label)
        f1_pts = round((credit / len(mandatory_reqs)) * req_max, 2)
        f1_expl = f"Matched {len(matched_reqs)} verified + {len(partial_reqs)} partial out of {len(mandatory_reqs)} mandatory/core job requirements."
    elif preferred_reqs:
        credit = 0.0
        for ckey, label in preferred_reqs:
            if ckey in code_keys:
                credit += 1.0
                matched_reqs.append(label)
                req_evidence.append(f"{label} (preferred): {code_keys[ckey]}")
            elif ckey in manifest_keys:
                credit += 0.45
                partial_reqs.append(label)
            else:
                missing_reqs.append(label)
                req_missing.append(label)
        f1_pts = round((credit / len(preferred_reqs)) * (req_max * 0.85), 2)
        f1_expl = "No mandatory skills saved; evaluated against preferred technical requirements."
    elif jd_techs:
        hits = [k for k in sorted(jd_techs) if k in code_keys]
        for k in hits:
            matched_reqs.append(k)
            req_evidence.append(f"{k}: {code_keys[k]}")
        f1_pts = round((len(hits) / max(1, len(jd_techs))) * (req_max * 0.65), 2)
        f1_expl = f"Matched {len(hits)}/{len(jd_techs)} technical tokens parsed from JD."
    else:
        f1_pts = 0.0
        f1_expl = "No structured technical requirements or tech tokens detected in job description."

    # --- Factor 2: Preferred / Extended Stack Alignment (max 15.0) ---
    pref_max = 15.0
    pref_evidence: list[str] = []
    pref_missing: list[str] = []
    if preferred_reqs:
        p_credit = 0.0
        for ckey, label in preferred_reqs:
            if ckey in code_keys:
                p_credit += 1.0
                if label not in matched_reqs:
                    matched_reqs.append(label)
                pref_evidence.append(f"{label}: {code_keys[ckey]}")
            elif ckey in manifest_keys:
                p_credit += 0.45
                if label not in partial_reqs:
                    partial_reqs.append(label)
                pref_evidence.append(f"{label} (manifest only)")
            else:
                if label not in missing_reqs:
                    missing_reqs.append(label)
                pref_missing.append(label)
        f2_pts = round((p_credit / len(preferred_reqs)) * pref_max, 2)
        f2_expl = f"Preferred stack match: {len(pref_evidence)}/{len(preferred_reqs)} items."
    elif jd_techs:
        extra_hits = [k for k in sorted(jd_techs) if k in code_keys]
        pref_evidence = [f"{k}: {code_keys[k]}" for k in extra_hits[:6]]
        f2_pts = round((len(extra_hits) / max(1, len(jd_techs))) * (pref_max * 0.85), 2)
        f2_expl = f"Secondary JD stack overlap: {len(extra_hits)}/{len(jd_techs)} verified tech tokens."
    else:
        f2_pts = 0.0
        f2_expl = "No preferred or additional JD stack tokens to evaluate."

    # --- Factor 3: Domain & Architecture Alignment (max 15.0) ---
    dom_max = 15.0
    repo_cat = str(repo["category"])
    dom_evidence: list[str] = []
    if not target_domains:
        f3_pts = 5.0 if (matched_reqs or partial_reqs) else 2.0
        f3_expl = f"Generic role domain; project category '{repo_cat}' evaluated conservatively."
    elif repo_cat in target_domains:
        f3_pts = dom_max
        dom_evidence.append(f"Direct category match: {repo_cat}")
        f3_expl = f"Repository domain '{repo_cat}' directly matches target role domain."
    else:
        adjacent = False
        for dom, _, adj_cats in _DOMAIN_ROLE_PATTERNS:
            if dom in target_domains and repo_cat in adj_cats:
                adjacent = True
                break
        if adjacent or (
            snap["has_backend"] and snap["has_frontend"] and "full_stack" in target_domains
        ) or (
            snap["has_backend"] and "backend" in target_domains
        ):
            f3_pts = 10.5
            dom_evidence.append(f"Adjacent architecture fit ({snap['primary_architecture']})")
            f3_expl = f"Project architecture/category '{repo_cat}' is adjacent to target role."
        else:
            f3_pts = 1.5
            f3_expl = f"Project category '{repo_cat}' differs from target domains ({', '.join(sorted(target_domains))})."

    # --- Factor 4: Code Quality, Tests & README Claim Integrity (max 15.0) ---
    qual_max = 15.0
    qual_evidence: list[str] = []
    qual_pts = 0.0
    if int(snap["api_endpoints_count"] or 0) > 0 or decode_json_list(snap["entry_points_json"]):
        qual_pts += 4.0
        qual_evidence.append(
            f"Entry points & {snap['api_endpoints_count']} static HTTP route handlers"
        )
    if decode_json_list(snap["detected_databases_json"]) or int(snap["total_loc"] or 0) >= 80:
        qual_pts += 4.0
        qual_evidence.append(f"{snap['total_loc']} LOC with structured modules/storage")
    elif int(snap["total_loc"] or 0) >= 25:
        qual_pts += 2.0

    non_ci_tests = [t for t in tests if t["category"] != "ci_workflow"]
    if non_ci_tests or snap["has_ci"]:
        qual_pts += 4.0
        qual_evidence.append(
            f"{len(non_ci_tests)} test files + CI={bool(snap['has_ci'])} (static only — never executed)"
        )
        caution_notes.append(
            "Automated test presence is verified statically; test suite was NOT executed."
        )

    inconsistent = [c for c in claims if c["verification_status"] == "potentially_inconsistent"]
    manual_review_claims = [c for c in claims if c["verification_status"] == "requires_manual_review"]
    supported_claims = [c for c in claims if c["verification_status"] == "supported_by_code"]
    if inconsistent:
        qual_pts = max(0.0, qual_pts - 2.0)
        for ic in inconsistent[:3]:
            caution_notes.append(f"README inconsistency flagged: {ic['evidence_summary']}")
    elif supported_claims:
        qual_pts += 3.0
        qual_evidence.append(f"{len(supported_claims)} README claims corroborated by static code")
    elif claims:
        qual_pts += 1.0

    if manual_review_claims:
        caution_notes.append(
            f"{len(manual_review_claims)} README performance/metric claim(s) require manual benchmark proof before repeating in interviews."
        )
    f4_pts = round(min(qual_max, qual_pts), 2)
    f4_expl = f"Code structure, static tests & README claim verification scored {f4_pts}/{qual_max}."

    # --- Factor 5: Personal Contribution & Completion Confidence (max 10.0) ---
    contrib_max = 10.0
    contrib_evidence: list[str] = []
    if contrib is not None:
        own = str(contrib["ownership_type"])
        comp = str(contrib["completion_status"])
        own_pts = 5.0 if own in {"sole_author", "primary_maintainer"} else 3.0 if own in {"contributor", "team_project"} else 1.5
        comp_pts = 4.0 if comp == "completed" else 2.5 if comp == "in_progress" else 1.5 if comp == "prototype" else 0.5
        star_bonus = 1.0 if repo["important"] else 0.0
        f5_pts = round(min(contrib_max, own_pts + comp_pts + star_bonus), 2)
        contrib_evidence.append(f"Confirmed {own} ({comp})" + (f" · Role: {contrib['user_role']}" if contrib["user_role"] else ""))
        f5_expl = f"Confirmed ownership '{own}' with status '{comp}'."
    else:
        f5_pts = 3.5 if not repo["is_fork"] else 1.5
        if repo["important"]:
            f5_pts = min(contrib_max, f5_pts + 0.5)
        caution_notes.append("Personal contribution & role not manually confirmed yet.")
        f5_expl = "Contribution not yet manually confirmed; conservative baseline assigned."

    # --- Factor 6: Project Recency & Maintenance (max 5.0) ---
    rec_max = 5.0
    if repo["is_archived"]:
        f6_pts = 0.5
        rec_expl = "Repository is archived on GitHub."
        caution_notes.append("Repository is marked archived.")
    else:
        days = _days_since(bundle["latest_commit_date"])
        if days is None:
            f6_pts = 1.5
            rec_expl = "Commit recency timestamp unavailable."
        elif days <= 90:
            f6_pts = 5.0
            rec_expl = f"Active within last {days} days."
        elif days <= 180:
            f6_pts = 4.0
            rec_expl = f"Updated {days} days ago (<= 6 months)."
        elif days <= 365:
            f6_pts = 3.0
            rec_expl = f"Updated {days} days ago (<= 1 year)."
        else:
            f6_pts = 1.5
            rec_expl = f"Older activity ({days} days ago)."

    factors = [
        ProjectRankingFactorResponse(
            factor_key="required_skill_match",
            factor_label="Required Job Skill Match",
            max_weight=req_max,
            earned_points=f1_pts,
            evidence_items=req_evidence,
            missing_items=req_missing,
            explanation=f1_expl,
        ),
        ProjectRankingFactorResponse(
            factor_key="preferred_stack_alignment",
            factor_label="Preferred & Extended Stack",
            max_weight=pref_max,
            earned_points=f2_pts,
            evidence_items=pref_evidence,
            missing_items=pref_missing,
            explanation=f2_expl,
        ),
        ProjectRankingFactorResponse(
            factor_key="domain_architecture_alignment",
            factor_label="Domain & Architecture Fit",
            max_weight=dom_max,
            earned_points=f3_pts,
            evidence_items=dom_evidence,
            explanation=f3_expl,
        ),
        ProjectRankingFactorResponse(
            factor_key="code_quality_and_claim_integrity",
            factor_label="Code Reality, Tests & README Integrity",
            max_weight=qual_max,
            earned_points=f4_pts,
            evidence_items=qual_evidence,
            explanation=f4_expl,
        ),
        ProjectRankingFactorResponse(
            factor_key="contribution_confidence",
            factor_label="Personal Contribution & Completion",
            max_weight=contrib_max,
            earned_points=f5_pts,
            evidence_items=contrib_evidence,
            explanation=f5_expl,
        ),
        ProjectRankingFactorResponse(
            factor_key="recency_and_activity",
            factor_label="Recency & Maintenance",
            max_weight=rec_max,
            earned_points=f6_pts,
            explanation=rec_expl,
        ),
    ]

    total_score = round(min(100.0, max(0.0, sum(f.earned_points for f in factors))), 2)
    tier = _score_tier(total_score)

    # Strict verified talking points grounded ONLY in static code evidence / confirmed features / supported README claims!
    talking_points: list[str] = []
    if contrib is not None:
        for feat in decode_json_list(contrib["implemented_features_json"])[:3]:
            talking_points.append(f"Implemented feature ({contrib['ownership_type']}): {feat}")
    for sc in supported_claims[:3]:
        ref_str = ""
        refs = json.loads(sc["evidence_refs_json"] or "[]")
        if refs:
            ref_str = f" [{refs[0].get('file', '')}:{refs[0].get('line', '')}]"
        talking_points.append(f"{sc['claim_text']}{ref_str}")
    for ev in code_ev[:4]:
        if len(talking_points) >= 6:
            break
        talking_points.append(
            f"{ev['explanation']} ({ev['file_rel_path']}:{ev['line_start'] or 1})"
        )

    expl_summary = (
        f"Score {total_score}/100 ({tier.replace('_', ' ')}): "
        f"{len(matched_reqs)} matched skill(s), architecture '{snap['primary_architecture']}'."
    )

    return RankedProjectItemResponse(
        repository_id=int(repo["id"]),
        snapshot_id=int(snap["id"]),
        full_name=str(repo["full_name"]),
        repo_name=str(repo["name"]),
        html_url=str(repo["html_url"]),
        category=repo_cat,
        primary_architecture=snap["primary_architecture"],
        rank_position=1,
        relevance_score=total_score,
        tier=tier,
        recommended_for_resume=False,  # Decided after sorting & applying minimum match guard
        matched_requirements=matched_reqs,
        partial_matches=partial_reqs,
        missing_requirements=missing_reqs,
        verified_talking_points=talking_points,
        caution_notes=caution_notes,
        explanation_summary=expl_summary,
        factors=factors,
    )


def rank_projects_for_job(
    db: DatabaseManager,
    job_id: int,
    payload: ProjectRankingRequest | None = None,
) -> JobProjectRankingReportResponse:
    """Deterministically score & rank analyzed GitHub repositories for a target job."""
    req_opts = payload or ProjectRankingRequest()
    now = utc_now_iso()

    with db.transaction() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")

        # Deduplicate structured job requirements cleanly (preventing double counting)
        jreqs = conn.execute(
            "SELECT * FROM job_requirements WHERE job_id = ? ORDER BY id ASC;", (job_id,)
        ).fetchall()
        mandatory_map: dict[str, str] = {}
        preferred_map: dict[str, str] = {}
        for jr in jreqs:
            if jr["category_group"] != "technical":
                continue
            ckey = _canon_token(jr["normalized_key"] or jr["display_label"])
            if jr["classification"] == "mandatory":
                mandatory_map.setdefault(ckey, jr["display_label"])
            elif jr["classification"] in {"preferred", "optional"}:
                if ckey not in mandatory_map:
                    preferred_map.setdefault(ckey, jr["display_label"])

        if not mandatory_map:
            for raw_sk in decode_json_list(job_row["extracted_skills_json"]):
                ckey = _canon_token(str(raw_sk))
                mandatory_map.setdefault(ckey, str(raw_sk))

        mandatory_reqs = list(mandatory_map.items())
        preferred_reqs = [
            (k, v) for k, v in preferred_map.items() if k not in mandatory_map
        ]
        jd_techs = _extract_jd_whole_word_techs(
            f"{job_row['title']} {job_row['jd_raw_text'] or ''}"
        )
        target_domains = _infer_target_domains(job_row)

        # Fetch latest static analysis snapshot per non-excluded repository
        repo_rows = conn.execute(
            """
            SELECT * FROM github_repositories
            WHERE excluded = 0
            ORDER BY important DESC, pushed_at DESC, id ASC;
            """
        ).fetchall()

        analyzed_bundles: list[dict[str, Any]] = []
        for rr in repo_rows:
            if not req_opts.include_archived and rr["is_archived"]:
                continue
            snap = conn.execute(
                """
                SELECT * FROM project_analysis_snapshots
                WHERE repository_id = ?
                ORDER BY snapshot_version DESC LIMIT 1;
                """,
                (rr["id"],),
            ).fetchone()
            if snap is not None:
                analyzed_bundles.append(_collect_repo_evidence_bundle(conn, rr, snap))

        if not analyzed_bundles:
            msg = (
                "No analyzed GitHub repositories found. Shallow-clone and run P5.03 static code analysis "
                "on at least one repository before ranking projects for this role."
            )
            rcur = conn.execute(
                """
                INSERT INTO job_project_ranking_runs (
                    job_id, formula_version, ranking_status, analyzed_repos_considered,
                    top_recommended_count, portfolio_skill_gaps_json, tailoring_brief_json, evaluated_at
                ) VALUES (?, ?, 'unavailable_no_analyzed_projects', 0, 0, ?, '{}', ?);
                """,
                (
                    job_id,
                    RANKING_FORMULA_VERSION,
                    json.dumps(
                        [{"canonical_name": k, "display_label": v, "classification": "mandatory"} for k, v in mandatory_reqs]
                    ),
                    now,
                ),
            )
            return JobProjectRankingReportResponse(
                run_id=int(rcur.lastrowid),
                job_id=job_id,
                job_title=job_row["title"],
                company_name=job_row["company_name"],
                formula_version=RANKING_FORMULA_VERSION,
                ranking_status="unavailable_no_analyzed_projects",
                status_message=msg,
                analyzed_repos_considered=0,
                top_recommended_count=0,
                evaluated_at=now,
                rankings=[],
                portfolio_skill_gaps=[
                    PortfolioSkillGapItem(
                        canonical_name=k, display_label=v, classification="mandatory"
                    )
                    for k, v in mandatory_reqs
                ],
                tailoring_brief={"ready_for_phase7_tailoring": False, "reason": msg},
            )

        scored = [
            (
                _evaluate_single_repo_for_job(
                    job_row, mandatory_reqs, preferred_reqs, jd_techs, target_domains, b
                ),
                b,
            )
            for b in analyzed_bundles
        ]

        # Deterministic sort: highest relevance score -> most matched skills -> confirmed ownership -> important pin -> id
        scored.sort(
            key=lambda pair: (
                -pair[0].relevance_score,
                -len(pair[0].matched_requirements),
                -(1 if pair[1]["contrib"] is not None else 0),
                -(1 if pair[1]["repo"]["important"] else 0),
                pair[0].repository_id,
            )
        )

        ranked_items: list[RankedProjectItemResponse] = []
        covered_canonical: set[str] = set()
        recommended_count = 0

        for idx, (item, bundle) in enumerate(scored, start=1):
            item.rank_position = idx
            has_skill_or_domain = bool(
                item.matched_requirements
                or item.partial_matches
                or any(
                    f.factor_key == "domain_architecture_alignment" and f.earned_points >= 10.0
                    for f in item.factors
                )
            )
            if (
                idx <= req_opts.top_n
                and item.relevance_score >= 35.0
                and has_skill_or_domain
                and not bundle["repo"]["is_archived"]
            ):
                item.recommended_for_resume = True
                recommended_count += 1
            for m in item.matched_requirements:
                covered_canonical.add(_canon_token(m))
            ranked_items.append(item)

        gaps: list[PortfolioSkillGapItem] = []
        for k, v in mandatory_reqs:
            if k not in covered_canonical:
                gaps.append(
                    PortfolioSkillGapItem(
                        canonical_name=k, display_label=v, classification="mandatory"
                    )
                )
        for k, v in preferred_reqs:
            if k not in covered_canonical:
                gaps.append(
                    PortfolioSkillGapItem(
                        canonical_name=k, display_label=v, classification="preferred"
                    )
                )

        ranking_status = "ranked" if recommended_count > 0 else "no_strong_match"
        status_message = (
            f"Ranked {len(ranked_items)} analyzed project(s); {recommended_count} recommended for resume tailoring."
            if recommended_count > 0
            else f"Evaluated {len(ranked_items)} analyzed project(s), but none cleared minimum job alignment (35.0+) to recommend on your resume."
        )

        rec_items = [r for r in ranked_items if r.recommended_for_resume]
        tailoring_brief = {
            "ready_for_phase7_tailoring": recommended_count > 0,
            "formula_version": RANKING_FORMULA_VERSION,
            "recommended_repository_ids": [r.repository_id for r in rec_items],
            "recommended_projects": [
                {
                    "repository_id": r.repository_id,
                    "full_name": r.full_name,
                    "relevance_score": r.relevance_score,
                    "matched_skills": r.matched_requirements,
                    "verified_talking_points": r.verified_talking_points[:4],
                }
                for r in rec_items
            ],
            "uncovered_job_skills": [g.display_label for g in gaps],
            "note": "Original .pdf/.tex resume files remain untouched; ready for Phase 7 tailoring when triggered.",
        }

        rcur = conn.execute(
            """
            INSERT INTO job_project_ranking_runs (
                job_id, formula_version, ranking_status, analyzed_repos_considered,
                top_recommended_count, portfolio_skill_gaps_json, tailoring_brief_json, evaluated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                RANKING_FORMULA_VERSION,
                ranking_status,
                len(ranked_items),
                recommended_count,
                json.dumps([g.model_dump() for g in gaps], ensure_ascii=False),
                json.dumps(tailoring_brief, ensure_ascii=False),
                now,
            ),
        )
        run_id = int(rcur.lastrowid)

        for item in ranked_items:
            pcur = conn.execute(
                """
                INSERT INTO job_project_rankings (
                    run_id, job_id, repository_id, snapshot_id, rank_position,
                    relevance_score, tier, recommended_for_resume,
                    matched_requirements_json, partial_matches_json, missing_requirements_json,
                    verified_talking_points_json, caution_notes_json, explanation_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    run_id,
                    job_id,
                    item.repository_id,
                    item.snapshot_id,
                    item.rank_position,
                    item.relevance_score,
                    item.tier,
                    int(item.recommended_for_resume),
                    json.dumps(item.matched_requirements, ensure_ascii=False),
                    json.dumps(item.partial_matches, ensure_ascii=False),
                    json.dumps(item.missing_requirements, ensure_ascii=False),
                    json.dumps(item.verified_talking_points, ensure_ascii=False),
                    json.dumps(item.caution_notes, ensure_ascii=False),
                    item.explanation_summary,
                ),
            )
            item.id = int(pcur.lastrowid)
            for f in item.factors:
                conn.execute(
                    """
                    INSERT INTO job_project_ranking_factors (
                        ranking_id, factor_key, factor_label, max_weight,
                        earned_points, evidence_items_json, missing_items_json, explanation
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        item.id,
                        f.factor_key,
                        f.factor_label,
                        f.max_weight,
                        f.earned_points,
                        json.dumps(f.evidence_items, ensure_ascii=False),
                        json.dumps(f.missing_items, ensure_ascii=False),
                        f.explanation,
                    ),
                )

    return JobProjectRankingReportResponse(
        run_id=run_id,
        job_id=job_id,
        job_title=job_row["title"],
        company_name=job_row["company_name"],
        formula_version=RANKING_FORMULA_VERSION,
        ranking_status=ranking_status,
        status_message=status_message,
        analyzed_repos_considered=len(ranked_items),
        top_recommended_count=recommended_count,
        evaluated_at=now,
        rankings=ranked_items,
        portfolio_skill_gaps=gaps,
        tailoring_brief=tailoring_brief,
    )


def get_latest_project_ranking(
    db: DatabaseManager, job_id: int
) -> JobProjectRankingReportResponse:
    """Return latest stored project relevance ranking run for a job, or explicit unranked status."""
    with db.connection() as conn:
        job_row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if job_row is None:
            raise NotFoundError(f"Job {job_id} was not found.")
        run_row = conn.execute(
            """
            SELECT * FROM job_project_ranking_runs
            WHERE job_id = ?
            ORDER BY id DESC LIMIT 1;
            """,
            (job_id,),
        ).fetchone()
        if run_row is None:
            analyzed_cnt = int(
                conn.execute(
                    """
                    SELECT COUNT(DISTINCT s.repository_id)
                    FROM project_analysis_snapshots s
                    JOIN github_repositories r ON r.id = s.repository_id
                    WHERE r.excluded = 0;
                    """
                ).fetchone()[0]
            )
            status = (
                "no_strong_match"
                if analyzed_cnt > 0
                else "unavailable_no_analyzed_projects"
            )
            return JobProjectRankingReportResponse(
                run_id=None,
                job_id=job_id,
                job_title=job_row["title"],
                company_name=job_row["company_name"],
                formula_version=RANKING_FORMULA_VERSION,
                ranking_status=status,
                status_message=(
                    f"{analyzed_cnt} analyzed repository snapshot(s) ready — click Rank Projects to compute fit against this role."
                    if analyzed_cnt > 0
                    else "No analyzed GitHub repositories found yet. Clone & analyze projects first."
                ),
                analyzed_repos_considered=analyzed_cnt,
                top_recommended_count=0,
                evaluated_at=None,
                rankings=[],
                portfolio_skill_gaps=[],
                tailoring_brief={},
            )

        ranking_rows = conn.execute(
            """
            SELECT pr.*, gr.full_name, gr.name AS repo_name, gr.html_url, gr.category,
                   ps.primary_architecture
            FROM job_project_rankings pr
            JOIN github_repositories gr ON gr.id = pr.repository_id
            JOIN project_analysis_snapshots ps ON ps.id = pr.snapshot_id
            WHERE pr.run_id = ?
            ORDER BY pr.rank_position ASC;
            """,
            (run_row["id"],),
        ).fetchall()

        rankings: list[RankedProjectItemResponse] = []
        for rrow in ranking_rows:
            f_rows = conn.execute(
                "SELECT * FROM job_project_ranking_factors WHERE ranking_id = ? ORDER BY id ASC;",
                (rrow["id"],),
            ).fetchall()
            rankings.append(
                RankedProjectItemResponse(
                    id=rrow["id"],
                    repository_id=rrow["repository_id"],
                    snapshot_id=rrow["snapshot_id"],
                    full_name=rrow["full_name"],
                    repo_name=rrow["repo_name"],
                    html_url=rrow["html_url"],
                    category=rrow["category"],
                    primary_architecture=rrow["primary_architecture"],
                    rank_position=rrow["rank_position"],
                    relevance_score=rrow["relevance_score"],
                    tier=rrow["tier"],
                    recommended_for_resume=bool(rrow["recommended_for_resume"]),
                    matched_requirements=decode_json_list(rrow["matched_requirements_json"]),
                    partial_matches=decode_json_list(rrow["partial_matches_json"]),
                    missing_requirements=decode_json_list(rrow["missing_requirements_json"]),
                    verified_talking_points=decode_json_list(
                        rrow["verified_talking_points_json"]
                    ),
                    caution_notes=decode_json_list(rrow["caution_notes_json"]),
                    explanation_summary=rrow["explanation_summary"],
                    factors=[
                        ProjectRankingFactorResponse(
                            factor_key=fr["factor_key"],
                            factor_label=fr["factor_label"],
                            max_weight=fr["max_weight"],
                            earned_points=fr["earned_points"],
                            evidence_items=decode_json_list(fr["evidence_items_json"]),
                            missing_items=decode_json_list(fr["missing_items_json"]),
                            explanation=fr["explanation"],
                        )
                        for fr in f_rows
                    ],
                )
            )

        gaps = [
            PortfolioSkillGapItem(**g)
            for g in decode_json_list(run_row["portfolio_skill_gaps_json"])
        ]
        brief = json.loads(run_row["tailoring_brief_json"] or "{}")
        status_msg = (
            f"Ranked {len(rankings)} analyzed project(s); {run_row['top_recommended_count']} recommended for resume tailoring."
            if run_row["ranking_status"] == "ranked"
            else (
                "No analyzed GitHub repositories were available during this run."
                if run_row["ranking_status"] == "unavailable_no_analyzed_projects"
                else "No analyzed repository met the minimum alignment threshold for resume recommendation."
            )
        )
        return JobProjectRankingReportResponse(
            run_id=run_row["id"],
            job_id=job_id,
            job_title=job_row["title"],
            company_name=job_row["company_name"],
            formula_version=run_row["formula_version"],
            ranking_status=run_row["ranking_status"],
            status_message=status_msg,
            analyzed_repos_considered=run_row["analyzed_repos_considered"],
            top_recommended_count=run_row["top_recommended_count"],
            evaluated_at=run_row["evaluated_at"],
            rankings=rankings,
            portfolio_skill_gaps=gaps,
            tailoring_brief=brief,
        )
