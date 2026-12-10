import { apiFetch } from "./client";
import type { FollowUpItem } from "./followups";
import type { PaginatedResponse } from "./search";

export type ContactCategory =
  | "recruiter"
  | "hiring_manager"
  | "alumni"
  | "employee"
  | "referral_contact"
  | "mentor"
  | "other";

export type PreferredChannel =
  | "email"
  | "linkedin_message"
  | "linkedin_connection"
  | "phone"
  | "in_person"
  | "other";

export type RelationshipStatus =
  | "new"
  | "not_contacted"
  | "contacted"
  | "connected"
  | "responded"
  | "in_conversation"
  | "referral_discussed"
  | "not_interested"
  | "do_not_contact"
  | "archived";

export type InteractionChannel =
  | "email"
  | "linkedin_message"
  | "linkedin_connection"
  | "phone"
  | "meeting"
  | "other";

export type InteractionDirection = "outgoing" | "incoming" | "bidirectional";

export type InteractionType =
  | "email_sent"
  | "email_received"
  | "linkedin_message_sent"
  | "linkedin_response_received"
  | "connection_request"
  | "phone_call"
  | "meeting"
  | "referral_discussion"
  | "interview_conversation"
  | "follow_up"
  | "other";

export interface ContactOpportunityLink {
  id: number;
  contact_id: number;
  company_id: number | null;
  company_name: string | null;
  job_id: number | null;
  job_title: string | null;
  application_id: number | null;
  application_status: string | null;
  relationship_role: string | null;
  context_note: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ContactDuplicateCandidate {
  contact_id: number;
  full_name: string;
  organization_name: string | null;
  current_title: string | null;
  email: string | null;
  linkedin_url: string | null;
  relationship_status: RelationshipStatus;
  match_reasons: string[];
  confidence: "high" | "medium";
}

export interface ContactInteractionAuditLog {
  id: number;
  interaction_id: number;
  action: string;
  previous_snapshot: Record<string, unknown>;
  new_snapshot: Record<string, unknown>;
  reason: string | null;
  created_at: string;
}

export interface ContactInteraction {
  id: number;
  contact_id: number;
  company_id: number | null;
  company_name: string | null;
  job_id: number | null;
  job_title: string | null;
  application_id: number | null;
  outreach_draft_id: number | null;
  interaction_at: string;
  channel: InteractionChannel;
  direction: InteractionDirection;
  interaction_type: InteractionType;
  summary: string;
  private_notes: string | null;
  outcome: string | null;
  follow_up_required: boolean;
  follow_up_id: number | null;
  is_edited: boolean;
  audit_logs: ContactInteractionAuditLog[];
  created_at: string;
  updated_at: string;
}

export interface ContactStatusHistoryItem {
  id: number;
  contact_id: number;
  from_status: string | null;
  to_status: string;
  reason: string | null;
  actor: string;
  changed_at: string;
}

export interface ContactSummary {
  id: number;
  full_name: string;
  current_title: string | null;
  organization_name: string | null;
  primary_company_id: number | null;
  primary_company_name: string | null;
  category: ContactCategory;
  email: string | null;
  linkedin_url: string | null;
  phone: string | null;
  preferred_channel: PreferredChannel;
  relationship_status: RelationshipStatus;
  do_not_contact: boolean;
  do_not_contact_reason: string | null;
  last_interaction_at: string | null;
  last_interaction_channel: string | null;
  next_follow_up_date: string | null;
  linked_jobs_count: number;
  interactions_count: number;
  open_follow_ups_count: number;
  duplicate_candidates_count: number;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface ContactDetail extends ContactSummary {
  other_url: string | null;
  location_or_timezone: string | null;
  discovery_source: string | null;
  relationship_context: string | null;
  private_notes: string | null;
  merged_into_contact_id: number | null;
  recent_contact_warning: string | null;
  opportunity_links: ContactOpportunityLink[];
  interactions: ContactInteraction[];
  status_history: ContactStatusHistoryItem[];
  follow_ups: FollowUpItem[];
  duplicate_candidates: ContactDuplicateCandidate[];
}

export function browseContacts(params?: {
  category?: string;
  company_id?: number;
  relationship_status?: string;
  follow_up_filter?: string;
  recently_contacted_days?: number;
  do_not_contact?: boolean;
  include_archived?: boolean;
  q?: string;
  sort_by?: string;
  sort_order?: string;
  limit?: number;
  offset?: number;
}): Promise<PaginatedResponse<ContactSummary>> {
  const qs = new URLSearchParams();
  if (params?.category) qs.set("category", params.category);
  if (params?.company_id) qs.set("company_id", String(params.company_id));
  if (params?.relationship_status) qs.set("relationship_status", params.relationship_status);
  if (params?.follow_up_filter) qs.set("follow_up_filter", params.follow_up_filter);
  if (params?.recently_contacted_days)
    qs.set("recently_contacted_days", String(params.recently_contacted_days));
  if (params?.do_not_contact !== undefined)
    qs.set("do_not_contact", String(params.do_not_contact));
  if (params?.include_archived) qs.set("include_archived", "true");
  if (params?.q) qs.set("q", params.q);
  if (params?.sort_by) qs.set("sort_by", params.sort_by);
  if (params?.sort_order) qs.set("sort_order", params.sort_order);
  if (params?.limit) qs.set("limit", String(params.limit));
  if (params?.offset !== undefined) qs.set("offset", String(params.offset));
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<PaginatedResponse<ContactSummary>>(`/api/v1/contacts${query}`);
}

export function createContact(payload: {
  full_name: string;
  current_title?: string | null;
  organization_name?: string | null;
  primary_company_id?: number | null;
  category: ContactCategory;
  email?: string | null;
  linkedin_url?: string | null;
  phone?: string | null;
  location_or_timezone?: string | null;
  discovery_source?: string | null;
  relationship_context?: string | null;
  private_notes?: string | null;
  preferred_channel?: PreferredChannel;
  relationship_status?: RelationshipStatus;
  do_not_contact?: boolean;
  do_not_contact_reason?: string | null;
}): Promise<ContactDetail> {
  return apiFetch<ContactDetail>("/api/v1/contacts", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchContactDetail(contactId: number): Promise<ContactDetail> {
  return apiFetch<ContactDetail>(`/api/v1/contacts/${contactId}`);
}

export function updateContact(
  contactId: number,
  payload: Record<string, unknown>,
): Promise<ContactDetail> {
  return apiFetch<ContactDetail>(`/api/v1/contacts/${contactId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function updateContactStatus(
  contactId: number,
  payload: { to_status: RelationshipStatus; reason?: string | null; do_not_contact_reason?: string | null },
): Promise<ContactDetail> {
  return apiFetch<ContactDetail>(`/api/v1/contacts/${contactId}/status`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function linkContactOpportunity(
  contactId: number,
  payload: {
    company_id?: number | null;
    job_id?: number | null;
    application_id?: number | null;
    relationship_role?: string | null;
    context_note?: string | null;
  },
): Promise<ContactDetail> {
  return apiFetch<ContactDetail>(`/api/v1/contacts/${contactId}/opportunities`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function unlinkContactOpportunity(
  contactId: number,
  linkId: number,
): Promise<ContactDetail> {
  return apiFetch<ContactDetail>(`/api/v1/contacts/${contactId}/opportunities/${linkId}`, {
    method: "DELETE",
  });
}

export function logContactInteraction(
  contactId: number,
  payload: {
    channel: InteractionChannel;
    direction: InteractionDirection;
    interaction_type: InteractionType;
    summary: string;
    private_notes?: string | null;
    outcome?: string | null;
    follow_up_required?: boolean;
    company_id?: number | null;
    job_id?: number | null;
    application_id?: number | null;
    outreach_draft_id?: number | null;
    complete_follow_up_id?: number | null;
    new_relationship_status?: RelationshipStatus | null;
  },
): Promise<ContactDetail> {
  return apiFetch<ContactDetail>(`/api/v1/contacts/${contactId}/interactions`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateInteractionNotes(
  contactId: number,
  interactionId: number,
  payload: { summary?: string; private_notes?: string | null; outcome?: string | null; reason: string },
): Promise<ContactDetail> {
  return apiFetch<ContactDetail>(
    `/api/v1/contacts/${contactId}/interactions/${interactionId}/notes`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function scheduleContactFollowUp(
  contactId: number,
  payload: {
    title: string;
    due_date: string;
    due_time?: string | null;
    reason?: string | null;
    application_id?: number | null;
    company_id?: number | null;
    priority?: "high" | "medium" | "low";
  },
): Promise<FollowUpItem> {
  return apiFetch<FollowUpItem>(`/api/v1/contacts/${contactId}/follow-ups`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function mergeDuplicateContacts(
  survivorId: number,
  payload: { duplicate_contact_id: number; prefer_fields_from_duplicate?: string[]; notes?: string | null },
): Promise<ContactDetail> {
  return apiFetch<ContactDetail>(`/api/v1/contacts/${survivorId}/merge`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function dismissDuplicateCandidate(
  contactId: number,
  otherContactId: number,
): Promise<unknown> {
  return apiFetch(`/api/v1/contacts/${contactId}/duplicates/dismiss`, {
    method: "POST",
    body: JSON.stringify({ other_contact_id: otherContactId }),
  });
}
