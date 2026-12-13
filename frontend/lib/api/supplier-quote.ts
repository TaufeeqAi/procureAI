/**
 * The supplier's quote page talks to the API with no sign-in: the token
 * from their link, sent in a header, is the only credential. No cookies
 * are sent.
 */

import { BROWSER_API_BASE_URL, BrowserApiError, apiErrorCode, apiErrorMessage } from "@/lib/api/browser";
import type { SupplierQuoteInput, SupplierRFQView } from "@/types/rfq";

async function request(
  token: string,
  path: string,
  init?: { method: string; body: unknown },
  extraHeaders: Record<string, string> = {},
): Promise<SupplierRFQView> {
  let response: Response;
  try {
    response = await fetch(`${BROWSER_API_BASE_URL}/supplier-quote${path}`, {
      method: init?.method ?? "GET",
      headers: { Accept: "application/json", "Content-Type": "application/json", "X-RFQ-Token": token, ...extraHeaders },
      body: init ? JSON.stringify(init.body) : undefined,
      credentials: "omit",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
  } catch {
    throw new BrowserApiError("We couldn't reach the server. Check your connection and try again.", 0);
  }
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new BrowserApiError(
      apiErrorMessage(payload, `Something went wrong (HTTP ${response.status}).`),
      response.status,
      apiErrorCode(payload),
    );
  }
  return payload as SupplierRFQView;
}

/** `preview`: the buyer checking the page, which isn't recorded as opened. */
export function getSupplierRFQ(token: string, preview = false): Promise<SupplierRFQView> {
  return request(token, "", undefined, preview ? { "X-RFQ-Preview": "true" } : {});
}

export function submitSupplierQuote(token: string, input: SupplierQuoteInput): Promise<SupplierRFQView> {
  return request(token, "", { method: "POST", body: input });
}

export function declineSupplierRFQ(token: string, reason: string | null): Promise<SupplierRFQView> {
  return request(token, "/decline", { method: "POST", body: { reason } });
}
