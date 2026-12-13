/**
 * Error reporting to Sentry. It is on only when NEXT_PUBLIC_SENTRY_DSN is set
 * at build time, and the SDK is loaded on demand, so a build without a DSN
 * ships no Sentry code at all. A DSN only says where to send events; it is
 * not a secret.
 */
export const SENTRY_DSN = process.env.NEXT_PUBLIC_SENTRY_DSN;

export const SENTRY_ENVIRONMENT = process.env.NEXT_PUBLIC_SENTRY_ENVIRONMENT ?? process.env.NODE_ENV;

export function reportError(error: unknown): void {
  if (!SENTRY_DSN) return;
  void import("@sentry/nextjs").then((Sentry) => Sentry.captureException(error));
}
