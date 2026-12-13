"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { startDemoSession } from "@/lib/auth/auth-call";
import { reloadTo } from "@/lib/utils/reload-to";

/** "Try the demo": a session in the shared Demo Company, no account needed. */
export function DemoButton({ variant = "secondary", label = "Try the demo" }: {
  variant?: "primary" | "secondary";
  label?: string;
}) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setLoading(true);
    setError(null);
    const problem = await startDemoSession();
    if (problem) {
      setError(problem);
      setLoading(false);
      return;
    }
    reloadTo("/dashboard");
  }

  return (
    <div className="space-y-2">
      <Button type="button" variant={variant} onClick={start} loading={loading} className="w-full justify-center">
        {label}
      </Button>
      {error && <p className="text-center text-xs text-danger">{error}</p>}
    </div>
  );
}
