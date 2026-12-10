"""P9.03 Category Scoring Rubrics, Orchestrated AI/Offline Evaluation, Post-Submit Reveal & Weak-Topic Tracking."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from typing import Any, Literal

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import clean_optional_str, decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.agents import AgentRunCreateRequest, AgentRunApprovalRequest
from app.schemas.assessments_planner import AssessmentCreateRequest
from app.schemas.learning_tracks import GenerateStarterTrackRequest
from app.schemas.mock_interviews import (
    EvaluationSource,
    IdealAnswerRevealResponse,
    MockInterviewEvaluateActionResponse,
    MockInterviewEvaluateRequest,
    MockInterviewEvaluationResponse,
    MockInterviewIdealFeedbackRequest,
    MockInterviewSelfReviewRequest,
    PendingCloudApprovalInfo,
    QuestionCategory,
    RubricDimensionScore,
    TrendDirection,
    WeakTopicAddToLearningRequest,
    WeakTopicClassification,
    WeakTopicItemResponse,
    WeakTopicLearningIntegrationResponse,
    WeakTopicSourceBreakdown,
    WeakTopicStatusUpdateRequest,
)
from app.services import assessments_service, learning_tracks_service, mock_interview_service
from app.services.agents.execution_policy import (
    POLICY_CLOUD_WITH_APPROVAL,
    POLICY_LOCAL_FIRST,
)

RUBRIC_VERSION = "rubric_v1.0"

# Every category rubric sums cleanly to weight = 1.00 across 4-5 explicit dimensions.
RUBRIC_DIMENSIONS: dict[str, tuple[tuple[str, str, float], ...]] = {
    "dsa": (
        ("problem_understanding", "Problem Understanding & Invariants", 0.20),
        ("correctness_logic", "Correctness & Algorithm Logic", 0.30),
        ("complexity_analysis", "Time & Space Complexity Analysis", 0.25),
        ("edge_cases", "Edge Cases & Constraint Handling", 0.15),
        ("clarity", "Communication & Code Clarity", 0.10),
    ),
    "python": (
        ("language_semantics", "Python Semantics & Runtime Accuracy", 0.35),
        ("correctness_code", "Code Quality & Bug Avoidance", 0.25),
        ("memory_performance", "Memory, Complexity & Pythonic Idioms", 0.20),
        ("edge_cases_errors", "Edge Cases & Exception Safety", 0.10),
        ("clarity", "Explanation Clarity", 0.10),
    ),
    "sql": (
        ("query_correctness", "Relational Logic & Output Correctness", 0.35),
        ("null_edge_cases", "NULL, Ties & Fan-Out Edge Handling", 0.25),
        ("clauses_windows", "Clause Order, Joins, CTEs & Windows", 0.25),
        ("performance_indexes", "Index Sargability & Efficiency", 0.15),
    ),
    "ml": (
        ("conceptual_rigor", "Core ML Theory & Mechanism", 0.30),
        ("leakage_validation", "Data Leakage & Validation Rigor", 0.30),
        ("metrics_tradeoffs", "Metrics, Regularization & Trade-Offs", 0.25),
        ("practical_deployment", "Production Constraints & Monitoring", 0.15),
    ),
    "technical": (
        ("core_accuracy", "Technical & Architectural Accuracy", 0.35),
        ("tradeoff_depth", "Design Trade-Offs & Alternatives", 0.25),
        ("reliability_scale", "Failure Modes, Reliability & Scale", 0.25),
        ("clarity", "Structured Communication Clarity", 0.15),
    ),
    "hr": (
        ("star_structure", "STAR Structure & Conciseness", 0.30),
        ("personal_ownership", "Personal Action & Accountability", 0.30),
        ("reflection_learning", "Honest Reflection & Growth Signal", 0.25),
        ("authenticity_clarity", "Factual Grounding & Clarity", 0.15),
    ),
    "project_deep_dive": (
        ("architecture_clarity", "Verified Architecture & Data Flow", 0.30),
        ("ownership_precision", "Honest Contribution Scope", 0.25),
        ("tradeoff_depth", "Engineering Decisions & Trade-Offs", 0.25),
        ("evidence_humility", "Evidence Fidelity & Limitations", 0.20),
    ),
}

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "when",
        "where",
        "which",
        "while",
        "what",
        "your",
        "about",
        "between",
        "only",
        "each",
        "without",
        "using",
        "over",
        "than",
        "more",
        "also",
        "both",
        "such",
        "like",
        "cleanly",
        "must",
    }
)


def _tokenize_terms(text: str) -> set[str]:
    low = text.lower()
    raw = set(re.findall(r"[a-z0-9_+#/@]+", low))
    return {t for t in raw if len(t) >= 2 and t not in _STOPWORDS}


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _topic_key_for_row(
    category: str, topic: str, canonical_skill_key: str | None
) -> str:
    canon = clean_optional_str(canonical_skill_key)
    if canon:
        return canon.lower()
    return f"{category}_{_slugify(topic)}"


def _compute_weighted_totals(
    category: str, raw_scores: dict[str, tuple[float, str]]
) -> tuple[list[RubricDimensionScore], float, float]:
    dims = RUBRIC_DIMENSIONS[category]
    out_dims: list[RubricDimensionScore] = []
    weighted_0_5 = 0.0
    for dim_key, dim_label, weight in dims:
        sc_raw, rationale = raw_scores.get(dim_key, (2.5, "Baseline evaluation applied."))
        sc = round(max(0.0, min(5.0, float(sc_raw))), 2)
        w_pts = round(sc * weight, 4)
        weighted_0_5 += sc * weight
        out_dims.append(
            RubricDimensionScore(
                dimension_key=dim_key,
                label=dim_label,
                weight=weight,
                score_0_to_5=sc,
                weighted_points=w_pts,
                rationale=rationale,
            )
        )
    weighted_0_5 = round(weighted_0_5, 2)
    pct = round(max(0.0, min(100.0, (weighted_0_5 / 5.0) * 100.0)), 2)
    return out_dims, weighted_0_5, pct


def evaluate_answer_deterministic(
    sq_row: sqlite3.Row,
    answer_text: str,
) -> dict[str, Any]:
    """Deterministic offline category-specific evaluator (no LLM or code execution)."""
    category = str(sq_row["category"])
    topic = str(sq_row["topic"])
    expected_fmt = str(sq_row["expected_answer_format"])
    key_concepts = decode_json_list(sq_row["key_concepts_json"])
    common_mistakes = decode_json_list(sq_row["common_mistakes_json"])

    ans_low = answer_text.lower()
    ans_tokens = _tokenize_terms(answer_text)
    words = [w for w in answer_text.strip().split() if w]
    word_cnt = len(words)

    # 1. Concept matching via direct phrase substring or high token overlap
    matched_concepts: list[str] = []
    missing_concepts: list[str] = []
    for kc in key_concepts:
        kc_tokens = _tokenize_terms(kc)
        if not kc_tokens:
            continue
        overlap = len(kc_tokens & ans_tokens) / len(kc_tokens)
        if overlap >= 0.45 or any(tok in ans_low for tok in kc_tokens if len(tok) >= 5 and len(kc_tokens) <= 2):
            matched_concepts.append(kc)
        else:
            missing_concepts.append(kc)

    concept_ratio = (
        len(matched_concepts) / len(key_concepts) if key_concepts else (0.7 if word_cnt >= 25 else 0.4)
    )

    # 2. Structural & domain signal detection per category
    has_complexity = bool(re.search(r"(?i)\bo\s*\([^)]+\)|time\s+complexity|space\s+complexity|auxiliary\s+space", answer_text))
    has_code_blocks = bool(re.search(r"\b(def |return |while |for |if |SELECT |FROM |JOIN |WITH |GROUP BY|OVER\s*\()\b", answer_text, re.IGNORECASE))
    has_edge_signals = bool(re.search(r"(?i)\b(edge\s+case|empty|null|duplicate|tie|cycle|negative|overflow|skew|fallback|error|exception)\b", answer_text))
    has_tradeoff_signals = bool(re.search(r"(?i)\b(trade-?off|versus|vs\.?|instead|alternatively|latency|memory|cost|advantage|drawback|limitation)\b", answer_text))

    # Substance multiplier prevents 4-word answers from scoring high even by hitting a buzzword
    substance_factor = min(1.0, word_cnt / 35.0)
    base_concept_score = 5.0 * (0.75 * concept_ratio + 0.25 * substance_factor)

    strengths: list[str] = []
    misconceptions: list[str] = []
    improvements: list[str] = []
    raw_dims: dict[str, tuple[float, str]] = {}

    if category == "dsa":
        logic_score = base_concept_score + (0.6 if has_code_blocks else -0.7)
        comp_score = 4.6 if has_complexity else (2.4 if concept_ratio > 0.5 else 1.2)
        if not has_complexity:
            improvements.append("Explicitly state both time and auxiliary space complexity using Big-O notation.")
        edge_score = (3.8 * concept_ratio + 1.1) if has_edge_signals else max(1.0, 2.8 * concept_ratio)
        if not has_edge_signals:
            improvements.append("Walk through boundary cases explicitly (empty input, duplicates, negative/cyclic inputs).")
        clarity_score = min(5.0, 2.0 + 2.5 * substance_factor + (0.5 if "\n" in answer_text else 0.0))
        raw_dims = {
            "problem_understanding": (
                min(5.0, 1.5 + 3.2 * concept_ratio + (0.3 if word_cnt >= 20 else 0.0)),
                f"Matched {len(matched_concepts)}/{max(1, len(key_concepts))} core invariant concepts.",
            ),
            "correctness_logic": (
                logic_score,
                "Code structure / algorithmic steps detected cleanly."
                if has_code_blocks
                else "Explained prose steps, though runnable pseudocode or concrete code structure was sparse.",
            ),
            "complexity_analysis": (
                comp_score,
                "Explicit Big-O time/space complexity detected."
                if has_complexity
                else "Explicit Big-O time & space complexity bounds were omitted.",
            ),
            "edge_cases": (
                edge_score,
                "Boundary/duplicate/edge handling mentioned."
                if has_edge_signals
                else "Boundary conditions need explicit coverage.",
            ),
            "clarity": (clarity_score, f"Response length: {word_cnt} word(s)."),
        }
    elif category == "python":
        has_py_construct = bool(
            re.search(r"\b(is None|__enter__|__exit__|__hash__|__eq__|yield|wraps|deepcopy|gil|asyncio|multiprocessing|with\s+)\b", ans_low)
        )
        raw_dims = {
            "language_semantics": (
                min(5.0, base_concept_score + (0.7 if has_py_construct else -0.4)),
                f"Python runtime semantics matched {len(matched_concepts)}/{max(1, len(key_concepts))} expected concepts.",
            ),
            "correctness_code": (
                min(5.0, base_concept_score + (0.6 if has_code_blocks else -0.5)),
                "Concrete Python syntax included." if has_code_blocks else "Consider adding a concise Python code snippet illustrating the pattern.",
            ),
            "memory_performance": (
                min(5.0, 1.8 + 2.5 * concept_ratio + (0.7 if re.search(r"(?i)\b(o\(1\)|o\(n\)|memory|stream|refcount|hash|stack|thread|process)\b", answer_text) else 0.0)),
                "Assesses memory/execution complexity signals.",
            ),
            "edge_cases_errors": (
                min(5.0, (3.6 * concept_ratio + 1.0) if has_edge_signals or "except" in ans_low or "finally" in ans_low else 2.2 * substance_factor),
                "Checks exception, mutability, or sentinel pitfalls.",
            ),
            "clarity": (
                min(5.0, 2.0 + 2.6 * substance_factor),
                f"Response depth: {word_cnt} word(s).",
            ),
        }
        if not has_py_construct and expected_fmt == "code_python":
            improvements.append("Reference concrete Python runtime primitives (`None` check, `with`, `@functools.wraps`, `yield`, or GIL mechanics).")
    elif category == "sql":
        has_sql = bool(re.search(r"(?i)\b(select|from|join|left join|where|group by|having|over|partition|cte|with|not exists|is null|count\()\b", answer_text))
        has_null_safety = bool(re.search(r"(?i)\b(is null|is not null|not exists|coalesce|unknown|three-valued|count\([a-z0-9_.]+\))\b", answer_text))
        raw_dims = {
            "query_correctness": (
                min(5.0, base_concept_score + (0.7 if has_sql else -0.8)),
                "Valid SQL relational phrasing present." if has_sql else "Missing concrete SQL clauses (`SELECT`/`JOIN`/`CTE`).",
            ),
            "null_edge_cases": (
                min(5.0, 1.5 + 2.5 * concept_ratio + (1.0 if has_null_safety else 0.0)),
                "Addresses NULL/tie/fan-out traps." if has_null_safety else "Explicitly guard NULL 3-valued logic, COUNT(*) vs COUNT(col), or ties.",
            ),
            "clauses_windows": (
                min(5.0, 1.8 + 2.6 * concept_ratio + (0.6 if has_sql else 0.0)),
                f"SQL clause/window coverage: {len(matched_concepts)}/{max(1, len(key_concepts))} concepts.",
            ),
            "performance_indexes": (
                min(5.0, 2.0 + 2.0 * concept_ratio + (1.0 if re.search(r"(?i)\b(index|sargable|scan|leftmost|b-tree|pre-aggregat)\b", answer_text) else 0.0)),
                "Evaluates query-plan / index impact.",
            ),
        }
        if not has_sql:
            improvements.append("Include an actual SQL query or CTE illustrating the exact clauses and predicate placement.")
    elif category == "ml":
        has_val_rigor = bool(re.search(r"(?i)\b(pipeline|fold|cv|train_test_split|leak|precision|recall|pr-auc|threshold|drift|psi|regulariz|bias|variance)\b", answer_text))
        raw_dims = {
            "conceptual_rigor": (
                min(5.0, base_concept_score + (0.5 if has_val_rigor else -0.4)),
                f"Covered {len(matched_concepts)}/{max(1, len(key_concepts))} core ML concepts.",
            ),
            "leakage_validation": (
                min(5.0, 1.4 + 2.6 * concept_ratio + (1.0 if has_val_rigor else 0.0)),
                "Strong validation/leakage framing." if has_val_rigor else "Clarify exact train-only fit boundary (`Pipeline` inside CV) or metric rationale.",
            ),
            "metrics_tradeoffs": (
                min(5.0, 1.6 + 2.5 * concept_ratio + (0.9 if has_tradeoff_signals else 0.0)),
                "Trade-offs between alternative metrics/models.",
            ),
            "practical_deployment": (
                min(5.0, 1.8 + 2.2 * concept_ratio + (0.8 if re.search(r"(?i)\b(prod|production|monitor|latency|cost|calibra|serving)\b", answer_text) else 0.0)),
                "Production / serving realism check.",
            ),
        }
    elif category in {"technical", "project_deep_dive"}:
        first_dim = "core_accuracy" if category == "technical" else "architecture_clarity"
        second_dim = "tradeoff_depth"
        third_dim = "reliability_scale" if category == "technical" else "ownership_precision"
        fourth_dim = "clarity" if category == "technical" else "evidence_humility"
        has_own = bool(re.search(r"\b(i built|i implemented|i designed|i wrote|my contribution|personally|we|limited)\b", ans_low))
        raw_dims = {
            first_dim: (
                min(5.0, base_concept_score + (0.4 if has_tradeoff_signals else 0.0)),
                f"Matched {len(matched_concepts)}/{max(1, len(key_concepts))} core architecture/mechanism concepts.",
            ),
            second_dim: (
                min(5.0, 1.5 + 2.5 * concept_ratio + (1.0 if has_tradeoff_signals else 0.0)),
                "Explicit trade-offs/alternatives analyzed." if has_tradeoff_signals else "Explain why alternatives were rejected and what trade-offs remain.",
            ),
            third_dim: (
                min(5.0, 1.6 + 2.4 * concept_ratio + (0.9 if (has_edge_signals or has_own) else 0.0)),
                "Evaluates failure resilience / clear ownership scope.",
            ),
            fourth_dim: (
                min(5.0, 2.0 + 2.4 * substance_factor),
                f"Clarity & grounded specificity ({word_cnt} words).",
            ),
        }
    else:  # hr STAR evaluation
        star_hits = sum(
            1
            for pat in (
                r"(?i)\b(situation|context|project|team)\b",
                r"(?i)\b(task|goal|needed to|responsible)\b",
                r"(?i)\b(action|i diagnosed|i wrote|i tested|i refactored|i talked|i aligned|i fixed)\b",
                r"(?i)\b(result|outcome|learned|prevent|improved|resolved)\b",
            )
            if re.search(pat, answer_text)
        )
        i_pronouns = len(re.findall(r"\b(?:i|my)\b", ans_low))
        we_only = bool(re.search(r"\bwe\b", ans_low)) and i_pronouns == 0
        if we_only:
            misconceptions.append("Used 'we' without specifying your personal technical action ('I diagnosed / built / owned...').")
            improvements.append("Make your own individual action unmistakable (`I did X...`) alongside team context.")
        if star_hits < 3:
            improvements.append("Follow concise STAR framing: Situation/Task -> personal Action -> verified Result + lesson learned.")
        raw_dims = {
            "star_structure": (
                min(5.0, 1.2 + star_hits * 0.9 + 0.3 * substance_factor),
                f"Detected {star_hits}/4 STAR structural elements.",
            ),
            "personal_ownership": (
                min(5.0, 4.4 if i_pronouns >= 2 else (3.0 if i_pronouns == 1 else 1.5)),
                "Clear first-person technical ownership." if i_pronouns >= 2 else "Strengthen individual ownership ('I implemented/resolved...') instead of passive framing.",
            ),
            "reflection_learning": (
                min(5.0, 1.5 + 3.0 * concept_ratio + (0.5 if re.search(r"(?i)\b(learn|prevent|guardrail|next time|improve)\b", answer_text) else 0.0)),
                "Reflection and preventive habit signal.",
            ),
            "authenticity_clarity": (
                min(5.0, 2.0 + 2.6 * substance_factor),
                f"Clarity and grounded specificity ({word_cnt} words). Note: automated rules cannot verify real-world HR factual accuracy.",
            ),
        }

    # Check common traps/antipatterns conservatively (only warn when clear positive mismatch phrasing appears or trap missing)
    for cm in common_mistakes:
        cm_low = cm.lower()
        if "count(*)" in cm_low and "count(*)" in ans_low and "count(a." not in ans_low:
            misconceptions.append(f"Potential SQL pitfall: {cm}")
        elif "not in" in cm_low and "not in" in ans_low and "not exists" not in ans_low and "is null" not in ans_low:
            misconceptions.append(f"Potential NULL trap: {cm}")
        elif "or []" in cm_low and ("or []" in ans_low or "or list" in ans_low):
            misconceptions.append(f"Potential Python sentinel trap: {cm}")

    if matched_concepts:
        strengths.append(f"Addressed key concept(s): {', '.join(matched_concepts[:3])}.")
    if has_complexity and category in {"dsa", "python"}:
        strengths.append("Included explicit time/space asymptotic reasoning.")
    if has_tradeoff_signals and category in {"technical", "ml", "project_deep_dive"}:
        strengths.append("Articulated concrete design trade-offs rather than a one-sided summary.")
    if not strengths:
        strengths.append("Submitted an initial attempt covering part of the prompt domain.")

    for mc in missing_concepts[:4]:
        improvements.append(f"Cover missing point: {mc}")

    dim_list, weighted_0_5, pct = _compute_weighted_totals(category, raw_dims)

    followups_by_cat = {
        "dsa": [
            f"How would your `{topic}` approach change under strict O(1) auxiliary space or streaming input constraints?",
            "Walk step-by-step through the trickiest adversarial edge case in your solution.",
        ],
        "python": [
            f"What subtle runtime bug appears when scaling `{topic}` to untrusted inputs or concurrent workers?",
            "How would you write a minimal pytest assertion verifying that invariant?",
        ],
        "sql": [
            f"Inspecting `{topic}`: what happens if join keys contain `NULL` or 1:N duplicate rows?",
            "Which index key order would make `EXPLAIN QUERY PLAN` avoid a full scan here?",
        ],
        "ml": [
            f"In `{topic}`, how would you detect silent offline-to-online failure before delayed business labels arrive?",
            "What concrete ablation proves this choice beats a simple baseline?",
        ],
        "technical": [
            f"If traffic or write contention grew 20x around `{topic}`, what bottleneck breaks first?",
            "What observability signal would pinpoint root cause within 5 minutes?",
        ],
        "project_deep_dive": [
            "Which exact file/module implements that claim, and what part remains unfinished or unmeasured?",
            "If rewriting that component with your current knowledge, what one design choice would you change?",
        ],
        "hr": [
            "What concrete trade-off or stakeholder constraint made that decision difficult at the time?",
            "How did that experience concretely change your engineering workflow afterwards?",
        ],
    }

    structure_hints = {
        "dsa": "Intuition -> Invariant -> Clean Code -> Time/Space Complexity -> Duplicate/Empty Edge Cases.",
        "python": "Runtime Rule (`__defaults__`/GIL/Hash) -> Safe Idiomatic Snippet -> Pitfall & Exception Safety.",
        "sql": "Target Output Grain -> Join/CTE Predicate Placement (`ON` vs `WHERE`) -> NULL/Tie Handling -> Index Note.",
        "ml": "Problem Diagnosis -> Exact Leakage/Math Mechanism -> Pipeline/Metric Choice -> Production Monitoring.",
        "technical": "Core Mechanism -> Concrete Example -> Alternative Trade-Off -> Failure/Scale Mitigation.",
        "project_deep_dive": "Problem -> Verified Architecture & Boundaries -> Your Exact Code Ownership -> Trade-Off & Limitation.",
        "hr": "Concise Context (Situation/Task, 20%) -> First-Person Action (60%) -> Truthful Result & Lesson (20%).",
    }

    return {
        "rubric_version": RUBRIC_VERSION,
        "evaluation_source": "deterministic",
        "is_estimate_disclaimer": (
            "Rule-based deterministic rubric score (key-concept coverage + structural/complexity heuristics). "
            "Does not execute submitted code or replace live interviewer judgment."
        ),
        "model_name": None,
        "agent_run_id": None,
        "overall_score_pct": pct,
        "weighted_score_0_to_5": weighted_0_5,
        "dimension_scores": dim_list,
        "strengths": strengths,
        "missing_concepts": missing_concepts,
        "misconceptions": misconceptions,
        "improvements": list(dict.fromkeys(improvements))[:6],
        "better_structure_hint": structure_hints.get(category, structure_hints["technical"]),
        "follow_up_questions": followups_by_cat.get(category, followups_by_cat["technical"]),
        "evaluator_confidence": "low" if category == "hr" else "medium",
        "limitation_note": (
            "Offline heuristic evaluation checks concept coverage, complexity/SQL/Python signals, and known antipatterns; "
            "it cannot verify execution correctness or personal real-world HR claims."
        ),
    }


def _row_to_evaluation_response(
    conn: sqlite3.Connection, row: sqlite3.Row, sq_row: sqlite3.Row | None = None
) -> MockInterviewEvaluationResponse:
    dims_raw = json.loads(row["dimension_scores_json"] or "[]")
    dims = [RubricDimensionScore(**d) for d in dims_raw]
    revealed = bool(row["ideal_answer_revealed"])
    revealed_ref: IdealAnswerRevealResponse | None = None
    if revealed:
        qrow = sq_row or conn.execute(
            "SELECT * FROM mock_interview_session_questions WHERE id = ?;",
            (int(row["session_question_id"]),),
        ).fetchone()
        if qrow is not None:
            revealed_ref = _build_ideal_answer_payload(qrow, row)
    useful_raw = row["ideal_answer_useful"]
    return MockInterviewEvaluationResponse(
        id=int(row["id"]),
        session_id=int(row["session_id"]),
        session_question_id=int(row["session_question_id"]),
        answer_id=int(row["answer_id"]),
        rubric_version=row["rubric_version"],
        category=row["category"],
        evaluation_source=row["evaluation_source"],
        is_estimate_disclaimer=row["is_estimate_disclaimer"],
        model_name=row["model_name"],
        agent_run_id=row["agent_run_id"],
        overall_score_pct=row["overall_score_pct"],
        weighted_score_0_to_5=row["weighted_score_0_to_5"],
        dimension_scores=dims,
        strengths=decode_json_list(row["strengths_json"]),
        missing_concepts=decode_json_list(row["missing_concepts_json"]),
        misconceptions=decode_json_list(row["misconceptions_json"]),
        improvements=decode_json_list(row["improvements_json"]),
        better_structure_hint=row["better_structure_hint"],
        follow_up_questions=decode_json_list(row["follow_up_questions_json"]),
        reference_revealed=revealed,
        reference_revealed_at=row["ideal_answer_revealed_at"],
        reference_useful=None if useful_raw is None else bool(useful_raw),
        evaluator_confidence=row["evaluator_confidence"],
        limitation_note=row["limitation_note"],
        evaluated_revision_number=int(row["evaluated_revision_number"]),
        revealed_reference=revealed_ref,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _upsert_evaluation_in_conn(
    conn: sqlite3.Connection,
    *,
    sq_row: sqlite3.Row,
    ans_row: sqlite3.Row,
    eval_payload: dict[str, Any],
    now: str,
) -> int:
    sq_id = int(sq_row["id"])
    dims_json = json.dumps(
        [
            d.model_dump() if isinstance(d, RubricDimensionScore) else d
            for d in eval_payload["dimension_scores"]
        ],
        ensure_ascii=False,
    )
    existing = conn.execute(
        "SELECT id FROM mock_interview_evaluations WHERE session_question_id = ?;",
        (sq_id,),
    ).fetchone()
    rev_num = int(ans_row["revision_count"]) + 1
    if existing is None:
        cur = conn.execute(
            """
            INSERT INTO mock_interview_evaluations (
                session_id, session_question_id, answer_id, rubric_version, category,
                evaluation_source, is_estimate_disclaimer, model_name, agent_run_id,
                overall_score_pct, weighted_score_0_to_5, dimension_scores_json,
                strengths_json, missing_concepts_json, misconceptions_json, improvements_json,
                better_structure_hint, follow_up_questions_json, evaluator_confidence,
                limitation_note, evaluated_revision_number, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                int(sq_row["session_id"]),
                sq_id,
                int(ans_row["id"]),
                eval_payload["rubric_version"],
                sq_row["category"],
                eval_payload["evaluation_source"],
                eval_payload["is_estimate_disclaimer"],
                eval_payload.get("model_name"),
                eval_payload.get("agent_run_id"),
                eval_payload.get("overall_score_pct"),
                eval_payload.get("weighted_score_0_to_5"),
                dims_json,
                json.dumps(eval_payload.get("strengths", []), ensure_ascii=False),
                json.dumps(eval_payload.get("missing_concepts", []), ensure_ascii=False),
                json.dumps(eval_payload.get("misconceptions", []), ensure_ascii=False),
                json.dumps(eval_payload.get("improvements", []), ensure_ascii=False),
                eval_payload.get("better_structure_hint"),
                json.dumps(eval_payload.get("follow_up_questions", []), ensure_ascii=False),
                eval_payload.get("evaluator_confidence", "medium"),
                eval_payload.get("limitation_note"),
                rev_num,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)

    eval_id = int(existing["id"])
    conn.execute(
        """
        UPDATE mock_interview_evaluations
        SET evaluation_source = ?, is_estimate_disclaimer = ?, model_name = ?, agent_run_id = ?,
            overall_score_pct = ?, weighted_score_0_to_5 = ?, dimension_scores_json = ?,
            strengths_json = ?, missing_concepts_json = ?, misconceptions_json = ?, improvements_json = ?,
            better_structure_hint = ?, follow_up_questions_json = ?, evaluator_confidence = ?,
            limitation_note = ?, evaluated_revision_number = ?, updated_at = ?
        WHERE id = ?;
        """,
        (
            eval_payload["evaluation_source"],
            eval_payload["is_estimate_disclaimer"],
            eval_payload.get("model_name"),
            eval_payload.get("agent_run_id"),
            eval_payload.get("overall_score_pct"),
            eval_payload.get("weighted_score_0_to_5"),
            dims_json,
            json.dumps(eval_payload.get("strengths", []), ensure_ascii=False),
            json.dumps(eval_payload.get("missing_concepts", []), ensure_ascii=False),
            json.dumps(eval_payload.get("misconceptions", []), ensure_ascii=False),
            json.dumps(eval_payload.get("improvements", []), ensure_ascii=False),
            eval_payload.get("better_structure_hint"),
            json.dumps(eval_payload.get("follow_up_questions", []), ensure_ascii=False),
            eval_payload.get("evaluator_confidence", "medium"),
            eval_payload.get("limitation_note"),
            rev_num,
            now,
            eval_id,
        ),
    )
    return eval_id


