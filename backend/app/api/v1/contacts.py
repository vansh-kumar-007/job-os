"""FastAPI endpoints for P10.01 Contact Manager, Deduplication, Interactions & Follow-Up Integration."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, status

from app.schemas.contacts import (
    ContactCreate,
    ContactDedupDecisionResponse,
    ContactDetailResponse,
    ContactDuplicateCandidate,
    ContactFollowUpScheduleRequest,
    ContactInteractionCreate,
    ContactInteractionNotesUpdate,
    ContactMarkDistinctRequest,
    ContactMergeRequest,
    ContactOpportunityLinkCreate,
    ContactStatusUpdateRequest,
    ContactSummaryResponse,
    ContactUpdate,
)
from app.schemas.followups import FollowUpResponse
from app.schemas.search import PaginatedResponse
from app.services import contacts_service

router = APIRouter(prefix="/contacts", tags=["Contacts & Networking"])


@router.get("", response_model=PaginatedResponse[ContactSummaryResponse])
def browse_contacts_endpoint(
    request: Request,
    category: str | None = Query(default=None),
    company_id: int | None = Query(default=None, ge=1),
    relationship_status: str | None = Query(default=None),
    follow_up_filter: str | None = Query(default=None),
    recently_contacted_days: int | None = Query(default=None, ge=1, le=365),
    do_not_contact: bool | None = Query(default=None),
    include_archived: bool = Query(default=False),
    q: str | None = Query(default=None),
    sort_by: str = Query(default="updated_at"),
    sort_order: str = Query(default="desc"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[ContactSummaryResponse]:
    """Filter, search, sort, and paginate professional networking contacts."""
    return contacts_service.browse_contacts(
        request.app.state.db,
        category=category,
        company_id=company_id,
        relationship_status=relationship_status,
        follow_up_filter=follow_up_filter,
        recently_contacted_days=recently_contacted_days,
        do_not_contact=do_not_contact,
        include_archived=include_archived,
        q=q,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=ContactDetailResponse, status_code=status.HTTP_201_CREATED)
def create_contact_endpoint(
    payload: ContactCreate,
    request: Request,
) -> ContactDetailResponse:
    """Create a contact (never silently merges; flags possible duplicates on detail)."""
    return contacts_service.create_contact(request.app.state.db, payload)


@router.get("/{contact_id}", response_model=ContactDetailResponse)
def get_contact_detail_endpoint(
    contact_id: int,
    request: Request,
) -> ContactDetailResponse:
    """Retrieve complete contact profile, linked opportunities, timeline, follow-ups & duplicate flags."""
    return contacts_service.get_contact_detail(request.app.state.db, contact_id)


@router.patch("/{contact_id}", response_model=ContactDetailResponse)
def update_contact_endpoint(
    contact_id: int,
    payload: ContactUpdate,
    request: Request,
) -> ContactDetailResponse:
    """Manually update contact details or Do-Not-Contact preference."""
    return contacts_service.update_contact(request.app.state.db, contact_id, payload)


@router.patch("/{contact_id}/status", response_model=ContactDetailResponse)
def update_contact_status_endpoint(
    contact_id: int,
    payload: ContactStatusUpdateRequest,
    request: Request,
) -> ContactDetailResponse:
    """Manually transition contact relationship lifecycle status with audit log."""
    return contacts_service.update_relationship_status(
        request.app.state.db, contact_id, payload
    )


@router.post("/{contact_id}/opportunities", response_model=ContactDetailResponse)
def link_contact_opportunity_endpoint(
    contact_id: int,
    payload: ContactOpportunityLinkCreate,
    request: Request,
) -> ContactDetailResponse:
    """Link an existing company, job, or application without duplicating the contact."""
    return contacts_service.link_opportunity(request.app.state.db, contact_id, payload)


@router.delete("/{contact_id}/opportunities/{link_id}", response_model=ContactDetailResponse)
def unlink_contact_opportunity_endpoint(
    contact_id: int,
    link_id: int,
    request: Request,
) -> ContactDetailResponse:
    """Remove an active opportunity link without deleting historical interactions."""
    return contacts_service.unlink_opportunity(request.app.state.db, contact_id, link_id)


@router.post(
    "/{contact_id}/interactions",
    response_model=ContactDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def log_contact_interaction_endpoint(
    contact_id: int,
    payload: ContactInteractionCreate,
    request: Request,
) -> ContactDetailResponse:
    """Record a confirmed interaction explicitly (never auto-created from drafts)."""
    return contacts_service.create_interaction(request.app.state.db, contact_id, payload)


@router.patch(
    "/{contact_id}/interactions/{interaction_id}/notes",
    response_model=ContactDetailResponse,
)
def update_interaction_notes_endpoint(
    contact_id: int,
    interaction_id: int,
    payload: ContactInteractionNotesUpdate,
    request: Request,
) -> ContactDetailResponse:
    """Edit interaction summary/notes with full before/after audit log."""
    return contacts_service.update_interaction_notes(
        request.app.state.db, contact_id, interaction_id, payload
    )


@router.post(
    "/{contact_id}/follow-ups",
    response_model=FollowUpResponse,
    status_code=status.HTTP_201_CREATED,
)
def schedule_contact_follow_up_endpoint(
    contact_id: int,
    payload: ContactFollowUpScheduleRequest,
    request: Request,
) -> FollowUpResponse:
    """Schedule a contact follow-up integrated directly into P2.09 follow_ups."""
    return contacts_service.schedule_contact_follow_up(
        request.app.state.db, contact_id, payload
    )


@router.get("/{contact_id}/duplicates", response_model=list[ContactDuplicateCandidate])
def list_contact_duplicates_endpoint(
    contact_id: int,
    request: Request,
) -> list[ContactDuplicateCandidate]:
    """Inspect flagged duplicate contact candidates matching normalized email, LinkedIn URL, or name+company."""
    return contacts_service.list_duplicate_candidates(request.app.state.db, contact_id)


@router.post("/{contact_id}/merge", response_model=ContactDetailResponse)
def merge_contacts_endpoint(
    contact_id: int,
    payload: ContactMergeRequest,
    request: Request,
) -> ContactDetailResponse:
    """Execute user-confirmed contact merge preserving all interactions, notes, links, and follow-ups."""
    return contacts_service.merge_contacts(request.app.state.db, contact_id, payload)


@router.post(
    "/{contact_id}/duplicates/dismiss",
    response_model=ContactDedupDecisionResponse,
)
def mark_contact_duplicates_distinct_endpoint(
    contact_id: int,
    payload: ContactMarkDistinctRequest,
    request: Request,
) -> ContactDedupDecisionResponse:
    """Confirm two flagged contacts are genuinely distinct people."""
    return contacts_service.mark_duplicates_distinct(request.app.state.db, contact_id, payload)
