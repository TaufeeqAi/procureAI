"use client";

import { useState } from "react";
import { Check, Copy, ExternalLink, MessageCircle } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { formatPhone } from "@/lib/constants/india";
import { formatDateTime } from "@/lib/utils/format";
import type { SupplierLink } from "@/types/rfq";

const DELIVERY_LABEL: Record<SupplierLink["delivery"], { label: string; tone: "success" | "warning" | "neutral" }> = {
  EMAILED: { label: "Emailed", tone: "success" },
  EMAIL_FAILED: { label: "Email failed", tone: "warning" },
  SHARE: { label: "Share it yourself", tone: "neutral" },
};

/** The message a buyer sends on WhatsApp (wa.me opens it ready to send). */
export function whatsappUrl(link: SupplierLink, details: { buyerCompany: string; summary: string; rfqNumber: string }) {
  const greeting = link.contactName ? `Hello ${link.contactName},` : "Hello,";
  const text =
    `${greeting} ${details.buyerCompany} requests your quotation for ${details.summary} (${details.rfqNumber}). ` +
    `Please quote by ${formatDateTime(link.expiresAt)} on this private link:\n${link.url}`;
  const phone = link.phone ? link.phone.replace(/\D/g, "") : "";
  return `https://wa.me/${phone}?text=${encodeURIComponent(text)}`;
}

/** The buyer's own view of the page: read-only, and not counted as the
 *  supplier opening it. */
function previewUrl(url: string): string {
  return url.replace("/q#", "/q?preview=1#");
}

/**
 * One supplier's private link, shown once: copy it, open it, or send it on
 * WhatsApp. The server keeps only a hash, so it can't be shown again; a new
 * link can be made from the RFQ page.
 */
export function ShareLink({
  link,
  buyerCompany,
  summary,
  rfqNumber,
}: {
  link: SupplierLink;
  buyerCompany: string;
  summary: string;
  rfqNumber: string;
}) {
  const [copied, setCopied] = useState(false);
  const delivery = DELIVERY_LABEL[link.delivery];

  async function copy() {
    try {
      await navigator.clipboard.writeText(link.url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt("Copy this link:", link.url);
    }
  }

  return (
    <li className="rounded-md border border-border bg-canvas p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-ink-primary">{link.supplierName}</p>
          <p className="truncate text-xs text-ink-tertiary">
            {[link.contactName, link.email, formatPhone(link.phone)].filter(Boolean).join(" · ") || "No contact details"}
          </p>
        </div>
        <Badge tone={delivery.tone}>{delivery.label}</Badge>
      </div>
      {link.message && <p className="mt-2 text-xs text-ink-secondary">{link.message}</p>}
      <div className="mt-2.5 flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={copy}>
          {copied ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />}
          {copied ? "Copied" : "Copy link"}
        </Button>
        <a
          href={whatsappUrl(link, { buyerCompany, summary, rfqNumber })}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border-strong px-3 text-[13px] font-medium text-ink-primary hover:bg-surface-raised"
        >
          <MessageCircle className="h-3.5 w-3.5" aria-hidden="true" /> Share on WhatsApp
        </a>
        <a
          href={previewUrl(link.url)}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-[13px] font-medium text-ink-secondary hover:bg-surface-raised hover:text-ink-primary"
        >
          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Preview the supplier&apos;s page
        </a>
      </div>
      <p className="mt-2 text-[11px] text-ink-tertiary">Works until {formatDateTime(link.expiresAt)}.</p>
    </li>
  );
}
