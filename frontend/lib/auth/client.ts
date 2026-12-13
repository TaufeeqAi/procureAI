"use client";

import { createAuthClient } from "@neon/auth/next";

/**
 * Neon Auth in the browser: sign-in and sign-up forms, email codes, Google,
 * and sign-out. It talks to this app's /api/auth routes, never to Neon
 * directly.
 */
export const authClient = createAuthClient();
