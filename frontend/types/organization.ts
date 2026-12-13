import type { Money } from "@/types/common";

/** Mirrors backend/app/schemas/organization.py. */
export type MemberRole = "OWNER" | "ADMIN" | "BUYER" | "APPROVER" | "VIEWER";

export type Permission = "read" | "run_ai" | "source" | "approve" | "manage_members" | "manage_company";

export interface OrganizationSummary {
  id: string;
  name: string;
  isDemo: boolean;
  role: MemberRole;
  approvalLimit: Money | null;
}

export interface Me {
  user: { id: string; name: string; email: string | null };
  isDemo: boolean;
  organizations: OrganizationSummary[];
}

export interface OrganizationDetail {
  id: string;
  name: string;
  kind: string;
  gstin: string | null;
  stateCode: string | null;
  isDemo: boolean;
  createdAt: string;
  role: MemberRole;
  permissions: Permission[];
  approvalLimit: Money | null;
}

export interface Member {
  id: string;
  userId: string;
  name: string;
  email: string | null;
  role: MemberRole;
  approvalLimit: Money | null;
  joinedAt: string;
  isYou: boolean;
}

export type InvitationStatus = "PENDING" | "ACCEPTED" | "REVOKED" | "EXPIRED";

export interface Invitation {
  id: string;
  email: string;
  role: MemberRole;
  approvalLimit: Money | null;
  invitedByName: string | null;
  createdAt: string;
  expiresAt: string;
  status: InvitationStatus;
}

export interface InvitationCreated {
  invitation: Invitation;
  token: string;
}

export interface InvitationPreview {
  organizationName: string;
  email: string;
  role: MemberRole;
  invitedByName: string | null;
  expiresAt: string;
  status: InvitationStatus;
}

export const ROLE_LABELS: Record<MemberRole, string> = {
  OWNER: "Owner",
  ADMIN: "Admin",
  BUYER: "Buyer",
  APPROVER: "Approver",
  VIEWER: "Viewer",
};

export const ROLE_DESCRIPTIONS: Record<MemberRole, string> = {
  OWNER: "Everything, including other owners",
  ADMIN: "Members, company settings and suppliers",
  BUYER: "Requests, RFQs and AI analysis",
  APPROVER: "What a buyer does, plus approving up to a limit",
  VIEWER: "Read only",
};
