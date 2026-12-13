"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { AIRiskList } from "@/components/ai/AIRiskList";
import { approveRequisition } from "@/lib/api/approvals";
import { BrowserApiError } from "@/lib/api/browser";
import { formatDateTime, formatMoney } from "@/lib/utils/format";
import type { ProcurementRecommendation } from "@/types/ai";
import type { ApprovalRecord } from "@/types/procurement";

type Stage = "reviewing" | "confirming" | "pending" | "confirmed";

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `approval-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/**
 * The unsafe-mutation pattern from docs/architecture/state-machines.md:
 * PENDING (button loading, idempotency key attached) → CONFIRMED (server
 * acknowledged) or FAILED (explicit error, dialog stays open for retry).
 *
 * One idempotency key is generated each time the confirmation dialog opens
 * and reused for every retry inside it, so a double-click or a retry after
 * a dropped response can never record two approvals.
 */
export function ApprovalConfirm({
  prNumber,
  supplierId,
  supplierName,
  totalValue,
  risks,
  existingApproval,
}: {
  prNumber: string;
  supplierId: string;
  supplierName: string;
  totalValue: { currency: "INR" | "USD" | "EUR"; amount: number };
  risks: ProcurementRecommendation["risks"];
  existingApproval?: ApprovalRecord;
}) {
  const router = useRouter();
  const [stage, setStage] = useState<Stage>(existingApproval ? "confirmed" : "reviewing");
  const [approval, setApproval] = useState<ApprovalRecord | undefined>(existingApproval);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState(`${supplierName} selected due to strongest combined price, quality, and delivery.`);
  const idempotencyKey = useRef<string>("");

  function openConfirmation() {
    idempotencyKey.current = newIdempotencyKey();
    setError(null);
    setStage("confirming");
  }

  function closeConfirmation() {
    setError(null);
    setStage("reviewing");
  }

  async function confirm() {
    setStage("pending");
    setError(null);
    try {
      const record = await approveRequisition(prNumber, { supplierId, note: note.trim() }, idempotencyKey.current);
      setApproval(record);
      setStage("confirmed");
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The approval could not be recorded.");
      setStage("confirming");
      // Someone else's approval landed first: reload so the page shows it.
      if (err instanceof BrowserApiError && err.code === "already_approved") router.refresh();
    }
  }

  if (stage === "confirmed" && approval) {
    return (
      <div className="space-y-2 rounded-md border border-success/30 bg-success-subtle px-4 py-3.5 text-sm text-ink-primary">
        <p className="flex items-center gap-2.5 font-medium">
          <CheckCircle2 className="h-4 w-4 text-success" />
          Decision recorded — {approval.supplierName} approved.
        </p>
        <dl className="grid grid-cols-2 gap-2 text-xs text-ink-secondary">
          <div>
            <dt className="text-ink-tertiary">Approved by</dt>
            <dd>{approval.approvedByName ?? "Not recorded"}</dd>
          </div>
          <div>
            <dt className="text-ink-tertiary">Approved at</dt>
            <dd>{formatDateTime(approval.approvedAt)}</dd>
          </div>
          {approval.totalValue && (
            <div>
              <dt className="text-ink-tertiary">Landed value</dt>
              <dd className="tabular-nums">{formatMoney(approval.totalValue)}</dd>
            </div>
          )}
        </dl>
        {approval.overridesRecommendation && (
          <p className="text-xs text-warning">This decision overrides the system recommendation.</p>
        )}
        <p className="text-xs text-ink-secondary">{approval.note}</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-ink-secondary">Risks</p>
        <AIRiskList risks={risks} />
      </div>

      <div>
        <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-ink-secondary">Decision note</label>
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          rows={3}
          maxLength={2000}
          className="w-full rounded-md border border-border-strong bg-canvas p-3 text-sm text-ink-primary focus:border-brand"
        />
      </div>

      <div className="flex justify-end">
        <Button onClick={openConfirmation} disabled={!note.trim()}>
          Confirm decision
        </Button>
      </div>

      <Dialog
        open={stage === "confirming" || stage === "pending"}
        onClose={() => {
          if (stage !== "pending") closeConfirmation();
        }}
        title="Confirm procurement decision"
        footer={
          <>
            <Button variant="secondary" onClick={closeConfirmation} disabled={stage === "pending"}>
              Cancel
            </Button>
            <Button onClick={() => void confirm()} loading={stage === "pending"}>
              {error ? "Retry approval" : "Confirm approval"}
            </Button>
          </>
        }
      >
        <p>
          You are authorizing the procurement workflow to proceed with <span className="font-medium text-ink-primary">{supplierName}</span> for{" "}
          <span className="font-medium tabular-nums text-ink-primary">{formatMoney(totalValue)}</span>.
        </p>
        {error && (
          <p role="alert" className="mt-3 flex items-start gap-2 rounded-md bg-danger-subtle px-3 py-2 text-xs text-danger">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            {error}
          </p>
        )}
      </Dialog>
    </div>
  );
}
