import type { ReactNode } from "react";
import { BRAND_NAME } from "@/lib/constants/brand";

/** The centered card every sign-in page sits in. */
export function AuthCard({ title, subtitle, children, footer }: {
  title: string;
  subtitle?: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-canvas px-4 py-10">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-10 w-10 items-center justify-center rounded-md bg-brand text-base font-semibold text-ink-inverse">
            P
          </div>
          <p className="text-xs font-semibold uppercase tracking-wide text-ink-tertiary">{BRAND_NAME}</p>
          <h1 className="mt-2 text-lg font-semibold tracking-tight text-ink-primary">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-ink-secondary">{subtitle}</p>}
        </div>
        <div className="rounded-lg border border-border bg-surface p-6">{children}</div>
        {footer && <div className="mt-4 text-center text-sm text-ink-secondary">{footer}</div>}
      </div>
    </div>
  );
}

export function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-md bg-danger-subtle px-3 py-2 text-sm text-danger">
      {message}
    </p>
  );
}

export function Field({ id, label, children, hint }: { id: string; label: string; children: ReactNode; hint?: string }) {
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-medium text-ink-primary">
        {label}
      </label>
      {children}
      {hint && <p className="mt-1 text-xs text-ink-tertiary">{hint}</p>}
    </div>
  );
}
