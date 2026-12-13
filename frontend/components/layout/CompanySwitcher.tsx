"use client";

import { useCallback, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Building2, Check, ChevronsUpDown, Plus } from "lucide-react";
import { selectOrganization } from "@/lib/api/organization-actions";
import type { AppSession } from "@/lib/auth/session-context";
import { useDismiss } from "@/lib/hooks/useDismiss";
import { cn } from "@/lib/utils/cn";
import { ROLE_LABELS } from "@/types/organization";

/** The current company, and a menu to switch to another or create one. */
export function CompanySwitcher({ session }: { session: AppSession }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [switching, setSwitching] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(ref, open, close);

  if (session.isDemo) {
    return (
      <div className="hidden items-center gap-2 sm:flex">
        <span className="rounded-md border border-border-strong px-2 py-1 text-xs text-ink-secondary">
          Demo Company
        </span>
        <span className="rounded bg-warning-subtle px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-warning">
          Demo
        </span>
        <Link href="/signup" className="text-xs font-medium text-brand hover:underline">
          Sign up to use your own data
        </Link>
      </div>
    );
  }

  async function choose(organizationId: string) {
    if (organizationId === session.current.id) return setOpen(false);
    setSwitching(organizationId);
    try {
      await selectOrganization(organizationId);
      setOpen(false);
      router.push("/dashboard");
      router.refresh();
    } finally {
      setSwitching(null);
    }
  }

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex max-w-[14rem] items-center gap-2 rounded-md border border-border-strong px-2 py-1 text-xs text-ink-primary hover:bg-surface-raised"
      >
        <Building2 className="h-3.5 w-3.5 shrink-0 text-ink-tertiary" aria-hidden="true" />
        <span className="truncate">{session.current.name}</span>
        <ChevronsUpDown className="h-3 w-3 shrink-0 text-ink-tertiary" aria-hidden="true" />
      </button>

      {open && (
        <div role="menu" className="absolute left-0 top-full z-50 mt-1 w-64 rounded-md border border-border bg-surface p-1 shadow-lg">
          <p className="px-2 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink-tertiary">Your companies</p>
          {session.organizations.map((organization) => (
            <button
              key={organization.id}
              type="button"
              role="menuitem"
              disabled={switching !== null}
              onClick={() => choose(organization.id)}
              className={cn(
                "flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-surface-raised",
                organization.id === session.current.id ? "text-ink-primary" : "text-ink-secondary",
              )}
            >
              <span className="min-w-0">
                <span className="block truncate">{organization.name}</span>
                <span className="block text-[11px] text-ink-tertiary">{ROLE_LABELS[organization.role]}</span>
              </span>
              {organization.id === session.current.id && <Check className="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden="true" />}
            </button>
          ))}
          <div className="my-1 border-t border-border" />
          <Link
            href="/onboarding"
            role="menuitem"
            className="flex items-center gap-2 rounded px-2 py-1.5 text-sm text-ink-secondary hover:bg-surface-raised hover:text-ink-primary"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Create a company
          </Link>
        </div>
      )}
    </div>
  );
}
