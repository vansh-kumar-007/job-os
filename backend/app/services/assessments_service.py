"""P8.03 Offline Deterministic Skill Assessment & Quiz Engine (Zero Auto-Promotion)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import httpx
from pydantic import BaseModel as _PydBase

from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import clean_optional_str, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.assessments_planner import (
    AssessmentAttemptResponse,
    AssessmentAttemptSubmitRequest,
    AssessmentCreateRequest,
    AssessmentDetailResponse,
    AssessmentQuestionCreateRequest,
    AssessmentQuestionOption,
    AssessmentQuestionResponse,
    AssessmentQuestionUpdateRequest,
    ConfirmProficiencyRequest,
    GradedQuestionBreakdown,
    OllamaDraftQuestionsRequest,
    WeakSubtopicItem,
)
from app.schemas.skills import SkillCreate, SkillEvidenceCreate, SkillUpdate
from app.services import skill_gap_service, skills_service
from app.services.agents.providers.base import AIGenerationRequest, ProviderExecutionError
from app.services.agents.providers.ollama import OllamaProvider
from app.services.agents.provider_router import load_ai_preferences

_LEVEL_RANK = {"L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}

# Curated offline engineering question bank keyed by canonical skill key.
# Contains deterministic MCQ / multi-select / true-false + explicit rubric self-evals.
_CURATED_OFFLINE_BANK: dict[str, list[dict[str, Any]]] = {
    "postgresql": [
        {
            "question_type": "mcq",
            "subtopic": "Indexing & Query Planning",
            "difficulty_level": "L2",
            "prompt": "Which PostgreSQL command executes the query and reports actual row counts and timing per plan node?",
            "options": [
                {"key": "A", "text": "SHOW QUERY PLAN"},
                {"key": "B", "text": "EXPLAIN ANALYZE"},
                {"key": "C", "text": "DESCRIBE TABLE"},
                {"key": "D", "text": "VACUUM VERBOSE"},
            ],
            "correct_answers": ["B"],
            "explanation": "EXPLAIN shows estimated costs, while EXPLAIN ANALYZE executes the statement and records actual rows and runtime.",
        },
        {
            "question_type": "true_false",
            "subtopic": "Indexing & Query Planning",
            "difficulty_level": "L2",
            "prompt": "True or False: A composite B-tree index on (a, b) can efficiently serve equality filters on (a) alone without indexing (b) separately.",
            "options": [
                {"key": "true", "text": "True"},
                {"key": "false", "text": "False"},
            ],
            "correct_answers": ["true"],
            "explanation": "B-tree composite indexes satisfy leftmost prefix predicates (a) or (a, b), though not efficiently for (b) alone.",
        },
        {
            "question_type": "multi_select",
            "subtopic": "Transactions & ACID",
            "difficulty_level": "L3",
            "prompt": "Select all valid statements about PostgreSQL MVCC and transactions:",
            "options": [
                {"key": "A", "text": "Readers do not block writers and writers do not block readers."},
                {"key": "B", "text": "VACUUM reclaims dead tuple storage left by MVCC updates/deletes."},
                {"key": "C", "text": "Default isolation level is SERIALIZABLE."},
                {"key": "D", "text": "Foreign key constraints prevent orphan child rows when enforced."},
            ],
            "correct_answers": ["A", "B", "D"],
            "explanation": "PostgreSQL defaults to READ COMMITTED, uses MVCC for non-blocking reads, and relies on VACUUM to reclaim dead tuples.",
        },
        {
            "question_type": "self_eval_short",
            "subtopic": "Schema Design & Normalization",
            "difficulty_level": "L3",
            "prompt": "Self-Check (Practical): Explain when you would add a partial or GIN index in PostgreSQL and how you verify index usage locally.",
            "rubric_text": "Verify you mentioned: (1) filtering condition or JSONB/full-text lookup, (2) comparing Seq Scan vs Index Scan in EXPLAIN ANALYZE, and (3) write-overhead trade-offs.",
            "explanation": "Self-evaluated reflection item recorded separately from objective quiz score.",
        },
    ],
    "python": [
        {
            "question_type": "mcq",
            "subtopic": "Data Structures & Complexity",
            "difficulty_level": "L2",
            "prompt": "What is the average-case lookup time complexity for membership checking (`x in container`) on a Python dict/set vs list?",
            "options": [
                {"key": "A", "text": "O(n) for both dict/set and list"},
                {"key": "B", "text": "O(1) average for dict/set; O(n) for list"},
                {"key": "C", "text": "O(log n) for dict/set; O(1) for list"},
                {"key": "D", "text": "O(n log n) for dict/set"},
            ],
            "correct_answers": ["B"],
            "explanation": "Python dict and set use hash tables with O(1) average-case lookup; list membership scans linearly O(n).",
        },
        {
            "question_type": "true_false",
            "subtopic": "Mutable Defaults & Functions",
            "difficulty_level": "L2",
            "prompt": "True or False: Using `def append_item(items=[]):` creates a single shared list object across calls rather than a fresh list per call.",
            "options": [{"key": "true", "text": "True"}, {"key": "false", "text": "False"}],
            "correct_answers": ["true"],
            "explanation": "Default argument objects in Python are evaluated once at function definition time.",
        },
        {
            "question_type": "multi_select",
            "subtopic": "Concurrency & Packaging",
            "difficulty_level": "L3",
            "prompt": "Select all accurate Python concurrency statements:",
            "options": [
                {"key": "A", "text": "asyncio excels for high-concurrency I/O-bound workloads on one thread."},
                {"key": "B", "text": "CPython's GIL prevents two Python bytecode threads from executing CPU-bound Python bytecode simultaneously."},
                {"key": "C", "text": "Context managers (`with`) guarantee `__exit__` cleanup even when exceptions are raised."},
            ],
            "correct_answers": ["A", "B", "C"],
            "explanation": "All three are core Python semantics.",
        },
    ],
    "fastapi": [
        {
            "question_type": "mcq",
            "subtopic": "Request Validation & Pydantic",
            "difficulty_level": "L2",
            "prompt": "What HTTP status code does FastAPI automatically return when a request JSON payload fails Pydantic model validation?",
            "options": [
                {"key": "A", "text": "400 Bad Request"},
                {"key": "B", "text": "422 Unprocessable Entity"},
                {"key": "C", "text": "500 Internal Server Error"},
                {"key": "D", "text": "404 Not Found"},
            ],
            "correct_answers": ["B"],
            "explanation": "FastAPI validates input via Pydantic and emits HTTP 422 Unprocessable Entity by default.",
        },
        {
            "question_type": "true_false",
            "subtopic": "Async & Dependencies",
            "difficulty_level": "L3",
            "prompt": "True or False: Performing blocking synchronous SQLite I/O inside an `async def` FastAPI endpoint without a threadpool can stall the event loop.",
            "options": [{"key": "true", "text": "True"}, {"key": "false", "text": "False"}],
            "correct_answers": ["true"],
            "explanation": "Sync routes (`def`) run in FastAPI's AnyIO worker threadpool; `async def` routes run directly on the event loop.",
        },
    ],
    "docker": [
        {
            "question_type": "mcq",
            "subtopic": "Image Layers & Caching",
            "difficulty_level": "L2",
            "prompt": "Why should `COPY requirements.txt .` and `RUN pip install ...` come BEFORE `COPY . .` in a Dockerfile?",
            "options": [
                {"key": "A", "text": "Docker cannot copy dependency files after application files."},
                {"key": "B", "text": "To reuse cached dependency layers when only application source code changes."},
                {"key": "C", "text": "To run containers with root privileges automatically."},
                {"key": "D", "text": "It reduces exposed container ports."},
            ],
            "correct_answers": ["B"],
            "explanation": "Ordering infrequently changed layers earlier maximizes Docker build layer cache hits.",
        },
        {
            "question_type": "true_false",
            "subtopic": "Networking & Persistence",
            "difficulty_level": "L2",
            "prompt": "True or False: Data written inside a container's writable layer without a mounted volume or bind mount is lost when that container is removed.",
            "options": [{"key": "true", "text": "True"}, {"key": "false", "text": "False"}],
            "correct_answers": ["true"],
            "explanation": "Container rootfs layers are ephemeral across container removal.",
        },
    ],
    "machine_learning": [
        {
            "question_type": "mcq",
            "subtopic": "Evaluation & Data Leakage",
            "difficulty_level": "L2",
            "prompt": "Why must feature scaling/imputation parameters (mean, std) be fitted strictly on training folds inside cross-validation?",
            "options": [
                {"key": "A", "text": "To reduce numpy float precision errors."},
                {"key": "B", "text": "To prevent validation/test distribution leakage into training preprocessing."},
                {"key": "C", "text": "Because scikit-learn crashes if called on a whole DataFrame."},
                {"key": "D", "text": "To increase model parameter count."},
            ],
            "correct_answers": ["B"],
            "explanation": "Fitting scalers before splitting leaks validation distribution statistics into training.",
        },
        {
            "question_type": "true_false",
            "subtopic": "Imbalanced Classification",
            "difficulty_level": "L3",
            "prompt": "True or False: Accuracy alone is reliable when the positive class accounts for 1% of test examples.",
            "options": [{"key": "true", "text": "True"}, {"key": "false", "text": "False"}],
            "correct_answers": ["false"],
            "explanation": "A trivial majority-class predictor gets 99% accuracy; Precision/Recall/PR-AUC are far more informative.",
        },
    ],
}


def _default_offline_questions(display_name: str, target_level: str) -> list[dict[str, Any]]:
    """Fallback authored structural check when a custom skill lacks a built-in curated bank."""
    return [
        {
            "question_type": "true_false",
            "subtopic": f"{display_name} Verification Discipline",
            "difficulty_level": target_level,
            "prompt": f"True or False: Reading {display_name} documentation alone is sufficient to mark official candidate skill proficiency as verified L4/L5.",
            "options": [{"key": "true", "text": "True"}, {"key": "false", "text": "False"}],
            "correct_answers": ["false"],
            "explanation": "L4/L5 requires real project/code or verified practical demonstration, not passive reading.",
        },
        {
            "question_type": "self_eval_short",
            "subtopic": f"{display_name} Practical Implementation",
            "difficulty_level": target_level,
            "prompt": f"Self-Check (Practical): Describe a minimal reproducible example or debugging case you implemented for {display_name}, then add custom objective questions below.",
            "rubric_text": f"Confirm you built, tested, and observed deterministic output using {display_name} before confirming a higher L0–L5 level.",
            "explanation": "Custom domain-specific MCQ/multi-select questions can be added offline at any time.",
        },
    ]


def _resolve_canonical(conn: sqlite3.Connection, canonical_key: str | None, display_name: str | None) -> tuple[str, str]:
    raw = clean_optional_str(canonical_key) or clean_optional_str(display_name)
    if not raw:
        raise BadRequestError("Either track_id, canonical_key, or display_name is required.")
    norm = normalize_canonical_name(raw)
    alias = conn.execute(
        """
        SELECT canonical_key, canonical_display
        FROM skill_normalization_aliases
        WHERE normalized_raw_phrase = ? AND review_status = 'confirmed'
        ORDER BY id DESC LIMIT 1;
        """,
        (norm,),
    ).fetchone()
    if alias is not None:
        return str(alias["canonical_key"]), str(alias["canonical_display"])
    if norm in skill_gap_service._CANONICAL_TECH_RULES:
        ck, disp, _ = skill_gap_service._CANONICAL_TECH_RULES[norm]
        return ck, disp
    return skill_gap_service._slugify_key(raw), (display_name or raw).strip()


def _hydrate_question(row: sqlite3.Row) -> AssessmentQuestionResponse:
    raw_opts = json.loads(row["options_json"] or "[]")
    return AssessmentQuestionResponse(
        id=int(row["id"]),
        assessment_id=int(row["assessment_id"]),
        question_order=int(row["question_order"]),
        question_type=row["question_type"],
        subtopic=row["subtopic"],
        difficulty_level=row["difficulty_level"],
        prompt=row["prompt"],
        options=[AssessmentQuestionOption(**o) for o in raw_opts],
        correct_answers=json.loads(row["correct_answers_json"] or "[]"),
        rubric_text=row["rubric_text"],
        explanation=row["explanation"],
        question_source=row["question_source"],
        user_reviewed=bool(row["user_reviewed"]),
        version_tag=int(row["version_tag"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _hydrate_assessment(conn: sqlite3.Connection, assessment_id: int) -> AssessmentDetailResponse:
    row = conn.execute(
        "SELECT * FROM skill_assessments WHERE id = ?;", (assessment_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Skill assessment {assessment_id} was not found.")
    q_rows = conn.execute(
        "SELECT * FROM skill_assessment_questions WHERE assessment_id = ? ORDER BY question_order ASC, id ASC;",
        (assessment_id,),
    ).fetchall()
    questions = [_hydrate_question(q) for q in q_rows]
    skill_disp = None
    cand_prof = None
    if row["skill_id"] is not None:
        srow = conn.execute(
            "SELECT display_name, proficiency_level FROM skills WHERE id = ?;",
            (row["skill_id"],),
        ).fetchone()
        if srow is not None:
            skill_disp = srow["display_name"]
            cand_prof = srow["proficiency_level"]

    latest_att = conn.execute(
        "SELECT objective_score_pct, passed_threshold FROM skill_assessment_attempts WHERE assessment_id = ? ORDER BY id DESC LIMIT 1;",
        (assessment_id,),
    ).fetchone()

    obj_cnt = sum(1 for q in questions if q.question_type != "self_eval_short")
    self_cnt = sum(1 for q in questions if q.question_type == "self_eval_short")
    unrev_ai = sum(1 for q in questions if q.question_source == "ai_draft" and not q.user_reviewed)

    return AssessmentDetailResponse(
        id=int(row["id"]),
        track_id=row["track_id"],
        skill_id=row["skill_id"],
        canonical_key=row["canonical_key"],
        skill_display_name=skill_disp,
        candidate_proficiency=cand_prof,
        title=row["title"],
        description=row["description"],
        target_level=row["target_level"],
        question_source=row["question_source"],
        user_reviewed=bool(row["user_reviewed"]),
        passing_score_pct=float(row["passing_score_pct"]),
        question_count=len(questions),
        objective_question_count=obj_cnt,
        self_eval_question_count=self_cnt,
        unreviewed_ai_count=unrev_ai,
        notes=row["notes"],
        questions=questions,
        latest_attempt_score_pct=(
            float(latest_att["objective_score_pct"])
            if latest_att is not None and latest_att["objective_score_pct"] is not None
            else None
        ),
        latest_attempt_passed=(
            bool(latest_att["passed_threshold"]) if latest_att is not None else None
        ),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _hydrate_attempt(conn: sqlite3.Connection, attempt_id: int) -> AssessmentAttemptResponse:
    row = conn.execute(
        """
        SELECT a.*, sa.title AS assessment_title
        FROM skill_assessment_attempts a
        JOIN skill_assessments sa ON sa.id = a.assessment_id
        WHERE a.id = ?;
        """,
        (attempt_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Assessment attempt {attempt_id} was not found.")
    return AssessmentAttemptResponse(
        id=int(row["id"]),
        assessment_id=int(row["assessment_id"]),
        track_id=row["track_id"],
        skill_id=row["skill_id"],
        canonical_key=row["canonical_key"],
        assessment_title=row["assessment_title"],
        target_level=row["target_level"],
        status=row["status"],
        objective_score_pct=(
            float(row["objective_score_pct"])
            if row["objective_score_pct"] is not None
            else None
        ),
        objective_correct_count=int(row["objective_correct_count"]),
        objective_total_count=int(row["objective_total_count"]),
        self_eval_count=int(row["self_eval_count"]),
        self_eval_passed_count=int(row["self_eval_passed_count"]),
        passed_threshold=bool(row["passed_threshold"]),
        weak_subtopics=[WeakSubtopicItem(**w) for w in json.loads(row["weak_subtopics_json"] or "[]")],
        recommended_level=row["recommended_level"],
        recommendation_rationale=row["recommendation_rationale"],
        candidate_level_at_attempt=row["candidate_level_at_attempt"],
        skill_level_auto_promoted=bool(row["skill_level_auto_promoted"]),
        user_confirmed_level=row["user_confirmed_level"],
        user_confirmed_at=row["user_confirmed_at"],
        agent_run_id=row["agent_run_id"],
        question_snapshots=json.loads(row["question_snapshots_json"] or "[]"),
        grading_breakdown=[
            GradedQuestionBreakdown(**g) for g in json.loads(row["grading_breakdown_json"] or "[]")
        ],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
    )


def create_or_bootstrap_assessment(
    db: DatabaseManager, payload: AssessmentCreateRequest
) -> AssessmentDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        track_id = payload.track_id
        skill_id: int | None = None
        target_level = payload.target_level
        if track_id is not None:
            trow = conn.execute(
                "SELECT * FROM learning_tracks WHERE id = ?;", (track_id,)
            ).fetchone()
            if trow is None:
                raise NotFoundError(f"Learning track {track_id} was not found.")
            canon_key = str(trow["canonical_key"])
            display_name = payload.display_name or str(trow["title"]).replace(" — Shared Track", "")
            skill_id = trow["skill_id"]
            if payload.target_level == "L3" and trow["target_level"] in {"L1", "L2", "L3", "L4", "L5"}:
                target_level = trow["target_level"]
        else:
            canon_key, display_name = _resolve_canonical(
                conn, payload.canonical_key, payload.display_name
            )
            srow = conn.execute(
                "SELECT id FROM skills WHERE LOWER(canonical_name) = ? OR LOWER(display_name) = ? LIMIT 1;",
                (canon_key.lower(), display_name.lower()),
            ).fetchone()
            skill_id = int(srow["id"]) if srow is not None else None
            trow = conn.execute(
                "SELECT id FROM learning_tracks WHERE canonical_key = ? AND status != 'archived' ORDER BY id ASC LIMIT 1;",
                (canon_key,),
            ).fetchone()
            if trow is not None:
                track_id = int(trow["id"])

        title = clean_optional_str(payload.title) or f"{display_name} — Readiness Assessment ({target_level})"
        description = (
            clean_optional_str(payload.description)
            or f"Offline deterministic mastery check for {display_name}. Passing gives a recommendation only — your L0-L5 Skills Matrix level never auto-promotes."
        )
        cur = conn.execute(
            """
            INSERT INTO skill_assessments (
                track_id, skill_id, canonical_key, title, description, target_level,
                question_source, user_reviewed, passing_score_pct, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'curated_offline', 1, ?, ?, ?, ?);
            """,
            (
                track_id,
                skill_id,
                canon_key,
                title,
                description,
                target_level,
                payload.passing_score_pct,
                clean_optional_str(payload.notes),
                now,
                now,
            ),
        )
        assessment_id = int(cur.lastrowid)

        if payload.seed_curated_offline:
            seed_items = _CURATED_OFFLINE_BANK.get(
                canon_key, _default_offline_questions(display_name, target_level)
            )
            for idx, q in enumerate(seed_items, start=1):
                conn.execute(
                    """
                    INSERT INTO skill_assessment_questions (
                        assessment_id, question_order, question_type, subtopic, difficulty_level,
                        prompt, options_json, correct_answers_json, rubric_text, explanation,
                        question_source, user_reviewed, version_tag, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'curated_offline', 1, 1, ?, ?);
                    """,
                    (
                        assessment_id,
                        idx,
                        q["question_type"],
                        q["subtopic"],
                        q.get("difficulty_level", target_level),
                        q["prompt"],
                        json.dumps(q.get("options", [])),
                        json.dumps(q.get("correct_answers", [])),
                        q.get("rubric_text"),
                        q.get("explanation"),
                        now,
                        now,
                    ),
                )

        conn.execute(
            """
            INSERT INTO study_planner_audit_logs (entity_type, entity_id, action, actor, details_json, created_at)
            VALUES ('assessment', ?, 'assessment_created', 'user', ?, ?);
            """,
            (assessment_id, json.dumps({"canonical_key": canon_key, "seeded": payload.seed_curated_offline}), now),
        )
        return _hydrate_assessment(conn, assessment_id)


def list_assessments(
    db: DatabaseManager, *, track_id: int | None = None, canonical_key: str | None = None
) -> list[AssessmentDetailResponse]:
    with db.connection() as conn:
        clauses: list[str] = []
        params: list[Any] = []
        if track_id is not None:
            clauses.append("track_id = ?")
            params.append(track_id)
        if canonical_key:
            clauses.append("canonical_key = ?")
            params.append(skill_gap_service._slugify_key(canonical_key))
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT id FROM skill_assessments {where_sql} ORDER BY updated_at DESC, id DESC;",
            tuple(params),
        ).fetchall()
        return [_hydrate_assessment(conn, int(r["id"])) for r in rows]


def get_assessment_detail(db: DatabaseManager, assessment_id: int) -> AssessmentDetailResponse:
    with db.connection() as conn:
        return _hydrate_assessment(conn, assessment_id)


def add_question(
    db: DatabaseManager, assessment_id: int, payload: AssessmentQuestionCreateRequest
) -> AssessmentDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        if conn.execute("SELECT 1 FROM skill_assessments WHERE id = ?;", (assessment_id,)).fetchone() is None:
            raise NotFoundError(f"Skill assessment {assessment_id} was not found.")
        max_ord = int(
            conn.execute(
                "SELECT COALESCE(MAX(question_order), 0) FROM skill_assessment_questions WHERE assessment_id = ?;",
                (assessment_id,),
            ).fetchone()[0]
        )
        # AI drafts strictly default user_reviewed = False!
        user_reviewed = False if payload.question_source == "ai_draft" else payload.user_reviewed
        options_list = [o.model_dump() for o in payload.options]
        if payload.question_type == "true_false" and not options_list:
            options_list = [{"key": "true", "text": "True"}, {"key": "false", "text": "False"}]

        conn.execute(
            """
            INSERT INTO skill_assessment_questions (
                assessment_id, question_order, question_type, subtopic, difficulty_level,
                prompt, options_json, correct_answers_json, rubric_text, explanation,
                question_source, user_reviewed, version_tag, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?);
            """,
            (
                assessment_id,
                max_ord + 1,
                payload.question_type,
                payload.subtopic.strip(),
                payload.difficulty_level,
                payload.prompt.strip(),
                json.dumps(options_list),
                json.dumps([a.strip() for a in payload.correct_answers]),
                clean_optional_str(payload.rubric_text),
                clean_optional_str(payload.explanation),
                payload.question_source,
                1 if user_reviewed else 0,
                now,
                now,
            ),
        )
        conn.execute("UPDATE skill_assessments SET updated_at = ? WHERE id = ?;", (now, assessment_id))
        return _hydrate_assessment(conn, assessment_id)


def update_question(
    db: DatabaseManager,
    assessment_id: int,
    question_id: int,
    payload: AssessmentQuestionUpdateRequest,
) -> AssessmentDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        qrow = conn.execute(
            "SELECT * FROM skill_assessment_questions WHERE id = ? AND assessment_id = ?;",
            (question_id, assessment_id),
        ).fetchone()
        if qrow is None:
            raise NotFoundError(f"Question {question_id} not found in assessment {assessment_id}.")
        bump_version = any(
            v is not None for v in (payload.prompt, payload.options, payload.correct_answers, payload.rubric_text)
        )
        new_version = int(qrow["version_tag"]) + (1 if bump_version else 0)
        updates: dict[str, Any] = {"version_tag": new_version, "updated_at": now}
        if payload.subtopic is not None:
            updates["subtopic"] = payload.subtopic.strip()
        if payload.difficulty_level is not None:
            updates["difficulty_level"] = payload.difficulty_level
        if payload.prompt is not None:
            updates["prompt"] = payload.prompt.strip()
        if payload.options is not None:
            updates["options_json"] = json.dumps([o.model_dump() for o in payload.options])
        if payload.correct_answers is not None:
            updates["correct_answers_json"] = json.dumps([a.strip() for a in payload.correct_answers])
        if payload.rubric_text is not None:
            updates["rubric_text"] = clean_optional_str(payload.rubric_text)
        if payload.explanation is not None:
            updates["explanation"] = clean_optional_str(payload.explanation)
        if payload.user_reviewed is not None:
            updates["user_reviewed"] = 1 if payload.user_reviewed else 0

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE skill_assessment_questions SET {set_sql} WHERE id = ?;",
            (*updates.values(), question_id),
        )
        conn.execute("UPDATE skill_assessments SET updated_at = ? WHERE id = ?;", (now, assessment_id))
        return _hydrate_assessment(conn, assessment_id)


def save_ai_draft_questions(
    db: DatabaseManager,
    assessment_id: int,
    drafts: list[dict[str, Any]],
) -> AssessmentDetailResponse:
    """Persist optional Ollama draft questions strictly tagged ai_draft & user_reviewed=False."""
    now = utc_now_iso()
    with db.transaction() as conn:
        if conn.execute("SELECT 1 FROM skill_assessments WHERE id = ?;", (assessment_id,)).fetchone() is None:
            raise NotFoundError(f"Skill assessment {assessment_id} was not found.")
        max_ord = int(
            conn.execute(
                "SELECT COALESCE(MAX(question_order), 0) FROM skill_assessment_questions WHERE assessment_id = ?;",
                (assessment_id,),
            ).fetchone()[0]
        )
        for idx, d in enumerate(drafts, start=1):
            qtype = str(d.get("question_type") or "mcq")
            if qtype not in {"mcq", "multi_select", "true_false", "self_eval_short"}:
                qtype = "self_eval_short"
            conn.execute(
                """
                INSERT INTO skill_assessment_questions (
                    assessment_id, question_order, question_type, subtopic, difficulty_level,
                    prompt, options_json, correct_answers_json, rubric_text, explanation,
                    question_source, user_reviewed, version_tag, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ai_draft', 0, 1, ?, ?);
                """,
                (
                    assessment_id,
                    max_ord + idx,
                    qtype,
                    str(d.get("subtopic") or "AI Draft Review Topic")[:120],
                    str(d.get("difficulty_level") or "L2") if str(d.get("difficulty_level")) in {"L1","L2","L3","L4","L5"} else "L2",
                    str(d.get("prompt") or "").strip()[:1800],
                    json.dumps(d.get("options") or []),
                    json.dumps(d.get("correct_answers") or []),
                    clean_optional_str(d.get("rubric_text")),
                    clean_optional_str(d.get("explanation")),
                    now,
                    now,
                ),
            )
        conn.execute("UPDATE skill_assessments SET updated_at = ? WHERE id = ?;", (now, assessment_id))
        return _hydrate_assessment(conn, assessment_id)


def evaluate_assessment_attempt(
    db: DatabaseManager,
    assessment_id: int,
    payload: AssessmentAttemptSubmitRequest,
    *,
    agent_run_id: int | None = None,
) -> AssessmentAttemptResponse:
    """Deterministically grade objective items, isolate self-eval items, freeze question snapshots & NEVER auto-promote."""
    now = utc_now_iso()
    with db.transaction() as conn:
        assessment = conn.execute(
            "SELECT * FROM skill_assessments WHERE id = ?;", (assessment_id,)
        ).fetchone()
        if assessment is None:
            raise NotFoundError(f"Skill assessment {assessment_id} was not found.")
        q_rows = conn.execute(
            "SELECT * FROM skill_assessment_questions WHERE assessment_id = ? ORDER BY question_order ASC, id ASC;",
            (assessment_id,),
        ).fetchall()
        if not q_rows:
            raise BadRequestError("Cannot submit attempt: assessment has no questions yet.")

        q_by_id = {int(r["id"]): r for r in q_rows}
        ans_by_qid = {a.question_id: a for a in payload.answers}

        snapshots: list[dict[str, Any]] = []
        breakdown: list[GradedQuestionBreakdown] = []
        subtopic_stats: dict[str, list[int]] = {}  # subtopic -> [correct, total]
        obj_total = 0
        obj_correct = 0
        self_total = 0
        self_passed = 0

        for q in q_rows:
            qid = int(q["id"])
            qtype = str(q["question_type"])
            opts = json.loads(q["options_json"] or "[]")
            expected = [str(x).strip() for x in json.loads(q["correct_answers_json"] or "[]")]
            snapshots.append(
                {
                    "question_id": qid,
                    "version_tag": int(q["version_tag"]),
                    "question_type": qtype,
                    "subtopic": q["subtopic"],
                    "difficulty_level": q["difficulty_level"],
                    "prompt": q["prompt"],
                    "options": opts,
                    "correct_answers": expected,
                    "rubric_text": q["rubric_text"],
                    "question_source": q["question_source"],
                    "user_reviewed": bool(q["user_reviewed"]),
                }
            )
            sub_item = ans_by_qid.get(qid)
            selected = [s.strip() for s in (sub_item.selected_answers if sub_item else []) if s.strip()]

            if qtype == "self_eval_short":
                self_total += 1
                sp = bool(sub_item.self_eval_passed) if sub_item and sub_item.self_eval_passed is not None else False
                if sp:
                    self_passed += 1
                breakdown.append(
                    GradedQuestionBreakdown(
                        question_id=qid,
                        question_type="self_eval_short",
                        subtopic=q["subtopic"],
                        difficulty_level=q["difficulty_level"],
                        prompt=q["prompt"],
                        question_source=q["question_source"],
                        user_reviewed=bool(q["user_reviewed"]),
                        version_tag=int(q["version_tag"]),
                        is_objective=False,
                        is_correct=None,
                        self_eval_response=clean_optional_str(sub_item.self_eval_response) if sub_item else None,
                        self_eval_passed=sp,
                        explanation=q["explanation"],
                    )
                )
            else:
                obj_total += 1
                # Deterministic objective match (case-insensitive for true_false; exact set match for multi_select)
                if qtype == "true_false":
                    sel_norm = {s.lower() for s in selected}
                    exp_norm = {e.lower() for e in expected}
                    is_ok = bool(sel_norm) and sel_norm == exp_norm
                elif qtype == "multi_select":
                    is_ok = set(selected) == set(expected)
                else:
                    is_ok = len(selected) == 1 and selected[0] == expected[0]

                if is_ok:
                    obj_correct += 1
                bucket = subtopic_stats.setdefault(str(q["subtopic"]), [0, 0])
                bucket[1] += 1
                if is_ok:
                    bucket[0] += 1
                breakdown.append(
                    GradedQuestionBreakdown(
                        question_id=qid,
                        question_type=qtype,  # type: ignore[arg-type]
                        subtopic=q["subtopic"],
                        difficulty_level=q["difficulty_level"],
                        prompt=q["prompt"],
                        question_source=q["question_source"],
                        user_reviewed=bool(q["user_reviewed"]),
                        version_tag=int(q["version_tag"]),
                        is_objective=True,
                        is_correct=is_ok,
                        selected_answers=selected,
                        expected_answers=expected,
                        explanation=q["explanation"],
                    )
                )

        score_pct = round((obj_correct / obj_total) * 100.0, 2) if obj_total > 0 else None
        passing_pct = float(assessment["passing_score_pct"])
        passed = bool(score_pct is not None and score_pct >= passing_pct)

        weak_subtopics: list[WeakSubtopicItem] = []
        for subtopic, (corr, tot) in sorted(subtopic_stats.items()):
            acc = round((corr / tot) * 100.0, 1) if tot else 0.0
            if acc < passing_pct:
                weak_subtopics.append(
                    WeakSubtopicItem(
                        subtopic=subtopic,
                        correct_count=corr,
                        total_count=tot,
                        accuracy_pct=acc,
                        recommended_action=f"Schedule focused revision & practice on '{subtopic}' ({corr}/{tot} objective checks passed).",
                    )
                )

        # Look up current official proficiency WITHOUT mutating it!
        cand_level: str | None = None
        skill_id = assessment["skill_id"]
        if skill_id is not None:
            srow = conn.execute(
                "SELECT proficiency_level FROM skills WHERE id = ?;", (skill_id,)
            ).fetchone()
            if srow is not None:
                cand_level = srow["proficiency_level"]

        # Recommendation strictly separates quiz signal from verified repo/project evidence!
        # Objective quiz alone suggests at most L2/L3 (never auto-claims L4/L5 project mastery or auto-updates DB!).
        recommended_level: str | None = None
        if score_pct is not None and passed:
            max_quiz_suggest = "L3" if assessment["target_level"] in {"L3", "L4", "L5"} else assessment["target_level"]
            if cand_level is None or _LEVEL_RANK.get(max_quiz_suggest, 0) > _LEVEL_RANK.get(cand_level, 0):
                recommended_level = max_quiz_suggest
            else:
                recommended_level = cand_level
            rationale = (
                f"Passed objective check ({obj_correct}/{obj_total} = {score_pct:.1f}% >= {passing_pct:.0f}%). "
                f"Suggested readiness ceiling from quiz alone is {recommended_level} (L4/L5 still require verified project/code evidence). "
                f"Official Skills Matrix level ({cand_level or 'none'}) stays UNCHANGED until explicit confirmation."
            )
        elif score_pct is not None:
            recommended_level = cand_level or "L1"
            rationale = (
                f"Scored {obj_correct}/{obj_total} ({score_pct:.1f}% < {passing_pct:.0f}%). "
                f"Keep/consolidate at {recommended_level} and schedule revision sessions on weak subtopics."
            )
        else:
            rationale = "Only self-evaluated items were completed; add reviewed objective questions for score-based recommendation."

        cur = conn.execute(
            """
            INSERT INTO skill_assessment_attempts (
                assessment_id, track_id, skill_id, canonical_key, target_level, status,
                objective_score_pct, objective_correct_count, objective_total_count,
                self_eval_count, self_eval_passed_count, passed_threshold,
                question_snapshots_json, submitted_answers_json, grading_breakdown_json,
                weak_subtopics_json, recommended_level, recommendation_rationale,
                candidate_level_at_attempt, skill_level_auto_promoted,
                agent_run_id, started_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, 'completed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?);
            """,
            (
                assessment_id,
                assessment["track_id"],
                skill_id,
                assessment["canonical_key"],
                assessment["target_level"],
                score_pct,
                obj_correct,
                obj_total,
                self_total,
                self_passed,
                1 if passed else 0,
                json.dumps(snapshots),
                payload.model_dump_json(),
                json.dumps([g.model_dump() for g in breakdown]),
                json.dumps([w.model_dump() for w in weak_subtopics]),
                recommended_level,
                rationale,
                cand_level,
                agent_run_id,
                now,
                now,
            ),
        )
        attempt_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO study_planner_audit_logs (entity_type, entity_id, action, actor, details_json, created_at)
            VALUES ('assessment_attempt', ?, 'attempt_evaluated_no_auto_promote', 'user', ?, ?);
            """,
            (
                attempt_id,
                json.dumps({"score_pct": score_pct, "passed": passed, "weak_count": len(weak_subtopics)}),
                now,
            ),
        )
        return _hydrate_attempt(conn, attempt_id)


def list_attempts(
    db: DatabaseManager, *, assessment_id: int | None = None, canonical_key: str | None = None
) -> list[AssessmentAttemptResponse]:
    with db.connection() as conn:
        clauses: list[str] = []
        params: list[Any] = []
        if assessment_id is not None:
            clauses.append("assessment_id = ?")
            params.append(assessment_id)
        if canonical_key:
            clauses.append("canonical_key = ?")
            params.append(skill_gap_service._slugify_key(canonical_key))
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT id FROM skill_assessment_attempts {where_sql} ORDER BY id DESC;",
            tuple(params),
        ).fetchall()
        return [_hydrate_attempt(conn, int(r["id"])) for r in rows]


