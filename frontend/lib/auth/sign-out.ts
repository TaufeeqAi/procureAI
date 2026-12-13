"use client";

import { authClient } from "@/lib/auth/client";
import { clearBrowserSession } from "@/lib/api/session-token";
import { reloadTo } from "@/lib/utils/reload-to";

/** Sign out of Neon Auth (if signed in), forget the demo session and the
 *  chosen company, then go to the login page. */
export async function signOut({ isDemo }: { isDemo: boolean }): Promise<void> {
  if (!isDemo) {
    try {
      await authClient.signOut();
    } catch {
      // Already signed out upstream; clearing our cookies below is enough.
    }
  }
  await fetch("/api/session/end", { method: "POST" }).catch(() => undefined);
  clearBrowserSession();
  reloadTo("/login");
}
