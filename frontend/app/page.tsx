import { redirect } from "next/navigation";
import { routes } from "@/lib/constants/routes";

/**
 * There is no session/auth layer yet, so the root route always starts the
 * demo journey at Login (see docs/architecture/user-journey.md,
 * "Login → Command Center"). A real session check belongs here once auth exists.
 */
export default function RootPage() {
  redirect(routes.login());
}
