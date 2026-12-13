import { redirect } from "next/navigation";
import { routes } from "@/lib/constants/routes";

/**
 * The route guard (proxy.ts) sends visitors without a session to /login;
 * everyone else starts at the Command Center.
 */
export default function RootPage() {
  redirect(routes.dashboard());
}
