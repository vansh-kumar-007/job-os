import { apiFetch } from "./client";

export type SearchEntityType =
  | "jobs"
  | "companies"
  | "applications"
  | "skills"
  | "follow_ups"
  | "contacts";

export interface GlobalSearchHit {
  entity_type: SearchEntityType;
  id: number;
  title: string;
  subtitle: string;
  snippet: string | null;
  matched_field: string | null;
  badge_label: string | null;
  route_path: string;
  metadata: Record<string, string | number | boolean | null>;
}

export interface GlobalSearchGroup {
  entity_type: SearchEntityType;
  label: string;
  total_matches: intLike;
  results: GlobalSearchHit[];
}

type intLike = number;

export interface GlobalSearchResponse {
  query: string;
  tokens: string[];
  total_count: number;
  groups: GlobalSearchGroup[];
  indexed_entities: SearchEntityType[];
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  page: number;
  page_size: number;
  sort_by: string;
  sort_order: "asc" | "desc";
}

export function fetchGlobalSearch(
  query: string,
  options: { types?: SearchEntityType[]; limitPerGroup?: number } = {},
): Promise<GlobalSearchResponse> {
  const qs = new URLSearchParams();
  qs.set("q", query);
  if (options.types && options.types.length > 0) {
    qs.set("types", options.types.join(","));
  }
  if (options.limitPerGroup !== undefined) {
    qs.set("limit_per_group", String(options.limitPerGroup));
  }
  return apiFetch<GlobalSearchResponse>(`/search?${qs.toString()}`);
}
