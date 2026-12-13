import type { MemberRole, OrganizationSummary } from "@/types/organization";

/** Who is using the app, as the layout hands it to client components. */
export interface AppSession {
  user: { id: string; name: string; email: string | null };
  isDemo: boolean;
  organizations: OrganizationSummary[];
  current: { id: string; name: string; role: MemberRole; isDemo: boolean };
}

export function initials(name: string): string {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .map((part) => part[0])
      .slice(0, 2)
      .join("")
      .toUpperCase() || "?"
  );
}