def run_deterministic_eval_in_conn(
    conn: sqlite3.Connection,
    *,
    sq_row: sqlite3.Row,
    ans_row: sqlite3.Row,
    now: str,
) -> int:
    eval_data = evaluate_answer_deterministic(sq_row, str(ans_row["current_answer_text"]))
    return _upsert_evaluation_in_conn(
        conn, sq_row=sq_row, ans_row=ans_row, eval_payload=eval_data, now=now
    )


def _normalize_ai_rubric_output(
    *,
    sq_row: sqlite3.Row,
    ai_data: dict[str, Any],
    source: Literal["local_llm", "cloud_llm_with_consent"],
    model_name: str | None,
    agent_run_id: int,
) -> dict[str, Any]:
    """Validate LLM rubric output strictly against known category dimensions; backend computes totals."""
    category = str(sq_row["category"])
    dim_map: dict[str, tuple[float, str]] = {}
    ai_dims = ai_data.get("dimension_scores") or {}
    if isinstance(ai_dims, list):
        for entry in ai_dims:
            if isinstance(entry, dict) and entry.get("dimension_key"):
                dim_map[str(entry["dimension_key"])] = (
                    float(entry.get("score_0_to_5", 2.5)),
                    str(entry.get("rationale") or "AI rubric score."),
                )
    elif isinstance(ai_dims, dict):
        for k, v in ai_dims.items():
            if isinstance(v, dict):
                dim_map[str(k)] = (float(v.get("score_0_to_5", 2.5)), str(v.get("rationale") or "AI rubric score."))
            else:
                dim_map[str(k)] = (float(v), "AI rubric assessment.")

    # Fill any dimension omitted by LLM with neutral baseline so all dimension weights remain 1.00
    for dim_key, _lbl, _w in RUBRIC_DIMENSIONS[category]:
        if dim_key not in dim_map:
            dim_map[dim_key] = (2.5, "Dimension omitted by AI output; neutral baseline retained.")

    dims, w_0_5, pct = _compute_weighted_totals(category, dim_map)
    src_label = "Local Ollama LLM" if source == "local_llm" else "User-consented Gemini Cloud LLM"
    return {
        "rubric_version": RUBRIC_VERSION,
        "evaluation_source": source,
        "is_estimate_disclaimer": (
            f"{src_label} estimated feedback under {RUBRIC_VERSION} weights (weighted totals computed deterministically). "
            "Treat AI feedback as coaching guidance, not ground truth."
        ),
        "model_name": model_name,
        "agent_run_id": agent_run_id,
        "overall_score_pct": pct,
        "weighted_score_0_to_5": w_0_5,
        "dimension_scores": dims,
        "strengths": [str(x) for x in (ai_data.get("strengths") or [])][:6],
        "missing_concepts": [str(x) for x in (ai_data.get("missing_concepts") or [])][:6],
        "misconceptions": [str(x) for x in (ai_data.get("misconceptions") or [])][:6],
        "improvements": [str(x) for x in (ai_data.get("improvements") or [])][:6],
        "better_structure_hint": clean_optional_str(ai_data.get("better_structure_hint")),
        "follow_up_questions": [str(x) for x in (ai_data.get("follow_up_questions") or [])][:4],
        "evaluator_confidence": "medium",
        "limitation_note": f"Generated by {src_label} using privacy-gated structured rubric JSON.",
    }


