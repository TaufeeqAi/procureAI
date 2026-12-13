import type { Actor } from "@/types/common";

/**
 * There is no sign-in yet (it arrives with company accounts), so everyone
 * using the public demo works as this one user.
 */
export const DEMO_USER: Actor = { id: "demo-user", name: "Demo User", role: "BUYER" };
