"use client";

import { Pencil, Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { ImportSuppliersDialog } from "@/components/suppliers/ImportSuppliersDialog";
import { SupplierFormDialog } from "@/components/suppliers/SupplierFormDialog";
import type { Supplier } from "@/types/supplier";

/** Header actions on the supplier list. */
export function SupplierListActions() {
  return (
    <>
      <ImportSuppliersDialog />
      <SupplierFormDialog
        trigger={(open) => (
          <Button size="sm" onClick={open}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" /> Add supplier
          </Button>
        )}
      />
    </>
  );
}

export function EditSupplierButton({ supplier }: { supplier: Supplier }) {
  return (
    <SupplierFormDialog
      supplier={supplier}
      trigger={(open) => (
        <Button size="sm" variant="secondary" onClick={open}>
          <Pencil className="h-3.5 w-3.5" aria-hidden="true" /> Edit
        </Button>
      )}
    />
  );
}
