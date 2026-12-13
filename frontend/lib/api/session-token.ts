"use client";

/**
 * Credentials for the browser's direct API calls, fetched from this app's
 * /api/session/token route and kept until shortly before the token expires.
 */

interface BrowserSession {
  token: string;
  organizationId: string | null;
  expiresAt: number;
}

let cached: BrowserSession | null = null;
let pending: Promise<BrowserSession | null> | null = null;

function expiryOf(token: string): number {
  try {
    const part = (token.split(".")[1] ?? "").replace(/-/g, "+").replace(/_/g, "/");
    const payload = JSON.parse(atob(part)) as { exp?: number };
    if (typeof payload.exp === "number") return payload.exp * 1000;
  } catch {
    // Not a JWT we can read; fall through to a short default.
  }
  return Date.now() + 60_000;
}

async function load(): Promise<BrowserSession | null> {
  const response = await fetch("/api/session/token", { cache: "no-store", credentials: "same-origin" });
  if (!response.ok) return null;
  const body = (await response.json()) as { token: string; organizationId: string | null };
  return { token: body.token, organizationId: body.organizationId, expiresAt: expiryOf(body.token) };
}

/** Headers for an API call: Authorization and, when chosen, X-Organization-ID. */
export async function getBrowserAuthHeaders(): Promise<Record<string, string>> {
  if (!cached || cached.expiresAt - Date.now() < 60_000) {
    pending ??= load().finally(() => {
      pending = null;
    });
    cached = await pending;
  }
  if (!cached) return {};
  const headers: Record<string, string> = { Authorization: `Bearer ${cached.token}` };
  if (cached.organizationId) headers["X-Organization-ID"] = cached.organizationId;
  return headers;
}

/** Forget the cached token (after signing out, switching company, or a 401). */
export function clearBrowserSession(): void {
  cached = null;
}

/** Fetch with credentials attached; on a 401, refresh them once and retry. */
export async function authorizedFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const send = async () =>
    fetch(url, { ...init, headers: { ...(init.headers as Record<string, string>), ...(await getBrowserAuthHeaders()) } });
  const response = await send();
  if (response.status !== 401) return response;
  clearBrowserSession();
  return send();
}
