import { SENTRY_DSN, SENTRY_ENVIRONMENT } from "@/lib/monitoring";

// Browser errors: see lib/monitoring.ts. Nothing loads without a DSN.
if (SENTRY_DSN) {
  void import("@sentry/nextjs").then((Sentry) =>
    Sentry.init({ dsn: SENTRY_DSN, environment: SENTRY_ENVIRONMENT, tracesSampleRate: 0 }),
  );
}
