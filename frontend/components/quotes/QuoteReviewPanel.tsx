"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { FormError, Textarea } from "@/components/ui/Form";
import { BrowserApiError } from "@/lib/api/browser";
import { markQuoteReviewed } from "@/lib/api/quote-actions";
import { STATE_NAMES } from "@/lib/constants/india";
import { formatDateTime } from "@/lib/utils/format";
import type { Quote } from "@/types/quote";

function stateName(code: string | null | undefined): string {
  return code ? (STATE_NAMES[code] ?? code) : "—";
}

/**
 * What the checks found on a quote (GST rate against its HSN heading,
 * quantity against the RFQ), the GST details and the supplier's remarks.
 * A quote sent for review can be marked reviewed once checked.
 */
export function QuoteReviewPanel({ quote, canReview }: { quote: Quote; canReview: boolean }) {
  const router = useRouter();
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const checks = quote.checks ?? [];

  async function review() {
    setSaving(true);
    setError(null);
    try {
      await markQuoteReviewed(quote.quoteReference, note.trim() || null);
      router.refresh();
    } catch (caught) {
      setError(caught instanceof BrowserApiError ? caught.message : "That didn't work. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4 rounded-lg border border-border bg-surface p-4">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
        <div>
          <dt className="text-xs text-ink-tertiary">Received by</dt>
          <dd className="text-ink-primary">
            {quote.submittedVia === "SUPPLIER_LINK" ? "Quote form" : "Document"}
            {quote.submittedByName ? ` · ${quote.submittedByName}` : ""}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-ink-tertiary">HSN code</dt>
          <dd className="text-ink-primary">{quote.hsnCode ?? "—"}</dd>
        </div>
        <div>
          <dt className="text-xs text-ink-tertiary">Supplier GSTIN</dt>
          <dd className="entity-code text-ink-primary">{quote.supplierGstin ?? "—"}</dd>
        </div>
        <div>
          <dt className="text-xs text-ink-tertiary">From → to</dt>
          <dd className="text-ink-primary">
            {stateName(quote.supplierStateCode)} → {stateName(quote.deliveryStateCode)}
          </dd>
        </div>
      </dl>

      {checks.length > 0 && (
        <ul className="space-y-1.5">
          {checks.map((check) => (
            <li key={check.code} className="flex items-start gap-2 text-sm">
              {check.severity === "warning" ? (
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" aria-hidden="true" />
              ) : (
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-tertiary" aria-hidden="true" />
              )}
              <span className={check.severity === "warning" ? "text-ink-primary" : "text-ink-secondary"}>
                {check.message}
              </span>
            </li>
          ))}
        </ul>
      )}

      {quote.remarks && (
        <div>
          <p className="text-xs text-ink-tertiary">Supplier&apos;s remarks</p>
          <p className="mt-1 whitespace-pre-line text-sm text-ink-secondary">{quote.remarks}</p>
        </div>
      )}

      {quote.reviewedAt && (
        <p className="flex items-center gap-1.5 text-sm text-success">
          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Reviewed {formatDateTime(quote.reviewedAt)}
        </p>
      )}

      {quote.canMarkReviewed && canReview && (
        <div className="space-y-2 border-t border-border pt-3">
          <p className="text-sm text-ink-secondary">
            Checked the points above with the supplier? Mark the quote reviewed so it can be approved.
          </p>
          <Textarea
            aria-label="Review note"
            rows={2}
            maxLength={500}
            placeholder="What you checked (optional)"
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
          <FormError message={error} />
          <Button size="sm" loading={saving} onClick={review}>
            Mark reviewed
          </Button>
        </div>
      )}
    </div>
  );
}
