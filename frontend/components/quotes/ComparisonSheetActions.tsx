"use client";

import { useState } from "react";
import { Download, Printer } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { BrowserApiError } from "@/lib/api/browser";
import { downloadComparisonSheet } from "@/lib/api/quote-actions";

/** Print (or Save as PDF) and Excel download for the comparison sheet. */
export function ComparisonSheetActions({ prNumber }: { prNumber: string }) {
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download() {
    setDownloading(true);
    setError(null);
    try {
      await downloadComparisonSheet(prNumber);
    } catch (caught) {
      setError(caught instanceof BrowserApiError ? caught.message : "The download didn't work. Try again.");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-2">
        <Button size="sm" variant="secondary" onClick={() => window.print()}>
          <Printer className="h-3.5 w-3.5" aria-hidden="true" /> Print or save as PDF
        </Button>
        <Button size="sm" loading={downloading} onClick={download}>
          <Download className="h-3.5 w-3.5" aria-hidden="true" /> Excel
        </Button>
      </div>
      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
