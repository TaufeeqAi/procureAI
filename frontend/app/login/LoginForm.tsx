"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Field, FormError } from "@/components/auth/AuthCard";
import { DemoButton } from "@/components/auth/DemoButton";
import { GoogleButton } from "@/components/auth/GoogleButton";
import { VerifyEmailStep } from "@/components/auth/VerifyEmailStep";
import { authCall, clearLocalSession } from "@/lib/auth/auth-call";
import { authClient } from "@/lib/auth/client";
import { reloadTo } from "@/lib/utils/reload-to";

export function LoginForm({ signInEnabled, next, expired }: { signInEnabled: boolean; next: string; expired: boolean }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(expired ? "Your session ended. Sign in again." : null);
  const [loading, setLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);

  async function signIn(): Promise<boolean> {
    const result = await authCall(() => authClient.signIn.email({ email: email.trim(), password }));
    if (result.ok) {
      reloadTo(next);
      return true;
    }
    if (result.code === "email_not_confirmed") {
      // Neon Auth has just emailed a fresh code.
      setVerifying(true);
    } else if (result.code === "invalid_credentials") {
      setError("Wrong email or password.");
    } else {
      setError(result.message);
    }
    return false;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    await clearLocalSession();
    if (!(await signIn())) setLoading(false);
  }

  if (verifying) {
    return (
      <VerifyEmailStep
        email={email.trim()}
        onVerified={async () => {
          await signIn();
        }}
      />
    );
  }

  return (
    <div className="space-y-5">
      {signInEnabled ? (
        <>
          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <Field id="email" label="Email">
              <Input
                id="email"
                type="email"
                autoComplete="username"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@company.com"
                required
              />
            </Field>
            <Field id="password" label="Password">
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </Field>
            <FormError message={error} />
            <Button type="submit" className="w-full justify-center" loading={loading} disabled={!email || !password}>
              Sign in
            </Button>
          </form>
          <GoogleButton next={next} />
          <p className="text-center text-sm text-ink-secondary">
            New here?{" "}
            <Link href={`/signup?next=${encodeURIComponent(next)}`} className="font-medium text-brand hover:underline">
              Create an account
            </Link>
          </p>
        </>
      ) : (
        <p className="text-sm text-ink-secondary">Sign-in isn&apos;t set up on this server yet. You can still explore the demo.</p>
      )}

      <div className="flex items-center gap-3 text-xs text-ink-tertiary">
        <span className="h-px flex-1 bg-border" />
        or
        <span className="h-px flex-1 bg-border" />
      </div>
      <DemoButton />
      <p className="text-center text-xs text-ink-tertiary">
        The demo is a shared sample company. No account needed.
      </p>
    </div>
  );
}
