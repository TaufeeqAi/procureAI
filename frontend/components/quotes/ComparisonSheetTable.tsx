import type { ReactNode } from "react";
import { Badge } from "@/components/ui/Badge";
import { formatDate, formatDateTime } from "@/lib/utils/format";
import { cn } from "@/lib/utils/cn";
import type { Money } from "@/types/common";
import type { ComparisonSheet, ComparisonSheetRow } from "@/types/quote";

function inr(money: Money | null | undefined): string {
  if (!money) return "—";
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: money.currency, maximumFractionDigits: 2 }).format(
    money.amount,
  );
}

function gstPart(row: ComparisonSheetRow, part: "cgst" | "sgst" | "igst"): string {
  if (!row.landedCost.gstKind) return "—";
  return inr(row.landedCost[part]);
}

type Line = { label: string; value: (row: ComparisonSheetRow) => ReactNode; strong?: boolean; numeric?: boolean };

const LINES: Line[] = [
  { label: "GSTIN", value: (r) => r.supplierGstin ?? "—" },
  { label: "Supplier's state", value: (r) => r.supplierState ?? "—" },
  { label: "Quote", value: (r) => r.quote.quoteReference },
  {
    label: "Received",
    value: (r) => (
      <>
        {formatDateTime(r.quote.receivedAt)}
        <span className="block text-[11px] text-ink-tertiary">
          {r.quote.submittedVia === "SUPPLIER_LINK" ? "Quote form" : "Document"}
        </span>
      </>
    ),
  },
  { label: "HSN code", value: (r) => r.quote.hsnCode ?? "—" },
  { label: "Unit price", value: (r) => inr(r.quote.unitPrice), numeric: true },
  { label: "Quantity quoted", value: (r) => r.quote.quantity.toLocaleString("en-IN"), numeric: true },
  { label: "Basic value", value: (r) => inr(r.landedCost.subtotal), numeric: true },
  { label: "Freight", value: (r) => inr(r.landedCost.freight), numeric: true },
  {
    label: "Taxable value",
    value: (r) => inr({ currency: r.landedCost.subtotal.currency, amount: r.landedCost.subtotal.amount + r.landedCost.freight.amount }),
    numeric: true,
  },
  { label: "GST rate", value: (r) => `${r.landedCost.taxRatePercent}%`, numeric: true },
  { label: "CGST", value: (r) => gstPart(r, "cgst"), numeric: true },
  { label: "SGST", value: (r) => gstPart(r, "sgst"), numeric: true },
  { label: "IGST", value: (r) => gstPart(r, "igst"), numeric: true },
  { label: "Total GST", value: (r) => inr(r.landedCost.taxAmount), numeric: true },
  { label: "Total (incl. GST)", value: (r) => inr(r.landedCost.total), numeric: true, strong: true },
  {
    label: "Landed cost per unit",
    value: (r) => (
      <span className={cn(r.lowestUnitCost && "font-semibold text-success")}>
        {inr(r.landedUnitCost)}
        {r.lowestUnitCost && <span className="block text-[11px] font-normal">Lowest</span>}
      </span>
    ),
    numeric: true,
  },
  { label: "Lead time", value: (r) => `${r.quote.leadTimeDays} days`, numeric: true },
  {
    label: "Expected delivery",
    value: (r) => (
      <>
        {formatDate(r.expectedDelivery)}
        {r.lateByDays > 0 && <span className="block text-[11px] text-danger">{r.lateByDays} days late</span>}
      </>
    ),
  },
  { label: "Payment terms", value: (r) => `${r.quote.paymentTermsDays} days`, numeric: true },
  { label: "Valid until", value: (r) => formatDate(r.validUntil) },
  {
    label: "Score",
    value: (r) => (
      <>
        {r.score.toFixed(1)} / 100
        {!r.hasHistory && <span className="block text-[11px] text-ink-tertiary">No history</span>}
      </>
    ),
    numeric: true,
  },
  { label: "Risk", value: (r) => <span className="capitalize">{String(r.riskLevel).toLowerCase()}</span> },
  {
    label: "Status",
    value: (r) =>
      r.quote.validationStatus === "VALID" ? (
        <Badge tone="success">Valid</Badge>
      ) : (
        <Badge tone="warning">Needs review</Badge>
      ),
  },
  {
    label: "Checks",
    value: (r) =>
      r.quote.checks && r.quote.checks.length > 0 ? (
        <ul className="space-y-1 text-xs">
          {r.quote.checks.map((c) => (
            <li key={c.code} className={c.severity === "warning" ? "text-warning" : "text-ink-tertiary"}>
              {c.message}
            </li>
          ))}
        </ul>
      ) : (
        "—"
      ),
  },
  {
    label: "Supplier's remarks",
    value: (r) => (r.quote.remarks ? <span className="whitespace-pre-line text-xs">{r.quote.remarks}</span> : "—"),
  },
];

/**
 * A comparative statement: parameters down the side, one column per
 * supplier in rank order. Prints on A4 landscape (Save as PDF).
 */
export function ComparisonSheetTable({ sheet }: { sheet: ComparisonSheet }) {
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-1.5 rounded-lg border border-border bg-surface p-4 text-sm sm:grid-cols-4 print:grid-cols-4">
        {[
          ["Company", sheet.buyerCompany],
          ["Requisition", sheet.prNumber],
          ["RFQ", sheet.rfqNumbers.join(", ") || "—"],
          ["Material", `${sheet.materialName}${sheet.partCode ? ` (${sheet.partCode})` : ""}`],
          ["Quantity", `${sheet.quantity.toLocaleString("en-IN")} ${sheet.unit}`],
          ["Required by", formatDate(sheet.requiredDate)],
          ["Deliver to", sheet.deliveryState ?? "—"],
          ["Prepared", formatDateTime(sheet.generatedAt)],
        ].map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-ink-tertiary">{label}</dt>
            <dd className="text-ink-primary">{value}</dd>
          </div>
        ))}
      </dl>

      <div className="overflow-x-auto rounded-lg border border-border bg-surface print:overflow-visible">
        <table className="w-full text-sm print:text-[11px]">
          <thead>
            <tr className="border-b border-border-strong">
              <th className="sticky left-0 bg-surface px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wide text-ink-tertiary">
                Supplier
              </th>
              {sheet.rows.map((row) => (
                <th key={row.supplierId} className="min-w-44 px-3 py-2.5 text-left align-top">
                  <span className="text-xs text-ink-tertiary">#{row.rank}</span>
                  <span className="block font-semibold text-ink-primary">{row.supplierName}</span>
                  <span className="block text-[11px] font-normal text-ink-tertiary">{row.supplierCode}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {LINES.map((line) => (
              <tr key={line.label} className="align-top">
                <th
                  scope="row"
                  className={cn(
                    "sticky left-0 bg-surface px-3 py-2 text-left text-xs font-medium text-ink-secondary",
                    line.strong && "text-ink-primary",
                  )}
                >
                  {line.label}
                </th>
                {sheet.rows.map((row) => (
                  <td
                    key={row.supplierId}
                    className={cn(
                      "px-3 py-2 text-ink-primary",
                      line.numeric && "tabular-nums",
                      line.strong && "font-semibold",
                    )}
                  >
                    {line.value(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ul className="list-disc space-y-1 pl-5 text-xs text-ink-tertiary">
        {sheet.notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
        <li>Score version {sheet.scoreConfigVersion}.</li>
      </ul>
    </div>
  );
}
