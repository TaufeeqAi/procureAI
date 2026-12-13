import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { EmptyState } from "@/components/shared/states";
import { ButtonLink } from "@/components/ui/Button";
import { routes } from "@/lib/constants/routes";
import { formatMoney } from "@/lib/utils/format";
import type { NegotiationOpportunity } from "@/types/procurement";

/**
 * Quotes priced well above the supplier's own average (GET
 * /negotiation-opportunities). Each row opens the requisition's decision
 * page, where the AI analysis drafts the negotiation message.
 */
export function NegotiationOpportunityList({ opportunities }: { opportunities: NegotiationOpportunity[] }) {
  if (opportunities.length === 0) {
    return (
      <EmptyState
        title="No negotiations suggested"
        description="No quote is more than 3% above its supplier's average price. To draft a negotiation message anyway, run the AI analysis on a requisition's decision page."
        action={
          <ButtonLink href={routes.requisitions()} variant="secondary" size="sm">
            Open PR queue
          </ButtonLink>
        }
      />
    );
  }

  return (
    <div className="rounded-lg border border-border bg-surface">
      <p className="border-b border-border px-5 py-3 text-xs text-ink-tertiary">
        Quotes more than 3% above the supplier&apos;s own average price. Open one and run the AI analysis to draft a
        negotiation message.
      </p>
      <ul className="divide-y divide-border">
        {opportunities.map((item) => (
          <li key={`${item.prNumber}:${item.quoteReference}`}>
            <Link
              href={routes.requisitionDecision(item.prNumber)}
              className="flex items-center justify-between gap-4 px-5 py-3.5 transition-colors duration-150 hover:bg-surface-raised"
            >
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-ink-primary">
                  {item.supplierName} · {item.materialName}
                </p>
                <p className="mt-0.5 text-xs text-ink-secondary">
                  {item.prNumber} · Quote {item.quoteReference}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-4 text-right">
                <div>
                  <p className="text-sm font-medium tabular-nums text-ink-primary">{formatMoney(item.quotedUnitPrice)}</p>
                  <p className="text-xs tabular-nums text-ink-tertiary">avg {formatMoney(item.averageUnitPrice)}</p>
                </div>
                <span className="rounded-full bg-warning-subtle px-2 py-0.5 text-xs font-semibold tabular-nums text-warning">
                  +{item.variancePercent.toFixed(1)}%
                </span>
                <ArrowRight className="h-4 w-4 text-ink-tertiary" aria-hidden="true" />
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
