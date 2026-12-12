import { AppShell } from "@/components/layout/AppShell";
import { getNavCounts, listNotifications } from "@/lib/api/queries";

export default async function AppGroupLayout({ children }: { children: React.ReactNode }) {
  // Fetched here (a Server Component) rather than inside AppShell itself,
  // which is a Client Component — data access stays on the server side of
  // this seam, so AppShell/Sidebar/Header never change with the data source.
  const [counts, notifications] = await Promise.all([getNavCounts(), listNotifications()]);
  const unread = notifications.filter((n) => !n.read).length;

  return (
    <AppShell counts={counts} unreadNotifications={unread}>
      {children}
    </AppShell>
  );
}