def _persist_orchestrator_eval(
    db: DatabaseManager,
    *,
    session_id: int,
    sq_id: int,
    run_result_data: dict[str, Any],
    source: Literal["local_llm", "cloud_llm_with_consent"],
    model_name: str | None,
    agent_run_id: int,
) -> MockInterviewEvaluationResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        sq_row = conn.execute(
            "SELECT * FROM mock_interview_session_questions WHERE id = ? AND session_id = ?;",
            (sq_id, session_id),
        ).fetchone()
        ans_row = conn.execute(
            "SELECT * FROM mock_interview_answers WHERE session_question_id = ?;", (sq_id,)
        ).fetchone()
        if sq_row is None or ans_row is None:
            raise NotFoundError("Submitted answer for this interview question was not found.")
        normalized = _normalize_ai_rubric_output(
            sq_row=sq_row,
            ai_data=run_result_data,
            source=source,
            model_name=model_name,
            agent_run_id=agent_run_id,
        )
        eval_id = _upsert_evaluation_in_conn(
            conn, sq_row=sq_row, ans_row=ans_row, eval_payload=normalized, now=now
        )
        mock_interview_service._append_audit(
            conn,
            session_id=session_id,
            session_question_id=sq_id,
            action="answer_evaluated_ai",
            actor=source,
            details={"evaluation_id": eval_id, "agent_run_id": agent_run_id, "score_pct": normalized["overall_score_pct"]},
            now=now,
        )
        erow = conn.execute(
            "SELECT * FROM mock_interview_evaluations WHERE id = ?;", (eval_id,)
        ).fetchone()
        assert erow is not None
        return _row_to_evaluation_response(conn, erow, sq_row)


