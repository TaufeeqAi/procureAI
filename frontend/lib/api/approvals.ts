import { browserRequest } from "@/lib/api/browser";
import type { ApprovalRecord } from "@/types/procurement";

/**
 * Approve a supplier for a requisition.
 *
 * `idempotencyKey` must be generated once per confirmation attempt and
 * reused for any retry of that attempt: the backend returns the original
 * approval for a repeated key instead of recording a second decision.
 */
export function approveRequisition(
  prNumber: string,
  body: { supplierId: string; note: string },
  idempotencyKey: string,
): Promise<ApprovalRecord> {
  return browserRequest<ApprovalRecord>(`/requisitions/${encodeURIComponent(prNumber)}/approval`, {
    method: "POST",
    body: JSON.stringify(body),
    headers: { "Idempotency-Key": idempotencyKey },
  });
}
