"""P9.02 Interactive 1-Question-at-a-Time Mock Interviewer Service & Question Selection Engine."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import clean_optional_str, decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.mock_interviews import (
    DifficultyLevel,
    InterviewMode,
    InterviewStyle,
    MockInterviewAnswerResponse,
    MockInterviewAnswerRevisionResponse,
    MockInterviewAuditLogResponse,
    MockInterviewQuestionPublicResponse,
    MockInterviewReviseAnswerRequest,
    MockInterviewSessionDetailResponse,
    MockInterviewSessionSummaryResponse,
    MockInterviewStartRequest,
    MockInterviewSubmitAnswerRequest,
    QuestionBankCreateRequest,
    QuestionBankItemResponse,
    QuestionBankUpdateRequest,
    QuestionCategory,
)
from app.services.interview_question_bank import ensure_curated_question_bank_seeded

_MODE_TO_CATEGORY: dict[str, str] = {
    "technical_fundamentals": "technical",
    "dsa": "dsa",
    "python": "python",
    "sql": "sql",
    "ml": "ml",
    "hr_behavioral": "hr",
}

_DEFAULT_MIXED_CATEGORIES: tuple[QuestionCategory, ...] = (
    "dsa",
    "python",
    "sql",
    "ml",
    "technical",
)

_DIFFICULTY_ORDER: dict[str, int] = {
    "beginner": 0,
    "intermediate": 1,
    "advanced": 2,
}

_STYLE_CUES: dict[InterviewStyle, str] = {
    "supportive": (
        "Take a structured breath first: explain core intuition cleanly before covering edge cases and trade-offs."
    ),
    "professional": (
        "Respond clearly and concisely as in a live engineering loop, justifying key design choices and bounds."
    ),
    "challenging": (
        "Be rigorous: defend exact invariants, asymptotic or query-plan behavior, failure modes, and hard edge cases."
    ),
}


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _append_audit(
    conn: sqlite3.Connection,
    *,
    session_id: int,
    action: str,
    session_question_id: int | None = None,
    actor: str = "user",
    details: dict[str, Any] | None = None,
    now: str | None = None,
) -> None:
    ts = now or utc_now_iso()
    conn.execute(
        """
        INSERT INTO mock_interview_audit_logs (
            session_id, session_question_id, action, actor, details_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?);
        """,
        (
            session_id,
            session_question_id,
            action,
            actor,
            json.dumps(details or {}, ensure_ascii=False),
            ts,
        ),
    )


def _row_to_bank_item(row: sqlite3.Row) -> QuestionBankItemResponse:
    ideal_raw = json.loads(row["ideal_answer_payload_json"] or "{}")
    return QuestionBankItemResponse(
        id=int(row["id"]),
        question_key=row["question_key"],
        version_number=int(row["version_number"]),
        category=row["category"],
        topic=row["topic"],
        canonical_skill_key=row["canonical_skill_key"],
        difficulty=row["difficulty"],
        question_type=row["question_type"],
        expected_answer_format=row["expected_answer_format"],
        question_text=row["question_text"],
        constraints_text=row["constraints_text"],
        provenance=row["provenance"],
        skill_tags=decode_json_list(row["skill_tags_json"]),
        has_reference_answer=bool(ideal_raw),
        is_active=bool(row["is_active"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def list_question_bank(
    db: DatabaseManager,
    *,
    category: QuestionCategory | None = None,
    difficulty: DifficultyLevel | None = None,
    active_only: bool = True,
    search: str | None = None,
) -> list[QuestionBankItemResponse]:
    """List reusable interview bank items without exposing reference answers prematurely."""
    ensure_curated_question_bank_seeded(db)
    clauses: list[str] = []
    params: list[Any] = []
    if active_only:
        clauses.append("is_active = 1")
    if category is not None:
        clauses.append("category = ?")
        params.append(category)
    if difficulty is not None:
        clauses.append("difficulty = ?")
        params.append(difficulty)
    if search and search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(question_text LIKE ? OR topic LIKE ? OR COALESCE(canonical_skill_key, '') LIKE ?)")
        params.extend([like, like, like])
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db.connection() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM interview_question_bank
            {where_sql}
            ORDER BY category ASC, difficulty ASC, id ASC;
            """,
            tuple(params),
        ).fetchall()
        return [_row_to_bank_item(r) for r in rows]


def create_bank_question(
    db: DatabaseManager, payload: QuestionBankCreateRequest
) -> QuestionBankItemResponse:
    """Create a custom versioned interview bank question."""
    ensure_curated_question_bank_seeded(db)
    now = utc_now_iso()
    base_key = clean_optional_str(payload.question_key) or (
        f"custom_{payload.category}_{_slugify(payload.topic)[:32]}"
    )
    key_slug = _slugify(base_key)
    if not key_slug:
        raise BadRequestError("Valid question_key or topic is required.")
    with db.transaction() as conn:
        ver_row = conn.execute(
            "SELECT COALESCE(MAX(version_number), 0) AS max_v FROM interview_question_bank WHERE question_key = ?;",
            (key_slug,),
        ).fetchone()
        next_ver = int(ver_row["max_v"]) + 1 if ver_row else 1
        cur = conn.execute(
            """
            INSERT INTO interview_question_bank (
                question_key, version_number, category, topic, canonical_skill_key,
                difficulty, question_type, expected_answer_format,
                question_text, constraints_text, key_concepts_json, common_mistakes_json,
                ideal_answer_payload_json, provenance, skill_tags_json, is_active,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'user_custom', ?, 1, ?, ?);
            """,
            (
                key_slug,
                next_ver,
                payload.category,
                payload.topic.strip(),
                clean_optional_str(payload.canonical_skill_key),
                payload.difficulty,
                payload.question_type,
                payload.expected_answer_format,
                payload.question_text.strip(),
                clean_optional_str(payload.constraints_text),
                json.dumps(payload.key_concepts, ensure_ascii=False),
                json.dumps(payload.common_mistakes, ensure_ascii=False),
                json.dumps(payload.ideal_answer_payload, ensure_ascii=False),
                json.dumps(payload.skill_tags, ensure_ascii=False),
                now,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM interview_question_bank WHERE id = ?;", (int(cur.lastrowid),)
        ).fetchone()
        assert row is not None
        return _row_to_bank_item(row)


def update_bank_question(
    db: DatabaseManager, question_id: int, payload: QuestionBankUpdateRequest
) -> QuestionBankItemResponse:
    ensure_curated_question_bank_seeded(db)
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM interview_question_bank WHERE id = ?;", (question_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Question bank item {question_id} was not found.")
        updates: dict[str, Any] = {"updated_at": now}
        if payload.topic is not None:
            updates["topic"] = payload.topic.strip()
        if payload.difficulty is not None:
            updates["difficulty"] = payload.difficulty
        if payload.question_text is not None:
            updates["question_text"] = payload.question_text.strip()
            updates["version_number"] = int(row["version_number"]) + 1
        if payload.constraints_text is not None:
            updates["constraints_text"] = clean_optional_str(payload.constraints_text)
        if payload.key_concepts is not None:
            updates["key_concepts_json"] = json.dumps(payload.key_concepts, ensure_ascii=False)
        if payload.common_mistakes is not None:
            updates["common_mistakes_json"] = json.dumps(payload.common_mistakes, ensure_ascii=False)
        if payload.ideal_answer_payload is not None:
            updates["ideal_answer_payload_json"] = json.dumps(
                payload.ideal_answer_payload, ensure_ascii=False
            )
        if payload.is_active is not None:
            updates["is_active"] = 1 if payload.is_active else 0
        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE interview_question_bank SET {set_sql} WHERE id = ?;",
            (*updates.values(), question_id),
        )
        updated = conn.execute(
            "SELECT * FROM interview_question_bank WHERE id = ?;", (question_id,)
        ).fetchone()
        assert updated is not None
        return _row_to_bank_item(updated)


