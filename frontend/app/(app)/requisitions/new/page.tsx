import { redirect } from "next/navigation";
import { PageHeader } from "@/components/layout/PageHeader";
import { RequisitionForm } from "@/components/procurement/RequisitionForm";
import { getCurrentOrganization } from "@/lib/api/organizations";
import { routes } from "@/lib/constants/routes";

export const metadata = { title: "New requisition" };

export default async function NewRequisitionPage() {
  const organization = await getCurrentOrganization();
  if (!organization.permissions.includes("source")) redirect(routes.requisitions());

  return (
    <div>
      <PageHeader
        breadcrumbs={[{ label: "Requisitions", href: routes.requisitions() }, { label: "New" }]}
        title="New requisition"
        description="What you need, how many, and by when. You'll pick suppliers and send the RFQ next."
      />
      <RequisitionForm defaultStateCode={organization.stateCode ?? null} />
    </div>
  );
}
