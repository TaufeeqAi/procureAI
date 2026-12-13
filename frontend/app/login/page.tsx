import { AuthCard } from "@/components/auth/AuthCard";
import { safeNextPath } from "@/lib/auth/constants";
import { isSignInConfigured } from "@/lib/auth/server";
import { LoginForm } from "./LoginForm";

export const metadata = { title: "Sign in" };

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string; expired?: string }>;
}) {
  const params = await searchParams;
  return (
    <AuthCard title="Sign in" subtitle="Intelligent procurement workspace">
      <LoginForm signInEnabled={isSignInConfigured()} next={safeNextPath(params.next)} expired={params.expired === "1"} />
    </AuthCard>
  );
}
