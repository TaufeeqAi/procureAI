import type { ISODateTime } from "@/types/common";

export interface Attachment {
  id: string;
  fileName: string;
  contentType: string;
  sizeBytes: number;
  uploadedVia: "BUYER" | "SUPPLIER";
  createdAt: ISODateTime;
}

export interface AttachmentList {
  /** False when the server has no file storage set up. */
  uploadsEnabled: boolean;
  maxUploadMb: number;
  /** Accepted extensions, e.g. ".pdf". */
  accepted: string[];
  files: Attachment[];
}

/** A download link that works for a few minutes. */
export interface AttachmentLink {
  url: string;
  expiresAt: ISODateTime;
}
