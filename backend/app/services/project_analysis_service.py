"""Service layer for P5.03 Static Project Analysis snapshots, diffs, skill confirmations & contributions."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import decode_json_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.project_analysis import (
    ProjectAnalysisReportResponse,
    ProjectAnalysisSnapshotSummary,
    ProjectCodeEvidenceResponse,
    ProjectCommitResponse,
    ProjectContributionResponse,
    ProjectContributionUpsert,
    ProjectDependencyResponse,
    ProjectLanguageStatsResponse,
    ProjectReadmeClaimResponse,
    ProjectSkillConfirmRequest,
    ProjectSkillSuggestionResponse,
    ProjectTestEvidenceResponse,
)
from app.services.project_analyzer import analyze_repository_tree
from app.services.vault import WorkspaceVaultManager


def _row_to_snapshot(row: sqlite3.Row) -> ProjectAnalysisSnapshotSummary:
    return ProjectAnalysisSnapshotSummary(
        id=row["id"],
        repository_id=row["repository_id"],
        snapshot_version=row["snapshot_version"],
        commit_sha=row["commit_sha"],
        commit_date=row["commit_date"],
        commit_message=row["commit_message"],
        analyzer_version=row["analyzer_version"],
        total_files=row["total_files"],
        total_loc=row["total_loc"],
        primary_architecture=row["primary_architecture"],
        detected_frameworks=decode_json_list(row["detected_frameworks_json"]),
        detected_databases=decode_json_list(row["detected_databases_json"]),
        entry_points=decode_json_list(row["entry_points_json"]),
        api_endpoints_count=row["api_endpoints_count"],
        has_frontend=bool(row["has_frontend"]),
        has_backend=bool(row["has_backend"]),
        has_docker=bool(row["has_docker"]),
        has_ci=bool(row["has_ci"]),
        test_status_note=row["test_status_note"],
        diff_from_previous=json.loads(row["diff_from_previous_json"] or "{}"),
        readme_present=bool(row["readme_present"]),
        readme_sha256=row["readme_sha256"],
        overall_evidence_confidence=row["overall_evidence_confidence"],
        summary_text=row["summary_text"],
        analyzed_at=row["analyzed_at"],
    )


def analyze_repository(
    db: DatabaseManager, vault: WorkspaceVaultManager, repo_id: int
) -> ProjectAnalysisReportResponse:
    """Statically analyze a cloned repository, store a new versioned snapshot, and diff against prior scans."""
    with db.connection() as conn:
        repo = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        if repo is None:
            raise NotFoundError(f"GitHub repository {repo_id} was not found.")
        clone = conn.execute(
            "SELECT * FROM github_clone_records WHERE repository_id = ?;", (repo_id,)
        ).fetchone()
        if clone is None or clone["clone_status"] not in {"cloned", "dirty"}:
            raise BadRequestError(
                f"Repository {repo['full_name']} does not have a local shallow clone yet. Clone it first before running static code analysis."
            )
        clone_dir = vault.resolve_safe_path(clone["clone_rel_path"])
        if not clone_dir.is_dir():
            raise BadRequestError("Managed shallow clone directory is missing on disk.")

        prev_snap = conn.execute(
            """
            SELECT * FROM project_analysis_snapshots
            WHERE repository_id = ?
            ORDER BY snapshot_version DESC LIMIT 1;
            """,
            (repo_id,),
        ).fetchone()
        prev_deps = (
            {
                r["canonical_name"]
                for r in conn.execute(
                    "SELECT canonical_name FROM project_dependencies WHERE snapshot_id = ?;",
                    (prev_snap["id"],),
                ).fetchall()
            }
            if prev_snap is not None
            else set()
        )
        prev_tests = (
            {
                r["file_rel_path"]
                for r in conn.execute(
                    "SELECT file_rel_path FROM project_test_evidence WHERE snapshot_id = ?;",
                    (prev_snap["id"],),
                ).fetchall()
            }
            if prev_snap is not None
            else set()
        )

    # Pure static inspection (NEVER runs repo scripts/tests!)
    analysis = analyze_repository_tree(clone_dir)
    now = utc_now_iso()

    diff_json: dict[str, Any] = {}
    if prev_snap is not None:
        prev_hashes = json.loads(prev_snap["file_hashes_json"] or "{}")
        new_hashes = analysis.file_hashes
        added_files = sorted(set(new_hashes.keys()) - set(prev_hashes.keys()))[:30]
        removed_files = sorted(set(prev_hashes.keys()) - set(new_hashes.keys()))[:30]
        modified_files = sorted(
            f for f in (set(new_hashes.keys()) & set(prev_hashes.keys())) if new_hashes[f] != prev_hashes[f]
        )[:30]
        new_dep_set = {d.canonical_name for d in analysis.dependencies}
        new_test_set = {t.file_rel_path for t in analysis.test_evidence}
        diff_json = {
            "previous_snapshot_version": prev_snap["snapshot_version"],
            "previous_commit_sha": prev_snap["commit_sha"],
            "new_commit_sha": clone["head_commit_sha"],
            "added_files": added_files,
            "removed_files": removed_files,
            "modified_files": modified_files,
            "added_dependencies": sorted(new_dep_set - prev_deps),
            "removed_dependencies": sorted(prev_deps - new_dep_set),
            "new_test_files": sorted(new_test_set - prev_tests),
            "readme_changed": analysis.readme_sha256 != prev_snap["readme_sha256"],
        }

    next_ver = (int(prev_snap["snapshot_version"]) + 1) if prev_snap is not None else 1

    with db.transaction() as conn:
        scur = conn.execute(
            """
            INSERT INTO project_analysis_snapshots (
                repository_id, snapshot_version, commit_sha, commit_date, commit_message,
                analyzer_version, total_files, total_loc, primary_architecture,
                detected_frameworks_json, detected_databases_json, entry_points_json,
                api_endpoints_count, has_frontend, has_backend, has_docker, has_ci,
                test_status_note, file_hashes_json, diff_from_previous_json,
                readme_present, readme_sha256, overall_evidence_confidence,
                summary_text, analyzed_at, created_at
            ) VALUES (?, ?, ?, ?, ?, 'analyzer_v1.0', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                repo_id,
                next_ver,
                clone["head_commit_sha"],
                clone["head_commit_date"],
                clone["head_commit_message"],
                analysis.total_files,
                analysis.total_loc,
                analysis.primary_architecture,
                json.dumps(analysis.detected_frameworks),
                json.dumps(analysis.detected_databases),
                json.dumps(analysis.entry_points),
                analysis.api_endpoints_count,
                int(analysis.has_frontend),
                int(analysis.has_backend),
                int(analysis.has_docker),
                int(analysis.has_ci),
                analysis.test_status_note,
                json.dumps(analysis.file_hashes),
                json.dumps(diff_json),
                int(analysis.readme_present),
                analysis.readme_sha256,
                analysis.overall_evidence_confidence,
                analysis.summary_text,
                now,
                now,
            ),
        )
        snap_id = int(scur.lastrowid)

        for lang in analysis.languages:
            conn.execute(
                """
                INSERT INTO project_languages (snapshot_id, language, file_count, byte_count, loc_count, pct)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (snap_id, lang["language"], lang["file_count"], lang["byte_count"], lang["loc_count"], lang["pct"]),
            )

        for dep in analysis.dependencies:
            conn.execute(
                """
                INSERT INTO project_dependencies (
                    snapshot_id, name, canonical_name, version_spec, scope,
                    package_manager, manifest_rel_path, used_in_code, import_evidence_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    snap_id,
                    dep.name,
                    dep.canonical_name,
                    dep.version_spec,
                    dep.scope,
                    dep.package_manager,
                    dep.manifest_rel_path,
                    int(dep.used_in_code),
                    json.dumps(dep.import_evidence),
                ),
            )

        for te in analysis.test_evidence:
            conn.execute(
                """
                INSERT INTO project_test_evidence (snapshot_id, framework, category, file_rel_path, execution_status)
                VALUES (?, ?, ?, ?, 'not_executed_static_only');
                """,
                (snap_id, te.framework, te.category, te.file_rel_path),
            )

        for clm in analysis.readme_claims:
            conn.execute(
                """
                INSERT INTO project_readme_claims (
                    snapshot_id, claim_type, section_name, claim_text, extracted_keywords_json,
                    verification_status, confidence, evidence_summary, evidence_refs_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    snap_id,
                    clm.claim_type,
                    clm.section_name,
                    clm.claim_text,
                    json.dumps(clm.extracted_keywords),
                    clm.verification_status,
                    clm.confidence,
                    clm.evidence_summary,
                    json.dumps(clm.evidence_refs),
                ),
            )

        for ev in analysis.code_evidence[:200]:
            conn.execute(
                """
                INSERT INTO project_code_evidence (
                    snapshot_id, evidence_type, symbol_or_topic, file_rel_path,
                    symbol_name, line_start, line_end, explanation, confidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    snap_id,
                    ev.evidence_type,
                    ev.symbol_or_topic,
                    ev.file_rel_path,
                    ev.symbol_name,
                    ev.line_start,
                    ev.line_end,
                    ev.explanation,
                    ev.confidence,
                ),
            )

        # Store commit evidence cleanly (reusing GitHub API recent commits + shallow HEAD)
        api_commits = json.loads(repo["recent_commits_json"] or "[]")
        conn.execute("DELETE FROM project_commits WHERE repository_id = ?;", (repo_id,))
        seen_shas: set[str] = set()
        for c in api_commits:
            sha = str(c.get("sha") or "").strip()
            if sha and sha not in seen_shas:
                seen_shas.add(sha)
                conn.execute(
                    """
                    INSERT INTO project_commits (
                        repository_id, snapshot_id, commit_sha, commit_date, author_name,
                        author_login, message, source, is_shallow_history_only, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'github_api', 1, ?);
                    """,
                    (
                        repo_id,
                        snap_id,
                        sha,
                        c.get("date"),
                        c.get("author_name"),
                        c.get("author_login"),
                        str(c.get("message") or "")[:300],
                        now,
                    ),
                )
        if clone["head_commit_sha"] and str(clone["head_commit_sha"])[:12] not in seen_shas:
            conn.execute(
                """
                INSERT INTO project_commits (
                    repository_id, snapshot_id, commit_sha, commit_date, message,
                    source, is_shallow_history_only, created_at
                ) VALUES (?, ?, ?, ?, ?, 'shallow_clone_head', 1, ?);
                """,
                (
                    repo_id,
                    snap_id,
                    str(clone["head_commit_sha"])[:12],
                    clone["head_commit_date"],
                    str(clone["head_commit_message"] or "")[:300],
                    now,
                ),
            )

        # Upsert skill evidence suggestions cleanly WITHOUT auto-confirming or mutating Skills Matrix!
        for canon_k, info in analysis.detected_skill_candidates.items():
            matched_sk = conn.execute(
                "SELECT id FROM skills WHERE canonical_name = ?;",
                (normalize_canonical_name(info["display_name"]),),
            ).fetchone()
            conn.execute(
                """
                INSERT INTO project_skill_links (
                    repository_id, skill_id, skill_name, canonical_name, detected_from,
                    evidence_excerpt, evidence_file_path, user_confirmed, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(repository_id, canonical_name) DO UPDATE SET
                    skill_id = COALESCE(project_skill_links.skill_id, excluded.skill_id),
                    detected_from = excluded.detected_from,
                    evidence_excerpt = excluded.evidence_excerpt,
                    evidence_file_path = excluded.evidence_file_path,
                    updated_at = excluded.updated_at;
                """,
                (
                    repo_id,
                    int(matched_sk["id"]) if matched_sk is not None else None,
                    info["display_name"],
                    canon_k,
                    info["detected_from"],
                    info["excerpt"],
                    info["file"] or None,
                    now,
                    now,
                ),
            )

        conn.execute(
            "UPDATE github_repositories SET last_analyzed_at = ?, updated_at = ? WHERE id = ?;",
            (now, now, repo_id),
        )
        conn.execute(
            """
            INSERT INTO github_scan_runs (
                account_id, repository_id, run_kind, status, updated_count, started_at, finished_at
            ) VALUES (?, ?, 'analyze_repo', 'completed', 1, ?, ?);
            """,
            (repo["account_id"], repo_id, now, now),
        )

    return get_project_analysis_report(db, repo_id)


