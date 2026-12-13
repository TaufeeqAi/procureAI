from datetime import date, datetime
from typing import Literal

from app.schemas.common import CamelModel, Money, RiskLevel

QuoteValidationStatus = Literal["VALID", "NEEDS_REVIEW", "INVALID"]


class ExtractedQuoteField(CamelModel):
    field: str
    label: str
    value: str
    confidence: float


class QuoteFieldConflictCandidate(CamelModel):
    value: str
    source_location: str


class QuoteFieldConflict(CamelModel):
    field: str
    label: str
    candidate_values: list[QuoteFieldConflictCandidate]


QuoteSource = Literal["DOCUMENT", "SUPPLIER_LINK"]
GstKind = Literal["INTRA_STATE", "INTER_STATE"]


class QuoteCheck(CamelModel):
    """Something to look at before trusting a quote (app/calculations/gst.py).
    A "warning" sends the quote for review; "info" is only shown."""

    code: str
    message: str
    severity: Literal["warning", "info"]


class Quote(CamelModel):
    id: str
    quote_reference: str
    pr_id: str
    supplier_id: str
    supplier_name: str
    source_document_name: str
    unit_price: Money
    quantity: int
    freight: Money
    tax_rate_percent: float
    lead_time_days: int
    payment_terms_days: int
    validity_days: int
    extracted_fields: list[ExtractedQuoteField]
    conflicts: list[QuoteFieldConflict]
    validation_status: QuoteValidationStatus
    received_at: datetime
    pr_number: str | None = None
    submitted_via: QuoteSource = "DOCUMENT"
    submitted_by_name: str | None = None
    hsn_code: str | None = None
    supplier_gstin: str | None = None
    supplier_state_code: str | None = None
    delivery_state_code: str | None = None
    # The supplier's own words: show them, never act on them.
    remarks: str | None = None
    checks: list[QuoteCheck] = []
    reviewed_at: datetime | None = None
    can_mark_reviewed: bool = False


class LandedCostBreakdown(CamelModel):
    """Always computed by app/calculations/pricing.py — never a value
    read straight off a database column — mirroring how the frontend's
    lib/utils/pricing.ts is the one place this formula exists there too.
    See app/models/quote.py for why this is never persisted on a Quote."""

    subtotal: Money
    freight: Money
    tax_amount: Money
    tax_rate_percent: float
    total: Money
    # How the tax divides, when both the supplier's and the delivery state
    # are known: CGST + SGST within a state, IGST between states.
    gst_kind: GstKind | None = None
    cgst: Money | None = None
    sgst: Money | None = None
    igst: Money | None = None


class QuoteComparisonRow(CamelModel):
    quote: Quote
    landed_cost: LandedCostBreakdown
    quality_acceptance_rate: float
    on_time_delivery_rate: float
    risk_level: RiskLevel
    deterministic_score: float
    score_config_version: str
    risk_score: float
    # False for a supplier with no purchase history: quality and delivery
    # are scored as neutral, not measured.
    has_history: bool = True


class QuoteComparisonData(CamelModel):
    pr_id: str
    rows: list[QuoteComparisonRow]
    ai_interpretation: str | None = None
    generated_at: datetime


class HistoricalPricePoint(CamelModel):
    date: date
    unit_price: Money



class QuoteReviewInput(CamelModel):
    note: str | None = None


class ComparisonSheetRow(CamelModel):
    rank: int
    supplier_id: str
    supplier_code: str
    supplier_name: str
    supplier_gstin: str | None = None
    supplier_state: str | None = None
    quote: Quote
    landed_cost: LandedCostBreakdown
    landed_unit_cost: Money
    expected_delivery: date
    late_by_days: int
    valid_until: date
    score: float
    has_history: bool
    risk_level: RiskLevel
    # The lowest landed cost per unit (quotes may be for different quantities).
    lowest_unit_cost: bool


class ComparisonSheet(CamelModel):
    """A comparative statement: every quote on a requisition side by side,
    with GST split and landed cost, ranked by the deterministic score."""

    buyer_company: str
    pr_number: str
    material_name: str
    part_code: str | None = None
    quantity: int
    unit: str
    required_date: date
    delivery_state: str | None = None
    rfq_numbers: list[str]
    rows: list[ComparisonSheetRow]
    score_config_version: str
    notes: list[str]
    generated_at: datetime
