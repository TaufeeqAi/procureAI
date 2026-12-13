import { notFound, redirect } from "next/navigation";
import { PageHeader } from "@/components/layout/PageHeader";
import { RequisitionForm } from "@/components/procurement/RequisitionForm";
import { getCurrentOrganization } from "@/lib/api/organizations";
import { getRequisitionByNumber } from "@/lib/api/queries";
import { routes } from "@/lib/constants/routes";

export async function generateMetadata({ params }: { params: Promise<{ prNumber: string }> }) {
  const { prNumber } = await params;
  return { title: `${prNumber} · Edit` };
}

export default async function EditRequisitionPage({ params }: { params: Promise<{ prNumber: string }> }) {
  const { prNumber } = await params;
  const [requisition, organization] = await Promise.all([getRequisitionByNumber(prNumber), getCurrentOrganization()]);
  if (!requisition) notFound();
  if (!requisition.editable || !organization.permissions.includes("source")) redirect(routes.requisition(prNumber));

  return (
    <div>
      <PageHeader
        breadcrumbs={[
          { label: "Requisitions", href: routes.requisitions() },
          { label: prNumber, href: routes.requisition(prNumber) },
          { label: "Edit" },
        ]}
        title={`Edit ${prNumber}`}
        description="Changes are possible until the RFQ goes out."
      />
      <RequisitionForm existing={requisition} defaultStateCode={organization.stateCode ?? null} />
    </div>
  );
}
