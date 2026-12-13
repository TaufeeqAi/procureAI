import Link from "next/link";
import { notFound } from "next/navigation";
import { PageHeader } from "@/components/layout/PageHeader";
import { RecipientActions } from "@/components/rfq/RecipientActions";
import { RFQStatusBadge } from "@/components/rfq/RFQTable";
import { getCurrentOrganization } from "@/lib/api/organizations";
import { getRequisitionByNumber, getRFQDetail } from "@/lib/api/queries";
import { formatPhone } from "@/lib/constants/india";
import { formatDateTime } from "@/lib/utils/format";
import { routes } from "@/lib/constants/routes";
import type { RFQRecipient } from "@/types/rfq";

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return { title: slug };
}

const CHANNEL: Record<string, string> = { EMAIL: "Email", WHATSAPP: "WhatsApp", LINK: "Link shared by hand" };

function Delivery({ recipient }: { recipient: RFQRecipient }) {
  const channel = recipient.deliveryChannel ? CHANNEL[recipient.deliveryChannel] : null;
  return (
    <div className="text-xs">
      <p className="text-ink-secondary">{channel ?? "—"}</p>
      {recipient.deliveryStatus === "FAILED" && (
        <p className="text-danger">Email failed{recipient.deliveryError ? `: ${recipient.deliveryError}` : ""}</p>
      )}
      {recipient.linkExpiresAt && (
        <p className="text-ink-tertiary">Link until {formatDateTime(recipient.linkExpiresAt)}</p>
      )}
    </div>
  );
}

function Progress({ recipient }: { recipient: RFQRecipient }) {
  if (recipient.status === "RESPONDED" && recipient.quoteReference) {
    return (
      <p className="text-xs text-ink-secondary">
        Quoted {recipient.respondedAt ? formatDateTime(recipient.respondedAt) : ""}
        <Link href={routes.quote(recipient.quoteReference)} className="ml-1 text-brand hover:underline">
          {recipient.quoteReference}
        </Link>
      </p>
    );
  }
  if (recipient.status === "DECLINED") {
    return (
      <p className="text-xs text-ink-secondary">
        Declined{recipient.declineReason ? `: “${recipient.declineReason}”` : ""}
      </p>
    );
  }
  return (
    <div className="text-xs text-ink-tertiary">
      <p>{recipient.openedAt ? `Opened ${formatDateTime(recipient.openedAt)}` : "Not opened yet"}</p>
      {recipient.remindersSent > 0 && (
        <p>
          {recipient.remindersSent} reminder{recipient.remindersSent === 1 ? "" : "s"}
          {recipient.lastRemindedAt ? `, last ${formatDateTime(recipient.lastRemindedAt)}` : ""}
        </p>
      )}
    </div>
  );
}

export default async function RFQDetailPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const rfq = await getRFQDetail(slug);
  if (!rfq) notFound();
  const [organization, requisition] = await Promise.all([getCurrentOrganization(), getRequisitionByNumber(rfq.prNumber)]);
  const canSource = organization.permissions.includes("source");
  const material = requisition?.material;
  const summary = material
    ? `${material.quantity.toLocaleString("en-IN")} ${material.unit} of ${material.materialName}`
    : rfq.materialName;
  const responded = rfq.recipients.filter((r) => r.status === "RESPONDED").length;

  return (
    <div className="space-y-4">
      <PageHeader
        breadcrumbs={[{ label: "Sourcing", href: routes.rfqs() }, { label: slug }]}
        title={rfq.materialName}
        description={`${responded} of ${rfq.recipients.length} quoted · For ${rfq.prNumber} · Due ${formatDateTime(rfq.dueDate)}`}
      />
      {rfq.notes && (
        <p className="rounded-md border border-border bg-surface px-4 py-3 text-sm text-ink-secondary">
          <span className="font-medium text-ink-primary">Message to suppliers: </span>
          {rfq.notes}
        </p>
      )}
      <div className="overflow-x-auto rounded-lg border border-border bg-surface">
        <table className="w-full min-w-[760px] text-sm">
          <thead>
            <tr className="border-b border-border text-left text-[11px] uppercase tracking-wide text-ink-tertiary">
              <th className="px-4 py-2.5 font-semibold">Supplier</th>
              <th className="px-4 py-2.5 font-semibold">Status</th>
              <th className="px-4 py-2.5 font-semibold">Sent by</th>
              <th className="px-4 py-2.5 font-semibold">Progress</th>
              {canSource && <th className="px-4 py-2.5 text-right font-semibold">Actions</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rfq.recipients.map((r) => (
              <tr key={r.supplierId} className="align-top">
                <td className="px-4 py-3">
                  <p className="text-ink-primary">{r.supplierName}</p>
                  <p className="text-xs text-ink-tertiary">
                    {[r.contactName, r.contactEmail, formatPhone(r.contactPhone)].filter(Boolean).join(" · ")}
                  </p>
                </td>
                <td className="px-4 py-3">
                  <RFQStatusBadge status={r.status} />
                </td>
                <td className="px-4 py-3">
                  <Delivery recipient={r} />
                </td>
                <td className="px-4 py-3">
                  <Progress recipient={r} />
                </td>
                {canSource && (
                  <td className="px-4 py-3 text-right">
                    <RecipientActions
                      rfqNumber={rfq.rfqNumber}
                      recipient={r}
                      buyerCompany={organization.name}
                      summary={summary}
                    />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
