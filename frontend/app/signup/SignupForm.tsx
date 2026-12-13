"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Field, FormError } from "@/components/auth/AuthCard";
import { GoogleButton } from "@/components/auth/GoogleButton";
import { VerifyEmailStep } from "@/components/auth/VerifyEmailStep";
import { authCall, clearLocalSession } from "@/lib/auth/auth-call";
import { authClient } from "@/lib/auth/client";
import { reloadTo } from "@/lib/utils/reload-to";

const MIN_PASSWORD = 8;

export function SignupForm({ next, presetEmail }: { next: string; presetEmail: string }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState(presetEmail);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (password.length < MIN_PASSWORD) {
      setError(`Use at least ${MIN_PASSWORD} characters for your password.`);
      return;
    }
    setLoading(true);
    setError(null);
    await clearLocalSession();
    const result = await authCall(() =>
      authClient.signUp.email({ name: name.trim(), email: email.trim(), password }),
    );
    setLoading(false);
    if (!result.ok) {
      setError(
        result.code === "user_already_exists"
          ? "An account with this email already exists. Sign in instead."
          : result.message,
      );
      return;
    }
    // Neon Auth emails a code; the address is confirmed before first sign-in.
    setVerifying(true);
  }

  async function signInAfterVerifying() {
    const result = await authCall(() => authClient.signIn.email({ email: email.trim(), password }));
    if (!result.ok) {
      reloadTo(`/login?next=${encodeURIComponent(next)}`);
      return;
    }
    reloadTo(next);
  }

  if (verifying) return <VerifyEmailStep email={email.trim()} onVerified={signInAfterVerifying} />;

  return (
    <div className="space-y-5">
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <Field id="name" label="Your name">
          <Input id="name" autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} required />
        </Field>
        <Field id="email" label="Work email">
          <Input
            id="email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@company.com"
            required
          />
        </Field>
        <Field id="password" label="Password" hint={`At least ${MIN_PASSWORD} characters.`}>
          <Input
            id="password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </Field>
        <FormError message={error} />
        <Button type="submit" className="w-full justify-center" loading={loading} disabled={!name || !email || !password}>
          Create account
        </Button>
      </form>
      <GoogleButton next={next} />
      <p className="text-center text-sm text-ink-secondary">
        Already have an account?{" "}
        <Link href={`/login?next=${encodeURIComponent(next)}`} className="font-medium text-brand hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