def evaluate_session_question(
    db: DatabaseManager,
    *,
    session_id: int,
    session_question_id: int,
    payload: MockInterviewEvaluateRequest,
    orchestrator: Any,
    settings: Settings,
) -> MockInterviewEvaluateActionResponse:
    """Evaluate an already-submitted interview answer via deterministic, local Ollama, or consented Gemini."""
    now = utc_now_iso()
    with db.connection() as conn:
        sq_row = conn.execute(
            "SELECT * FROM mock_interview_session_questions WHERE id = ? AND session_id = ?;",
            (session_question_id, session_id),
        ).fetchone()
        if sq_row is None:
            raise NotFoundError(f"Session question {session_question_id} not found in session {session_id}.")
        if sq_row["state"] != "answered":
            raise ConflictError(
                f"Evaluation is only allowed after submitting an answer (question state is '{sq_row['state']}')."
            )
        ans_row = conn.execute(
            "SELECT * FROM mock_interview_answers WHERE session_question_id = ?;",
            (session_question_id,),
        ).fetchone()
        if ans_row is None:
            raise ConflictError("No submitted answer exists to evaluate.")

        category = str(sq_row["category"])
        dim_specs = [
            {"dimension_key": dk, "label": dl, "weight": dw}
            for dk, dl, dw in RUBRIC_DIMENSIONS[category]
        ]
        ai_input_payload = {
            "session_id": session_id,
            "session_question_id": session_question_id,
            "category": category,
            "topic": sq_row["topic"],
            "difficulty": sq_row["difficulty"],
            "question_text": sq_row["question_text"],
            "expected_answer_format": sq_row["expected_answer_format"],
            "key_concepts": decode_json_list(sq_row["key_concepts_json"]),
            "rubric_dimensions": dim_specs,
            "submitted_answer": ans_row["current_answer_text"],
        }

    # Mode 1: Deterministic offline evaluation
    if payload.mode == "deterministic":
        with db.transaction() as conn:
            sq_r = conn.execute(
                "SELECT * FROM mock_interview_session_questions WHERE id = ?;",
                (session_question_id,),
            ).fetchone()
            ans_r = conn.execute(
                "SELECT * FROM mock_interview_answers WHERE session_question_id = ?;",
                (session_question_id,),
            ).fetchone()
            assert sq_r is not None and ans_r is not None
            eval_id = run_deterministic_eval_in_conn(conn, sq_row=sq_r, ans_row=ans_r, now=now)
            erow = conn.execute("SELECT * FROM mock_interview_evaluations WHERE id = ?;", (eval_id,)).fetchone()
            assert erow is not None
            eval_resp = _row_to_evaluation_response(conn, erow, sq_r)
        return MockInterviewEvaluateActionResponse(
            status="evaluated",
            evaluation=eval_resp,
            session=mock_interview_service.get_session_detail(db, session_id),
            provider_notice="Evaluated deterministically offline at Rs. 0.",
        )

    # Mode 2 & 3: Local Ollama or User-Consented Gemini strictly via P6.01 AgentOrchestrator + Privacy Gate
    if orchestrator is None:
        return MockInterviewEvaluateActionResponse(
            status="provider_unavailable",
            session=mock_interview_service.get_session_detail(db, session_id),
            provider_notice="AgentOrchestrator is unavailable in this app instance; deterministic evaluation remains active.",
        )

    run_detail = orchestrator.submit_run(
        AgentRunCreateRequest(
            task_id="interview_prep.evaluate_answer",
            payload=ai_input_payload,
            requested_provider=payload.mode,
            execution_policy=(
                POLICY_CLOUD_WITH_APPROVAL
                if payload.mode == "gemini_free"
                else POLICY_LOCAL_FIRST
            ),
            model_name=payload.model_name,
            execution_mode="sync",
            approval_token=payload.approval_token,
            confirm_external_data_warning=payload.confirm_external_data_warning,
            input_refs={
                "session_id": session_id,
                "session_question_id": session_question_id,
            },
        )
    )

    if run_detail.status == "awaiting_approval":
        pa = run_detail.pending_approval
        return MockInterviewEvaluateActionResponse(
            status="awaiting_approval",
            pending_cloud_approval=PendingCloudApprovalInfo(
                run_id=run_detail.id,
                approval_token=pa.approval_token if pa else None,
                provider="gemini_free",
                model_name=run_detail.model_name,
                privacy_gate_status=run_detail.privacy_gate_status,
                sanitized_payload=pa.sanitized_payload if pa else {},
                redacted_fields=pa.redacted_fields if pa else [],
                provider_terms_notice=pa.provider_terms_notice if pa else None,
            ),
            session=mock_interview_service.get_session_detail(db, session_id),
            provider_notice=(
                "Cloud evaluation paused at Privacy Gate: review redacted payload and grant single-use consent before sending."
            ),
        )

    if run_detail.status == "blocked_by_privacy":
        return MockInterviewEvaluateActionResponse(
            status="blocked_by_privacy",
            pending_cloud_approval=PendingCloudApprovalInfo(
                run_id=run_detail.id,
                provider=payload.mode,
                model_name=run_detail.model_name,
                privacy_gate_status=run_detail.privacy_gate_status,
                block_reason=run_detail.safe_error_summary,
            ),
            session=mock_interview_service.get_session_detail(db, session_id),
            provider_notice=run_detail.safe_error_summary or "Blocked by Privacy Gate.",
        )

    if run_detail.status != "succeeded" or not run_detail.result_payload:
        return MockInterviewEvaluateActionResponse(
            status="provider_unavailable",
            session=mock_interview_service.get_session_detail(db, session_id),
            provider_notice=(
                run_detail.safe_error_summary
                or f"Provider '{payload.mode}' was unavailable (did NOT switch to cloud automatically). Deterministic or self-review remains available."
            ),
        )

    if run_detail.provider == "ollama":
        src_kind: Literal["local_llm", "cloud_llm_with_consent"] = "local_llm"
    elif run_detail.provider == "gemini_free":
        src_kind = "cloud_llm_with_consent"
    else:
        return MockInterviewEvaluateActionResponse(
            status="provider_unavailable",
            session=mock_interview_service.get_session_detail(db, session_id),
            provider_notice=(
                f"Provider '{payload.mode}' was unavailable (executed fallback '{run_detail.provider}'); "
                "deterministic offline scoring remains available."
            ),
        )
    eval_resp = _persist_orchestrator_eval(
        db,
        session_id=session_id,
        sq_id=session_question_id,
        run_result_data=run_detail.result_payload,
        source=src_kind,
        model_name=run_detail.model_name,
        agent_run_id=run_detail.id,
    )
    return MockInterviewEvaluateActionResponse(
        status="evaluated",
        evaluation=eval_resp,
        session=mock_interview_service.get_session_detail(db, session_id),
        provider_notice=f"Evaluated cleanly via {src_kind} (run #{run_detail.id}).",
    )


