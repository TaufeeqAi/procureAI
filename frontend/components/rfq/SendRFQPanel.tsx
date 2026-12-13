"use client";

import { useMemo, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Send } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Field, FormError, Textarea } from "@/components/ui/Form";
import { Input, Select } from "@/components/ui/Input";
import { ShareLink } from "@/components/rfq/ShareLink";
import { BrowserApiError } from "@/lib/api/browser";
import { sendRFQ } from "@/lib/api/rfq-actions";
import { formatPhone } from "@/lib/constants/india";
import type { RFQSendResult } from "@/types/rfq";
import type { Supplier, SupplierContact } from "@/types/supplier";

const MAX_RECIPIENTS = 20;

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

/** A `datetime-local` value, in the buyer's time zone. */
function localInputValue(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function defaultDeadline(): string {
  const date = new Date();
  date.setDate(date.getDate() + 3);
  date.setHours(17, 0, 0, 0);
  return localInputValue(date);
}

function orderedContacts(supplier: Supplier): SupplierContact[] {
  return [...(supplier.contacts ?? [])].sort((a, b) => Number(b.isPrimary) - Number(a.isPrimary));
}

function contactLine(contact: SupplierContact | undefined): string {
  if (!contact) return "No contact: you'll share the link yourself";
  return [contact.name, contact.email ?? formatPhone(contact.phone)].filter(Boolean).join(" · ");
}

/**
 * Send this requisition's RFQ to chosen suppliers. Each gets a private
 * link: emailed when they have an address, otherwise shown here to copy or
 * share on WhatsApp.
 */
export function SendRFQPanel({
  prNumber,
  suppliers,
  alreadySent,
  buyerCompany,
  summary,
  defaultNotes,
}: {
  prNumber: string;
  suppliers: Supplier[];
  /** Suppliers already on an RFQ for this requisition. */
  alreadySent: string[];
  buyerCompany: string;
  /** e.g. "25 unit of Gear Coupling", for the WhatsApp message. */
  summary: string;
  defaultNotes: string | null;
}) {
  const router = useRouter();
  // Supplier ID → chosen contact ID ("" for their primary contact).
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const [deadline, setDeadline] = useState(defaultDeadline);
  // A hint for the date picker; the server checks the real limit (an hour from now).
  const [earliestDeadline] = useState(() => localInputValue(new Date(Date.now() + 60 * 60 * 1000)));
  const [notes, setNotes] = useState(defaultNotes ?? "");
  const [filter, setFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<RFQSendResult | null>(null);
  // One key per RFQ: a retried request returns the first result.
  const [idempotencyKey, setIdempotencyKey] = useState(() => crypto.randomUUID());

  const sent = useMemo(() => new Set(alreadySent), [alreadySent]);
  const approved = useMemo(
    () => suppliers.filter((s) => s.approvalStatus === "APPROVED").sort((a, b) => a.name.localeCompare(b.name)),
    [suppliers],
  );
  const visible = approved.filter((s) => {
    const query = filter.trim().toLowerCase();
    if (!query) return true;
    return s.name.toLowerCase().includes(query) || s.categories.some((c) => c.toLowerCase().includes(query));
  });
  const count = Object.keys(chosen).length;

  function toggle(supplierId: string, on: boolean) {
    setChosen((current) => {
      const next = { ...current };
      if (on) next[supplierId] = "";
      else delete next[supplierId];
      return next;
    });
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (count === 0) {
      setError("Choose at least one supplier.");
      return;
    }
    const due = new Date(deadline);
    if (Number.isNaN(due.getTime())) {
      setError("Set a deadline.");
      return;
    }
    setSending(true);
    try {
      const response = await sendRFQ(
        prNumber,
        {
          recipients: Object.entries(chosen).map(([supplierId, contactId]) => ({
            supplierId,
            contactId: contactId || null,
          })),
          dueDate: due.toISOString(),
          notes: notes.trim() || null,
        },
        idempotencyKey,
      );
      setResult(response);
      setChosen({});
      setIdempotencyKey(crypto.randomUUID());
      router.refresh();
    } catch (caught) {
      setError(caught instanceof BrowserApiError ? caught.message : "The RFQ couldn't be sent. Try again.");
    } finally {
      setSending(false);
    }
  }

  if (result) {
    return (
      <div className="space-y-4">
        <div>
          <h3 className="text-sm font-semibold text-ink-primary">
            {result.rfq.rfqNumber} {result.replayed ? "was already sent" : "sent"}
          </h3>
          <p className="mt-1 text-sm text-ink-secondary">
            {result.replayed
              ? "This repeated an earlier request, so no new links were made. Make a new link from the RFQ page if you need one."
              : "Each supplier has a private link. Links are shown only now: copy or share any that weren't emailed."}
          </p>
        </div>
        {result.links.length > 0 && (
          <ul className="space-y-2">
            {result.links.map((link) => (
              <ShareLink
                key={link.supplierId}
                link={link}
                buyerCompany={buyerCompany}
                summary={summary}
                rfqNumber={result.rfq.rfqNumber}
              />
            ))}
          </ul>
        )}
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" onClick={() => setResult(null)}>
            Send to more suppliers
          </Button>
        </div>
      </div>
    );
  }

  if (approved.length === 0) {
    return (
      <p className="text-sm text-ink-secondary">
        Add an approved supplier with a contact on the Suppliers page, then send them this RFQ.
      </p>
    );
  }

  return (
    <form onSubmit={onSubmit} className="space-y-5" noValidate>
      <div>
        <div className="mb-2 flex flex-wrap items-end justify-between gap-2">
          <p className="text-sm font-medium text-ink-primary">
            Suppliers <span className="font-normal text-ink-tertiary">({count} chosen, up to {MAX_RECIPIENTS})</span>
          </p>
          {approved.length > 8 && (
            <Input
              aria-label="Filter suppliers"
              placeholder="Filter by name or category"
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
              className="h-8 max-w-xs"
            />
          )}
        </div>
        <ul className="max-h-80 divide-y divide-border overflow-y-auto rounded-md border border-border">
          {visible.map((supplier) => {
            const contacts = orderedContacts(supplier);
            const isChosen = supplier.id in chosen;
            const already = sent.has(supplier.id);
            const full = !isChosen && count >= MAX_RECIPIENTS;
            const contact = contacts.find((c) => c.id === chosen[supplier.id]) ?? contacts[0];
            const inputId = `rfq-supplier-${supplier.id}`;
            return (
              <li key={supplier.id} className="flex flex-col gap-2 px-3 py-2.5 sm:flex-row sm:items-center">
                <div className="flex min-w-0 flex-1 items-start gap-2.5">
                  <input
                    id={inputId}
                    type="checkbox"
                    checked={isChosen}
                    disabled={already || full}
                    onChange={(event) => toggle(supplier.id, event.target.checked)}
                    className="mt-0.5 h-4 w-4 shrink-0"
                  />
                  <label htmlFor={inputId} className="min-w-0 text-sm">
                    <span className="block truncate text-ink-primary">{supplier.name}</span>
                    <span className="block truncate text-xs text-ink-tertiary">
                      {already ? "Already sent this RFQ" : contactLine(contact)}
                    </span>
                  </label>
                </div>
                {isChosen && contacts.length > 1 && (
                  <Select
                    aria-label={`Contact at ${supplier.name}`}
                    value={chosen[supplier.id] || contacts[0]?.id || ""}
                    onChange={(event) => setChosen((current) => ({ ...current, [supplier.id]: event.target.value }))}
                    options={contacts.map((c) => ({ value: c.id, label: contactLine(c) }))}
                    className="h-8 sm:max-w-64"
                  />
                )}
              </li>
            );
          })}
          {visible.length === 0 && <li className="px-3 py-3 text-sm text-ink-tertiary">No supplier matches.</li>}
        </ul>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="rfq-deadline" label="Quotes due by" hint="Links stop working after this. Your local time.">
          <Input
            id="rfq-deadline"
            type="datetime-local"
            value={deadline}
            min={earliestDeadline}
            onChange={(event) => setDeadline(event.target.value)}
            required
          />
        </Field>
      </div>

      <Field id="rfq-notes" label="Message to suppliers" hint="Shown on their quote page. Optional.">
        <Textarea
          id="rfq-notes"
          rows={3}
          maxLength={2000}
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          placeholder="Delivery terms, inspection needs, anything they should know"
        />
      </Field>

      <FormError message={error} />
      <Button type="submit" loading={sending} disabled={count === 0}>
        <Send className="h-3.5 w-3.5" aria-hidden="true" />
        {count > 1 ? `Send to ${count} suppliers` : count === 1 ? "Send to 1 supplier" : "Send RFQ"}
      </Button>
    </form>
  );
}
