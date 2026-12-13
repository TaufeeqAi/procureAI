"use client";

import { useSyncExternalStore } from "react";

function greetingFor(hour: number): string {
  if (hour >= 5 && hour < 12) return "Good morning";
  if (hour >= 12 && hour < 17) return "Good afternoon";
  return "Good evening";
}

// The hour is read once per render; nothing needs to re-render as it changes.
const subscribe = () => () => {};

/**
 * Greets by the visitor's own clock. The server doesn't know the visitor's
 * time zone, so it renders a neutral greeting and the browser swaps in the
 * time-of-day one when the page hydrates.
 */
export function Greeting({ name }: { name: string }) {
  const greeting = useSyncExternalStore(
    subscribe,
    () => greetingFor(new Date().getHours()),
    () => "Welcome back",
  );
  return <>{`${greeting}, ${name}`}</>;
}
