import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState } from "@/components/shared/states";
import { SupplierListActions } from "@/components/suppliers/SupplierActions";
import { SupplierTable } from "@/components/suppliers/SupplierTable";
import { getCurrentOrganization } from "@/lib/api/organizations";
import { listSuppliers } from "@/lib/api/queries";
import { routes } from "@/lib/constants/routes";

export const metadata = { title: "Suppliers" };

export default async function SuppliersPage() {
  const [suppliers, organization] = await Promise.all([listSuppliers(), getCurrentOrganization()]);
  const canSource = organization.permissions.includes("source");
  const approved = suppliers.filter((s) => s.approvalStatus === "APPROVED").length;

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "Suppliers", href: routes.suppliers() }]}
        title="Suppliers"
        description={`${suppliers.length} supplier${suppliers.length === 1 ? "" : "s"} · ${approved} approved`}
        actions={canSource && <SupplierListActions />}
      />
      {suppliers.length === 0 ? (
        <EmptyState
          title="No suppliers yet"
          description={
            canSource
              ? "Add the suppliers you buy from, one at a time or from a CSV or Excel file, with who should receive your RFQs."
              : undefined
          }
        />
      ) : (
        <div className="rounded-lg border border-border bg-surface">
          <SupplierTable suppliers={suppliers} />
        </div>
      )}
    </div>
  );
}