def get_attempt_detail(db: DatabaseManager, attempt_id: int) -> AssessmentAttemptResponse:
    with db.connection() as conn:
        return _hydrate_attempt(conn, attempt_id)


def confirm_proficiency_from_attempt(
    db: DatabaseManager,
    attempt_id: int,
    payload: ConfirmProficiencyRequest,
) -> AssessmentAttemptResponse:
    """Explicit user confirmation ONLY: update Skills Matrix L0-L5 + log history + record assessment evidence."""
    now = utc_now_iso()
    with db.connection() as conn:
        att = conn.execute(
            """
            SELECT a.*, sa.title AS assessment_title
            FROM skill_assessment_attempts a
            JOIN skill_assessments sa ON sa.id = a.assessment_id
            WHERE a.id = ?;
            """,
            (attempt_id,),
        ).fetchone()
        if att is None:
            raise NotFoundError(f"Assessment attempt {attempt_id} was not found.")
        skill_id = att["skill_id"]
        canon_key = str(att["canonical_key"])

    if skill_id is None:
        if not payload.create_skill_if_missing:
            raise BadRequestError(
                f"No skill record exists in Skills Matrix for '{canon_key}'. Set create_skill_if_missing=true to create it."
            )
        with db.connection() as conn:
            _, disp = _resolve_canonical(conn, canon_key, None)
        created_skill = skills_service.create_skill(
            db,
            SkillCreate(
                display_name=disp,
                category="technical",
                proficiency_level=payload.target_level,
                is_core_target_skill=True,
                notes=clean_optional_str(payload.notes),
                initial_reason=f"User confirmed after passing assessment attempt #{attempt_id}",
            ),
        )
        skill_id = created_skill.id
    else:
        reason = (
            clean_optional_str(payload.notes)
            or f"User confirmed proficiency {payload.target_level} after assessment attempt #{attempt_id} ({att['objective_score_pct']}%)."
        )
        skills_service.update_skill(
            db,
            int(skill_id),
            SkillUpdate(proficiency_level=payload.target_level, change_reason=reason),
        )

    # Record honest self-administered assessment evidence (user_declared, NOT auto-claimed production project evidence!)
    skills_service.add_skill_evidence(
        db,
        int(skill_id),
        SkillEvidenceCreate(
            evidence_type="assessment",
            title=f"Assessment Check: {att['assessment_title']} (#{attempt_id})",
            source_excerpt=(
                f"Objective score: {att['objective_correct_count']}/{att['objective_total_count']} "
                f"({att['objective_score_pct']}%). User explicitly confirmed proficiency {payload.target_level}."
            ),
            verification_status="user_declared",
        ),
    )

    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE skill_assessment_attempts
            SET skill_id = ?, user_confirmed_level = ?, user_confirmed_at = ?
            WHERE id = ?;
            """,
            (skill_id, payload.target_level, now, attempt_id),
        )
        conn.execute(
            "UPDATE skill_assessments SET skill_id = COALESCE(skill_id, ?) WHERE id = ?;",
            (skill_id, int(att["assessment_id"])),
        )
        conn.execute(
            """
            INSERT INTO study_planner_audit_logs (entity_type, entity_id, action, actor, details_json, created_at)
            VALUES ('assessment_attempt', ?, 'proficiency_explicitly_confirmed', 'user', ?, ?);
            """,
            (
                attempt_id,
                json.dumps({"skill_id": skill_id, "confirmed_level": payload.target_level}),
                now,
            ),
        )
        return _hydrate_attempt(conn, attempt_id)


def draft_questions_with_ollama(
    db: DatabaseManager,
    settings: Settings,
    assessment_id: int,
    payload: OllamaDraftQuestionsRequest,
    *,
    ollama_transport: httpx.BaseTransport | None = None,
) -> AssessmentDetailResponse:
    """Optionally draft unreviewed practice questions via local Ollama ONLY (zero candidate PII)."""
    detail = get_assessment_detail(db, assessment_id)
    prefs = load_ai_preferences(db, settings)
    ollama = OllamaProvider(
        settings,
        preferred_model=prefs.preferred_ollama_model,
        transport=ollama_transport,
    )
    hc = ollama.health_check()
    if hc.status != "available":
        raise BadRequestError(
            f"Local Ollama unavailable ({hc.status}: {hc.status_message}). Add curated/custom questions offline instead; Ollama is never installed automatically."
        )

    class _DraftOpt(_PydBase):
        key: str
        text: str

    class _DraftItem(_PydBase):
        question_type: str = "mcq"
        subtopic: str
        difficulty_level: str = "L2"
        prompt: str
        options: list[_DraftOpt] = []
        correct_answers: list[str] = []
        rubric_text: str | None = None
        explanation: str | None = None

    class _DraftOut(_PydBase):
        questions: list[_DraftItem]

    topic_focus = payload.subtopic or detail.canonical_key
    prompt = (
        f"Draft {payload.count} technical practice quiz questions on skill '{detail.canonical_key}' "
        f"(subtopic focus: '{topic_focus}', target level: {detail.target_level}).\n"
        "Output ONLY JSON matching schema {\"questions\": [...]}. "
        "Prefer 'mcq' with keys A/B/C/D and single correct_answers key."
    )
    try:
        res = ollama.generate_structured(
            AIGenerationRequest(
                task_id="assessments.draft_questions_ollama",
                system_instruction="You generate technical computer science review questions strictly as JSON.",
                prompt=prompt,
                model_name=prefs.preferred_ollama_model,
                timeout_seconds=prefs.request_timeout_seconds,
                max_output_tokens=min(900, prefs.max_output_tokens),
            ),
            _DraftOut,
        )
    except (ProviderExecutionError, Exception) as exc:
        raise BadRequestError(f"Ollama question drafting failed safely: {exc}") from exc

    raw_items = (res.structured_output or {}).get("questions") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise BadRequestError("Ollama returned no usable question drafts.")
    return save_ai_draft_questions(db, assessment_id, raw_items[: payload.count])