def _load_job_and_gap_priority_keys(
    conn: sqlite3.Connection, job_id: int | None
) -> tuple[dict[str, Any] | None, set[str], set[str]]:
    """Collect normalized skill requirements & unresolved skill gaps for job-aware question prioritization."""
    job_meta: dict[str, Any] | None = None
    priority_keys: set[str] = set()
    gap_keys: set[str] = set()

    if job_id is not None:
        jrow = conn.execute(
            """
            SELECT j.id, j.title, c.name AS company_name
            FROM jobs j
            LEFT JOIN companies c ON c.id = j.company_id
            WHERE j.id = ?;
            """,
            (job_id,),
        ).fetchone()
        if jrow is None:
            raise NotFoundError(f"Target job {job_id} was not found.")
        job_meta = {
            "job_id": int(jrow["id"]),
            "job_title": jrow["title"],
            "company_name": jrow["company_name"],
        }
        req_rows = conn.execute(
            "SELECT normalized_key, display_label FROM job_requirements WHERE job_id = ?;",
            (job_id,),
        ).fetchall()
        for rr in req_rows:
            if rr["normalized_key"]:
                priority_keys.add(str(rr["normalized_key"]).lower())
            if rr["display_label"]:
                priority_keys.add(_slugify(str(rr["display_label"])))

    # Reuse latest Phase 8 skill gap snapshot if present
    latest_run = conn.execute(
        "SELECT id FROM skill_gap_aggregation_runs ORDER BY id DESC LIMIT 1;"
    ).fetchone()
    if latest_run is not None:
        gap_rows = conn.execute(
            """
            SELECT canonical_key, display_name, contributing_jobs_json
            FROM skill_gap_items
            WHERE gap_run_id = ?
              AND gap_classification IN ('missing_skill', 'insufficient_proficiency', 'insufficient_evidence');
            """,
            (int(latest_run["id"]),),
        ).fetchall()
        for gr in gap_rows:
            ck = str(gr["canonical_key"]).lower()
            if job_id is None:
                gap_keys.add(ck)
            else:
                contribs = json.loads(gr["contributing_jobs_json"] or "[]")
                if any(int(c.get("job_id") or 0) == job_id for c in contribs):
                    gap_keys.add(ck)
                    priority_keys.add(ck)

    return job_meta, priority_keys, gap_keys


