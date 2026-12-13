import type { Instrumentation } from "next";
import { SENTRY_DSN, SENTRY_ENVIRONMENT } from "@/lib/monitoring";

// Server-side errors (server components, route handlers): see lib/monitoring.ts.
export async function register() {
  if (!SENTRY_DSN) return;
  const Sentry = await import("@sentry/nextjs");
  Sentry.init({ dsn: SENTRY_DSN, environment: SENTRY_ENVIRONMENT, tracesSampleRate: 0 });
}

export const onRequestError: Instrumentation.onRequestError = async (...args) => {
  if (!SENTRY_DSN) return;
  const Sentry = await import("@sentry/nextjs");
  Sentry.captureRequestError(...args);
};
