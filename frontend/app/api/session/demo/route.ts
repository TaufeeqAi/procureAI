import { NextResponse, type NextRequest } from "next/server";
import { getApiBaseUrl } from "@/lib/api/client";
import { DEMO_COOKIE, ORGANIZATION_COOKIE } from "@/lib/auth/constants";

/**
 * "Try the demo": asks the API for a demo session and keeps its token in
 * an httpOnly cookie. The visitor's IP is passed on, because the API limits
 * how many demo sessions one network may start.
 */
export async function POST(request: NextRequest) {
  const forwardedFor = request.headers.get("x-forwarded-for");
  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}/auth/demo`, {
      method: "POST",
      headers: { Accept: "application/json", ...(forwardedFor ? { "X-Forwarded-For": forwardedFor } : {}) },
      cache: "no-store",
      signal: AbortSignal.timeout(60_000),
    });
  } catch {
    return NextResponse.json(
      { code: "api_unreachable", message: "The demo server is waking up. Try again in a minute." },
      { status: 503 },
    );
  }

  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    return NextResponse.json(payload ?? { code: "demo_failed", message: "Couldn't start the demo." }, {
      status: response.status,
      headers: response.headers.get("retry-after") ? { "Retry-After": response.headers.get("retry-after")! } : {},
    });
  }

  const { token, expiresAt } = payload as { token: string; expiresAt: string };
  const result = NextResponse.json({ ok: true });
  result.cookies.set(DEMO_COOKIE, token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    expires: new Date(expiresAt),
  });
  result.cookies.delete(ORGANIZATION_COOKIE);
  return result;
}