def _build_project_deep_dive_candidates(
    conn: sqlite3.Connection,
    *,
    repository_id: int | None,
    deep_dive_id: int | None,
) -> tuple[list[dict[str, Any]], int, int | None, str, str | None]:
    """Reuse approved (or latest reviewed/draft) P9.01 project deep-dive Q&As without inventing facts."""
    dd_row: sqlite3.Row | None = None
    if deep_dive_id is not None:
        dd_row = conn.execute(
            """
            SELECT dd.*, r.name AS repo_name
            FROM project_deep_dives dd
            JOIN github_repositories r ON r.id = dd.repository_id
            WHERE dd.id = ?;
            """,
            (deep_dive_id,),
        ).fetchone()
        if dd_row is None:
            raise NotFoundError(f"Project deep-dive {deep_dive_id} was not found.")
    elif repository_id is not None:
        rrow = conn.execute(
            "SELECT id, name FROM github_repositories WHERE id = ?;", (repository_id,)
        ).fetchone()
        if rrow is None:
            raise NotFoundError(f"GitHub repository {repository_id} was not found.")
        dd_row = conn.execute(
            """
            SELECT dd.*, r.name AS repo_name
            FROM project_deep_dives dd
            JOIN github_repositories r ON r.id = dd.repository_id
            WHERE dd.repository_id = ? AND dd.status IN ('approved', 'reviewed', 'draft')
            ORDER BY CASE dd.status WHEN 'approved' THEN 0 WHEN 'reviewed' THEN 1 ELSE 2 END,
                     dd.version_number DESC
            LIMIT 1;
            """,
            (repository_id,),
        ).fetchone()
    else:
        dd_row = conn.execute(
            """
            SELECT dd.*, r.name AS repo_name
            FROM project_deep_dives dd
            JOIN github_repositories r ON r.id = dd.repository_id
            WHERE dd.status IN ('approved', 'reviewed', 'draft')
            ORDER BY CASE dd.status WHEN 'approved' THEN 0 WHEN 'reviewed' THEN 1 ELSE 2 END,
                     dd.updated_at DESC, dd.id DESC
            LIMIT 1;
            """
        ).fetchone()

    if dd_row is None:
        raise BadRequestError(
            "No P9.01 Project Deep-Dive exists for the selected repository yet. "
            "Generate a Project Deep-Dive first (or switch to any of the other 7 standalone interview modes)."
        )

    eff_repo_id = int(dd_row["repository_id"])
    eff_dd_id = int(dd_row["id"])
    repo_name = str(dd_row["repo_name"])
    dd_status = str(dd_row["status"])
    warning_note = (
        None
        if dd_status == "approved"
        else f"Using P9.01 deep-dive v{dd_row['version_number']} (status: '{dd_status}'; approve deep-dive after confirming details)."
    )

    q_rows = conn.execute(
        """
        SELECT * FROM project_deep_dive_questions
        WHERE deep_dive_id = ?
        ORDER BY CASE WHEN evidence_status IN ('verified', 'user_confirmed') THEN 0 ELSE 1 END,
                 CASE question_kind WHEN 'tradeoff' THEN 0 ELSE 1 END,
                 question_order ASC;
        """,
        (eff_dd_id,),
    ).fetchall()

    candidates: list[dict[str, Any]] = []
    # Core 2-minute walkthrough defense question grounded in P9.01 evidence
    candidates.append(
        {
            "bank_question_id": None,
            "deep_dive_question_id": None,
            "question_version": int(dd_row["version_number"]),
            "category": "project_deep_dive",
            "topic": f"{repo_name}: Architecture & Pitch Defense",
            "canonical_skill_key": "system_design",
            "difficulty": "intermediate",
            "question_type": "project_defense",
            "expected_answer_format": "structured_technical",
            "question_text": (
                f"Walk me through your `{repo_name}` project cleanly in about 2 minutes: explain the problem it solves, "
                "the core components in its verified architecture, and one concrete engineering decision you personally made."
            ),
            "constraints_text": "Stick strictly to implemented components, verified dependencies, and genuine outcomes.",
            "selection_reason": f"P9.01 deep-dive v{dd_row['version_number']} ({dd_status}) core defense for {repo_name}",
            "key_concepts": [
                "clear problem statement and user workflow",
                "accurate component architecture and data boundaries",
                "honest personal contribution without overclaiming",
            ],
            "common_mistakes": [
                "Mentioning technologies in README that were never actually wired in code",
                "Reciting vague buzzwords without explaining data flow",
            ],
            "ideal_answer_payload": {
                "summary": dd_row["edited_pitch_2m"] or dd_row["generated_pitch_2m"],
                "architecture_excerpt": (dd_row["edited_architecture_md"] or dd_row["generated_architecture_md"])[:800],
                "provenance_note": f"Grounded strictly in P9.01 Deep-Dive v{dd_row['version_number']} ({dd_status}).",
            },
            "_score": 85.0,
        }
    )

    for qr in q_rows:
        concise = clean_optional_str(qr["edited_concise_answer"]) or clean_optional_str(
            qr["generated_concise_answer"]
        )
        ev_refs = json.loads(qr["evidence_refs_json"] or "[]")
        follow_ups = json.loads(qr["follow_up_questions_json"] or "[]")
        has_grounding = bool(concise) or qr["evidence_status"] in {"verified", "user_confirmed"}
        concepts = []
        if qr["technical_reasoning"]:
            concepts.append(str(qr["technical_reasoning"]))
        if qr["tradeoff_explanation"]:
            concepts.append(str(qr["tradeoff_explanation"]))
        if qr["caveat_or_limitation"]:
            concepts.append(f"Acknowledge limitation: {qr['caveat_or_limitation']}")
        if not concepts:
            concepts = [
                f"Honest explanation of {qr['category']} decision in {repo_name}",
                "Explicitly distinguish implemented reality vs unverified assumptions",
            ]
        q_text = str(qr["question_text"])
        if qr["evidence_status"] == "needs_user_confirmation":
            q_text = (
                f"{q_text} (Note: Explain what was actually implemented or clarify gaps honestly without guessing.)"
            )
        candidates.append(
            {
                "bank_question_id": None,
                "deep_dive_question_id": int(qr["id"]),
                "question_version": int(dd_row["version_number"]),
                "category": "project_deep_dive",
                "topic": f"{repo_name}: {qr['category']}",
                "canonical_skill_key": "system_design",
                "difficulty": "intermediate" if qr["question_kind"] == "tradeoff" else "advanced",
                "question_type": "project_defense",
                "expected_answer_format": "structured_technical",
                "question_text": q_text,
                "constraints_text": (
                    f"Evidence status: {qr['evidence_status']}. "
                    "Ground examples strictly in observed project structure or explicitly flag missing facts."
                ),
                "selection_reason": (
                    f"Reused P9.01 {qr['question_kind']} question ({qr['evidence_status']}) from deep-dive v{dd_row['version_number']}"
                ),
                "key_concepts": concepts[:5],
                "common_mistakes": [
                    "Claiming unimplemented metrics or components",
                    "Ignoring trade-offs or failure limitations",
                ],
                "ideal_answer_payload": {
                    "summary": concise or (
                        qr["missing_info_prompt"]
                        or "Insufficient repository artifact to pre-fill answer; give an honest engineering explanation referencing only verified files."
                    ),
                    "technical_reasoning": qr["technical_reasoning"],
                    "tradeoff_explanation": qr["tradeoff_explanation"],
                    "caveat_or_limitation": qr["caveat_or_limitation"],
                    "follow_up_questions": follow_ups,
                    "evidence_refs": ev_refs,
                    "evidence_status": qr["evidence_status"],
                },
                "_score": 78.0 if has_grounding else 45.0,
            }
        )

    return candidates, eff_repo_id, eff_dd_id, repo_name, warning_note


def _score_bank_row(
    row: sqlite3.Row,
    *,
    target_diff: DifficultyLevel,
    focus_norm: set[str],
    priority_keys: set[str],
    gap_keys: set[str],
) -> tuple[float, str]:
    score = 10.0
    reasons: list[str] = []

    diff_delta = abs(_DIFFICULTY_ORDER[row["difficulty"]] - _DIFFICULTY_ORDER[target_diff])
    if diff_delta == 0:
        score += 50.0
        reasons.append(f"exact {target_diff} difficulty")
    elif diff_delta == 1:
        score += 18.0
        reasons.append(f"adjacent {row['difficulty']} difficulty fallback")
    else:
        score += 4.0
        reasons.append(f"{row['difficulty']} difficulty fallback")

    canon = (row["canonical_skill_key"] or "").lower()
    topic_low = (row["topic"] or "").lower()
    tags = {str(t).lower() for t in decode_json_list(row["skill_tags_json"])}

    if focus_norm:
        if (
            canon in focus_norm
            or any(f in topic_low or f in canon for f in focus_norm)
            or bool(tags & focus_norm)
        ):
            score += 40.0
            reasons.append("matched focus topic")

    if priority_keys and (canon in priority_keys or bool(tags & priority_keys)):
        score += 30.0
        reasons.append("aligned with job requirements")

    if gap_keys and (canon in gap_keys or bool(tags & gap_keys)):
        score += 22.0
        reasons.append("targets Phase 8 skill gap")

    return score, "; ".join(reasons)


