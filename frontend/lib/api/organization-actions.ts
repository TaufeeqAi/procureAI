"use client";

import { browserRequest } from "@/lib/api/browser";
import { clearBrowserSession } from "@/lib/api/session-token";
import type { Money } from "@/types/common";
import type { InvitationCreated, Member, MemberRole, OrganizationSummary } from "@/types/organization";

/** Browser-side changes to companies, members and invitations. */

export function createOrganization(body: { name: string; gstin?: string }): Promise<OrganizationSummary> {
  return browserRequest<OrganizationSummary>("/organizations", { method: "POST", body: JSON.stringify(body) });
}

export function inviteMember(body: {
  email: string;
  role: MemberRole;
  approvalLimit: Money | null;
}): Promise<InvitationCreated> {
  return browserRequest<InvitationCreated>("/organization/invitations", { method: "POST", body: JSON.stringify(body) });
}

export function revokeInvitation(invitationId: string): Promise<void> {
  return browserRequest<void>(`/organization/invitations/${encodeURIComponent(invitationId)}`, { method: "DELETE" });
}

/** `approvalLimit: null` removes the limit; leave it out to keep the current one. */
export function updateMember(
  membershipId: string,
  body: { role?: MemberRole; approvalLimit?: Money | null },
): Promise<Member> {
  return browserRequest<Member>(`/organization/members/${encodeURIComponent(membershipId)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function removeMember(membershipId: string): Promise<void> {
  return browserRequest<void>(`/organization/members/${encodeURIComponent(membershipId)}`, { method: "DELETE" });
}

export function acceptInvitation(token: string): Promise<OrganizationSummary> {
  return browserRequest<OrganizationSummary>(`/invitations/${encodeURIComponent(token)}/accept`, { method: "POST" });
}

/** Make `organizationId` the company the app works in. */
export async function selectOrganization(organizationId: string): Promise<void> {
  const response = await fetch("/api/session/organization", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ organizationId }),
  });
  if (!response.ok) throw new Error("Couldn't switch company.");
  clearBrowserSession();
}
