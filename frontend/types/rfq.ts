import type { Attachment } from "@/types/attachment";
import type { ISODate, ISODateTime, Money } from "@/types/common";

export type RFQRecipientStatus =
  | "SENT"
  | "DELIVERED"
  | "OPENED"
  | "RESPONDED"
  | "PARTIAL"
  | "NO_RESPONSE"
  | "ESCALATED"
  | "DECLINED";

/** EMAIL once an email went out; LINK when the buyer shares the link. */
export type DeliveryChannel = "EMAIL" | "WHATSAPP" | "LINK";

export interface RFQRecipient {
  supplierId: string;
  supplierName: string;
  status: RFQRecipientStatus;
  sentAt?: ISODateTime;
  respondedAt?: ISODateTime;
  remindersSent: number;
  contactName?: string | null;
  contactEmail?: string | null;
  contactPhone?: string | null;
  deliveryChannel?: DeliveryChannel | null;
  deliveryStatus?: string | null;
  deliveryError?: string | null;
  openedAt?: ISODateTime | null;
  declinedAt?: ISODateTime | null;
  declineReason?: string | null;
  lastRemindedAt?: ISODateTime | null;
  linkExpiresAt?: ISODateTime | null;
  quoteReference?: string | null;
}

export interface RFQ {
  id: string;
  rfqNumber: string;
  prId: string;
  prNumber: string;
  materialName: string;
  dueDate: ISODateTime;
  recipients: RFQRecipient[];
  createdAt: ISODateTime;
  notes?: string | null;
}

export interface RFQInput {
  recipients: { supplierId: string; contactId?: string | null }[];
  dueDate: ISODateTime;
  notes?: string | null;
}

/** EMAILED: on its way. EMAIL_FAILED or SHARE: the buyer sends it themselves. */
export type LinkDelivery = "EMAILED" | "EMAIL_FAILED" | "SHARE";

/** A supplier's private link. Returned only when made: the server keeps a hash. */
export interface SupplierLink {
  supplierId: string;
  supplierName: string;
  contactName?: string | null;
  email?: string | null;
  phone?: string | null;
  url: string;
  expiresAt: ISODateTime;
  delivery: LinkDelivery;
  message?: string | null;
}

export interface RFQSendResult {
  rfq: RFQ;
  links: SupplierLink[];
  /** A repeat of an earlier request: links aren't returned again. */
  replayed: boolean;
}

export interface ReminderResult {
  link: SupplierLink;
  recipient: RFQRecipient;
}

// --- The supplier's quote page -------------------------------------------------

export type SupplierRFQState = "OPEN" | "SUBMITTED" | "DECLINED";

export interface SupplierSubmittedQuote {
  quoteReference: string;
  unitPrice: Money;
  quantity: number;
  freight: Money;
  gstRatePercent: number;
  hsnCode?: string | null;
  leadTimeDays: number;
  paymentTermsDays: number;
  validityDays: number;
  remarks?: string | null;
  submittedAt: ISODateTime;
  submittedByName?: string | null;
}

export interface SupplierRFQView {
  buyerCompany: string;
  rfqNumber: string;
  supplierName: string;
  materialName: string;
  partCode?: string | null;
  quantity: number;
  unit: string;
  requiredDate: ISODate;
  deliveryState?: string | null;
  drawingReference?: string | null;
  notes?: string | null;
  dueDate: ISODateTime;
  state: SupplierRFQState;
  submittedQuote?: SupplierSubmittedQuote | null;
  declinedReason?: string | null;
  privacyNotice: { version: string; text: string };
  contactName?: string | null;
  uploadsEnabled?: boolean;
  /** The buyer's drawings and specifications. */
  drawings?: Attachment[];
  /** What the supplier has attached to their quote. */
  files?: Attachment[];
  maxUploadMb?: number;
  acceptedFiles?: string[];
}

export interface SupplierQuoteInput {
  contactName: string;
  contactEmail?: string | null;
  unitPrice: number;
  quantity: number;
  freight: number;
  hsnCode: string;
  gstRatePercent: number;
  leadTimeDays: number;
  paymentTermsDays: number;
  validityDays: number;
  supplierGstin?: string | null;
  remarks?: string | null;
  acceptPrivacyNotice: boolean;
  noticeVersion: string;
}

export type MessageSender = "BUYER" | "SUPPLIER" | "AI_DRAFT";

export interface CommunicationMessage {
  id: string;
  sender: MessageSender;
  body: string;
  sentAt: ISODateTime;
  /** Present when sender === "AI_DRAFT" and the message has not yet been
   *  sent — an unsent AI draft must never render identically to a sent
   *  message. */
  requiresApproval?: boolean;
}

export type ExtractedFieldStatus = "MATCHED" | "CONFLICT" | "MISSING";

export interface ExtractedResponseField {
  field: "quantity" | "unitPrice" | "deliveryDate" | "paymentTerms" | "freightTerms";
  label: string;
  value: string;
  status: ExtractedFieldStatus;
}

export type ResponseCompleteness = "COMPLETE" | "PARTIAL" | "AWAITING";

export interface SupplierResponseThread {
  supplierId: string;
  supplierName: string;
  rfqId: string;
  messages: CommunicationMessage[];
  extractedFields: ExtractedResponseField[];
  completeness: ResponseCompleteness;
}
