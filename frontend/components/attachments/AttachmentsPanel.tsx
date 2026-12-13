"use client";

import { useRef, useState, type ChangeEvent } from "react";
import { useRouter } from "next/navigation";
import { Download, FileText, Paperclip, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { FormError } from "@/components/ui/Form";
import { BrowserApiError } from "@/lib/api/browser";
import { deleteAttachment, downloadAttachment, uploadRequisitionFile } from "@/lib/api/attachment-actions";
import { formatDateTime } from "@/lib/utils/format";
import type { Attachment, AttachmentList } from "@/types/attachment";

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * Files on a record. With `uploadTo` (a requisition number) and the right
 * role, buyers can add their own files and remove them; a supplier's files
 * are kept as sent.
 */
export function AttachmentsPanel({
  list,
  uploadTo,
  canEdit,
  emptyText,
}: {
  list: AttachmentList;
  uploadTo?: string;
  canEdit: boolean;
  emptyText: string;
}) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(key: string, action: () => Promise<void>, refresh = true) {
    setBusy(key);
    setError(null);
    try {
      await action();
      if (refresh) router.refresh();
    } catch (caught) {
      setError(caught instanceof BrowserApiError ? caught.message : "That didn't work. Try again.");
    } finally {
      setBusy(null);
    }
  }

  function onPick(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || !uploadTo) return;
    if (file.size > list.maxUploadMb * 1024 * 1024) {
      setError(`Files can be up to ${list.maxUploadMb} MB.`);
      return;
    }
    void run("upload", async () => {
      await uploadRequisitionFile(uploadTo, file);
    });
  }

  const canUpload = Boolean(uploadTo) && canEdit && list.uploadsEnabled;

  return (
    <div className="space-y-3">
      {list.files.length === 0 ? (
        <p className="text-sm text-ink-tertiary">{emptyText}</p>
      ) : (
        <ul className="divide-y divide-border rounded-md border border-border">
          {list.files.map((file: Attachment) => (
            <li key={file.id} className="flex items-center gap-3 px-3 py-2">
              <FileText className="h-4 w-4 shrink-0 text-ink-tertiary" aria-hidden="true" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm text-ink-primary">{file.fileName}</p>
                <p className="text-xs text-ink-tertiary">
                  {formatBytes(file.sizeBytes)} · {file.uploadedVia === "SUPPLIER" ? "From the supplier" : "Added"}{" "}
                  {formatDateTime(file.createdAt)}
                </p>
              </div>
              <Button
                size="sm"
                variant="ghost"
                loading={busy === `download-${file.id}`}
                disabled={busy !== null}
                onClick={() => run(`download-${file.id}`, () => downloadAttachment(file.id), false)}
                aria-label={`Download ${file.fileName}`}
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
              </Button>
              {canEdit && file.uploadedVia === "BUYER" && (
                <Button
                  size="sm"
                  variant="ghost"
                  loading={busy === `delete-${file.id}`}
                  disabled={busy !== null}
                  onClick={() => run(`delete-${file.id}`, () => deleteAttachment(file.id))}
                  aria-label={`Remove ${file.fileName}`}
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}

      {uploadTo && canEdit && !list.uploadsEnabled && (
        <p className="text-xs text-ink-tertiary">File uploads aren&apos;t set up on this server yet.</p>
      )}
      {canUpload && (
        <div>
          <input
            ref={input}
            type="file"
            accept={list.accepted.join(",")}
            className="hidden"
            onChange={onPick}
            aria-label="Choose a file to attach"
          />
          <Button size="sm" variant="secondary" loading={busy === "upload"} disabled={busy !== null} onClick={() => input.current?.click()}>
            <Paperclip className="h-3.5 w-3.5" aria-hidden="true" /> Attach a file
          </Button>
          <p className="mt-1 text-xs text-ink-tertiary">
            {list.accepted.map((e) => e.replace(".", "").toUpperCase()).join(", ")} · up to {list.maxUploadMb} MB
          </p>
        </div>
      )}
      <FormError message={error} />
    </div>
  );
}
