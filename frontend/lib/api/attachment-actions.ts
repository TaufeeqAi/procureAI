/** Browser-side file actions for buyers. */

import { browserRequest, browserUpload } from "@/lib/api/browser";
import type { Attachment, AttachmentLink } from "@/types/attachment";

const segment = encodeURIComponent;

export function uploadRequisitionFile(prNumber: string, file: File): Promise<Attachment> {
  const form = new FormData();
  form.append("file", file);
  return browserUpload(`/requisitions/${segment(prNumber)}/attachments`, form);
}

export function deleteAttachment(id: string): Promise<void> {
  return browserRequest(`/attachments/${segment(id)}`, { method: "DELETE" });
}

/** Starts the download: the link is sent as an attachment, so the page stays put. */
export async function downloadAttachment(id: string): Promise<void> {
  const link = await browserRequest<AttachmentLink>(`/attachments/${segment(id)}/download`);
  window.location.assign(link.url);
}
