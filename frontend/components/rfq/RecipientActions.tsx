"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { BellRing, Link2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { FormError } from "@/components/ui/Form";
import { ShareLink } from "@/components/rfq/ShareLink";
import { BrowserApiError } from "@/lib/api/browser";
import { newSupplierLink, remindSupplier } from "@/lib/api/rfq-actions";
import type { RFQRecipient, SupplierLink } from "@/types/rfq";

const ANSWERED = new Set(["RESPONDED", "DECLINED"]);

/**
 * A supplier row's actions on the RFQ page. Both make a new private link
 * (the old one stops working): a reminder emails it, "New link" shows it to
 * copy or share on WhatsApp.
 */
export function RecipientActions({
  rfqNumber,
  recipient,
  buyerCompany,
  summary,
}: {
  rfqNumber: string;
  recipient: RFQRecipient;
  buyerCompany: string;
  summary: string;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState<"link" | "remind" | null>(null);
  const [link, setLink] = useState<SupplierLink | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (ANSWERED.has(recipient.status)) return null;

  async function run(kind: "link" | "remind") {
    setBusy(kind);
    setError(null);
    try {
      const made =
        kind === "link"
          ? await newSupplierLink(rfqNumber, recipient.supplierId)
          : (await remindSupplier(rfqNumber, recipient.supplierId)).link;
      setLink(made);
      router.refresh();
    } catch (caught) {
      setError(caught instanceof BrowserApiError ? caught.message : "That didn't work. Try again.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap justify-end gap-2">
        {recipient.contactEmail && (
          <Button size="sm" variant="secondary" loading={busy === "remind"} disabled={busy !== null} onClick={() => run("remind")}>
            <BellRing className="h-3.5 w-3.5" aria-hidden="true" /> Send reminder
          </Button>
        )}
        <Button size="sm" variant="ghost" loading={busy === "link"} disabled={busy !== null} onClick={() => run("link")}>
          <Link2 className="h-3.5 w-3.5" aria-hidden="true" /> New link
        </Button>
      </div>
      <FormError message={error} />
      {link && (
        <ul className="text-left">
          <ShareLink link={link} buyerCompany={buyerCompany} summary={summary} rfqNumber={rfqNumber} />
        </ul>
      )}
    </div>
  );
}
