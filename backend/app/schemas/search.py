"""Pydantic schemas for P3.03 cross-entity Global Search and paginated browse responses."""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field

SearchEntityType = Literal["jobs", "companies", "applications", "skills", "follow_ups", "contacts"]


class GlobalSearchHit(BaseModel):
    entity_type: SearchEntityType
    id: int
    title: str
    subtitle: str
    snippet: str | None = None
    matched_field: str | None = None
    badge_label: str | None = None
    route_path: str
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class GlobalSearchGroup(BaseModel):
    entity_type: SearchEntityType
    label: str
    total_matches: int
    results: list[GlobalSearchHit]


class GlobalSearchResponse(BaseModel):
    query: str
    tokens: list[str]
    total_count: int
    groups: list[GlobalSearchGroup]
    indexed_entities: list[SearchEntityType]


T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int
    page: int
    page_size: int
    sort_by: str
    sort_order: Literal["asc", "desc"]