def _select_questions_for_session(
    conn: sqlite3.Connection,
    payload: MockInterviewStartRequest,
) -> tuple[list[dict[str, Any]], dict[str, Any], int | None, int | None]:
    job_meta, priority_keys, gap_keys = _load_job_and_gap_priority_keys(conn, payload.job_id)
    focus_norm = {
        _slugify(t) for t in payload.focus_topics if t and t.strip()
    } | {t.strip().lower() for t in payload.focus_topics if t and t.strip()}

    warnings: list[str] = []
    used_repo_id = payload.repository_id
    used_dd_id = payload.deep_dive_id

    if payload.mode == "project_deep_dive":
        candidates, eff_repo, eff_dd, repo_name, dd_warn = _build_project_deep_dive_candidates(
            conn, repository_id=payload.repository_id, deep_dive_id=payload.deep_dive_id
        )
        used_repo_id = eff_repo
        used_dd_id = eff_dd
        if dd_warn:
            warnings.append(dd_warn)
        candidates.sort(key=lambda item: (-item["_score"], item["topic"]))
        selected = candidates[: payload.question_count]
        summary = {
            "mode": payload.mode,
            "repository_id": eff_repo,
            "repository_name": repo_name,
            "deep_dive_id": eff_dd,
            "job_context": job_meta,
            "warnings": warnings,
        }
        return selected, summary, used_repo_id, used_dd_id

    # Standard modes + mixed_technical
    if payload.mode == "mixed_technical":
        cats = list(dict.fromkeys(payload.mixed_categories)) or list(_DEFAULT_MIXED_CATEGORIES)
        # Disallow raw mixed empty & validate
        if not cats:
            cats = list(_DEFAULT_MIXED_CATEGORIES)
    else:
        cats = [_MODE_TO_CATEGORY[payload.mode]]

    placeholders = ",".join("?" for _ in cats)
    bank_rows = conn.execute(
        f"""
        SELECT * FROM interview_question_bank
        WHERE is_active = 1 AND category IN ({placeholders})
        ORDER BY id ASC;
        """,
        tuple(cats),
    ).fetchall()

    by_cat: dict[str, list[dict[str, Any]]] = {c: [] for c in cats}
    for r in bank_rows:
        sc, rsn = _score_bank_row(
            r,
            target_diff=payload.difficulty,
            focus_norm=focus_norm,
            priority_keys=priority_keys,
            gap_keys=gap_keys,
        )
        by_cat[str(r["category"])].append(
            {
                "bank_question_id": int(r["id"]),
                "deep_dive_question_id": None,
                "question_version": int(r["version_number"]),
                "category": r["category"],
                "topic": r["topic"],
                "canonical_skill_key": r["canonical_skill_key"],
                "difficulty": r["difficulty"],
                "question_type": r["question_type"],
                "expected_answer_format": r["expected_answer_format"],
                "question_text": r["question_text"],
                "constraints_text": r["constraints_text"],
                "selection_reason": rsn,
                "key_concepts": decode_json_list(r["key_concepts_json"]),
                "common_mistakes": decode_json_list(r["common_mistakes_json"]),
                "ideal_answer_payload": json.loads(r["ideal_answer_payload_json"] or "{}"),
                "_score": sc,
            }
        )

    for c in by_cat:
        by_cat[c].sort(key=lambda item: (-item["_score"], item["bank_question_id"] or 0))

    # Optionally include 1 verified P9.01 project defense question inside mixed_technical when requested
    if payload.mode == "mixed_technical" and (
        payload.deep_dive_id is not None or payload.repository_id is not None
    ):
        try:
            dd_cands, eff_repo, eff_dd, _, dd_warn = _build_project_deep_dive_candidates(
                conn, repository_id=payload.repository_id, deep_dive_id=payload.deep_dive_id
            )
            used_repo_id = eff_repo
            used_dd_id = eff_dd
            if dd_warn:
                warnings.append(dd_warn)
            if dd_cands:
                by_cat["project_deep_dive"] = dd_cands[:2]
                cats.append("project_deep_dive")
        except (BadRequestError, NotFoundError) as exc:
            warnings.append(str(exc))

    # Round-robin balanced pick across categories without repeats
    selected: list[dict[str, Any]] = []
    seen_bank_ids: set[int] = set()
    indices: dict[str, int] = {c: 0 for c in cats}
    while len(selected) < payload.question_count:
        progressed = False
        for c in cats:
            pool = by_cat.get(c, [])
            while indices[c] < len(pool):
                cand = pool[indices[c]]
                indices[c] += 1
                bid = cand.get("bank_question_id")
                if bid is not None and bid in seen_bank_ids:
                    continue
                if bid is not None:
                    seen_bank_ids.add(bid)
                selected.append(cand)
                progressed = True
                break
            if len(selected) >= payload.question_count:
                break
        if not progressed:
            break

    if not selected:
        raise BadRequestError("No active questions matched the requested interview configuration.")
    if len(selected) < payload.question_count:
        warnings.append(
            f"Requested {payload.question_count} questions, found {len(selected)} unique active bank questions matching selected mode/categories."
        )

    summary = {
        "mode": payload.mode,
        "categories_used": sorted({s["category"] for s in selected}),
        "category_counts": {
            cat: sum(1 for s in selected if s["category"] == cat)
            for cat in dict.fromkeys(s["category"] for s in selected)
        },
        "job_context": job_meta,
        "prioritized_gap_keys": sorted(gap_keys),
        "warnings": warnings,
    }
    return selected, summary, used_repo_id, used_dd_id


def _hydrate_answer(conn: sqlite3.Connection, sq_id: int) -> MockInterviewAnswerResponse | None:
    arow = conn.execute(
        "SELECT * FROM mock_interview_answers WHERE session_question_id = ?;",
        (sq_id,),
    ).fetchone()
    if arow is None:
        return None
    rev_rows = conn.execute(
        """
        SELECT * FROM mock_interview_answer_revisions
        WHERE answer_id = ?
        ORDER BY revision_number ASC;
        """,
        (int(arow["id"]),),
    ).fetchall()
    return MockInterviewAnswerResponse(
        id=int(arow["id"]),
        session_id=int(arow["session_id"]),
        session_question_id=int(arow["session_question_id"]),
        original_answer_text=arow["original_answer_text"],
        current_answer_text=arow["current_answer_text"],
        answer_format=arow["answer_format"],
        user_notes=arow["user_notes"],
        revision_count=int(arow["revision_count"]),
        revisions=[
            MockInterviewAnswerRevisionResponse(
                id=int(rr["id"]),
                revision_number=int(rr["revision_number"]),
                answer_text=rr["answer_text"],
                revision_reason=rr["revision_reason"],
                created_at=rr["created_at"],
            )
            for rr in rev_rows
        ],
        submitted_at=arow["submitted_at"],
        updated_at=arow["updated_at"],
    )