def approve_cloud_evaluation(
    db: DatabaseManager,
    *,
    session_id: int,
    session_question_id: int,
    run_id: int,
    approval_req: AgentRunApprovalRequest,
    orchestrator: Any,
) -> MockInterviewEvaluateActionResponse:
    """Complete an explicitly consented Gemini evaluation run and store labeled feedback."""
    if orchestrator is None:
        raise ConflictError("AgentOrchestrator is unavailable.")
    run_detail = orchestrator.approve_run(run_id, approval_req)
    if run_detail.status != "succeeded" or not run_detail.result_payload:
        return MockInterviewEvaluateActionResponse(
            status="provider_unavailable",
            session=mock_interview_service.get_session_detail(db, session_id),
            provider_notice=run_detail.safe_error_summary or "Cloud evaluation failed after approval.",
        )
    eval_resp = _persist_orchestrator_eval(
        db,
        session_id=session_id,
        sq_id=session_question_id,
        run_result_data=run_detail.result_payload,
        source="cloud_llm_with_consent",
        model_name=run_detail.model_name,
        agent_run_id=run_detail.id,
    )
    return MockInterviewEvaluateActionResponse(
        status="evaluated",
        evaluation=eval_resp,
        session=mock_interview_service.get_session_detail(db, session_id),
        provider_notice=f"User-consented Gemini cloud evaluation saved (run #{run_detail.id}).",
    )


