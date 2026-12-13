import Link from "next/link";
import { AuthCard } from "@/components/auth/AuthCard";
import { isApiNotFound } from "@/lib/api/client";
import { getInvitationPreview } from "@/lib/api/organizations";
import { getSessionKind } from "@/lib/auth/session";
import { ROLE_DESCRIPTIONS, ROLE_LABELS, type InvitationPreview } from "@/types/organization";
import { AcceptInvitation } from "./AcceptInvitation";

export const metadata = { title: "Invitation" };

const CLOSED: Record<string, string> = {
  ACCEPTED: "This invitation has already been used.",
  REVOKED: "This invitation was withdrawn. Ask for a new one.",
  EXPIRED: "This invitation has expired. Ask for a new one.",
};

export default async function InvitationPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  let invitation: InvitationPreview;
  try {
    invitation = await getInvitationPreview(token);
  } catch (error) {
    if (!isApiNotFound(error)) throw error;
    return (
      <AuthCard title="Invitation not found">
        <p className="text-sm text-ink-secondary">This link isn&apos;t valid. Check you copied all of it, or ask for a new one.</p>
      </AuthCard>
    );
  }

  const here = `/invite/${encodeURIComponent(token)}`;
  const kind = await getSessionKind();
  const closed = CLOSED[invitation.status];

  return (
    <AuthCard
      title={`Join ${invitation.organizationName}`}
      subtitle={invitation.invitedByName ? `${invitation.invitedByName} invited you.` : undefined}
    >
      <div className="space-y-4">
        <dl className="space-y-2 rounded-md border border-border bg-canvas px-3 py-2.5 text-sm">
          <div className="flex justify-between gap-4">
            <dt className="text-ink-tertiary">For</dt>
            <dd className="truncate text-ink-primary">{invitation.email}</dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="text-ink-tertiary">Role</dt>
            <dd className="text-right text-ink-primary">
              {ROLE_LABELS[invitation.role]}
              <span className="block text-xs text-ink-tertiary">{ROLE_DESCRIPTIONS[invitation.role]}</span>
            </dd>
          </div>
        </dl>

        {closed ? (
          <p className="text-sm text-ink-secondary">{closed}</p>
        ) : kind === "person" ? (
          <>
            <AcceptInvitation token={token} organizationName={invitation.organizationName} />
            <p className="text-center text-xs text-ink-tertiary">Sign in as {invitation.email} to accept.</p>
          </>
        ) : (
          <div className="space-y-2">
            <p className="text-sm text-ink-secondary">Sign in or create an account with {invitation.email} to accept.</p>
            <Link
              href={`/signup?next=${encodeURIComponent(here)}&email=${encodeURIComponent(invitation.email)}`}
              className="flex h-9 w-full items-center justify-center rounded-md bg-brand text-sm font-medium text-ink-inverse hover:bg-brand-strong"
            >
              Create an account
            </Link>
            <Link
              href={`/login?next=${encodeURIComponent(here)}`}
              className="flex h-9 w-full items-center justify-center rounded-md border border-border-strong text-sm font-medium text-ink-primary hover:bg-surface-raised"
            >
              Sign in
            </Link>
          </div>
        )}
      </div>
    </AuthCard>
  );
}
