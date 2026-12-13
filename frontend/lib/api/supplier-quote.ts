/**
 * The supplier's quote page talks to the API with no sign-in: the token
 * from their link, sent in a header, is the only credential. No cookies
 * are sent.
 */

import { BROWSER_API_BASE_URL, BrowserApiError, apiErrorCode, apiErrorMessage } from "@/lib/api/browser";
import type { AttachmentLink } from "@/types/attachment";
import type { SupplierQuoteInput, SupplierRFQView } from "@/types/rfq";

async function request<T = SupplierRFQView>(
  token: string,
  path: string,
  init?: { method: string; body?: unknown; form?: FormData },
  extraHeaders: Record<string, string> = {},
): Promise<T> {
  let response: Response;
  const headers: Record<string, string> = { Accept: "application/json", "X-RFQ-Token": token, ...extraHeaders };
  // A form sets its own Content-Type (with the multipart boundary).
  if (init?.body !== undefined) headers["Content-Type"] = "application/json";
  try {
    response = await fetch(`${BROWSER_API_BASE_URL}/supplier-quote${path}`, {
      method: init?.method ?? "GET",
      headers,
      body: init?.form ?? (init?.body !== undefined ? JSON.stringify(init.body) : undefined),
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
  return payload as T;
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

export function uploadSupplierFile(token: string, file: File): Promise<SupplierRFQView> {
  const form = new FormData();
  form.append("file", file);
  return request(token, "/attachments", { method: "POST", form });
}

export function removeSupplierFile(token: string, id: string): Promise<SupplierRFQView> {
  return request(token, `/attachments/${encodeURIComponent(id)}`, { method: "DELETE" });
}

/** Starts the download of a drawing or one of the supplier's own files. */
export async function downloadSupplierFile(token: string, id: string): Promise<void> {
  const link = await request<AttachmentLink>(token, `/attachments/${encodeURIComponent(id)}/download`);
  window.location.assign(link.url);
}