def get_project_analysis_report(
    db: DatabaseManager, repo_id: int, *, snapshot_id: int | None = None
) -> ProjectAnalysisReportResponse:
    with db.connection() as conn:
        repo = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        if repo is None:
            raise NotFoundError(f"GitHub repository {repo_id} was not found.")

        hist_rows = conn.execute(
            """
            SELECT * FROM project_analysis_snapshots
            WHERE repository_id = ?
            ORDER BY snapshot_version DESC;
            """,
            (repo_id,),
        ).fetchall()
        history = [_row_to_snapshot(r) for r in hist_rows]

        selected_row = None
        if snapshot_id is not None:
            selected_row = next((r for r in hist_rows if int(r["id"]) == snapshot_id), None)
            if selected_row is None:
                raise NotFoundError(f"Analysis snapshot {snapshot_id} not found for repository {repo_id}.")
        elif hist_rows:
            selected_row = hist_rows[0]

        languages: list[ProjectLanguageStatsResponse] = []
        dependencies: list[ProjectDependencyResponse] = []
        tests: list[ProjectTestEvidenceResponse] = []
        claims: list[ProjectReadmeClaimResponse] = []
        code_ev: list[ProjectCodeEvidenceResponse] = []

        if selected_row is not None:
            sid = int(selected_row["id"])
            languages = [
                ProjectLanguageStatsResponse(
                    language=r["language"],
                    file_count=r["file_count"],
                    byte_count=r["byte_count"],
                    loc_count=r["loc_count"],
                    pct=float(r["pct"]),
                )
                for r in conn.execute(
                    "SELECT * FROM project_languages WHERE snapshot_id = ? ORDER BY byte_count DESC;",
                    (sid,),
                ).fetchall()
            ]
            dependencies = [
                ProjectDependencyResponse(
                    id=r["id"],
                    name=r["name"],
                    canonical_name=r["canonical_name"],
                    version_spec=r["version_spec"],
                    scope=r["scope"],
                    package_manager=r["package_manager"],
                    manifest_rel_path=r["manifest_rel_path"],
                    used_in_code=bool(r["used_in_code"]),
                    import_evidence=decode_json_list(r["import_evidence_json"]),
                )
                for r in conn.execute(
                    "SELECT * FROM project_dependencies WHERE snapshot_id = ? ORDER BY used_in_code DESC, name ASC;",
                    (sid,),
                ).fetchall()
            ]
            tests = [
                ProjectTestEvidenceResponse(
                    id=r["id"],
                    framework=r["framework"],
                    category=r["category"],
                    file_rel_path=r["file_rel_path"],
                    execution_status=r["execution_status"],
                )
                for r in conn.execute(
                    "SELECT * FROM project_test_evidence WHERE snapshot_id = ? ORDER BY file_rel_path ASC;",
                    (sid,),
                ).fetchall()
            ]
            claims = [
                ProjectReadmeClaimResponse(
                    id=r["id"],
                    claim_type=r["claim_type"],
                    section_name=r["section_name"],
                    claim_text=r["claim_text"],
                    extracted_keywords=decode_json_list(r["extracted_keywords_json"]),
                    verification_status=r["verification_status"],
                    confidence=r["confidence"],
                    evidence_summary=r["evidence_summary"],
                    evidence_refs=json.loads(r["evidence_refs_json"] or "[]"),
                )
                for r in conn.execute(
                    "SELECT * FROM project_readme_claims WHERE snapshot_id = ? ORDER BY id ASC;",
                    (sid,),
                ).fetchall()
            ]
            code_ev = [
                ProjectCodeEvidenceResponse(
                    id=r["id"],
                    evidence_type=r["evidence_type"],
                    symbol_or_topic=r["symbol_or_topic"],
                    file_rel_path=r["file_rel_path"],
                    symbol_name=r["symbol_name"],
                    line_start=r["line_start"],
                    line_end=r["line_end"],
                    explanation=r["explanation"],
                    confidence=r["confidence"],
                )
                for r in conn.execute(
                    "SELECT * FROM project_code_evidence WHERE snapshot_id = ? ORDER BY id ASC;",
                    (sid,),
                ).fetchall()
            ]

        commits = [
            ProjectCommitResponse(
                commit_sha=r["commit_sha"],
                commit_date=r["commit_date"],
                author_name=r["author_name"],
                author_login=r["author_login"],
                message=r["message"],
                source=r["source"],
                is_shallow_history_only=bool(r["is_shallow_history_only"]),
            )
            for r in conn.execute(
                "SELECT * FROM project_commits WHERE repository_id = ? ORDER BY id ASC;",
                (repo_id,),
            ).fetchall()
        ]
        skills = [
            ProjectSkillSuggestionResponse(
                id=r["id"],
                repository_id=r["repository_id"],
                skill_id=r["skill_id"],
                skill_name=r["skill_name"],
                canonical_name=r["canonical_name"],
                detected_from=r["detected_from"],
                evidence_excerpt=r["evidence_excerpt"],
                evidence_file_path=r["evidence_file_path"],
                user_confirmed=bool(r["user_confirmed"]),
                skill_evidence_id=r["skill_evidence_id"],
                confirmed_at=r["confirmed_at"],
            )
            for r in conn.execute(
                "SELECT * FROM project_skill_links WHERE repository_id = ? ORDER BY user_confirmed DESC, skill_name ASC;",
                (repo_id,),
            ).fetchall()
        ]

        contrib_row = conn.execute(
            "SELECT * FROM project_contributions WHERE repository_id = ?;", (repo_id,)
        ).fetchone()
        contribution = (
            ProjectContributionResponse(
                id=contrib_row["id"],
                repository_id=repo_id,
                ownership_type=contrib_row["ownership_type"],
                user_role=contrib_row["user_role"],
                personal_responsibilities=decode_json_list(
                    contrib_row["personal_responsibilities_json"]
                ),
                implemented_features=decode_json_list(contrib_row["implemented_features_json"]),
                completion_status=contrib_row["completion_status"],
                verified_metrics_notes=contrib_row["verified_metrics_notes"],
                confirmed_at=contrib_row["confirmed_at"],
            )
            if contrib_row is not None
            else ProjectContributionResponse(repository_id=repo_id)
        )

    return ProjectAnalysisReportResponse(
        repository_id=repo_id,
        full_name=repo["full_name"],
        snapshot=_row_to_snapshot(selected_row) if selected_row is not None else None,
        history=history,
        languages=languages,
        dependencies=dependencies,
        test_evidence=tests,
        readme_claims=claims,
        code_evidence=code_ev,
        commits=commits,
        skill_suggestions=skills,
        contribution=contribution,
    )


