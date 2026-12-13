"use client";

import { useState, type ReactNode } from "react";
import { Header } from "@/components/layout/Header";
import { Sidebar } from "@/components/layout/Sidebar";
import { MobileNavigation } from "@/components/layout/MobileNavigation";
import type { AppSession } from "@/lib/auth/session-context";
import type { NavCounts } from "@/types/procurement";

export interface AppShellProps {
  children: ReactNode;
  counts: NavCounts;
  unreadNotifications: number;
  session: AppSession;
}

/**
 * Full-width Header on top; Sidebar + main content as a row beneath it.
 * `counts` and `unreadNotifications` are fetched server-side in
 * app/(app)/layout.tsx and passed down — this client component never
 * reaches into the data layer itself, so changing the data source touches
 * the layout, not the shell.
 */
export function AppShell({ children, counts, unreadNotifications, session }: AppShellProps) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-canvas print:block print:h-auto print:overflow-visible">
      <div className="contents print:hidden">
      <Header
        onMenuClick={() => setMobileNavOpen(true)}
        unreadNotifications={unreadNotifications}
        session={session}
      />
      </div>

      <div className="flex flex-1 overflow-hidden print:block print:overflow-visible">
        <div className="contents print:hidden">
          <Sidebar counts={counts} />
        </div>
        <MobileNavigation open={mobileNavOpen} onClose={() => setMobileNavOpen(false)} counts={counts} />

        <main className="thin-scrollbar flex-1 overflow-y-auto print:overflow-visible">
          <div className="mx-auto w-full max-w-[1440px] px-4 py-6 md:px-8 md:py-7 print:max-w-none print:p-0">{children}</div>
        </main>
      </div>
    </div>
  );
}