def _hydrate_public_question(
    conn: sqlite3.Connection, row: sqlite3.Row, style: InterviewStyle
) -> MockInterviewQuestionPublicResponse:
    """Serialize question WITHOUT any reference answer, key concepts, or unpresented metadata."""
    sq_id = int(row["id"])
    ans = _hydrate_answer(conn, sq_id)
    eval_resp = None
    if row["state"] == "answered":
        erow = conn.execute(
            "SELECT * FROM mock_interview_evaluations WHERE session_question_id = ?;",
            (sq_id,),
        ).fetchone()
        if erow is not None:
            from app.services import interview_evaluation_service

            eval_resp = interview_evaluation_service._row_to_evaluation_response(conn, erow, row)
    return MockInterviewQuestionPublicResponse(
        id=sq_id,
        session_id=int(row["session_id"]),
        question_order=int(row["question_order"]),
        category=row["category"],
        topic=row["topic"],
        canonical_skill_key=row["canonical_skill_key"],
        difficulty=row["difficulty"],
        question_type=row["question_type"],
        expected_answer_format=row["expected_answer_format"],
        question_text=row["question_text"],
        constraints_text=row["constraints_text"],
        selection_reason=row["selection_reason"],
        style_cue=_STYLE_CUES[style],
        state=row["state"],
        presented_at=row["presented_at"],
        answered_at=row["answered_at"],
        skipped_at=row["skipped_at"],
        answer=ans,
        evaluation=eval_resp,
    )


def _session_counts(conn: sqlite3.Connection, session_id: int) -> tuple[int, int]:
    row = conn.execute(
        """
        SELECT
            SUM(CASE WHEN state = 'answered' THEN 1 ELSE 0 END) AS answered_cnt,
            SUM(CASE WHEN state = 'skipped' AND presented_at IS NOT NULL THEN 1 ELSE 0 END) AS skipped_cnt
        FROM mock_interview_session_questions
        WHERE session_id = ?;
        """,
        (session_id,),
    ).fetchone()
    if row is None:
        return 0, 0
    return int(row["answered_cnt"] or 0), int(row["skipped_cnt"] or 0)


def _hydrate_session_summary(
    conn: sqlite3.Connection, srow: sqlite3.Row
) -> MockInterviewSessionSummaryResponse:
    answered_cnt, skipped_cnt = _session_counts(conn, int(srow["id"]))
    j_title = None
    c_name = None
    if srow["job_id"] is not None:
        jrow = conn.execute(
            """
            SELECT j.title, c.name AS company_name
            FROM jobs j
            LEFT JOIN companies c ON c.id = j.company_id
            WHERE j.id = ?;
            """,
            (int(srow["job_id"]),),
        ).fetchone()
        if jrow:
            j_title = jrow["title"]
            c_name = jrow["company_name"]
    r_name = None
    if srow["repository_id"] is not None:
        rrow = conn.execute(
            "SELECT name FROM github_repositories WHERE id = ?;", (int(srow["repository_id"]),)
        ).fetchone()
        if rrow:
            r_name = rrow["name"]
    eval_stats = conn.execute(
        """
        SELECT COUNT(*) AS eval_cnt, AVG(overall_score_pct) AS avg_pct
        FROM mock_interview_evaluations
        WHERE session_id = ?
          AND evaluation_source != 'not_evaluated'
          AND overall_score_pct IS NOT NULL;
        """,
        (int(srow["id"]),),
    ).fetchone()
    src_rows = conn.execute(
        """
        SELECT DISTINCT evaluation_source
        FROM mock_interview_evaluations
        WHERE session_id = ? AND evaluation_source != 'not_evaluated';
        """,
        (int(srow["id"]),),
    ).fetchall()
    eval_cnt = int(eval_stats["eval_cnt"] or 0) if eval_stats else 0
    avg_pct = (
        round(float(eval_stats["avg_pct"]), 2)
        if eval_stats and eval_stats["avg_pct"] is not None
        else None
    )
    return MockInterviewSessionSummaryResponse(
        id=int(srow["id"]),
        mode=srow["mode"],
        difficulty=srow["difficulty"],
        style=srow["style"],
        status=srow["status"],
        requested_question_count=int(srow["requested_question_count"]),
        actual_question_count=int(srow["actual_question_count"]),
        answered_count=answered_cnt,
        skipped_count=skipped_cnt,
        current_question_order=int(srow["current_question_order"]),
        job_id=srow["job_id"],
        job_title=j_title,
        company_name=c_name,
        repository_id=srow["repository_id"],
        repository_name=r_name,
        deep_dive_id=srow["deep_dive_id"],
        focus_topics=decode_json_list(srow["focus_topics_json"]),
        mixed_categories=decode_json_list(srow["mixed_categories_json"]),
        started_at=srow["started_at"],
        paused_at=srow["paused_at"],
        completed_at=srow["completed_at"],
        abandoned_at=srow["abandoned_at"],
        updated_at=srow["updated_at"],
        evaluated_count=eval_cnt,
        avg_score_pct=avg_pct,
        evaluation_sources_used=[r["evaluation_source"] for r in src_rows],
    )


