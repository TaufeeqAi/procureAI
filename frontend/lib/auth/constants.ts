/**
 * Cookie names shared by the route guard (proxy.ts), the session routes
 * under app/api/session, and the server-side API client.
 */

/** The API's own "Try the demo" session token. httpOnly. */
export const DEMO_COOKIE = "procurenix_demo";

/** The company the signed-in person is working in (sent as X-Organization-ID). */
export const ORGANIZATION_COOKIE = "procurenix_org";

/** Set by Neon Auth when someone is signed in. */
export const NEON_SESSION_COOKIE = "__Secure-neon-auth.session_token";

/** Pages anyone can open without signing in. /q is a supplier's quote page. */
export const PUBLIC_PATHS = ["/login", "/signup", "/invite", "/q"] as const;

export function isPublicPath(pathname: string): boolean {
  return PUBLIC_PATHS.some((path) => pathname === path || pathname.startsWith(`${path}/`));
}

/** A same-site path to return to after signing in, or the dashboard. */
export function safeNextPath(next: string | null | undefined, fallback = "/dashboard"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return fallback;
  return next;
}