def submit_self_review(
    db: DatabaseManager,
    *,
    session_id: int,
    session_question_id: int,
    payload: MockInterviewSelfReviewRequest,
) -> MockInterviewEvaluationResponse:
    """Save explicit user self-evaluation scores cleanly without overwriting real AI/deterministic attribution."""
    now = utc_now_iso()
    with db.transaction() as conn:
        sq_row = conn.execute(
            "SELECT * FROM mock_interview_session_questions WHERE id = ? AND session_id = ?;",
            (session_question_id, session_id),
        ).fetchone()
        if sq_row is None:
            raise NotFoundError(f"Session question {session_question_id} not found.")
        if sq_row["state"] != "answered":
            raise ConflictError("Self-review is only allowed after submitting an answer.")
        ans_row = conn.execute(
            "SELECT * FROM mock_interview_answers WHERE session_question_id = ?;",
            (session_question_id,),
        ).fetchone()
        if ans_row is None:
            raise ConflictError("No submitted answer exists for self-review.")

        cat = str(sq_row["category"])
        raw_dims: dict[str, tuple[float, str]] = {}
        for dk, dl, _w in RUBRIC_DIMENSIONS[cat]:
            sc = float(payload.dimension_scores.get(dk, 3.0))
            if sc < 0.0 or sc > 5.0:
                raise BadRequestError(f"Dimension score for '{dk}' must be between 0 and 5.")
            raw_dims[dk] = (sc, clean_optional_str(payload.notes) or f"Candidate self-score for {dl}.")
        dims, w_0_5, pct = _compute_weighted_totals(cat, raw_dims)

        eval_payload = {
            "rubric_version": RUBRIC_VERSION,
            "evaluation_source": "self_review",
            "is_estimate_disclaimer": (
                "Candidate self-evaluation score stored explicitly as 'self_review' (distinct from automated/LLM checks)."
            ),
            "model_name": None,
            "agent_run_id": None,
            "overall_score_pct": pct,
            "weighted_score_0_to_5": w_0_5,
            "dimension_scores": dims,
            "strengths": [s.strip() for s in payload.strengths if s.strip()],
            "missing_concepts": [],
            "misconceptions": [],
            "improvements": [s.strip() for s in payload.improvements if s.strip()],
            "better_structure_hint": clean_optional_str(payload.notes),
            "follow_up_questions": [],
            "evaluator_confidence": "medium",
            "limitation_note": "Candidate self-assessment based on post-submission comparison.",
        }
        eval_id = _upsert_evaluation_in_conn(
            conn, sq_row=sq_row, ans_row=ans_row, eval_payload=eval_payload, now=now
        )
        mock_interview_service._append_audit(
            conn,
            session_id=session_id,
            session_question_id=session_question_id,
            action="self_review_saved",
            details={"evaluation_id": eval_id, "score_pct": pct},
            now=now,
        )
        erow = conn.execute("SELECT * FROM mock_interview_evaluations WHERE id = ?;", (eval_id,)).fetchone()
        assert erow is not None
        return _row_to_evaluation_response(conn, erow, sq_row)


def _build_ideal_answer_payload(
    sq_row: sqlite3.Row, eval_row: sqlite3.Row
) -> IdealAnswerRevealResponse:
    snap = json.loads(sq_row["ideal_answer_snapshot_json"] or "{}")
    cat = str(sq_row["category"])
    truthfulness = clean_optional_str(snap.get("note") or snap.get("provenance_note"))
    if cat == "hr":
        truthfulness = (
            "Behavioral framework ONLY — never fabricate projects, metrics, or ownership details. "
            "Replace bracketed placeholders strictly with verified examples from your Career Vault."
        )
    elif cat == "project_deep_dive":
        truthfulness = truthfulness or (
            "Grounded strictly in your P9.01 Project Deep-Dive & static repository analysis; "
            "missing evidence must be confirmed directly by you rather than guessed."
        )
    else:
        truthfulness = truthfulness or "Curated engineering reference guide aligned to key concepts and trade-offs."

    useful_raw = eval_row["ideal_answer_useful"] if eval_row is not None else None
    return IdealAnswerRevealResponse(
        session_id=int(sq_row["session_id"]),
        session_question_id=int(sq_row["id"]),
        question_order=int(sq_row["question_order"]),
        category=sq_row["category"],
        topic=sq_row["topic"],
        summary=clean_optional_str(snap.get("summary") or snap.get("architecture_excerpt")),
        structure=[str(s) for s in (snap.get("structure") or [])],
        reference_code=clean_optional_str(snap.get("reference_code")),
        edge_cases=[str(e) for e in (snap.get("edge_cases") or [])],
        key_concepts=decode_json_list(sq_row["key_concepts_json"]),
        common_mistakes=decode_json_list(sq_row["common_mistakes_json"]),
        evidence_refs=snap.get("evidence_refs") or [],
        truthfulness_note=truthfulness,
        revealed_at=eval_row["ideal_answer_revealed_at"] or utc_now_iso(),
        reference_useful=None if useful_raw is None else bool(useful_raw),
    )


