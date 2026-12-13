import { PageHeader } from "@/components/layout/PageHeader";
import { MembersPanel } from "@/components/settings/MembersPanel";
import { getCurrentOrganization, getMe, listMembers, listPendingInvitations } from "@/lib/api/organizations";
import { routes } from "@/lib/constants/routes";
import { ROLE_DESCRIPTIONS, ROLE_LABELS } from "@/types/organization";

export const metadata = { title: "Settings" };

function ReadOnlyField({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="mb-1 block text-xs text-ink-tertiary">{label}</p>
      <p className="rounded-md border border-border-strong bg-canvas px-3 py-2 text-sm text-ink-primary">{value}</p>
    </div>
  );
}

export default async function SettingsPage() {
  const [me, organization] = await Promise.all([getMe(), getCurrentOrganization()]);
  const canManage = organization.permissions.includes("manage_members");
  const [members, invitations] = await Promise.all([
    listMembers(),
    canManage ? listPendingInvitations() : Promise.resolve([]),
  ]);
  const limit = organization.approvalLimit;

  return (
    <div>
      <PageHeader breadcrumbs={[{ label: "Settings", href: routes.settings() }]} title="Settings" />

      <div className="grid gap-6 xl:grid-cols-[22rem_1fr]">
        <div className="space-y-6">
          <section className="rounded-lg border border-border bg-surface px-5 py-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Your profile</h2>
            {me.isDemo && (
              <p className="mb-3 text-xs text-ink-tertiary">
                You&apos;re in the shared demo. Everyone exploring it uses this profile.
              </p>
            )}
            <div className="space-y-3">
              <ReadOnlyField label="Name" value={me.user.name} />
              {me.user.email && <ReadOnlyField label="Email" value={me.user.email} />}
              <ReadOnlyField
                label={`Role in ${organization.name}`}
                value={`${ROLE_LABELS[organization.role]} — ${ROLE_DESCRIPTIONS[organization.role]}`}
              />
              {organization.permissions.includes("approve") && (
                <ReadOnlyField
                  label="You can approve up to"
                  value={
                    limit
                      ? new Intl.NumberFormat("en-IN", { style: "currency", currency: limit.currency, maximumFractionDigits: 0 }).format(limit.amount)
                      : "Any amount"
                  }
                />
              )}
            </div>
          </section>

          <section className="rounded-lg border border-border bg-surface px-5 py-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">AI preferences</h2>
            <div className="space-y-2.5">
              {[
                { id: "evidence", label: "Show evidence by default" },
                { id: "confidence", label: "Show AI confidence" },
                { id: "risks", label: "Show procurement risks" },
              ].map((pref) => (
                <label key={pref.id} className="flex items-center gap-2.5 text-sm text-ink-primary">
                  <input type="checkbox" defaultChecked className="h-4 w-4 rounded border-border-strong accent-brand" />
                  {pref.label}
                </label>
              ))}
            </div>
          </section>

          <section className="rounded-lg border border-border bg-surface px-5 py-4">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Company</h2>
            <div className="space-y-3">
              <ReadOnlyField label="Name" value={organization.name} />
              <ReadOnlyField label="GSTIN" value={organization.gstin ?? "Not set"} />
            </div>
          </section>
        </div>

        <MembersPanel
          members={members}
          invitations={invitations}
          canManage={canManage && !organization.isDemo}
          isOwner={organization.role === "OWNER"}
        />
      </div>
    </div>
  );
}
