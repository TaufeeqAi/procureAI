"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { authCall, clearLocalSession } from "@/lib/auth/auth-call";
import { authClient } from "@/lib/auth/client";

/** Sign in or sign up with Google; returns to `next` afterwards. */
export function GoogleButton({ next }: { next: string }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setLoading(true);
    setError(null);
    await clearLocalSession();
    const result = await authCall(() => authClient.signIn.social({ provider: "google", callbackURL: next }));
    if (!result.ok) {
      setError(result.message);
      setLoading(false);
    }
    // On success the browser is already on its way to Google.
  }

  return (
    <div className="space-y-2">
      <Button type="button" variant="secondary" onClick={start} loading={loading} className="w-full justify-center">
        Continue with Google
      </Button>
      {error && <p className="text-center text-xs text-danger">{error}</p>}
    </div>
  );
}
