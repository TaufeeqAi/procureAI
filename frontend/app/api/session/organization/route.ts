import { NextResponse, type NextRequest } from "next/server";
import { ORGANIZATION_COOKIE, safeNextPath } from "@/lib/auth/constants";

const COOKIE_OPTIONS = {
  httpOnly: true,
  secure: process.env.NODE_ENV === "production",
  sameSite: "lax" as const,
  path: "/",
  maxAge: 60 * 60 * 24 * 365,
};

/** Switch company: `{ organizationId }`. The API checks membership on every request. */
export async function POST(request: NextRequest) {
  const body = (await request.json().catch(() => null)) as { organizationId?: unknown } | null;
  const organizationId = typeof body?.organizationId === "string" ? body.organizationId.trim() : "";
  if (!organizationId || organizationId.length > 64) {
    return NextResponse.json({ code: "invalid_organization", message: "Choose a company." }, { status: 400 });
  }
  const response = NextResponse.json({ ok: true });
  response.cookies.set(ORGANIZATION_COOKIE, organizationId, COOKIE_OPTIONS);
  return response;
}

/** Forget the chosen company (it may no longer exist) and go back to `next`. */
export async function GET(request: NextRequest) {
  const next = safeNextPath(request.nextUrl.searchParams.get("next"));
  const response = NextResponse.redirect(new URL(next, request.url));
  response.cookies.delete(ORGANIZATION_COOKIE);
  return response;
}
