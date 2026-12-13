/**
 * Browser-side RFQ actions for buyers: sending an RFQ, making a supplier a
 * new link, and emailing a reminder.
 */

import { browserRequest } from "@/lib/api/browser";
import type { ReminderResult, RFQInput, RFQSendResult, SupplierLink } from "@/types/rfq";

const segment = encodeURIComponent;

/** `idempotencyKey` makes a retried send (a double click, a dropped
 *  connection) return the first RFQ instead of creating a second. */
export function sendRFQ(prNumber: string, input: RFQInput, idempotencyKey: string): Promise<RFQSendResult> {
  return browserRequest(`/requisitions/${segment(prNumber)}/rfqs`, {
    method: "POST",
    body: JSON.stringify(input),
    headers: { "Idempotency-Key": idempotencyKey },
  });
}

/** A fresh link for one supplier; their previous link stops working. */
export function newSupplierLink(rfqNumber: string, supplierId: string): Promise<SupplierLink> {
  return browserRequest(`/rfqs/${segment(rfqNumber)}/recipients/${segment(supplierId)}/link`, { method: "POST" });
}

export function remindSupplier(rfqNumber: string, supplierId: string): Promise<ReminderResult> {
  return browserRequest(`/rfqs/${segment(rfqNumber)}/recipients/${segment(supplierId)}/remind`, { method: "POST" });
}
