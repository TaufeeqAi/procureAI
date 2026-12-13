import Link from "next/link";
import { AuthCard } from "@/components/auth/AuthCard";
import { DemoButton } from "@/components/auth/DemoButton";
import { getSessionKind } from "@/lib/auth/session";
import { CreateCompanyForm } from "./CreateCompanyForm";

export const metadata = { title: "Set up your company" };

export default async function OnboardingPage() {
  const kind = await getSessionKind();

  if (kind === "demo") {
    return (
      <AuthCard title="Create your own company" subtitle="The demo is shared, so it can't hold your data.">
        <div className="space-y-4 text-sm text-ink-secondary">
          <p>Create a free account to set up your company and invite your team.</p>
          <Link
            href="/api/session/end?next=/signup"
            className="flex h-9 w-full items-center justify-center rounded-md bg-brand text-sm font-medium text-ink-inverse hover:bg-brand-strong"
          >
            Leave the demo and sign up
          </Link>
          <Link href="/dashboard" className="block text-center text-xs text-ink-tertiary hover:text-ink-primary">
            Back to the demo
          </Link>
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Set up your company"
      subtitle="You'll be its owner, and can invite your team next."
      footer={
        <span>
          Waiting for an invitation? Open the link your colleague sent you.
        </span>
      }
    >
      <div className="space-y-5">
        <CreateCompanyForm />
        <div className="flex items-center gap-3 text-xs text-ink-tertiary">
          <span className="h-px flex-1 bg-border" />
          or
          <span className="h-px flex-1 bg-border" />
        </div>
        <DemoButton label="Explore the demo company first" />
      </div>
    </AuthCard>
  );
}
