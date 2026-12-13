import { cache } from "react";
import { cookies } from "next/headers";
import { DEMO_COOKIE, NEON_SESSION_COOKIE, ORGANIZATION_COOKIE } from "@/lib/auth/constants";
import { getNeonAuth } from "@/lib/auth/server";

/**
 * Server-side: the credentials for calling the API on behalf of the
 * current visitor. Cached per request, so a page that makes several API
 * calls asks Neon Auth for a token once.
 */

export type SessionKind = "demo" | "person" | "none";

type JwtEndpoint = { token: () => Promise<{ data: { token?: unknown } | null }> };

export const getSessionKind = cache(async (): Promise<SessionKind> => {
  const jar = await cookies();
  if (jar.get(DEMO_COOKIE)?.value) return "demo";
  if (jar.get(NEON_SESSION_COOKIE)?.value && getNeonAuth()) return "person";
  return "none";
});

/** The bearer token for the API, or null when no one is signed in. */
export const getApiToken = cache(async (): Promise<string | null> => {
  const jar = await cookies();
  const demo = jar.get(DEMO_COOKIE)?.value;
  if (demo) return demo;

  const auth = getNeonAuth();
  if (!auth || !jar.get(NEON_SESSION_COOKIE)?.value) return null;
  try {
    // Neon Auth's JWT endpoint (GET /token): a short-lived EdDSA token the
    // API verifies. The SDK serves it but its types don't declare it.
    const { data } = await (auth as unknown as JwtEndpoint).token();
    const token = data?.token;
    return typeof token === "string" && token ? token : null;
  } catch {
    return null;
  }
});

/** The company chosen in the company switcher, if any. */
export const getSelectedOrganizationId = cache(async (): Promise<string | null> => {
  const jar = await cookies();
  if (jar.get(DEMO_COOKIE)?.value) return null;
  return jar.get(ORGANIZATION_COOKIE)?.value || null;
});

export const getApiHeaders = cache(async (): Promise<Record<string, string>> => {
  const [token, organizationId] = await Promise.all([getApiToken(), getSelectedOrganizationId()]);
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (organizationId) headers["X-Organization-ID"] = organizationId;
  return headers;
});
