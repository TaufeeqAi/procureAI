/** Browser-side quote actions for buyers. */

import { browserDownload, browserRequest } from "@/lib/api/browser";
import type { Quote } from "@/types/quote";

const segment = encodeURIComponent;

/** After checking what was flagged, so the quote can be approved. */
export function markQuoteReviewed(quoteReference: string, note: string | null): Promise<Quote> {
  return browserRequest(`/quotes/${segment(quoteReference)}/review`, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}

export function downloadComparisonSheet(prNumber: string): Promise<void> {
  return browserDownload(`/requisitions/${segment(prNumber)}/comparison-sheet.xlsx`, `${prNumber}-comparison.xlsx`);
}
