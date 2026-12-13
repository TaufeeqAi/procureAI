"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Field, FormError } from "@/components/auth/AuthCard";
import { authCall } from "@/lib/auth/auth-call";
import { authClient } from "@/lib/auth/client";

/** Enter the 6-digit code Neon Auth emailed, to confirm the address. */
export function VerifyEmailStep({ email, onVerified }: { email: string; onVerified: () => Promise<void> }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function verify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    const result = await authCall(() => authClient.emailOtp.verifyEmail({ email, otp: code.trim() }));
    if (!result.ok) {
      setError(result.code === "invalid_otp" ? "That code isn't right. Check the email and try again." : result.message);
      setLoading(false);
      return;
    }
    await onVerified();
  }

  async function resend() {
    setError(null);
    const result = await authCall(() =>
      authClient.emailOtp.sendVerificationOtp({ email, type: "email-verification" }),
    );
    setNotice(result.ok ? "We sent a new code." : null);
    if (!result.ok) setError(result.message);
  }

  return (
    <form onSubmit={verify} className="space-y-4" noValidate>
      <p className="text-sm text-ink-secondary">
        We emailed a 6-digit code to <span className="font-medium text-ink-primary">{email}</span>. It expires in 15
        minutes.
      </p>
      <Field id="code" label="Code">
        <Input
          id="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          value={code}
          onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))}
          placeholder="123456"
          autoFocus
        />
      </Field>
      <FormError message={error} />
      {notice && <p className="text-sm text-success">{notice}</p>}
      <Button type="submit" className="w-full justify-center" loading={loading} disabled={code.length !== 6}>
        Confirm email
      </Button>
      <button type="button" onClick={resend} className="w-full text-center text-xs text-ink-tertiary hover:text-ink-primary">
        Didn&apos;t get it? Send a new code
      </button>
    </form>
  );
}
