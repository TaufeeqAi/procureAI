import { getNeonAuth } from "@/lib/auth/server";

/**
 * Neon Auth's endpoints (sign-in, sign-up, email codes, Google, sessions),
 * proxied through this app so its session cookie is first-party. Answers
 * 404 when sign-in isn't configured on this deployment.
 */
type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

function forward(method: Method) {
  return async (request: Request, context: Context) => {
    const auth = getNeonAuth();
    if (!auth) {
      return Response.json({ code: "sign_in_not_configured", message: "Sign-in isn't set up here." }, { status: 404 });
    }
    return auth.handler()[method](request, context);
  };
}

export const GET = forward("GET");
export const POST = forward("POST");
export const PUT = forward("PUT");
export const PATCH = forward("PATCH");
export const DELETE = forward("DELETE");
