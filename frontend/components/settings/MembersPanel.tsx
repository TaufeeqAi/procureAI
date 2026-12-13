"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Check, Copy, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Input";
import { BrowserApiError } from "@/lib/api/browser";
import { inviteMember, removeMember, revokeInvitation, updateMember } from "@/lib/api/organization-actions";
import type { Money } from "@/types/common";
import { ROLE_DESCRIPTIONS, ROLE_LABELS, type Invitation, type Member, type MemberRole } from "@/types/organization";

const ALL_ROLES: MemberRole[] = ["OWNER", "ADMIN", "BUYER", "APPROVER", "VIEWER"];
const CAN_APPROVE: MemberRole[] = ["OWNER", "ADMIN", "APPROVER"];

function formatLimit(limit: Money | null): string {
  if (!limit) return "No limit";
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: limit.currency, maximumFractionDigits: 0 }).format(
    limit.amount,
  );
}

function parseLimit(text: string): Money | null | "invalid" {
  const clean = text.replace(/[,\s₹]/g, "");
  if (!clean) return null;
  const amount = Number(clean);
  return Number.isFinite(amount) && amount >= 0 ? { currency: "INR", amount } : "invalid";
}

function messageOf(error: unknown): string {
  return error instanceof BrowserApiError ? error.message : "Something went wrong. Try again.";
}

export interface MembersPanelProps {
  members: Member[];
  invitations: Invitation[];
  canManage: boolean;
  isOwner: boolean;
}

