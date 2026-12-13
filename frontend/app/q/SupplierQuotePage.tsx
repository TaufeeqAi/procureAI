"use client";

import { useEffect, useRef, useState, useSyncExternalStore, type ChangeEvent, type FormEvent, type ReactNode } from "react";
import { CheckCircle2, Clock, Download, FileText, Loader2, Paperclip, Trash2, XCircle } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Checkbox, Field, FormError, Textarea } from "@/components/ui/Form";
import { Input, Select } from "@/components/ui/Input";
import { BrowserApiError } from "@/lib/api/browser";
import {
  declineSupplierRFQ,
  downloadSupplierFile,
  getSupplierRFQ,
  removeSupplierFile,
  submitSupplierQuote,
  uploadSupplierFile,
} from "@/lib/api/supplier-quote";
import { BRAND_NAME } from "@/lib/constants/brand";
import { formatDate, formatDateTime } from "@/lib/utils/format";
import type { Attachment } from "@/types/attachment";
import type { SupplierRFQView } from "@/types/rfq";

// Current GST rates on goods.
const GST_RATES = [0, 0.1, 0.25, 1.5, 3, 5, 18, 40];
const LINK_PROBLEMS = new Set(["link_invalid", "link_expired", "link_replaced", "rfq_closed"]);

type Loaded = { token: string; view: SupplierRFQView; preview: boolean } | { token: string; problem: string };

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

/** The token from `/q#<token>`; null while rendering on the server. */
function useLinkToken(): string | null {
  return useSyncExternalStore(
    subscribe,
    () => window.location.hash.replace(/^#/, ""),
    () => null,
  );
}

function inr(amount: number): string {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(amount);
}

function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-canvas">
      <main className="mx-auto w-full max-w-xl px-4 py-6 sm:py-10">{children}</main>
      <footer className="pb-8 text-center text-[11px] text-ink-tertiary">Sent with {BRAND_NAME}</footer>
    </div>
  );
}

function Notice({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-6 text-center">
      <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center">{icon}</div>
      <h1 className="text-lg font-semibold text-ink-primary">{title}</h1>
      {children && <div className="mt-2 text-sm text-ink-secondary">{children}</div>}
    </div>
  );
}

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-1.5">
      <dt className="text-ink-tertiary">{label}</dt>
      <dd className="text-right text-ink-primary">{children}</dd>
    </div>
  );
}

