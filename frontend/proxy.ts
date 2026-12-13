import { NextResponse, type NextRequest } from "next/server";
import { DEMO_COOKIE, NEON_SESSION_COOKIE, PUBLIC_PATHS, isPublicPath } from "@/lib/auth/constants";
import { getNeonAuth } from "@/lib/auth/server";

/**
 * The route guard (Next.js 16's replacement for middleware.ts).
 *
 * - Demo visitors carry the API's demo token in a cookie and pass through;
 *   the API decides what they may do.
 * - Signed-in people go through Neon Auth's middleware, which refreshes
 *   their session and completes the Google sign-in redirect.
 * - Everyone else is sent to /login, which brings them back afterwards.
 */
const OAUTH_VERIFIER_PARAM = "neon_auth_session_verifier";

function toLogin(request: NextRequest): NextResponse {
  const { pathname, search } = request.nextUrl;
  const login = new URL("/login", request.url);
  if (pathname !== "/") login.searchParams.set("next", `${pathname}${search}`);
  return NextResponse.redirect(login);
}

export default async function proxy(request: NextRequest) {
  const { pathname, searchParams } = request.nextUrl;
  if (pathname.startsWith("/api/")) return NextResponse.next();

  const auth = getNeonAuth();
  const hasSession = Boolean(request.cookies.get(NEON_SESSION_COOKIE)?.value);
  if (auth && (hasSession || searchParams.has(OAUTH_VERIFIER_PARAM))) {
    return auth.middleware({ loginUrl: "/login", publicRoutes: [...PUBLIC_PATHS] })(request);
  }

  if (isPublicPath(pathname) || request.cookies.get(DEMO_COOKIE)?.value) return NextResponse.next();
  return toLogin(request);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:png|jpg|jpeg|gif|svg|ico|webp|txt|xml)$).*)"],
};
