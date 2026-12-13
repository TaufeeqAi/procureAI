import { notFound } from "next/navigation";
import { PageHeader } from "@/components/layout/PageHeader";
import { RiskBadge } from "@/components/procurement/badges";
import { Badge } from "@/components/ui/Badge";
import { ContactsPanel } from "@/components/suppliers/ContactsPanel";
import { EditSupplierButton } from "@/components/suppliers/SupplierActions";
import { SupplierScorecard } from "@/components/suppliers/SupplierScorecard";
import { getCurrentOrganization } from "@/lib/api/organizations";
import { SupplierPerformancePanel, SupplierPriceHistoryTable, SupplierTransactionsTable } from "@/components/suppliers/SupplierPerformance";
import { getSupplierDetailBySlug } from "@/lib/api/queries";
import { stateName } from "@/lib/constants/india";
import { routes } from "@/lib/constants/routes";

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return { title: slug };
}

export default async function SupplierDetailPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const [detail, organization] = await Promise.all([getSupplierDetailBySlug(slug), getCurrentOrganization()]);
  if (!detail) notFound();

  const { supplier, performance, scoreBreakdown, trends, priceHistory, recentTransactions } = detail;
  const canEdit = organization.permissions.includes("source");
  const facts = [
    supplier.code,
    supplier.gstin ? `GSTIN ${supplier.gstin}` : null,
    stateName(supplier.stateCode),
    supplier.categories.join(", ") || null,
  ].filter(Boolean);

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "Suppliers", href: routes.suppliers() }, { label: supplier.name }]}
        title={supplier.name}
        status={
          <div className="flex items-center gap-1.5">
            <Badge tone={supplier.approvalStatus === "APPROVED" ? "success" : "warning"}>{supplier.approvalStatus.replace("_", " ")}</Badge>
            <RiskBadge level={supplier.riskLevel} />
          </div>
        }
        description={facts.join(" · ")}
        actions={canEdit && <EditSupplierButton supplier={supplier} />}
      />
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="rounded-lg border border-border bg-surface px-5 py-4 lg:col-span-2">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Contacts</h2>
          <ContactsPanel supplierCode={supplier.code} contacts={supplier.contacts ?? []} canEdit={canEdit} />
        </div>
        {scoreBreakdown && performance ? (
          <>
            <div className="rounded-lg border border-border bg-surface px-5 py-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Score breakdown</h2>
              <SupplierScorecard score={scoreBreakdown} />
            </div>
            <div className="rounded-lg border border-border bg-surface px-5 py-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Performance</h2>
              <SupplierPerformancePanel performance={performance} trends={trends} />
            </div>
          </>
        ) : (
          <div className="rounded-lg border border-border bg-surface px-5 py-4 text-sm text-ink-secondary lg:col-span-2">
            No purchase history yet. Quality, delivery and the supplier score appear once you&apos;ve bought from them.
          </div>
        )}
        <div className="rounded-lg border border-border bg-surface px-5 py-4">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Price history</h2>
          <SupplierPriceHistoryTable history={priceHistory} />
        </div>
        <div className="rounded-lg border border-border bg-surface px-5 py-4">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Recent transactions</h2>
          <SupplierTransactionsTable transactions={recentTransactions} />
        </div>
      </div>
    </div>
  );
}