def _hydrate_session_detail(
    conn: sqlite3.Connection, session_id: int
) -> MockInterviewSessionDetailResponse:
    srow = conn.execute(
        "SELECT * FROM mock_interview_sessions WHERE id = ?;", (session_id,)
    ).fetchone()
    if srow is None:
        raise NotFoundError(f"Mock interview session {session_id} was not found.")
    summary = _hydrate_session_summary(conn, srow)
    style: InterviewStyle = srow["style"]

    # STRICT 1-question-at-a-time invariant:
    # NEVER query or emit state='pending' rows, or unpresented rows!
    active_row = None
    if srow["status"] in {"in_progress", "paused"}:
        active_row = conn.execute(
            """
            SELECT * FROM mock_interview_session_questions
            WHERE session_id = ? AND state = 'active'
            ORDER BY question_order ASC LIMIT 1;
            """,
            (session_id,),
        ).fetchone()

    completed_rows = conn.execute(
        """
        SELECT * FROM mock_interview_session_questions
        WHERE session_id = ?
          AND state IN ('answered', 'skipped')
          AND presented_at IS NOT NULL
        ORDER BY question_order ASC;
        """,
        (session_id,),
    ).fetchall()

    audit_rows = conn.execute(
        """
        SELECT * FROM mock_interview_audit_logs
        WHERE session_id = ?
        ORDER BY id DESC LIMIT 40;
        """,
        (session_id,),
    ).fetchall()

    return MockInterviewSessionDetailResponse(
        **summary.model_dump(),
        selection_summary=json.loads(srow["selection_summary_json"] or "{}"),
        notes=srow["notes"],
        current_question=_hydrate_public_question(conn, active_row, style) if active_row else None,
        completed_questions=[_hydrate_public_question(conn, r, style) for r in completed_rows],
        audit_logs=[
            MockInterviewAuditLogResponse(
                id=int(ar["id"]),
                session_id=int(ar["session_id"]),
                session_question_id=ar["session_question_id"],
                action=ar["action"],
                actor=ar["actor"],
                details=json.loads(ar["details_json"] or "{}"),
                created_at=ar["created_at"],
            )
            for ar in audit_rows
        ],
    )