def reveal_ideal_answer(
    db: DatabaseManager,
    *,
    session_id: int,
    session_question_id: int,
) -> IdealAnswerRevealResponse:
    """Unlock structured reference answer strictly AFTER user submitted an answer."""
    now = utc_now_iso()
    with db.transaction() as conn:
        sq_row = conn.execute(
            "SELECT * FROM mock_interview_session_questions WHERE id = ? AND session_id = ?;",
            (session_question_id, session_id),
        ).fetchone()
        if sq_row is None:
            raise NotFoundError(f"Session question {session_question_id} not found.")
        if sq_row["state"] != "answered":
            raise ConflictError(
                f"Reference answer is strictly locked until you submit an answer (current question state: '{sq_row['state']}')."
            )
        ans_row = conn.execute(
            "SELECT * FROM mock_interview_answers WHERE session_question_id = ?;",
            (session_question_id,),
        ).fetchone()
        if ans_row is None:
            raise ConflictError("No submitted answer exists for this question yet.")

        erow = conn.execute(
            "SELECT * FROM mock_interview_evaluations WHERE session_question_id = ?;",
            (session_question_id,),
        ).fetchone()
        if erow is None:
            eval_id = run_deterministic_eval_in_conn(conn, sq_row=sq_row, ans_row=ans_row, now=now)
            erow = conn.execute(
                "SELECT * FROM mock_interview_evaluations WHERE id = ?;", (eval_id,)
            ).fetchone()
        assert erow is not None

        if not erow["ideal_answer_revealed"]:
            conn.execute(
                """
                UPDATE mock_interview_evaluations
                SET ideal_answer_revealed = 1,
                    ideal_answer_revealed_at = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (now, now, int(erow["id"])),
            )
            mock_interview_service._append_audit(
                conn,
                session_id=session_id,
                session_question_id=session_question_id,
                action="reference_answer_revealed",
                details={"evaluation_id": int(erow["id"])},
                now=now,
            )
            erow = conn.execute(
                "SELECT * FROM mock_interview_evaluations WHERE id = ?;", (int(erow["id"]),)
            ).fetchone()
            assert erow is not None

        return _build_ideal_answer_payload(sq_row, erow)


def mark_ideal_answer_feedback(
    db: DatabaseManager,
    *,
    session_id: int,
    session_question_id: int,
    payload: MockInterviewIdealFeedbackRequest,
) -> MockInterviewEvaluationResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        erow = conn.execute(
            "SELECT * FROM mock_interview_evaluations WHERE session_id = ? AND session_question_id = ?;",
            (session_id, session_question_id),
        ).fetchone()
        if erow is None:
            raise NotFoundError("Evaluation record was not found for this question.")
        if not erow["ideal_answer_revealed"]:
            raise ConflictError("Reveal the reference answer before rating its usefulness.")
        conn.execute(
            """
            UPDATE mock_interview_evaluations
            SET ideal_answer_useful = ?, updated_at = ?
            WHERE id = ?;
            """,
            (1 if payload.useful else 0, now, int(erow["id"])),
        )
        updated = conn.execute(
            "SELECT * FROM mock_interview_evaluations WHERE id = ?;", (int(erow["id"]),)
        ).fetchone()
        assert updated is not None
        return _row_to_evaluation_response(conn, updated)


# ---------------- Weak-Topic Tracking & Phase 8 Integration ----------------


def _compute_recency_weighted_avg(scores_newest_first: list[float]) -> float | None:
    if not scores_newest_first:
        return None
    decay = 0.85
    weights = [decay**idx for idx in range(len(scores_newest_first))]
    total_w = sum(weights)
    if total_w <= 0:
        return None
    return round(sum(s * w for s, w in zip(scores_newest_first, weights)) / total_w, 2)


def _compute_trend(scores_newest_first: list[float]) -> TrendDirection:
    if len(scores_newest_first) < 3:
        return "insufficient_data"
    recent_avg = sum(scores_newest_first[:2]) / 2.0
    older_avg = sum(scores_newest_first[2:]) / len(scores_newest_first[2:])
    delta = recent_avg - older_avg
    if delta >= 6.0:
        return "improving"
    if delta <= -6.0:
        return "declining"
    return "stable"


def list_weak_topics(
    db: DatabaseManager,
    *,
    category: QuestionCategory | None = None,
    classification: WeakTopicClassification | None = None,
    source: Literal["all", "deterministic", "local_llm", "cloud_llm_with_consent", "self_review"] = "all",
    job_id: int | None = None,
    include_dismissed: bool = False,
    min_attempts: int = 2,
) -> list[WeakTopicItemResponse]:
    """Aggregate repeated low scores & missing concepts transparently with min-attempt safeguard."""
    effective_min = max(1, min_attempts)
    with db.connection() as conn:
        clauses = [
            "e.evaluation_source != 'not_evaluated'",
            "e.overall_score_pct IS NOT NULL",
            "q.state = 'answered'",
        ]
        params: list[Any] = []
        if category is not None:
            clauses.append("q.category = ?")
            params.append(category)
        if source != "all":
            clauses.append("e.evaluation_source = ?")
            params.append(source)
        if job_id is not None:
            clauses.append("s.job_id = ?")
            params.append(job_id)

        rows = conn.execute(
            f"""
            SELECT
                e.id AS eval_id,
                e.session_id,
                e.evaluation_source,
                e.overall_score_pct,
                e.dimension_scores_json,
                e.missing_concepts_json,
                e.updated_at AS evaluated_at,
                q.category,
                q.topic,
                q.canonical_skill_key
            FROM mock_interview_evaluations e
            JOIN mock_interview_session_questions q ON q.id = e.session_question_id
            JOIN mock_interview_sessions s ON s.id = e.session_id
            WHERE {' AND '.join(clauses)}
            ORDER BY e.updated_at DESC, e.id DESC;
            """,
            tuple(params),
        ).fetchall()

        grouped: dict[str, list[sqlite3.Row]] = {}
        for r in rows:
            tkey = _topic_key_for_row(r["category"], r["topic"], r["canonical_skill_key"])
            grouped.setdefault(tkey, []).append(r)

        status_rows = {
            r["topic_key"]: r
            for r in conn.execute("SELECT * FROM interview_weak_topic_status;").fetchall()
        }

        # Load Phase 8 Skills / Gaps / Tracks / Assessments safely for enrichment
        skill_by_canon = {
            str(r["canonical_name"]).lower(): r
            for r in conn.execute("SELECT id, canonical_name, display_name, proficiency_level FROM skills;").fetchall()
        }
        latest_gap_run = conn.execute(
            "SELECT id FROM skill_gap_aggregation_runs ORDER BY id DESC LIMIT 1;"
        ).fetchone()
        gaps_by_canon: dict[str, str] = {}
        if latest_gap_run:
            for gr in conn.execute(
                "SELECT canonical_key, gap_classification FROM skill_gap_items WHERE gap_run_id = ?;",
                (int(latest_gap_run["id"]),),
            ).fetchall():
                gaps_by_canon[str(gr["canonical_key"]).lower()] = str(gr["gap_classification"])

        tracks_by_canon = {
            str(r["canonical_key"]).lower(): r
            for r in conn.execute(
                "SELECT id, canonical_key, title FROM learning_tracks WHERE status != 'archived' ORDER BY id ASC;"
            ).fetchall()
        }

        results: list[WeakTopicItemResponse] = []
        for tkey, items in grouped.items():
            first = items[0]
            cat = str(first["category"])
            canon = clean_optional_str(first["canonical_skill_key"])
            display_topic = (
                skill_by_canon[canon.lower()]["display_name"]
                if canon and canon.lower() in skill_by_canon
                else str(first["topic"])
            )

            scores = [float(i["overall_score_pct"]) for i in items]
            attempts_cnt = len(items)
            distinct_sessions = len({int(i["session_id"]) for i in items})
            recency_avg = _compute_recency_weighted_avg(scores)
            unweighted_avg = round(sum(scores) / attempts_cnt, 2)
            latest_sc = scores[0]
            trend = _compute_trend(scores)

            # Enforce conservative multi-attempt classification rule
            if attempts_cnt < effective_min:
                cls_val: WeakTopicClassification = "insufficient_samples"
            elif recency_avg is not None and recency_avg < 60.0:
                cls_val = "weak"
            elif recency_avg is not None and recency_avg < 78.0:
                cls_val = "developing"
            else:
                cls_val = "strong"

            st_row = status_rows.get(tkey)
            user_status = str(st_row["user_status"]) if st_row else "active"
            if not include_dismissed and user_status == "dismissed":
                continue
            if classification is not None and cls_val != classification:
                continue

            # Aggregate recurring missing concepts & weakest rubric dimension
            mc_counter: Counter[str] = Counter()
            dim_totals: dict[str, list[float]] = {}
            dim_labels: dict[str, str] = {}
            by_src: dict[str, list[float]] = {}
            for it in items:
                for mc in decode_json_list(it["missing_concepts_json"]):
                    mc_counter[mc] += 1
                for d in json.loads(it["dimension_scores_json"] or "[]"):
                    dk = d.get("dimension_key")
                    if dk is not None:
                        dim_totals.setdefault(str(dk), []).append(float(d.get("score_0_to_5", 0.0)))
                        dim_labels[str(dk)] = str(d.get("label") or dk)
                by_src.setdefault(str(it["evaluation_source"]), []).append(float(it["overall_score_pct"]))

            common_dim = None
            if dim_totals:
                weakest_k = min(dim_totals, key=lambda k: sum(dim_totals[k]) / len(dim_totals[k]))
                weakest_avg = sum(dim_totals[weakest_k]) / len(dim_totals[weakest_k])
                common_dim = f"{dim_labels.get(weakest_k, weakest_k)} ({weakest_avg:.2f}/5 avg)"

            src_breakdown = [
                WeakTopicSourceBreakdown(
                    source=src_k,  # type: ignore[arg-type]
                    attempts_count=len(vals),
                    avg_score_pct=round(sum(vals) / len(vals), 2),
                )
                for src_k, vals in sorted(by_src.items())
            ]

            srow = skill_by_canon.get((canon or "").lower())
            trow = tracks_by_canon.get((canon or tkey).lower())
            linked_track_id = (
                int(st_row["linked_track_id"])
                if st_row and st_row["linked_track_id"] is not None
                else (int(trow["id"]) if trow else None)
            )
            linked_track_title = None
            if linked_track_id is not None:
                tr_lookup = conn.execute(
                    "SELECT title FROM learning_tracks WHERE id = ?;", (linked_track_id,)
                ).fetchone()
                linked_track_title = tr_lookup["title"] if tr_lookup else None

            latest_assess_row = conn.execute(
                """
                SELECT a.id, att.objective_score_pct AS score_pct
                FROM skill_assessments a
                LEFT JOIN skill_assessment_attempts att ON att.assessment_id = a.id
                WHERE a.canonical_key = ?
                ORDER BY att.completed_at DESC, a.id DESC LIMIT 1;
                """,
                ((canon or tkey).lower(),),
            ).fetchone()

            if cls_val == "insufficient_samples":
                rec_action = (
                    f"Complete at least {effective_min - attempts_cnt} more mock answer(s) in '{display_topic}' "
                    "before diagnosing as a weak topic."
                )
            elif cls_val == "weak":
                rec_action = (
                    f"Prioritize targeted practice on '{display_topic}'"
                    + (f" via Shared Track #{linked_track_id}." if linked_track_id else " and link into Shared Learning Tracks.")
                )
            elif cls_val == "developing":
                rec_action = f"Sharpen '{common_dim or display_topic}' to stabilize scores above 78%."
            else:
                rec_action = f"Strong signal across {attempts_cnt} attempt(s); retain periodic mixed practice."

            results.append(
                WeakTopicItemResponse(
                    topic_key=tkey,
                    category=cat,  # type: ignore[arg-type]
                    display_topic=display_topic,
                    canonical_skill_key=canon,
                    classification=cls_val,
                    user_status=user_status,  # type: ignore[arg-type]
                    attempts_count=attempts_cnt,
                    distinct_sessions_count=distinct_sessions,
                    min_attempts_required=effective_min,
                    recency_weighted_avg_pct=recency_avg,
                    unweighted_avg_pct=unweighted_avg,
                    latest_score_pct=latest_sc,
                    trend_direction=trend,
                    last_practiced_at=str(first["evaluated_at"]),
                    recurring_missing_concepts=[mc for mc, _ in mc_counter.most_common(4)],
                    common_dimension_weakness=common_dim,
                    source_breakdown=src_breakdown,
                    has_mixed_sources=len(src_breakdown) > 1,
                    linked_skill_id=int(srow["id"]) if srow else None,
                    current_skill_level=srow["proficiency_level"] if srow else None,
                    skill_gap_classification=gaps_by_canon.get((canon or "").lower()),
                    linked_track_id=linked_track_id,
                    linked_track_title=linked_track_title,
                    latest_assessment_id=int(latest_assess_row["id"]) if latest_assess_row else None,
                    latest_assessment_score_pct=latest_assess_row["score_pct"] if latest_assess_row else None,
                    notes=st_row["notes"] if st_row else None,
                    recommended_action=rec_action,
                )
            )

        tier_rank = {"weak": 0, "developing": 1, "insufficient_samples": 2, "strong": 3}
        results.sort(
            key=lambda x: (
                0 if x.user_status == "priority_flagged" else 1,
                tier_rank.get(x.classification, 9),
                x.recency_weighted_avg_pct if x.recency_weighted_avg_pct is not None else 100.0,
            )
        )
        return results


def update_weak_topic_status(
    db: DatabaseManager,
    topic_key: str,
    payload: WeakTopicStatusUpdateRequest,
) -> WeakTopicItemResponse:
    """Persist user review decision (priority_flagged / dismissed / resolved / active) for a topic."""
    now = utc_now_iso()
    all_items = list_weak_topics(db, include_dismissed=True, min_attempts=1)
    match = next((x for x in all_items if x.topic_key == topic_key), None)
    if match is None:
        raise NotFoundError(f"Topic '{topic_key}' has no recorded interview evaluations yet.")

    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO interview_weak_topic_status (
                topic_key, category, display_topic, canonical_skill_key, user_status, notes, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(topic_key) DO UPDATE SET
                user_status = excluded.user_status,
                notes = excluded.notes,
                updated_at = excluded.updated_at;
            """,
            (
                topic_key,
                match.category,
                match.display_topic,
                match.canonical_skill_key,
                payload.user_status,
                clean_optional_str(payload.notes),
                now,
            ),
        )

    refreshed = list_weak_topics(db, include_dismissed=True, min_attempts=1)
    return next(x for x in refreshed if x.topic_key == topic_key)


