import Link from "next/link";
import { routes } from "@/lib/constants/routes";

/** Shown on a new company's dashboard until it has data of its own. */
export function EmptyCompanyNotice({ companyName, canInvite }: { companyName: string; canInvite: boolean }) {
  return (
    <div className="mb-6 rounded-lg border border-brand/30 bg-brand-subtle px-5 py-4 text-sm">
      <p className="font-medium text-ink-primary">{companyName} is ready.</p>
      <p className="mt-1 text-ink-secondary">
        Start by{" "}
        <Link href={routes.suppliers()} className="font-medium text-brand hover:underline">
          adding your suppliers
        </Link>{" "}
        and{" "}
        <Link href={routes.newRequisition()} className="font-medium text-brand hover:underline">
          creating a requisition
        </Link>
        ; then send the RFQ from its Sourcing tab.
        {canInvite && (
          <>
            {" "}You can also{" "}
            <Link href={routes.settings()} className="font-medium text-brand hover:underline">
              invite your team
            </Link>
            .
          </>
        )}{" "}
        To see the full workflow with sample data, sign out and choose <span className="font-medium">Try the demo</span>.
      </p>
    </div>
  );
}