function sizeText(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Files with download (and, before sending, remove) buttons. */
function Files({
  token,
  files,
  onRemove,
}: {
  token: string;
  files: Attachment[];
  onRemove?: (file: Attachment) => Promise<void>;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(id: string, action: () => Promise<void>) {
    setBusy(id);
    setError(null);
    try {
      await action();
    } catch (caught) {
      setError(caught instanceof BrowserApiError ? caught.message : "That didn't work. Try again.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div>
      <ul className="divide-y divide-border rounded-md border border-border">
        {files.map((file) => (
          <li key={file.id} className="flex items-center gap-2 px-3 py-2">
            <FileText className="h-4 w-4 shrink-0 text-ink-tertiary" aria-hidden="true" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm text-ink-primary">{file.fileName}</span>
              <span className="text-xs text-ink-tertiary">{sizeText(file.sizeBytes)}</span>
            </span>
            <Button
              size="sm"
              variant="ghost"
              loading={busy === `get-${file.id}`}
              disabled={busy !== null}
              onClick={() => run(`get-${file.id}`, () => downloadSupplierFile(token, file.id))}
              aria-label={`Download ${file.fileName}`}
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
            {onRemove && (
              <Button
                size="sm"
                variant="ghost"
                loading={busy === `rm-${file.id}`}
                disabled={busy !== null}
                onClick={() => run(`rm-${file.id}`, () => onRemove(file))}
                aria-label={`Remove ${file.fileName}`}
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              </Button>
            )}
          </li>
        ))}
      </ul>
      <FormError message={error} />
    </div>
  );
}

function RFQSummary({ token, view }: { token: string; view: SupplierRFQView }) {
  return (
    <section className="rounded-lg border border-border bg-surface p-4 sm:p-5">
      <p className="text-xs font-medium uppercase tracking-wide text-ink-tertiary">
        Request for quotation · {view.rfqNumber}
      </p>
      <h1 className="mt-1 text-xl font-semibold text-ink-primary">{view.materialName}</h1>
      <p className="mt-0.5 text-sm text-ink-secondary">
        From {view.buyerCompany} to {view.supplierName}
      </p>
      <dl className="mt-4 divide-y divide-border text-sm">
        <Detail label="Quantity">
          {view.quantity.toLocaleString("en-IN")} {view.unit}
        </Detail>
        {view.partCode && <Detail label="Part code">{view.partCode}</Detail>}
        {view.drawingReference && <Detail label="Drawing">{view.drawingReference}</Detail>}
        <Detail label="Needed by">{formatDate(view.requiredDate)}</Detail>
        {view.deliveryState && <Detail label="Deliver to">{view.deliveryState}</Detail>}
        <Detail label="Quote by">
          <span className="inline-flex items-center gap-1">
            <Clock className="h-3.5 w-3.5 text-warning" aria-hidden="true" />
            {formatDateTime(view.dueDate)}
          </span>
        </Detail>
      </dl>
      {view.notes && (
        <p className="mt-3 whitespace-pre-line rounded-md bg-canvas px-3 py-2 text-sm text-ink-secondary">{view.notes}</p>
      )}
      {view.drawings && view.drawings.length > 0 && (
        <div className="mt-4">
          <p className="mb-1.5 text-xs font-medium text-ink-primary">Drawings and specifications</p>
          <Files token={token} files={view.drawings} />
        </div>
      )}
    </section>
  );
}

function Submitted({ token, view }: { token: string; view: SupplierRFQView }) {
  const quote = view.submittedQuote;
  return (
    <div className="space-y-4">
      <Notice icon={<CheckCircle2 className="h-9 w-9 text-success" aria-hidden="true" />} title="Quote sent">
        <p>
          {view.buyerCompany} has your quote for {view.rfqNumber}. To change it, contact them directly.
        </p>
      </Notice>
      {quote && (
        <section className="rounded-lg border border-border bg-surface p-4 sm:p-5">
          <p className="text-xs font-medium uppercase tracking-wide text-ink-tertiary">
            Your quote · {quote.quoteReference}
          </p>
          <dl className="mt-2 divide-y divide-border text-sm">
            <Detail label="Unit price">{inr(quote.unitPrice.amount)}</Detail>
            <Detail label="Quantity">
              {quote.quantity.toLocaleString("en-IN")} {view.unit}
            </Detail>
            <Detail label="Freight">{inr(quote.freight.amount)}</Detail>
            <Detail label="GST">
              {quote.gstRatePercent}%{quote.hsnCode ? ` · HSN ${quote.hsnCode}` : ""}
            </Detail>
            <Detail label="Lead time">{quote.leadTimeDays} days</Detail>
            <Detail label="Payment terms">{quote.paymentTermsDays} days</Detail>
            <Detail label="Valid for">{quote.validityDays} days</Detail>
            <Detail label="Sent">
              {formatDateTime(quote.submittedAt)}
              {quote.submittedByName ? ` by ${quote.submittedByName}` : ""}
            </Detail>
          </dl>
          {quote.remarks && <p className="mt-3 whitespace-pre-line text-sm text-ink-secondary">{quote.remarks}</p>}
          {view.files && view.files.length > 0 && (
            <div className="mt-3">
              <p className="mb-1.5 text-xs font-medium text-ink-primary">Files you sent</p>
              <Files token={token} files={view.files} />
            </div>
          )}
        </section>
      )}
    </div>
  );
}

/** The supplier's own documents (a formal quotation, a datasheet), before sending. */
function AttachFiles({
  token,
  view,
  disabled,
  onChange,
}: {
  token: string;
  view: SupplierRFQView;
  disabled: boolean;
  onChange: (next: SupplierRFQView) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const files = view.files ?? [];
  const maxMb = view.maxUploadMb ?? 10;
  const accepted = view.acceptedFiles ?? [];

  async function onPick(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError(null);
    if (file.size > maxMb * 1024 * 1024) {
      setError(`Files can be up to ${maxMb} MB.`);
      return;
    }
    setUploading(true);
    try {
      onChange(await uploadSupplierFile(token, file));
    } catch (caught) {
      setError(caught instanceof BrowserApiError ? caught.message : "The file couldn't be attached. Try again.");
    } finally {
      setUploading(false);
    }
  }

  return (
    <div>
      <p className="mb-1.5 text-sm font-medium text-ink-primary">Attachments</p>
      {files.length > 0 && (
        <div className="mb-2">
          <Files token={token} files={files} onRemove={async (file) => onChange(await removeSupplierFile(token, file.id))} />
        </div>
      )}
      <input
        ref={input}
        type="file"
        accept={accepted.join(",")}
        className="hidden"
        onChange={onPick}
        aria-label="Choose a file to attach"
      />
      <Button size="sm" variant="secondary" loading={uploading} disabled={disabled || uploading} onClick={() => input.current?.click()}>
        <Paperclip className="h-3.5 w-3.5" aria-hidden="true" /> Attach your quotation
      </Button>
      <p className="mt-1 text-xs text-ink-tertiary">
        Optional. {accepted.map((e) => e.replace(".", "").toUpperCase()).join(", ")} up to {maxMb} MB.
      </p>
      <FormError message={error} />
    </div>
  );
}

function numberOrNaN(value: string): number {
  return value.trim() === "" ? Number.NaN : Number(value);
}

function QuoteForm({
  token,
  view,
  preview,
  onDone,
}: {
  token: string;
  view: SupplierRFQView;
  preview: boolean;
  onDone: (next: SupplierRFQView | string) => void;
}) {
  const [values, setValues] = useState({
    contactName: view.contactName ?? "",
    contactEmail: "",
    unitPrice: "",
    quantity: String(view.quantity),
    freight: "0",
    hsnCode: "",
    gstRatePercent: "18",
    leadTimeDays: "",
    paymentTermsDays: "30",
    validityDays: "30",
    supplierGstin: "",
    remarks: "",
  });
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [declining, setDeclining] = useState(false);
  const [declineReason, setDeclineReason] = useState("");

  function set(key: keyof typeof values, value: string) {
    setValues((current) => ({ ...current, [key]: value }));
  }

  const unitPrice = numberOrNaN(values.unitPrice);
  const quantity = numberOrNaN(values.quantity);
  const freight = numberOrNaN(values.freight) || 0;
  const rate = Number(values.gstRatePercent);
  const taxable = unitPrice > 0 && quantity > 0 ? unitPrice * quantity + freight : null;

  function handleFailure(caught: unknown, fallback: string) {
    if (caught instanceof BrowserApiError && caught.code && LINK_PROBLEMS.has(caught.code)) {
      onDone(caught.message);
      return;
    }
    setError(caught instanceof BrowserApiError ? caught.message : fallback);
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    const leadTime = numberOrNaN(values.leadTimeDays);
    const payment = numberOrNaN(values.paymentTermsDays);
    const validity = numberOrNaN(values.validityDays);
    if (!values.contactName.trim()) return setError("Enter your name.");
    if (!(unitPrice > 0)) return setError("Enter your unit price.");
    if (!Number.isInteger(quantity) || quantity < 1) return setError("Enter the quantity you're quoting for.");
    if (!/^\d{4}(\d{2}){0,2}$/.test(values.hsnCode.replace(/\s/g, ""))) return setError("Enter the HSN code: 4, 6 or 8 digits.");
    if (!Number.isInteger(leadTime) || leadTime < 0) return setError("Enter the lead time in days.");
    if (!Number.isInteger(payment) || payment < 0) return setError("Enter the payment terms in days.");
    if (!Number.isInteger(validity) || validity < 1) return setError("Enter how many days your quote is valid.");
    if (!accepted) return setError("Please read and accept the privacy notice.");

    setSending(true);
    try {
      const next = await submitSupplierQuote(token, {
        contactName: values.contactName.trim(),
        contactEmail: values.contactEmail.trim() || null,
        unitPrice,
        quantity,
        freight,
        hsnCode: values.hsnCode,
        gstRatePercent: rate,
        leadTimeDays: leadTime,
        paymentTermsDays: payment,
        validityDays: validity,
        supplierGstin: values.supplierGstin.trim() || null,
        remarks: values.remarks.trim() || null,
        acceptPrivacyNotice: accepted,
        noticeVersion: view.privacyNotice.version,
      });
      onDone(next);
    } catch (caught) {
      handleFailure(caught, "Your quote couldn't be sent. Try again.");
    } finally {
      setSending(false);
    }
  }

  async function decline() {
    setError(null);
    setSending(true);
    try {
      onDone(await declineSupplierRFQ(token, declineReason.trim() || null));
    } catch (caught) {
      handleFailure(caught, "That didn't work. Try again.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4 rounded-lg border border-border bg-surface p-4 sm:p-5" noValidate>
      <h2 className="text-base font-semibold text-ink-primary">Your quote</h2>

      <div className="grid grid-cols-2 gap-3">
        <Field id="q-price" label="Unit price (₹)">
          <Input id="q-price" inputMode="decimal" type="number" min="0" step="0.01" value={values.unitPrice} onChange={(e) => set("unitPrice", e.target.value)} />
        </Field>
        <Field id="q-qty" label={`Quantity (${view.unit})`}>
          <Input id="q-qty" inputMode="numeric" type="number" min="1" step="1" value={values.quantity} onChange={(e) => set("quantity", e.target.value)} />
        </Field>
        <Field id="q-freight" label="Freight (₹)" hint="0 if included">
          <Input id="q-freight" inputMode="decimal" type="number" min="0" step="0.01" value={values.freight} onChange={(e) => set("freight", e.target.value)} />
        </Field>
        <Field id="q-lead" label="Lead time (days)">
          <Input id="q-lead" inputMode="numeric" type="number" min="0" step="1" value={values.leadTimeDays} onChange={(e) => set("leadTimeDays", e.target.value)} />
        </Field>
        <Field id="q-hsn" label="HSN code">
          <Input id="q-hsn" inputMode="numeric" placeholder="e.g. 8483" value={values.hsnCode} onChange={(e) => set("hsnCode", e.target.value)} />
        </Field>
        <Field id="q-gst" label="GST rate">
          <Select
            id="q-gst"
            value={values.gstRatePercent}
            onChange={(e) => set("gstRatePercent", e.target.value)}
            options={GST_RATES.map((r) => ({ value: String(r), label: `${r}%` }))}
          />
        </Field>
        <Field id="q-payment" label="Payment terms (days)">
          <Input id="q-payment" inputMode="numeric" type="number" min="0" step="1" value={values.paymentTermsDays} onChange={(e) => set("paymentTermsDays", e.target.value)} />
        </Field>
        <Field id="q-validity" label="Quote valid for (days)">
          <Input id="q-validity" inputMode="numeric" type="number" min="1" step="1" value={values.validityDays} onChange={(e) => set("validityDays", e.target.value)} />
        </Field>
      </div>

      {taxable !== null && (
        <div className="rounded-md bg-canvas px-3 py-2 text-sm">
          <div className="flex justify-between text-ink-secondary">
            <span>Before GST</span>
            <span className="tabular-nums">{inr(taxable)}</span>
          </div>
          <div className="flex justify-between text-ink-secondary">
            <span>GST {rate}%</span>
            <span className="tabular-nums">{inr((taxable * rate) / 100)}</span>
          </div>
          <div className="mt-1 flex justify-between font-medium text-ink-primary">
            <span>Total</span>
            <span className="tabular-nums">{inr(taxable * (1 + rate / 100))}</span>
          </div>
        </div>
      )}

      <Field id="q-gstin" label="Your GSTIN" hint="Optional. Lets the buyer show CGST + SGST or IGST correctly.">
        <Input id="q-gstin" autoCapitalize="characters" maxLength={15} value={values.supplierGstin} onChange={(e) => set("supplierGstin", e.target.value)} />
      </Field>
      <Field id="q-remarks" label="Remarks" hint="Optional: terms, exclusions, delivery notes.">
        <Textarea id="q-remarks" rows={3} maxLength={2000} value={values.remarks} onChange={(e) => set("remarks", e.target.value)} />
      </Field>

      {view.uploadsEnabled && (
        <AttachFiles token={token} view={view} disabled={preview || sending} onChange={(next) => onDone(next)} />
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="q-name" label="Your name">
          <Input id="q-name" autoComplete="name" value={values.contactName} onChange={(e) => set("contactName", e.target.value)} />
        </Field>
        <Field id="q-email" label="Your email" hint="Optional">
          <Input id="q-email" type="email" autoComplete="email" value={values.contactEmail} onChange={(e) => set("contactEmail", e.target.value)} />
        </Field>
      </div>

      <div className="rounded-md border border-border bg-canvas p-3">
        <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-ink-primary">
          <FileText className="h-3.5 w-3.5" aria-hidden="true" /> Privacy notice
        </p>
        <p className="mb-3 whitespace-pre-line text-xs text-ink-secondary">{view.privacyNotice.text}</p>
        <Checkbox id="q-consent" checked={accepted} onChange={setAccepted} label="I have read this notice and agree." />
      </div>

      <FormError message={error} />
      <Button type="submit" loading={sending && !declining} disabled={sending || preview} className="w-full justify-center">
        Send quote
      </Button>

      <div className="border-t border-border pt-3">
        {declining ? (
          <div className="space-y-2">
            <Field id="q-decline" label="Can't quote? Tell the buyer why (optional)">
              <Textarea id="q-decline" rows={2} maxLength={1000} value={declineReason} onChange={(e) => setDeclineReason(e.target.value)} />
            </Field>
            <div className="flex gap-2">
              <Button size="sm" variant="danger" loading={sending} disabled={preview} onClick={decline}>
                Decline this RFQ
              </Button>
              <Button size="sm" variant="ghost" disabled={sending} onClick={() => setDeclining(false)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <button type="button" onClick={() => setDeclining(true)} className="text-sm text-ink-secondary underline-offset-2 hover:underline">
            Can&apos;t quote this time?
          </button>
        )}
      </div>
    </form>
  );
}

export function SupplierQuotePage() {
  const token = useLinkToken();
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    // The buyer's "Preview" link adds ?preview=1.
    const preview = new URLSearchParams(window.location.search).has("preview");
    getSupplierRFQ(token, preview).then(
      (view) => {
        if (!cancelled) setLoaded({ token, view, preview });
      },
      (caught: unknown) => {
        if (cancelled) return;
        const problem =
          caught instanceof BrowserApiError ? caught.message : "This page couldn't load. Check your connection and try again.";
        setLoaded({ token, problem });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [token]);

  if (token === "") {
    return (
      <Shell>
        <Notice icon={<XCircle className="h-9 w-9 text-danger" aria-hidden="true" />} title="This link isn't complete">
          <p>Open the whole link from the buyer&apos;s message, including the part after the #.</p>
        </Notice>
      </Shell>
    );
  }

  const current = loaded && loaded.token === token ? loaded : null;
  if (!token || !current) {
    return (
      <Shell>
        <div className="flex items-center justify-center gap-2 py-20 text-sm text-ink-tertiary">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Loading the RFQ…
        </div>
      </Shell>
    );
  }

  if ("problem" in current) {
    return (
      <Shell>
        <Notice icon={<XCircle className="h-9 w-9 text-danger" aria-hidden="true" />} title="This link can't be used">
          <p>{current.problem}</p>
        </Notice>
      </Shell>
    );
  }

  const { view, preview } = current;
  const onDone = (next: SupplierRFQView | string) =>
    setLoaded(typeof next === "string" ? { token, problem: next } : { token, view: next, preview });

  return (
    <Shell>
      <div className="space-y-4">
        {preview && (
          <p role="status" className="rounded-md border border-brand/30 bg-brand-subtle px-3 py-2 text-sm text-brand">
            Preview: this is what {view.supplierName} sees. Sending is turned off here.
          </p>
        )}
        <RFQSummary token={token} view={view} />
        {view.state === "SUBMITTED" ? (
          <Submitted token={token} view={view} />
        ) : view.state === "DECLINED" ? (
          <Notice icon={<XCircle className="h-9 w-9 text-ink-tertiary" aria-hidden="true" />} title="You declined this RFQ">
            <p>
              {view.declinedReason ? `Your reason: “${view.declinedReason}”. ` : ""}
              Contact {view.buyerCompany} if you&apos;d like to quote after all.
            </p>
          </Notice>
        ) : (
          <QuoteForm token={token} view={view} preview={preview} onDone={onDone} />
        )}
      </div>
    </Shell>
  );
}
