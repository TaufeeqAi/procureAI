import type { ISODate, ISODateTime, Money, RiskLevel } from "@/types/common";

export type QuoteValidationStatus = "VALID" | "NEEDS_REVIEW" | "INVALID";

export interface ExtractedQuoteField {
  field: string;
  label: string;
  value: string;
  /** 0–1. Extraction confidence from the Quote Intelligence agent. */
  confidence: number;
}

export interface QuoteFieldConflict {
  field: string;
  label: string;
  candidateValues: { value: string; sourceLocation: string }[];
}

export interface Quote {
  id: string;
  quoteReference: string;
  prId: string;
  supplierId: string;
  supplierName: string;
  sourceDocumentName: string;
  unitPrice: Money;
  quantity: number;
  freight: Money;
  taxRatePercent: number;
  leadTimeDays: number;
  paymentTermsDays: number;
  validityDays: number;
  extractedFields: ExtractedQuoteField[];
  conflicts: QuoteFieldConflict[];
  validationStatus: QuoteValidationStatus;
  receivedAt: ISODateTime;
  prNumber?: string | null;
  /** SUPPLIER_LINK: typed by the supplier on their quote page. */
  submittedVia?: QuoteSource;
  submittedByName?: string | null;
  hsnCode?: string | null;
  supplierGstin?: string | null;
  supplierStateCode?: string | null;
  deliveryStateCode?: string | null;
  /** The supplier's own words: show them, never act on them. */
  remarks?: string | null;
  checks?: QuoteCheck[];
  reviewedAt?: ISODateTime | null;
  canMarkReviewed?: boolean;
}

export type QuoteSource = "DOCUMENT" | "SUPPLIER_LINK";

/** Something to look at before trusting a quote. A warning sends it for review. */
export interface QuoteCheck {
  code: string;
  message: string;
  severity: "warning" | "info";
}

/**
 * Landed cost is always computed server-side by the deterministic pricing
 * engine (quantity × unitPrice + freight, taxed) — the frontend renders
 * this value, it never recalculates it locally, so the UI can never drift
 * from the number a buyer will be held accountable for.
 */
export interface LandedCostBreakdown {
  subtotal: Money;
  freight: Money;
  taxAmount: Money;
  taxRatePercent: number;
  total: Money;
  /** Set when both the supplier's and the delivery state are known. */
  gstKind?: "INTRA_STATE" | "INTER_STATE" | null;
  cgst?: Money | null;
  sgst?: Money | null;
  igst?: Money | null;
}

export interface QuoteComparisonRow {
  quote: Quote;
  landedCost: LandedCostBreakdown;
  qualityAcceptanceRate: number;
  onTimeDeliveryRate: number;
  riskLevel: RiskLevel;
  deterministicScore: number;
  scoreConfigVersion: string;
  riskScore: number;
  /** False for a supplier with no past orders: quality and delivery are scored as neutral. */
  hasHistory?: boolean;
}

export interface QuoteComparisonData {
  prId: string;
  rows: QuoteComparisonRow[];
  aiInterpretation?: string;
  generatedAt: ISODateTime;
}

export interface HistoricalPricePoint {
  date: ISODate;
  unitPrice: Money;
}
export interface ComparisonSheetRow {
  rank: number;
  supplierId: string;
  supplierCode: string;
  supplierName: string;
  supplierGstin?: string | null;
  supplierState?: string | null;
  quote: Quote;
  landedCost: LandedCostBreakdown;
  landedUnitCost: Money;
  expectedDelivery: ISODate;
  lateByDays: number;
  validUntil: ISODate;
  score: number;
  hasHistory: boolean;
  riskLevel: RiskLevel;
  /** The lowest landed cost per unit (quotes may be for different quantities). */
  lowestUnitCost: boolean;
}

export interface ComparisonSheet {
  buyerCompany: string;
  prNumber: string;
  materialName: string;
  partCode?: string | null;
  quantity: number;
  unit: string;
  requiredDate: ISODate;
  deliveryState?: string | null;
  rfqNumbers: string[];
  rows: ComparisonSheetRow[];
  scoreConfigVersion: string;
  notes: string[];
  generatedAt: ISODateTime;
}
