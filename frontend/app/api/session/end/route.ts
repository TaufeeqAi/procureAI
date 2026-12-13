import { NextResponse, type NextRequest } from "next/server";
import { DEMO_COOKIE, ORGANIZATION_COOKIE, safeNextPath } from "@/lib/auth/constants";

/**
 * Leave the demo, or clean up after a session the API no longer accepts.
 * Signing out of Neon Auth itself happens in the browser (authClient.signOut).
 * GET redirects (to `next`, default /login); POST answers JSON.
 */
function clear(response: NextResponse): NextResponse {
  response.cookies.delete(DEMO_COOKIE);
  response.cookies.delete(ORGANIZATION_COOKIE);
  return response;
}

export async function GET(request: NextRequest) {
  const params = request.nextUrl.searchParams;
  const url = new URL(safeNextPath(params.get("next"), "/login"), request.url);
  if (params.get("reason") === "expired") url.searchParams.set("expired", "1");
  return clear(NextResponse.redirect(url));
}

export async function POST() {
  return clear(NextResponse.json({ ok: true }));
}
