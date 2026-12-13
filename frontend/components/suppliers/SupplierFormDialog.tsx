"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field, FormError } from "@/components/ui/Form";
import { Input, Select } from "@/components/ui/Input";
import { BrowserApiError } from "@/lib/api/browser";
import { createSupplier, updateSupplier } from "@/lib/api/sourcing-actions";
import { STATE_OPTIONS } from "@/lib/constants/india";
import { routes } from "@/lib/constants/routes";
import type { Supplier, SupplierInput } from "@/types/supplier";

function text(value: string): string | null {
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

/** Add a supplier (with its first contact), or edit one's details. */
export function SupplierFormDialog({
  supplier,
  trigger,
}: {
  supplier?: Supplier;
  trigger: (open: () => void) => ReactNode;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [values, setValues] = useState(() => ({
    name: supplier?.name ?? "",
    code: supplier?.code ?? "",
    categories: supplier?.categories.join(", ") ?? "",
    gstin: supplier?.gstin ?? "",
    stateCode: supplier?.stateCode ?? "",
    contactName: "",
    email: "",
    phone: "",
  }));

  function set<K extends keyof typeof values>(key: K, value: string) {
    setValues((current) => {
      const next = { ...current, [key]: value };
      // A GSTIN's first two digits are its state code.
      if (key === "gstin" && /^\d{2}/.test(value.trim())) next.stateCode = value.trim().slice(0, 2);
      return next;
    });
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    const hasContact = values.email.trim() || values.phone.trim();
    const input: SupplierInput = {
      name: values.name.trim(),
      categories: values.categories.split(/[;,]/).map((c) => c.trim()).filter(Boolean),
      gstin: text(values.gstin),
      stateCode: values.stateCode || null,
    };
    if (!supplier) {
      input.code = text(values.code)?.toUpperCase() ?? null;
      input.contact = hasContact
        ? { name: values.contactName.trim() || "Sales", email: text(values.email), phone: text(values.phone) }
        : null;
    }
    setSaving(true);
    try {
      const saved = supplier ? await updateSupplier(supplier.code, input) : await createSupplier(input);
      setOpen(false);
      if (supplier) router.refresh();
      else router.push(routes.supplier(saved.code));
    } catch (problem) {
      setError(problem instanceof BrowserApiError ? problem.message : "Couldn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      {trigger(() => setOpen(true))}
      <Dialog open={open} onClose={() => setOpen(false)} title={supplier ? `Edit ${supplier.name}` : "Add a supplier"} size="lg">
        <form id="supplier-form" onSubmit={onSubmit} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field id="supplier-name" label="Name">
              <Input id="supplier-name" required maxLength={200} value={values.name} onChange={(e) => set("name", e.target.value)} />
            </Field>
            {!supplier && (
              <Field id="supplier-code" label="Code" hint="Optional; SUP-0001 and so on if left empty">
                <Input id="supplier-code" maxLength={50} value={values.code} onChange={(e) => set("code", e.target.value)} />
              </Field>
            )}
            <Field id="supplier-categories" label="Categories" hint="Separate with commas">
              <Input
                id="supplier-categories"
                value={values.categories}
                onChange={(e) => set("categories", e.target.value)}
                placeholder="Castings, Housings"
              />
            </Field>
            <Field id="supplier-gstin" label="GSTIN" hint="Optional; sets the state">
              <Input id="supplier-gstin" maxLength={15} value={values.gstin} onChange={(e) => set("gstin", e.target.value)} />
            </Field>
            <Field id="supplier-state" label="State" hint="Decides CGST + SGST or IGST">
              <Select
                id="supplier-state"
                options={STATE_OPTIONS}
                value={values.stateCode}
                onChange={(e) => set("stateCode", e.target.value)}
              />
            </Field>
          </div>
          {!supplier && (
            <fieldset className="space-y-3 rounded-md border border-border bg-canvas p-4">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                Who receives RFQs
              </legend>
              <p className="text-xs text-ink-tertiary">An email address, a WhatsApp number, or both. You can add more people later.</p>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <Field id="contact-name" label="Name">
                  <Input id="contact-name" value={values.contactName} onChange={(e) => set("contactName", e.target.value)} />
                </Field>
                <Field id="contact-email" label="Email">
                  <Input id="contact-email" type="email" value={values.email} onChange={(e) => set("email", e.target.value)} />
                </Field>
                <Field id="contact-phone" label="WhatsApp">
                  <Input
                    id="contact-phone"
                    inputMode="tel"
                    value={values.phone}
                    onChange={(e) => set("phone", e.target.value)}
                    placeholder="+91 98765 43210"
                  />
                </Field>
              </div>
            </fieldset>
          )}
          <FormError message={error} />
        </form>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button type="submit" form="supplier-form" loading={saving}>
            {supplier ? "Save" : "Add supplier"}
          </Button>
        </div>
      </Dialog>
    </>
  );
}
