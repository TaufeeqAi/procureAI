"use client";

import { isAuthError } from "@neon/auth/next";

/**
 * Runs a Neon Auth client call and reports failure the same way whether the
 * SDK throws or returns `{ error }`. Codes are normalized to lower case so
 * Neon's (`email_not_confirmed`) and Better Auth's (`EMAIL_NOT_VERIFIED`)
 * spellings both match.
 */
export type AuthResult<T> = { ok: true; data: T } | { ok: false; code: string; message: string };

const CODE_ALIASES: Record<string, string> = {
  email_not_verified: "email_not_confirmed",
  invalid_email_or_password: "invalid_credentials",
  invalid_password: "invalid_credentials",
};

function normalize(code: unknown): string {
  const value = typeof code === "string" ? code.toLowerCase() : "unknown";
  return CODE_ALIASES[value] ?? value;
}

export async function authCall<T>(run: () => Promise<T>): Promise<AuthResult<T>> {
  try {
    const result = (await run()) as unknown;
    if (result && typeof result === "object" && "error" in result && result.error) {
      const error = result.error as { code?: unknown; message?: unknown };
      return {
        ok: false,
        code: normalize(error.code),
        message: typeof error.message === "string" ? error.message : "Something went wrong.",
      };
    }
    const data = result && typeof result === "object" && "data" in result ? (result as { data: T }).data : (result as T);
    return { ok: true, data };
  } catch (error) {
    if (isAuthError(error)) return { ok: false, code: normalize(error.code), message: error.message };
    return { ok: false, code: "unknown", message: "Couldn't reach the sign-in service. Try again." };
  }
}

/** Forget a demo session and any chosen company before signing in as someone. */
export async function clearLocalSession(): Promise<void> {
  await fetch("/api/session/end", { method: "POST" }).catch(() => undefined);
}

/** Start a "Try the demo" session. Returns an error message, or null on success. */
export async function startDemoSession(): Promise<string | null> {
  try {
    const response = await fetch("/api/session/demo", { method: "POST" });
    if (response.ok) return null;
    const body = (await response.json().catch(() => null)) as { message?: string } | null;
    return body?.message ?? "Couldn't start the demo. Try again.";
  } catch {
    return "Couldn't start the demo. Check your connection and try again.";
  }
}
