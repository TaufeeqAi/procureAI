import type { Metadata } from "next";
import { SupplierQuotePage } from "./SupplierQuotePage";

/**
 * The supplier's quote page, opened from the private link a buyer sends
 * (`/q#<token>`). No sign-in: the token in the fragment, which never
 * reaches a server log, is the only credential. Never indexed.
 */
export const metadata: Metadata = {
  title: "Quotation",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function QuotePage() {
  return <SupplierQuotePage />;
}