def add_weak_topic_to_learning_track(
    db: DatabaseManager,
    topic_key: str,
    payload: WeakTopicAddToLearningRequest,
) -> WeakTopicLearningIntegrationResponse:
    """Connect weak/developing interview topic to deduplicated P8.02 Shared Learning Track cleanly (zero duplicates, zero auto-promotion)."""
    now = utc_now_iso()
    all_items = list_weak_topics(db, include_dismissed=True, min_attempts=1)
    match = next((x for x in all_items if x.topic_key == topic_key), None)
    if match is None:
        raise NotFoundError(f"Topic '{topic_key}' has no recorded interview evaluations yet.")

    canon_key = match.canonical_skill_key or topic_key
    track = learning_tracks_service.create_or_get_shared_track(
        db,
        GenerateStarterTrackRequest(
            canonical_key=canon_key,
            display_name=match.display_topic,
            track_scope="core",
            target_level="L3",
            job_ids=[payload.job_id] if payload.job_id else [],
        ),
    )

    assessment_id: int | None = None
    if payload.create_assessment:
        assess = assessments_service.create_or_bootstrap_assessment(
            db,
            AssessmentCreateRequest(
                track_id=track.id,
                canonical_key=canon_key,
                display_name=match.display_topic,
                target_level=track.target_level,
            ),
        )
        assessment_id = assess.id

    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO interview_weak_topic_status (
                topic_key, category, display_topic, canonical_skill_key,
                user_status, linked_track_id, updated_at
            ) VALUES (?, ?, ?, ?, 'priority_flagged', ?, ?)
            ON CONFLICT(topic_key) DO UPDATE SET
                linked_track_id = excluded.linked_track_id,
                updated_at = excluded.updated_at;
            """,
            (
                topic_key,
                match.category,
                match.display_topic,
                match.canonical_skill_key,
                track.id,
                now,
            ),
        )

    return WeakTopicLearningIntegrationResponse(
        topic_key=topic_key,
        track_id=track.id,
        track_title=track.title,
        reused_existing_track=track.reused_existing_track,
        linked_job_ids=[j.job_id for j in track.linked_jobs],
        assessment_id=assessment_id,
        skill_level_auto_promoted=False,
        message=(
            f"Linked weak topic '{match.display_topic}' to existing shared track #{track.id} (Skills Matrix level unchanged)."
            if track.reused_existing_track
            else f"Created shared learning track #{track.id} for '{match.display_topic}' (Skills Matrix level unchanged)."
        ),
    )
