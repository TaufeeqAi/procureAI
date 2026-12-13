"use client";

import { useCallback, useRef, useState } from "react";
import Link from "next/link";
import { LogOut, Settings } from "lucide-react";
import { routes } from "@/lib/constants/routes";
import { initials, type AppSession } from "@/lib/auth/session-context";
import { signOut } from "@/lib/auth/sign-out";
import { useDismiss } from "@/lib/hooks/useDismiss";
import { ROLE_LABELS } from "@/types/organization";

/** The signed-in person: who they are, their role here, settings, sign-out. */
export function UserMenu({ session }: { session: AppSession }) {
  const [open, setOpen] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(ref, open, close);

  async function leave() {
    setLeaving(true);
    await signOut({ isDemo: session.isDemo });
  }

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`${session.user.name} · account menu`}
        title={session.user.name}
        className="flex h-8 w-8 items-center justify-center rounded-full bg-brand text-xs font-bold text-ink-inverse"
      >
        {initials(session.user.name)}
      </button>

      {open && (
        <div role="menu" className="absolute right-0 top-full z-50 mt-1 w-64 rounded-md border border-border bg-surface p-1 shadow-lg">
          <div className="px-2 py-2">
            <p className="truncate text-sm font-medium text-ink-primary">{session.user.name}</p>
            {session.user.email && <p className="truncate text-xs text-ink-tertiary">{session.user.email}</p>}
            <p className="mt-1 text-xs text-ink-secondary">
              {ROLE_LABELS[session.current.role]} · {session.current.name}
            </p>
          </div>
          <div className="my-1 border-t border-border" />
          <Link
            href={routes.settings()}
            role="menuitem"
            onClick={close}
            className="flex items-center gap-2 rounded px-2 py-1.5 text-sm text-ink-secondary hover:bg-surface-raised hover:text-ink-primary"
          >
            <Settings className="h-3.5 w-3.5" aria-hidden="true" />
            Settings
          </Link>
          <button
            type="button"
            role="menuitem"
            onClick={leave}
            disabled={leaving}
            className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm text-ink-secondary hover:bg-surface-raised hover:text-ink-primary"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            {session.isDemo ? "Leave the demo" : "Sign out"}
          </button>
        </div>
      )}
    </div>
  );
}
