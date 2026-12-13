/**
 * Browser-side changes to requisitions and suppliers. Each call waits for
 * the server before the UI moves on (docs/architecture/state-machines.md,
 * "unsafe edges").
 */

import { browserRequest, browserUpload } from "@/lib/api/browser";
import type { PurchaseRequisition, RequisitionInput } from "@/types/procurement";
import type { Supplier, SupplierContactInput, SupplierImportResult, SupplierInput } from "@/types/supplier";

const segment = encodeURIComponent;

export function createRequisition(input: RequisitionInput): Promise<PurchaseRequisition> {
  return browserRequest("/requisitions", { method: "POST", body: JSON.stringify(input) });
}

export function updateRequisition(prNumber: string, changes: Partial<RequisitionInput>): Promise<PurchaseRequisition> {
  return browserRequest(`/requisitions/${segment(prNumber)}`, { method: "PATCH", body: JSON.stringify(changes) });
}

export function createSupplier(input: SupplierInput): Promise<Supplier> {
  return browserRequest("/suppliers", { method: "POST", body: JSON.stringify(input) });
}

export function updateSupplier(code: string, changes: Partial<SupplierInput>): Promise<Supplier> {
  return browserRequest(`/suppliers/${segment(code)}`, { method: "PATCH", body: JSON.stringify(changes) });
}

export function addContact(code: string, contact: SupplierContactInput): Promise<Supplier> {
  return browserRequest(`/suppliers/${segment(code)}/contacts`, { method: "POST", body: JSON.stringify(contact) });
}

export function updateContact(code: string, contactId: string, changes: Partial<SupplierContactInput>): Promise<Supplier> {
  return browserRequest(`/suppliers/${segment(code)}/contacts/${segment(contactId)}`, {
    method: "PATCH",
    body: JSON.stringify(changes),
  });
}

export function removeContact(code: string, contactId: string): Promise<Supplier> {
  return browserRequest(`/suppliers/${segment(code)}/contacts/${segment(contactId)}`, { method: "DELETE" });
}

/** With `apply` false nothing is saved; the result previews each row. */
export function importSuppliers(file: File, apply: boolean): Promise<SupplierImportResult> {
  const form = new FormData();
  form.append("file", file);
  return browserUpload(`/suppliers/import?dryRun=${apply ? "false" : "true"}`, form);
}
