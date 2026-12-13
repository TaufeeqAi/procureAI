"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/Button";
import { Checkbox, Field, FormError, Textarea } from "@/components/ui/Form";
import { Input, Select } from "@/components/ui/Input";
import { BrowserApiError } from "@/lib/api/browser";
import { createRequisition, updateRequisition } from "@/lib/api/sourcing-actions";
import { STATE_OPTIONS } from "@/lib/constants/india";
import { routes } from "@/lib/constants/routes";
import type { PurchaseRequisition, RequisitionInput } from "@/types/procurement";

const UNITS = ["unit", "set", "kg", "m", "litre", "box", "pair"].map((u) => ({ value: u, label: u }));

function text(value: string): string | null {
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

function initialValues(existing: PurchaseRequisition | undefined, defaultState: string | null) {
  const material = existing?.material;
  return {
    materialName: material?.materialName ?? "",
    partCode: material?.partCode ?? "",
    quantity: material ? String(material.quantity) : "",
    unit: material?.unit ?? "unit",
    application: material?.application ?? "",
    drawingRequired: material?.drawingRequired ?? true,
    drawingReference: material?.drawingReference ?? "",
    drawingRevisionAvailable: material?.drawingRevisionAvailable ?? false,
    requiredDate: existing?.requiredDate ?? "",
    requestingDepartment: existing?.requestingDepartment ?? "",
    estimatedValue: existing?.estimatedValue ? String(existing.estimatedValue.amount) : "",
    deliveryStateCode: existing ? (existing.deliveryStateCode ?? "") : (defaultState ?? ""),
    notes: existing?.notes ?? "",
  };
}

/** Create a requisition, or edit one before its RFQ goes out. */
export function RequisitionForm({
  existing,
  defaultStateCode,
}: {
  existing?: PurchaseRequisition;
  defaultStateCode: string | null;
}) {
  const router = useRouter();
  const [values, setValues] = useState(() => initialValues(existing, defaultStateCode));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  function set<K extends keyof typeof values>(key: K, value: (typeof values)[K]) {
    setValues((current) => ({ ...current, [key]: value }));
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    const quantity = Number(values.quantity);
    if (!Number.isInteger(quantity) || quantity < 1) {
      setError("Enter the quantity as a whole number.");
      return;
    }
    const estimate = values.estimatedValue.replace(/[,\s₹]/g, "");
    if (estimate && !(Number(estimate) >= 0)) {
      setError("Enter the estimated value as a number, or leave it empty.");
      return;
    }
    const input: RequisitionInput = {
      materialName: values.materialName.trim(),
      partCode: text(values.partCode),
      quantity,
      unit: values.unit,
      application: text(values.application),
      drawingRequired: values.drawingRequired,
      drawingReference: values.drawingRequired ? text(values.drawingReference) : null,
      drawingRevisionAvailable: values.drawingRequired && values.drawingRevisionAvailable,
      requiredDate: values.requiredDate,
      requestingDepartment: values.requestingDepartment.trim(),
      estimatedValue: estimate ? { currency: "INR", amount: Number(estimate) } : null,
      deliveryStateCode: values.deliveryStateCode || null,
      notes: text(values.notes),
    };
    setSaving(true);
    try {
      const saved = existing ? await updateRequisition(existing.prNumber, input) : await createRequisition(input);
      router.push(routes.requisition(saved.prNumber));
      router.refresh();
    } catch (problem) {
      setError(problem instanceof BrowserApiError ? problem.message : "Couldn't save. Try again.");
      setSaving(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="max-w-3xl space-y-6">
      <section className="space-y-4 rounded-lg border border-border bg-surface p-5">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">What is needed</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field id="materialName" label="Material">
            <Input
              id="materialName"
              required
              maxLength={200}
              value={values.materialName}
              onChange={(e) => set("materialName", e.target.value)}
              placeholder="Bearing housing"
            />
          </Field>
          <Field id="partCode" label="Part code" hint="Optional">
            <Input id="partCode" maxLength={50} value={values.partCode} onChange={(e) => set("partCode", e.target.value)} />
          </Field>
          <div className="grid grid-cols-[1fr_8rem] gap-2">
            <Field id="quantity" label="Quantity">
              <Input
                id="quantity"
                required
                inputMode="numeric"
                value={values.quantity}
                onChange={(e) => set("quantity", e.target.value)}
              />
            </Field>
            <Field id="unit" label="Unit">
              <Select id="unit" options={UNITS} value={values.unit} onChange={(e) => set("unit", e.target.value)} />
            </Field>
          </div>
          <Field id="application" label="Application" hint="Where it will be used. Optional">
            <Input
              id="application"
              maxLength={200}
              value={values.application}
              onChange={(e) => set("application", e.target.value)}
            />
          </Field>
        </div>
        <div className="space-y-3 rounded-md border border-border bg-canvas p-4">
          <Checkbox
            id="drawingRequired"
            checked={values.drawingRequired}
            onChange={(checked) => set("drawingRequired", checked)}
            label="This item is made to a drawing"
            hint="Leave unticked for catalogue items. Sourcing can't start until a required drawing's revision is confirmed."
          />
          {values.drawingRequired && (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field id="drawingReference" label="Drawing reference">
                <Input
                  id="drawingReference"
                  maxLength={100}
                  value={values.drawingReference}
                  onChange={(e) => set("drawingReference", e.target.value)}
                  placeholder="BH-2045-R3"
                />
              </Field>
              <div className="flex items-end pb-2">
                <Checkbox
                  id="drawingRevisionAvailable"
                  checked={values.drawingRevisionAvailable}
                  onChange={(checked) => set("drawingRevisionAvailable", checked)}
                  label="Latest revision confirmed"
                />
              </div>
            </div>
          )}
        </div>
      </section>

      <section className="space-y-4 rounded-lg border border-border bg-surface p-5">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">When and where</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field id="requiredDate" label="Required by">
            <Input
              id="requiredDate"
              type="date"
              required
              value={values.requiredDate}
              onChange={(e) => set("requiredDate", e.target.value)}
            />
          </Field>
          <Field id="requestingDepartment" label="Requested by (department)">
            <Input
              id="requestingDepartment"
              required
              maxLength={200}
              value={values.requestingDepartment}
              onChange={(e) => set("requestingDepartment", e.target.value)}
              placeholder="Gear manufacturing"
            />
          </Field>
          <Field id="deliveryStateCode" label="Delivery state" hint="Decides CGST + SGST or IGST on quotes">
            <Select
              id="deliveryStateCode"
              options={STATE_OPTIONS}
              value={values.deliveryStateCode}
              onChange={(e) => set("deliveryStateCode", e.target.value)}
            />
          </Field>
          <Field id="estimatedValue" label="Estimated value (₹)" hint="Optional">
            <Input
              id="estimatedValue"
              inputMode="decimal"
              value={values.estimatedValue}
              onChange={(e) => set("estimatedValue", e.target.value)}
            />
          </Field>
        </div>
        <Field id="notes" label="Notes for suppliers" hint="Shown on the RFQ: grade, finish, packing, inspection, and so on. Optional">
          <Textarea id="notes" rows={4} maxLength={2000} value={values.notes} onChange={(e) => set("notes", e.target.value)} />
        </Field>
      </section>

      <FormError message={error} />
      <div className="flex gap-2">
        <Button type="submit" loading={saving}>
          {existing ? "Save changes" : "Create requisition"}
        </Button>
        <Button
          type="button"
          variant="secondary"
          onClick={() => router.push(existing ? routes.requisition(existing.prNumber) : routes.requisitions())}
        >
          Cancel
        </Button>
      </div>
    </form>
  );
}
