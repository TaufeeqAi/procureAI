import { createNeonAuth, type NeonAuth } from "@neon/auth/next/server";

/**
 * Neon Auth on the server (sign-in, sessions, and the token the API checks).
 *
 * Created on first use, and only when NEON_AUTH_BASE_URL and
 * NEON_AUTH_COOKIE_SECRET are set. Without them (a fresh checkout, CI) the
 * app still builds and runs, and "Try the demo" is the only way in.
 */
let instance: NeonAuth | null | undefined;

export function getNeonAuth(): NeonAuth | null {
  if (instance === undefined) {
    const baseUrl = process.env.NEON_AUTH_BASE_URL?.trim();
    const secret = process.env.NEON_AUTH_COOKIE_SECRET?.trim();
    instance = baseUrl && secret ? createNeonAuth({ baseUrl, cookies: { secret } }) : null;
  }
  return instance;
}

export function isSignInConfigured(): boolean {
  return getNeonAuth() !== null;
}
