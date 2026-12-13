import { redirect } from "next/navigation";
import { AuthCard } from "@/components/auth/AuthCard";
import { safeNextPath } from "@/lib/auth/constants";
import { isSignInConfigured } from "@/lib/auth/server";
import { SignupForm } from "./SignupForm";

export const metadata = { title: "Create an account" };

export default async function SignupPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string; email?: string }>;
}) {
  if (!isSignInConfigured()) redirect("/login");
  const params = await searchParams;
  return (
    <AuthCard
      title="Create your account"
      subtitle="Then set up your company, or join one you were invited to."
    >
      <SignupForm next={safeNextPath(params.next)} presetEmail={params.email?.slice(0, 320) ?? ""} />
    </AuthCard>
  );
}
