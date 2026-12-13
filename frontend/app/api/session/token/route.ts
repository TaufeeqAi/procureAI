import { NextResponse } from "next/server";
import { getApiToken, getSelectedOrganizationId } from "@/lib/auth/session";

/**
 * The browser's credentials for calling the API directly (AI streaming,
 * approvals, settings). Short-lived: a Neon Auth token lasts 15 minutes.
 */
export async function GET() {
  const [token, organizationId] = await Promise.all([getApiToken(), getSelectedOrganizationId()]);
  if (!token) {
    return NextResponse.json(
      { code: "not_authenticated", message: "Sign in to continue." },
      { status: 401, headers: { "Cache-Control": "no-store" } },
    );
  }
  return NextResponse.json({ token, organizationId }, { headers: { "Cache-Control": "no-store" } });
}
