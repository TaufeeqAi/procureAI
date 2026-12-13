import { AppShell } from "@/components/layout/AppShell";
import { getCurrentOrganization, getMe } from "@/lib/api/organizations";
import { getNavCounts, listNotifications } from "@/lib/api/queries";
import type { AppSession } from "@/lib/auth/session-context";

export default async function AppGroupLayout({ children }: { children: React.ReactNode }) {
  // Fetched here (a Server Component) rather than inside AppShell itself,
  // which is a Client Component — data access stays on the server side of
  // this seam, so AppShell/Sidebar/Header never change with the data source.
  // A visitor without a valid session or a company never gets this far:
  // the API client redirects them to sign in or set up a company.
  const [me, organization] = await Promise.all([getMe(), getCurrentOrganization()]);
  const [counts, notifications] = await Promise.all([getNavCounts(), listNotifications()]);
  const unread = notifications.filter((n) => !n.read).length;

  const session: AppSession = {
    user: me.user,
    isDemo: me.isDemo,
    organizations: me.organizations,
    current: { id: organization.id, name: organization.name, role: organization.role, isDemo: organization.isDemo },
  };

  return (
    <AppShell counts={counts} unreadNotifications={unread} session={session}>
      {children}
    </AppShell>
  );
}