def confirm_project_skill_link(
    db: DatabaseManager,
    repo_id: int,
    link_id: int,
    payload: ProjectSkillConfirmRequest,
) -> ProjectSkillSuggestionResponse:
    """Explicitly confirm a repository skill suggestion and record 'project' evidence in Skills Matrix."""
    now = utc_now_iso()
    with db.transaction() as conn:
        repo = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        if repo is None:
            raise NotFoundError(f"GitHub repository {repo_id} was not found.")
        link = conn.execute(
            "SELECT * FROM project_skill_links WHERE id = ? AND repository_id = ?;",
            (link_id, repo_id),
        ).fetchone()
        if link is None:
            raise NotFoundError(f"Project skill suggestion {link_id} was not found.")

        if not payload.confirm:
            ev_id = link["skill_evidence_id"]
            conn.execute(
                "UPDATE project_skill_links SET user_confirmed = 0, skill_evidence_id = NULL, confirmed_at = NULL, updated_at = ? WHERE id = ?;",
                (now, link_id),
            )
            if ev_id is not None:
                conn.execute("DELETE FROM skill_evidence WHERE id = ?;", (ev_id,))
        else:
            skill_id = payload.target_skill_id or link["skill_id"]
            canon = normalize_canonical_name(link["skill_name"])
            if skill_id is None:
                ex = conn.execute("SELECT id FROM skills WHERE canonical_name = ?;", (canon,)).fetchone()
                if ex is not None:
                    skill_id = int(ex["id"])
                else:
                    scur = conn.execute(
                        """
                        INSERT INTO skills (
                            canonical_name, display_name, category, proficiency_level,
                            experience_months, is_core_target_skill, created_at, updated_at
                        ) VALUES (?, ?, 'tool', 'L1', NULL, 0, ?, ?);
                        """,
                        (canon, link["skill_name"], now, now),
                    )
                    skill_id = int(scur.lastrowid)

            ev_status = "verified" if link["detected_from"] in {"ast_import", "both"} else "user_declared"
            ev_cur = conn.execute(
                """
                INSERT INTO skill_evidence (
                    skill_id, evidence_type, title, reference_url_or_path, source_excerpt,
                    verification_status, verified_at, created_at, updated_at
                ) VALUES (?, 'project', ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    skill_id,
                    f"GitHub Project: {repo['full_name']}",
                    repo["html_url"],
                    link["evidence_excerpt"],
                    ev_status,
                    now if ev_status == "verified" else None,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE project_skill_links
                SET skill_id = ?, user_confirmed = 1, skill_evidence_id = ?, confirmed_at = ?, updated_at = ?
                WHERE id = ?;
                """,
                (skill_id, int(ev_cur.lastrowid), now, now, link_id),
            )

        updated = conn.execute(
            "SELECT * FROM project_skill_links WHERE id = ?;", (link_id,)
        ).fetchone()
        assert updated is not None
        return ProjectSkillSuggestionResponse(
            id=updated["id"],
            repository_id=updated["repository_id"],
            skill_id=updated["skill_id"],
            skill_name=updated["skill_name"],
            canonical_name=updated["canonical_name"],
            detected_from=updated["detected_from"],
            evidence_excerpt=updated["evidence_excerpt"],
            evidence_file_path=updated["evidence_file_path"],
            user_confirmed=bool(updated["user_confirmed"]),
            skill_evidence_id=updated["skill_evidence_id"],
            confirmed_at=updated["confirmed_at"],
        )