def start_session(
    db: DatabaseManager, payload: MockInterviewStartRequest
) -> MockInterviewSessionDetailResponse:
    """Start a new mock interview session presenting strictly Question #1 only."""
    ensure_curated_question_bank_seeded(db)
    now = utc_now_iso()
    with db.transaction() as conn:
        selected, sel_summary, used_repo_id, used_dd_id = _select_questions_for_session(conn, payload)
        cur = conn.execute(
            """
            INSERT INTO mock_interview_sessions (
                mode, difficulty, requested_question_count, actual_question_count, style,
                job_id, repository_id, deep_dive_id, focus_topics_json, mixed_categories_json,
                status, current_question_order, selection_summary_json, notes,
                started_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_progress', 1, ?, ?, ?, ?);
            """,
            (
                payload.mode,
                payload.difficulty,
                payload.question_count,
                len(selected),
                payload.style,
                payload.job_id,
                used_repo_id,
                used_dd_id,
                json.dumps(payload.focus_topics, ensure_ascii=False),
                json.dumps(payload.mixed_categories, ensure_ascii=False),
                json.dumps(sel_summary, ensure_ascii=False),
                clean_optional_str(payload.notes),
                now,
                now,
            ),
        )
        session_id = int(cur.lastrowid)

        first_sq_id: int | None = None
        for idx, item in enumerate(selected, start=1):
            is_first = idx == 1
            sq_cur = conn.execute(
                """
                INSERT INTO mock_interview_session_questions (
                    session_id, question_order, bank_question_id, deep_dive_question_id,
                    question_version, category, topic, canonical_skill_key, difficulty,
                    question_type, expected_answer_format, question_text, constraints_text,
                    selection_reason, key_concepts_json, common_mistakes_json,
                    ideal_answer_snapshot_json, state, presented_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    session_id,
                    idx,
                    item.get("bank_question_id"),
                    item.get("deep_dive_question_id"),
                    int(item.get("question_version", 1)),
                    item["category"],
                    item["topic"],
                    item.get("canonical_skill_key"),
                    item["difficulty"],
                    item["question_type"],
                    item["expected_answer_format"],
                    item["question_text"],
                    item.get("constraints_text"),
                    item.get("selection_reason"),
                    json.dumps(item.get("key_concepts", []), ensure_ascii=False),
                    json.dumps(item.get("common_mistakes", []), ensure_ascii=False),
                    json.dumps(item.get("ideal_answer_payload", {}), ensure_ascii=False),
                    "active" if is_first else "pending",
                    now if is_first else None,
                    now,
                ),
            )
            if is_first:
                first_sq_id = int(sq_cur.lastrowid)

        _append_audit(
            conn,
            session_id=session_id,
            session_question_id=first_sq_id,
            action="session_started",
            details={
                "mode": payload.mode,
                "difficulty": payload.difficulty,
                "actual_question_count": len(selected),
            },
            now=now,
        )
        return _hydrate_session_detail(conn, session_id)


def list_sessions(
    db: DatabaseManager, *, status: str | None = None
) -> list[MockInterviewSessionSummaryResponse]:
    with db.connection() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM mock_interview_sessions WHERE status = ? ORDER BY updated_at DESC, id DESC;",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM mock_interview_sessions ORDER BY updated_at DESC, id DESC;"
            ).fetchall()
        return [_hydrate_session_summary(conn, r) for r in rows]


def get_session_detail(db: DatabaseManager, session_id: int) -> MockInterviewSessionDetailResponse:
    with db.connection() as conn:
        return _hydrate_session_detail(conn, session_id)


def _advance_or_complete_in_conn(
    conn: sqlite3.Connection,
    *,
    session_id: int,
    current_order: int,
    total_questions: int,
    now: str,
) -> None:
    if current_order < total_questions:
        next_order = current_order + 1
        next_row = conn.execute(
            """
            SELECT id, state FROM mock_interview_session_questions
            WHERE session_id = ? AND question_order = ?;
            """,
            (session_id, next_order),
        ).fetchone()
        if next_row is not None and next_row["state"] == "pending":
            conn.execute(
                """
                UPDATE mock_interview_session_questions
                SET state = 'active', presented_at = ?
                WHERE id = ?;
                """,
                (now, int(next_row["id"])),
            )
            conn.execute(
                """
                UPDATE mock_interview_sessions
                SET current_question_order = ?, updated_at = ?
                WHERE id = ?;
                """,
                (next_order, now, session_id),
            )
            _append_audit(
                conn,
                session_id=session_id,
                session_question_id=int(next_row["id"]),
                action="question_presented",
                details={"question_order": next_order},
                now=now,
            )
            return

    conn.execute(
        """
        UPDATE mock_interview_sessions
        SET status = 'completed', completed_at = ?, updated_at = ?
        WHERE id = ?;
        """,
        (now, now, session_id),
    )
    _append_audit(
        conn,
        session_id=session_id,
        action="session_completed",
        details={"total_questions": total_questions},
        now=now,
    )


def submit_answer(
    db: DatabaseManager,
    session_id: int,
    payload: MockInterviewSubmitAnswerRequest,
) -> MockInterviewSessionDetailResponse:
    """Save answer against strictly the single active question and optionally advance 1 step."""
    cleaned_answer = payload.answer_text.strip()
    if not cleaned_answer:
        raise BadRequestError("Answer text cannot be blank.")
    now = utc_now_iso()

    with db.transaction() as conn:
        srow = conn.execute(
            "SELECT * FROM mock_interview_sessions WHERE id = ?;", (session_id,)
        ).fetchone()
        if srow is None:
            raise NotFoundError(f"Mock interview session {session_id} was not found.")
        if srow["status"] != "in_progress":
            raise ConflictError(
                f"Cannot submit answers when session status is '{srow['status']}'."
            )

        active_row = conn.execute(
            """
            SELECT * FROM mock_interview_session_questions
            WHERE session_id = ? AND state = 'active'
            ORDER BY question_order ASC LIMIT 1;
            """,
            (session_id,),
        ).fetchone()
        if active_row is None:
            raise ConflictError(
                "No active question awaits an answer; call /next to advance or complete the session."
            )

        active_id = int(active_row["id"])
        if payload.session_question_id is not None and payload.session_question_id != active_id:
            raise ConflictError(
                f"Out-of-order submission rejected: only active question #{active_row['question_order']} "
                f"(id={active_id}) can be answered right now."
            )

        existing_ans = conn.execute(
            "SELECT id FROM mock_interview_answers WHERE session_question_id = ?;",
            (active_id,),
        ).fetchone()
        if existing_ans is not None:
            raise ConflictError(
                "An answer is already recorded for this question; use the explicit revise endpoint instead."
            )

        ans_cur = conn.execute(
            """
            INSERT INTO mock_interview_answers (
                session_id, session_question_id, original_answer_text, current_answer_text,
                answer_format, user_notes, revision_count, submitted_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?);
            """,
            (
                session_id,
                active_id,
                cleaned_answer,
                cleaned_answer,
                active_row["expected_answer_format"],
                clean_optional_str(payload.user_notes),
                now,
                now,
            ),
        )
        ans_id = int(ans_cur.lastrowid)
        conn.execute(
            """
            INSERT INTO mock_interview_answer_revisions (
                answer_id, revision_number, answer_text, revision_reason, created_at
            ) VALUES (?, 1, ?, 'initial_submission', ?);
            """,
            (ans_id, cleaned_answer, now),
        )
        conn.execute(
            """
            UPDATE mock_interview_session_questions
            SET state = 'answered', answered_at = ?
            WHERE id = ?;
            """,
            (now, active_id),
        )
        conn.execute(
            "UPDATE mock_interview_sessions SET updated_at = ? WHERE id = ?;",
            (now, session_id),
        )
        _append_audit(
            conn,
            session_id=session_id,
            session_question_id=active_id,
            action="answer_submitted",
            details={"question_order": int(active_row["question_order"]), "answer_id": ans_id},
            now=now,
        )

        # Immediately record deterministic offline rubric evaluation on the submitted answer
        ans_row_full = conn.execute(
            "SELECT * FROM mock_interview_answers WHERE id = ?;", (ans_id,)
        ).fetchone()
        if ans_row_full is not None:
            from app.services import interview_evaluation_service

            interview_evaluation_service.run_deterministic_eval_in_conn(
                conn, sq_row=active_row, ans_row=ans_row_full, now=now
            )

        if payload.advance:
            _advance_or_complete_in_conn(
                conn,
                session_id=session_id,
                current_order=int(active_row["question_order"]),
                total_questions=int(srow["actual_question_count"]),
                now=now,
            )

        return _hydrate_session_detail(conn, session_id)


def advance_to_next_question(
    db: DatabaseManager, session_id: int
) -> MockInterviewSessionDetailResponse:
    """Explicitly advance from an already-answered question to the next single question (or complete)."""
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute(
            "SELECT * FROM mock_interview_sessions WHERE id = ?;", (session_id,)
        ).fetchone()
        if srow is None:
            raise NotFoundError(f"Mock interview session {session_id} was not found.")
        if srow["status"] != "in_progress":
            raise ConflictError(f"Cannot advance session while status is '{srow['status']}'.")
        still_active = conn.execute(
            "SELECT question_order FROM mock_interview_session_questions WHERE session_id = ? AND state = 'active';",
            (session_id,),
        ).fetchone()
        if still_active is not None:
            raise ConflictError(
                f"Active question #{still_active['question_order']} must be answered or explicitly skipped first."
            )
        _advance_or_complete_in_conn(
            conn,
            session_id=session_id,
            current_order=int(srow["current_question_order"]),
            total_questions=int(srow["actual_question_count"]),
            now=now,
        )
        return _hydrate_session_detail(conn, session_id)


def revise_answer(
    db: DatabaseManager,
    session_id: int,
    session_question_id: int,
    payload: MockInterviewReviseAnswerRequest,
) -> MockInterviewSessionDetailResponse:
    """Record an auditable revision on an answered question while preserving original_answer_text immutably."""
    cleaned_answer = payload.answer_text.strip()
    if not cleaned_answer:
        raise BadRequestError("Revised answer text cannot be blank.")
    now = utc_now_iso()

    with db.transaction() as conn:
        srow = conn.execute(
            "SELECT * FROM mock_interview_sessions WHERE id = ?;", (session_id,)
        ).fetchone()
        if srow is None:
            raise NotFoundError(f"Mock interview session {session_id} was not found.")
        if srow["status"] == "abandoned":
            raise ConflictError("Cannot revise answers inside an abandoned session.")

        arow = conn.execute(
            """
            SELECT a.*, q.question_order
            FROM mock_interview_answers a
            JOIN mock_interview_session_questions q ON q.id = a.session_question_id
            WHERE a.session_id = ? AND a.session_question_id = ?;
            """,
            (session_id, session_question_id),
        ).fetchone()
        if arow is None:
            raise NotFoundError(
                f"Submitted answer for session question {session_question_id} was not found."
            )

        next_rev_num = int(arow["revision_count"]) + 2
        conn.execute(
            """
            INSERT INTO mock_interview_answer_revisions (
                answer_id, revision_number, answer_text, revision_reason, created_at
            ) VALUES (?, ?, ?, ?, ?);
            """,
            (
                int(arow["id"]),
                next_rev_num,
                cleaned_answer,
                clean_optional_str(payload.revision_reason) or "user_revision",
                now,
            ),
        )
        conn.execute(
            """
            UPDATE mock_interview_answers
            SET current_answer_text = ?,
                revision_count = revision_count + 1,
                updated_at = ?
            WHERE id = ?;
            """,
            (cleaned_answer, now, int(arow["id"])),
        )
        conn.execute(
            "UPDATE mock_interview_sessions SET updated_at = ? WHERE id = ?;",
            (now, session_id),
        )
        sq_row_full = conn.execute(
            "SELECT * FROM mock_interview_session_questions WHERE id = ?;",
            (session_question_id,),
        ).fetchone()
        ans_row_full = conn.execute(
            "SELECT * FROM mock_interview_answers WHERE id = ?;", (int(arow["id"]),)
        ).fetchone()
        if sq_row_full is not None and ans_row_full is not None:
            existing_eval = conn.execute(
                "SELECT evaluation_source FROM mock_interview_evaluations WHERE session_question_id = ?;",
                (session_question_id,),
            ).fetchone()
            if existing_eval is None or existing_eval["evaluation_source"] == "deterministic":
                from app.services import interview_evaluation_service

                interview_evaluation_service.run_deterministic_eval_in_conn(
                    conn, sq_row=sq_row_full, ans_row=ans_row_full, now=now
                )
        _append_audit(
            conn,
            session_id=session_id,
            session_question_id=session_question_id,
            action="answer_revised",
            details={
                "question_order": int(arow["question_order"]),
                "revision_number": next_rev_num,
                "reason": clean_optional_str(payload.revision_reason),
            },
            now=now,
        )
        return _hydrate_session_detail(conn, session_id)


def skip_current_question(
    db: DatabaseManager, session_id: int
) -> MockInterviewSessionDetailResponse:
    """Explicitly skip the current active question and advance strictly 1 question."""
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute(
            "SELECT * FROM mock_interview_sessions WHERE id = ?;", (session_id,)
        ).fetchone()
        if srow is None:
            raise NotFoundError(f"Mock interview session {session_id} was not found.")
        if srow["status"] != "in_progress":
            raise ConflictError(f"Cannot skip when session status is '{srow['status']}'.")
        active_row = conn.execute(
            """
            SELECT * FROM mock_interview_session_questions
            WHERE session_id = ? AND state = 'active'
            ORDER BY question_order ASC LIMIT 1;
            """,
            (session_id,),
        ).fetchone()
        if active_row is None:
            raise ConflictError("No active question is available to skip.")
        active_id = int(active_row["id"])
        conn.execute(
            """
            UPDATE mock_interview_session_questions
            SET state = 'skipped', skipped_at = ?
            WHERE id = ?;
            """,
            (now, active_id),
        )
        _append_audit(
            conn,
            session_id=session_id,
            session_question_id=active_id,
            action="question_skipped",
            details={"question_order": int(active_row["question_order"])},
            now=now,
        )
        _advance_or_complete_in_conn(
            conn,
            session_id=session_id,
            current_order=int(active_row["question_order"]),
            total_questions=int(srow["actual_question_count"]),
            now=now,
        )
        return _hydrate_session_detail(conn, session_id)


def pause_session(db: DatabaseManager, session_id: int) -> MockInterviewSessionDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute(
            "SELECT * FROM mock_interview_sessions WHERE id = ?;", (session_id,)
        ).fetchone()
        if srow is None:
            raise NotFoundError(f"Mock interview session {session_id} was not found.")
        if srow["status"] != "in_progress":
            raise ConflictError(f"Only an in-progress session can be paused (current: '{srow['status']}').")
        conn.execute(
            """
            UPDATE mock_interview_sessions
            SET status = 'paused', paused_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (now, now, session_id),
        )
        _append_audit(conn, session_id=session_id, action="session_paused", now=now)
        return _hydrate_session_detail(conn, session_id)