/** Settings → Users: who is in the company, their roles and approval limits, and invitations. */
export function MembersPanel({ members, invitations, canManage, isOwner }: MembersPanelProps) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const grantable = isOwner ? ALL_ROLES : ALL_ROLES.filter((role) => role !== "OWNER");

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      router.refresh();
    } catch (problem) {
      setError(messageOf(problem));
    }
  }

  return (
    <div className="space-y-6">
      {canManage && <InviteForm grantable={grantable} onInvited={() => router.refresh()} />}

      <section className="rounded-lg border border-border bg-surface">
        <h2 className="border-b border-border px-5 py-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">
          Members ({members.length})
        </h2>
        {error && <p className="mx-5 mt-3 rounded-md bg-danger-subtle px-3 py-2 text-sm text-danger">{error}</p>}
        <ul className="divide-y divide-border">
          {members.map((member) => (
            <MemberRow
              key={member.id}
              member={member}
              editable={canManage && (isOwner || member.role !== "OWNER")}
              grantable={grantable}
              onChange={(body) => run(() => updateMember(member.id, body))}
              onRemove={() => run(() => removeMember(member.id))}
            />
          ))}
        </ul>
      </section>

      {canManage && invitations.length > 0 && (
        <section className="rounded-lg border border-border bg-surface">
          <h2 className="border-b border-border px-5 py-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">
            Pending invitations
          </h2>
          <ul className="divide-y divide-border">
            {invitations.map((invitation) => (
              <li key={invitation.id} className="flex items-center justify-between gap-4 px-5 py-3 text-sm">
                <div className="min-w-0">
                  <p className="truncate text-ink-primary">{invitation.email}</p>
                  <p className="text-xs text-ink-tertiary">
                    {ROLE_LABELS[invitation.role]}
                    {CAN_APPROVE.includes(invitation.role) && ` · ${formatLimit(invitation.approvalLimit)}`} · expires{" "}
                    {new Date(invitation.expiresAt).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => run(() => revokeInvitation(invitation.id))}
                  aria-label={`Withdraw the invitation for ${invitation.email}`}
                >
                  Withdraw
                </Button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function InviteForm({ grantable, onInvited }: { grantable: MemberRole[]; onInvited: () => void }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<MemberRole>("BUYER");
  const [limit, setLimit] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [link, setLink] = useState<{ url: string; email: string } | null>(null);
  const [copied, setCopied] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const approvalLimit = CAN_APPROVE.includes(role) ? parseLimit(limit) : null;
    if (approvalLimit === "invalid") {
      setError("Enter the approval limit as a number of rupees, or leave it empty for no limit.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const created = await inviteMember({ email: email.trim(), role, approvalLimit });
      setLink({ url: `${window.location.origin}/invite/${created.token}`, email: created.invitation.email });
      setCopied(false);
      setEmail("");
      setLimit("");
      onInvited();
    } catch (problem) {
      setError(messageOf(problem));
    } finally {
      setLoading(false);
    }
  }

  async function copy() {
    if (!link) return;
    await navigator.clipboard.writeText(link.url);
    setCopied(true);
  }

  return (
    <section className="rounded-lg border border-border bg-surface px-5 py-4">
      <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Invite someone</h2>
      <p className="mb-3 text-xs text-ink-tertiary">
        You&apos;ll get a link to send them. It works once, for that email address, for 7 days.
      </p>
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-[1fr_10rem_9rem_auto] sm:items-end" noValidate>
        <div>
          <label htmlFor="invite-email" className="mb-1 block text-xs text-ink-tertiary">Email</label>
          <Input
            id="invite-email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="colleague@company.com"
            required
          />
        </div>
        <div>
          <label htmlFor="invite-role" className="mb-1 block text-xs text-ink-tertiary">Role</label>
          <Select
            id="invite-role"
            value={role}
            onChange={(event) => setRole(event.target.value as MemberRole)}
            options={grantable.map((value) => ({ value, label: ROLE_LABELS[value] }))}
          />
        </div>
        <div>
          <label htmlFor="invite-limit" className="mb-1 block text-xs text-ink-tertiary">Approval limit (₹)</label>
          <Input
            id="invite-limit"
            inputMode="numeric"
            value={limit}
            onChange={(event) => setLimit(event.target.value)}
            placeholder={CAN_APPROVE.includes(role) ? "No limit" : "—"}
            disabled={!CAN_APPROVE.includes(role)}
          />
        </div>
        <Button type="submit" loading={loading} disabled={!email.trim()}>
          Invite
        </Button>
      </form>
      <p className="mt-2 text-xs text-ink-tertiary">{ROLE_DESCRIPTIONS[role]}.</p>
      {error && <p className="mt-3 rounded-md bg-danger-subtle px-3 py-2 text-sm text-danger">{error}</p>}
      {link && (
        <div className="mt-3 rounded-md border border-brand/40 bg-brand-subtle px-3 py-2.5">
          <p className="mb-2 text-xs text-ink-secondary">
            Send this link to <span className="font-medium text-ink-primary">{link.email}</span>. It won&apos;t be shown again.
          </p>
          <div className="flex gap-2">
            <Input readOnly value={link.url} onFocus={(event) => event.currentTarget.select()} className="font-mono text-xs" />
            <Button type="button" variant="secondary" onClick={copy} aria-label="Copy invitation link">
              {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}

function MemberRow({
  member,
  editable,
  grantable,
  onChange,
  onRemove,
}: {
  member: Member;
  editable: boolean;
  grantable: MemberRole[];
  onChange: (body: { role?: MemberRole; approvalLimit?: Money | null }) => Promise<void>;
  onRemove: () => Promise<void>;
}) {
  const [editingLimit, setEditingLimit] = useState(false);
  const [limit, setLimit] = useState(member.approvalLimit ? String(member.approvalLimit.amount) : "");
  const [busy, setBusy] = useState(false);
  const [limitError, setLimitError] = useState<string | null>(null);

  async function act(action: () => Promise<void>) {
    setBusy(true);
    await action();
    setBusy(false);
  }

  async function saveLimit() {
    const parsed = parseLimit(limit);
    if (parsed === "invalid") {
      setLimitError("Enter a number, or leave empty for no limit.");
      return;
    }
    setLimitError(null);
    await act(() => onChange({ approvalLimit: parsed }));
    setEditingLimit(false);
  }

  const approves = CAN_APPROVE.includes(member.role);
  const roleOptions = (editable ? grantable : [member.role]).map((value) => ({ value, label: ROLE_LABELS[value] }));
  if (!roleOptions.some((option) => option.value === member.role)) {
    roleOptions.unshift({ value: member.role, label: ROLE_LABELS[member.role] });
  }

  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3 text-sm">
      <div className="min-w-0 flex-1">
        <p className="truncate text-ink-primary">
          {member.name}
          {member.isYou && <span className="ml-1.5 text-xs text-ink-tertiary">(you)</span>}
        </p>
        {member.email && <p className="truncate text-xs text-ink-tertiary">{member.email}</p>}
      </div>

      <div className="w-36">
        {editable ? (
          <Select
            aria-label={`Role for ${member.name}`}
            value={member.role}
            disabled={busy}
            onChange={(event) => act(() => onChange({ role: event.target.value as MemberRole }))}
            options={roleOptions}
          />
        ) : (
          <span className="text-ink-secondary">{ROLE_LABELS[member.role]}</span>
        )}
      </div>

      <div className="w-44 text-ink-secondary">
        {!approves ? (
          <span className="text-xs text-ink-tertiary">Can&apos;t approve</span>
        ) : editingLimit ? (
          <div className="flex items-center gap-1.5">
            <Input
              aria-label={`Approval limit for ${member.name}`}
              inputMode="numeric"
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
              placeholder="No limit"
              className="h-8"
              autoFocus
            />
            <Button size="sm" onClick={saveLimit} loading={busy}>
              Save
            </Button>
          </div>
        ) : (
          <button
            type="button"
            disabled={!editable}
            onClick={() => setEditingLimit(true)}
            className="text-left text-sm enabled:hover:text-ink-primary enabled:hover:underline disabled:cursor-default"
          >
            {formatLimit(member.approvalLimit)}
          </button>
        )}
        {limitError && <p className="mt-1 text-xs text-danger">{limitError}</p>}
      </div>

      {editable && (
        <Button
          size="icon"
          variant="ghost"
          disabled={busy}
          onClick={() => {
            if (window.confirm(`Remove ${member.name} from the company?`)) void act(onRemove);
          }}
          aria-label={`Remove ${member.name}`}
        >
          <Trash2 className="h-4 w-4" />
        </Button>
      )}
    </li>
  );
}