def upsert_project_contribution(
    db: DatabaseManager, repo_id: int, payload: ProjectContributionUpsert
) -> ProjectContributionResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        repo = conn.execute("SELECT id FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        if repo is None:
            raise NotFoundError(f"GitHub repository {repo_id} was not found.")
        conn.execute(
            """
            INSERT INTO project_contributions (
                repository_id, ownership_type, user_role,
                personal_responsibilities_json, implemented_features_json,
                completion_status, verified_metrics_notes,
                confirmed_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(repository_id) DO UPDATE SET
                ownership_type = excluded.ownership_type,
                user_role = excluded.user_role,
                personal_responsibilities_json = excluded.personal_responsibilities_json,
                implemented_features_json = excluded.implemented_features_json,
                completion_status = excluded.completion_status,
                verified_metrics_notes = excluded.verified_metrics_notes,
                confirmed_at = excluded.confirmed_at,
                updated_at = excluded.updated_at;
            """,
            (
                repo_id,
                payload.ownership_type,
                payload.user_role,
                json.dumps(payload.personal_responsibilities, ensure_ascii=False),
                json.dumps(payload.implemented_features, ensure_ascii=False),
                payload.completion_status,
                payload.verified_metrics_notes,
                now,
                now,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM project_contributions WHERE repository_id = ?;", (repo_id,)
        ).fetchone()
        assert row is not None
        return ProjectContributionResponse(
            id=row["id"],
            repository_id=repo_id,
            ownership_type=row["ownership_type"],
            user_role=row["user_role"],
            personal_responsibilities=decode_json_list(row["personal_responsibilities_json"]),
            implemented_features=decode_json_list(row["implemented_features_json"]),
            completion_status=row["completion_status"],
            verified_metrics_notes=row["verified_metrics_notes"],
            confirmed_at=row["confirmed_at"],
        )
