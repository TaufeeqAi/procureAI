import Link from "next/link";
import { routes } from "@/lib/constants/routes";

/** Shown on a new company's dashboard until it has data of its own. */
export function EmptyCompanyNotice({ companyName, canInvite }: { companyName: string; canInvite: boolean }) {
  return (
    <div className="mb-6 rounded-lg border border-brand/30 bg-brand-subtle px-5 py-4 text-sm">
      <p className="font-medium text-ink-primary">{companyName} is ready.</p>
      <p className="mt-1 text-ink-secondary">
        There are no requisitions here yet. Creating requests and sending RFQs to suppliers arrives in the next release.
        {canInvite && (
          <>
            {" "}Meanwhile, you can{" "}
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
