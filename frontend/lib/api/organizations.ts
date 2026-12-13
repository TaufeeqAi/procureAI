import { cache } from "react";
import { apiGet } from "@/lib/api/client";
import type { Invitation, InvitationPreview, Me, Member, OrganizationDetail } from "@/types/organization";

/** Server-side reads about the visitor and their company. */

export const getMe = cache(() => apiGet<Me>("/me"));

export const getCurrentOrganization = cache(() => apiGet<OrganizationDetail>("/organization"));

export function listMembers(): Promise<Member[]> {
  return apiGet<Member[]>("/organization/members");
}

export function listPendingInvitations(): Promise<Invitation[]> {
  return apiGet<Invitation[]>("/organization/invitations");
}

/** What an invitation link offers. Needs no sign-in. */
export function getInvitationPreview(token: string): Promise<InvitationPreview> {
  return apiGet<InvitationPreview>(`/invitations/${encodeURIComponent(token)}`, { anonymous: true });
}