def resume_session(db: DatabaseManager, session_id: int) -> MockInterviewSessionDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute(
            "SELECT * FROM mock_interview_sessions WHERE id = ?;", (session_id,)
        ).fetchone()
        if srow is None:
            raise NotFoundError(f"Mock interview session {session_id} was not found.")
        if srow["status"] != "paused":
            raise ConflictError(f"Only a paused session can be resumed (current: '{srow['status']}').")
        conn.execute(
            """
            UPDATE mock_interview_sessions
            SET status = 'in_progress', updated_at = ?
            WHERE id = ?;
            """,
            (now, session_id),
        )
        _append_audit(conn, session_id=session_id, action="session_resumed", now=now)
        return _hydrate_session_detail(conn, session_id)


def complete_session(db: DatabaseManager, session_id: int) -> MockInterviewSessionDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute(
            "SELECT * FROM mock_interview_sessions WHERE id = ?;", (session_id,)
        ).fetchone()
        if srow is None:
            raise NotFoundError(f"Mock interview session {session_id} was not found.")
        if srow["status"] in {"completed", "abandoned"}:
            raise ConflictError(f"Session is already '{srow['status']}'.")
        # Mark unpresented pending questions as skipped WITHOUT populating presented_at, so they remain concealed.
        conn.execute(
            """
            UPDATE mock_interview_session_questions
            SET state = 'skipped', skipped_at = ?
            WHERE session_id = ? AND state IN ('pending', 'active');
            """,
            (now, session_id),
        )
        conn.execute(
            """
            UPDATE mock_interview_sessions
            SET status = 'completed', completed_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (now, now, session_id),
        )
        _append_audit(conn, session_id=session_id, action="session_completed_early", now=now)
        return _hydrate_session_detail(conn, session_id)


def abandon_session(db: DatabaseManager, session_id: int) -> MockInterviewSessionDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        srow = conn.execute(
            "SELECT * FROM mock_interview_sessions WHERE id = ?;", (session_id,)
        ).fetchone()
        if srow is None:
            raise NotFoundError(f"Mock interview session {session_id} was not found.")
        if srow["status"] in {"completed", "abandoned"}:
            raise ConflictError(f"Session is already '{srow['status']}'.")
        conn.execute(
            """
            UPDATE mock_interview_session_questions
            SET state = 'skipped', skipped_at = ?
            WHERE session_id = ? AND state IN ('pending', 'active');
            """,
            (now, session_id),
        )
        conn.execute(
            """
            UPDATE mock_interview_sessions
            SET status = 'abandoned', abandoned_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (now, now, session_id),
        )
        _append_audit(conn, session_id=session_id, action="session_abandoned", now=now)
        return _hydrate_session_detail(conn, session_id)
