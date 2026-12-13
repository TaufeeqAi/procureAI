"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Download, Upload } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { FormError } from "@/components/ui/Form";
import { BrowserApiError } from "@/lib/api/browser";
import { importSuppliers } from "@/lib/api/sourcing-actions";
import type { SupplierImportResult } from "@/types/supplier";

const TEMPLATE =
  "Name,Code,Categories,GSTIN,State code,Contact name,Email,Phone\n" +
  "Shree Castings,,Castings;Housings,,24,Anil Shah,anil@example.com,+91 98765 43210\n";

const STATUS_TONE = { create: "success", skip: "neutral", error: "danger" } as const;
const STATUS_LABEL = { create: "Will add", skip: "Skipped", error: "Error" } as const;

function downloadTemplate() {
  const url = URL.createObjectURL(new Blob([TEMPLATE], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "suppliers-template.csv";
  link.click();
  URL.revokeObjectURL(url);
}

/** Upload a CSV or Excel supplier list: preview every row, then import. */
export function ImportSuppliersDialog() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<SupplierImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function close() {
    setOpen(false);
    setFile(null);
    setPreview(null);
    setError(null);
  }

  async function run(chosen: File, apply: boolean) {
    setBusy(true);
    setError(null);
    try {
      const result = await importSuppliers(chosen, apply);
      setPreview(result);
      if (result.applied) {
        router.refresh();
      }
    } catch (problem) {
      setPreview(null);
      setError(problem instanceof BrowserApiError ? problem.message : "Couldn't read the file. Try again.");
    } finally {
      setBusy(false);
    }
  }

  const toCreate = preview?.rows.filter((r) => r.status === "create").length ?? 0;

  return (
    <>
      <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>
        <Upload className="h-3.5 w-3.5" aria-hidden="true" /> Import
      </Button>
      <Dialog open={open} onClose={close} title="Import suppliers" size="lg">
        <div className="space-y-4">
          <p>
            A CSV or Excel file with a header row. Only <span className="font-medium text-ink-primary">Name</span> is
            required; Code, Categories, GSTIN, State code, Contact name, Email and Phone are read when present.
            Suppliers already in your list are skipped.
          </p>
          <button type="button" onClick={downloadTemplate} className="inline-flex items-center gap-1.5 text-sm font-medium text-brand hover:underline">
            <Download className="h-3.5 w-3.5" aria-hidden="true" /> Download a template
          </button>
          <input
            type="file"
            accept=".csv,.xlsx"
            aria-label="Supplier file"
            onChange={(event) => {
              const chosen = event.target.files?.[0] ?? null;
              setFile(chosen);
              setPreview(null);
              if (chosen) void run(chosen, false);
            }}
            className="block w-full text-sm text-ink-secondary file:mr-3 file:rounded-md file:border file:border-border-strong file:bg-surface file:px-3 file:py-1.5 file:text-sm file:text-ink-primary"
          />
          <FormError message={error} />

          {preview && (
            <div className="space-y-3">
              {preview.applied ? (
                <p className="rounded-md bg-success-subtle px-3 py-2 text-success">
                  Added {preview.created} supplier{preview.created === 1 ? "" : "s"}.
                  {preview.skipped > 0 && ` ${preview.skipped} skipped.`}
                </p>
              ) : preview.errors > 0 ? (
                <p className="rounded-md bg-danger-subtle px-3 py-2 text-danger">
                  {preview.errors} row{preview.errors === 1 ? " has" : "s have"} a problem. Fix the file and choose it again;
                  nothing is imported until every row is fine.
                </p>
              ) : (
                <p>
                  {toCreate} supplier{toCreate === 1 ? "" : "s"} will be added
                  {preview.skipped > 0 && `, ${preview.skipped} skipped`}.
                </p>
              )}
              <div className="max-h-72 overflow-y-auto rounded-md border border-border">
                <table className="w-full text-left text-sm">
                  <thead className="sticky top-0 bg-surface text-[11px] uppercase tracking-wide text-ink-tertiary">
                    <tr>
                      <th className="px-3 py-2 font-semibold">Row</th>
                      <th className="px-3 py-2 font-semibold">Supplier</th>
                      <th className="px-3 py-2 font-semibold">Result</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {preview.rows.map((row) => (
                      <tr key={row.row}>
                        <td className="px-3 py-2 tabular-nums text-ink-tertiary">{row.row}</td>
                        <td className="px-3 py-2 text-ink-primary">{row.name || "—"}</td>
                        <td className="px-3 py-2">
                          <Badge tone={STATUS_TONE[row.status]}>{STATUS_LABEL[row.status]}</Badge>
                          {row.message && <span className="ml-2 text-xs text-ink-secondary">{row.message}</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={close}>
            {preview?.applied ? "Done" : "Cancel"}
          </Button>
          {!preview?.applied && (
            <Button
              loading={busy}
              disabled={!file || !preview || preview.errors > 0 || toCreate === 0}
              onClick={() => file && run(file, true)}
            >
              Import {toCreate > 0 ? toCreate : ""}
            </Button>
          )}
        </div>
      </Dialog>
    </>
  );
}
