"""Canonical 16-state application lifecycle definitions and strict transition graph."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ApplicationState = Literal[
    "discovered",
    "shortlisted",
    "preparing",
    "ready_to_apply",
    "applied",
    "assessment",
    "recruiter_screening",
    "technical_interview",
    "hr_interview",
    "final_round",
    "offer",
    "rejected",
    "ghosted",
    "withdrawn",
    "job_closed",
    "on_hold",
]

OutcomeDisposition = Literal["none", "offer_pending", "offer_accepted", "offer_declined"]
AttentionFlag = Literal["none", "no_response", "deadline_approaching"]
ApplicationEventType = Literal[
    "created",
    "state_transition",
    "note",
    "correction",
    "outcome_decision",
    "assessment",
    "interview",
    "outreach",
    "metadata_update",
]

INITIAL_ALLOWED_STATES: frozenset[ApplicationState] = frozenset(
    {"discovered", "shortlisted", "preparing", "ready_to_apply", "applied"}
)


@dataclass(frozen=True)
class ApplicationStateSpec:
    """Single-source-of-truth specification for each canonical lifecycle state."""

    id: ApplicationState
    label: str
    description: str
    is_terminal: bool
    stage_group: Literal["pre_apply", "submitted", "interviewing", "outcome", "paused"]
    allowed_transitions: tuple[ApplicationState, ...]


CANONICAL_APPLICATION_STATES: tuple[ApplicationStateSpec, ...] = (
    ApplicationStateSpec(
        id="discovered",
        label="Discovered",
        description="Application tracking initiated from a saved job opportunity.",
        is_terminal=False,
        stage_group="pre_apply",
        allowed_transitions=(
            "shortlisted",
            "preparing",
            "ready_to_apply",
            "on_hold",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="shortlisted",
        label="Shortlisted",
        description="Role vetted and prioritized by the candidate for pursuit.",
        is_terminal=False,
        stage_group="pre_apply",
        allowed_transitions=(
            "preparing",
            "ready_to_apply",
            "applied",
            "on_hold",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="preparing",
        label="Preparing",
        description="Tailoring resume, cover letter, or referral outreach before applying.",
        is_terminal=False,
        stage_group="pre_apply",
        allowed_transitions=(
            "shortlisted",
            "ready_to_apply",
            "applied",
            "on_hold",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="ready_to_apply",
        label="Ready to Apply",
        description="Documents and checks finalized; queued for submission.",
        is_terminal=False,
        stage_group="pre_apply",
        allowed_transitions=(
            "preparing",
            "applied",
            "on_hold",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="applied",
        label="Applied",
        description="Application formally submitted to employer portal or recruiter.",
        is_terminal=False,
        stage_group="submitted",
        allowed_transitions=(
            "assessment",
            "recruiter_screening",
            "technical_interview",
            "on_hold",
            "rejected",
            "ghosted",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="assessment",
        label="Assessment",
        description="Online test, coding challenge, or take-home assignment stage.",
        is_terminal=False,
        stage_group="interviewing",
        allowed_transitions=(
            "recruiter_screening",
            "technical_interview",
            "hr_interview",
            "final_round",
            "on_hold",
            "rejected",
            "ghosted",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="recruiter_screening",
        label="Recruiter Screening",
        description="Initial HR or recruiter screening call / outreach stage.",
        is_terminal=False,
        stage_group="interviewing",
        allowed_transitions=(
            "assessment",
            "technical_interview",
            "hr_interview",
            "final_round",
            "on_hold",
            "rejected",
            "ghosted",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="technical_interview",
        label="Technical Interview",
        description="Technical, DSA, system design, or project deep-dive interview rounds.",
        is_terminal=False,
        stage_group="interviewing",
        allowed_transitions=(
            "assessment",
            "hr_interview",
            "final_round",
            "offer",
            "on_hold",
            "rejected",
            "ghosted",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="hr_interview",
        label="HR Interview",
        description="Behavioral, cultural, or hiring manager alignment interview.",
        is_terminal=False,
        stage_group="interviewing",
        allowed_transitions=(
            "technical_interview",
            "final_round",
            "offer",
            "on_hold",
            "rejected",
            "ghosted",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="final_round",
        label="Final Round",
        description="Final executive or bar-raiser interview loop.",
        is_terminal=False,
        stage_group="interviewing",
        allowed_transitions=(
            "hr_interview",
            "offer",
            "on_hold",
            "rejected",
            "ghosted",
            "withdrawn",
            "job_closed",
        ),
    ),
    ApplicationStateSpec(
        id="offer",
        label="Offer",
        description="Formal job offer extended (track acceptance/decline via outcome_disposition).",
        is_terminal=True,
        stage_group="outcome",
        allowed_transitions=(),
    ),
    ApplicationStateSpec(
        id="rejected",
        label="Rejected",
        description="Employer formally declined candidacy.",
        is_terminal=True,
        stage_group="outcome",
        allowed_transitions=(),
    ),
    ApplicationStateSpec(
        id="ghosted",
        label="Ghosted",
        description="Application closed out after extended non-response following submission/interviews.",
        is_terminal=True,
        stage_group="outcome",
        allowed_transitions=(),
    ),
    ApplicationStateSpec(
        id="withdrawn",
        label="Withdrawn",
        description="Candidate voluntarily withdrew candidacy.",
        is_terminal=True,
        stage_group="outcome",
        allowed_transitions=(),
    ),
    ApplicationStateSpec(
        id="job_closed",
        label="Job Closed",
        description="Employer closed or filled the requisition before candidate offer/rejection.",
        is_terminal=True,
        stage_group="outcome",
        allowed_transitions=(),
    ),
    ApplicationStateSpec(
        id="on_hold",
        label="On Hold",
        description="Process paused by employer (requisition freeze or scheduling delay).",
        is_terminal=False,
        stage_group="paused",
        allowed_transitions=(
            "shortlisted",
            "preparing",
            "ready_to_apply",
            "applied",
            "assessment",
            "recruiter_screening",
            "technical_interview",
            "hr_interview",
            "final_round",
            "offer",
            "rejected",
            "ghosted",
            "withdrawn",
            "job_closed",
        ),
    ),
)

STATE_MAP: dict[ApplicationState, ApplicationStateSpec] = {
    spec.id: spec for spec in CANONICAL_APPLICATION_STATES
}
