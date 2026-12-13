from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.calculations.gst import split_gst
from app.calculations.pricing import compute_landed_cost
from app.calculations.risk import assess_quote_risk
from app.calculations.supplier_score import (
    SupplierScoreInput,
    compute_supplier_score,
    score_commercial,
    score_delivery,
    score_from_relative_price,
    score_quality,
)
from app.core.exceptions import ConflictError, NotFoundError
from app.models.quote import Quote as QuoteModel
from app.models.quote import QuoteValidationStatus
from app.models.requisition import Requisition
from app.schemas.common import Money
from app.schemas.quote import (
    ExtractedQuoteField,
    LandedCostBreakdown,
    Quote,
    QuoteCheck,
    QuoteComparisonData,
    QuoteComparisonRow,
    QuoteFieldConflict,
)
from app.services.audit_service import record_audit

TARGET_PAYMENT_DAYS = 45


def to_schema(q: QuoteModel, pr_number: str) -> Quote:
    return Quote(
        id=q.id,
        quote_reference=q.quote_reference,
        pr_id=q.requisition_id,
        pr_number=pr_number,
        supplier_id=q.supplier_id,
        supplier_name=q.supplier.name,
        source_document_name=q.source_document_name,
        unit_price=Money(currency=q.unit_price_currency, amount=q.unit_price_amount),
        quantity=q.quantity,
        freight=Money(currency=q.freight_currency, amount=q.freight_amount),
        tax_rate_percent=q.tax_rate_percent,
        lead_time_days=q.lead_time_days,
        payment_terms_days=q.payment_terms_days,
        validity_days=q.validity_days,
        extracted_fields=[ExtractedQuoteField.model_validate(f) for f in q.extracted_fields],
        conflicts=[QuoteFieldConflict.model_validate(f) for f in q.conflicts],
        validation_status=q.validation_status,
        received_at=q.received_at,
        submitted_via=q.submitted_via,
        submitted_by_name=q.submitted_by_name,
        hsn_code=q.hsn_code,
        supplier_gstin=q.supplier_gstin,
        supplier_state_code=q.supplier_state_code,
        delivery_state_code=q.delivery_state_code,
        remarks=q.remarks,
        checks=[QuoteCheck.model_validate(c) for c in (q.checks or [])],
        reviewed_at=q.reviewed_at,
        can_mark_reviewed=q.validation_status == QuoteValidationStatus.NEEDS_REVIEW,
    )


def landed_cost(q: QuoteModel) -> LandedCostBreakdown:
    """Landed cost, with the GST split when both states are known."""
    cost = compute_landed_cost(
        q.quantity, q.unit_price_amount, q.freight_amount, q.tax_rate_percent, q.unit_price_currency
    )
    split = split_gst(cost.tax_amount.amount, q.supplier_state_code, q.delivery_state_code)
    if split.kind is None:
        return cost
    currency = cost.tax_amount.currency
    return cost.model_copy(
        update={
            "gst_kind": split.kind,
            "cgst": Money(currency=currency, amount=split.cgst),
            "sgst": Money(currency=currency, amount=split.sgst),
            "igst": Money(currency=currency, amount=split.igst),
        }
    )


async def list_quotes(db: AsyncSession) -> list[Quote]:
    result = await db.execute(
        select(QuoteModel).options(selectinload(QuoteModel.supplier), selectinload(QuoteModel.requisition))
    )
    return [to_schema(q, q.requisition.pr_number) for q in result.scalars().all()]


async def get_quote_detail(db: AsyncSession, quote_reference: str) -> Quote:
    result = await db.execute(
        select(QuoteModel)
        .where(QuoteModel.quote_reference == quote_reference)
        .options(selectinload(QuoteModel.supplier), selectinload(QuoteModel.requisition))
    )
    quote = result.scalar_one_or_none()
    if quote is None:
        raise NotFoundError(f"Quote {quote_reference} not found", code="quote_not_found")
    return to_schema(quote, quote.requisition.pr_number)


async def get_quote_comparison(db: AsyncSession, pr_number: str) -> QuoteComparisonData | None:
    pr_result = await db.execute(select(Requisition).where(Requisition.pr_number == pr_number))
    pr = pr_result.scalar_one_or_none()
    if pr is None:
        raise NotFoundError(f"Requisition {pr_number} not found", code="requisition_not_found")

    quote_result = await db.execute(
        select(QuoteModel).where(QuoteModel.requisition_id == pr.id).options(selectinload(QuoteModel.supplier))
    )
    quotes = quote_result.scalars().all()
    if not quotes:
        return None

    lowest_price = min(q.unit_price_amount for q in quotes if q.unit_price_amount > 0)
    rows: list[QuoteComparisonRow] = []
    for q in quotes:
        supplier = q.supplier
        risk = assess_quote_risk(
            received_at=q.received_at,
            required_date=pr.required_date,
            lead_time_days=q.lead_time_days,
            supplier_risk_level=supplier.risk_level.value
            if hasattr(supplier.risk_level, "value")
            else supplier.risk_level,
            on_time_delivery_rate=supplier.on_time_delivery_rate,
            quality_acceptance_rate=supplier.quality_acceptance_rate,
            quote_valid=q.validation_status.value == "VALID"
            if hasattr(q.validation_status, "value")
            else q.validation_status == "VALID",
        )
        score = compute_supplier_score(
            SupplierScoreInput(
                price_score=score_from_relative_price(q.unit_price_amount, lowest_price),
                quality_score=score_quality(supplier.quality_acceptance_rate),
                delivery_score=score_delivery(supplier.on_time_delivery_rate),
                commercial_score=score_commercial(q.payment_terms_days, TARGET_PAYMENT_DAYS),
            )
        )
        rows.append(
            QuoteComparisonRow(
                quote=to_schema(q, pr_number),
                landed_cost=landed_cost(q),
                quality_acceptance_rate=supplier.quality_acceptance_rate or 0,
                on_time_delivery_rate=supplier.on_time_delivery_rate or 0,
                risk_level=risk.level,
                deterministic_score=score.overall,
                score_config_version=score.config_version,
                risk_score=risk.score,
                has_history=supplier.quality_acceptance_rate is not None
                or supplier.on_time_delivery_rate is not None,
            )
        )

    rows.sort(key=lambda row: (-row.deterministic_score, row.quote.supplier_name))
    return QuoteComparisonData(pr_id=pr.id, rows=rows, ai_interpretation=None, generated_at=datetime.now(UTC))


async def mark_reviewed(
    db: AsyncSession, quote_reference: str, *, organization_id: str, actor_user_id: str, note: str | None
) -> Quote:
    """The buyer has checked a quote that was sent for review (an unusual
    GST rate, a different quantity), so it can be approved."""
    result = await db.execute(
        select(QuoteModel)
        .where(QuoteModel.quote_reference == quote_reference)
        .options(selectinload(QuoteModel.supplier), selectinload(QuoteModel.requisition))
    )
    quote = result.scalar_one_or_none()
    if quote is None:
        raise NotFoundError(f"Quote {quote_reference} not found", code="quote_not_found")
    if quote.validation_status != QuoteValidationStatus.NEEDS_REVIEW:
        raise ConflictError(f"Quote {quote_reference} isn't waiting for review.", code="quote_not_in_review")
    quote.validation_status = QuoteValidationStatus.VALID
    quote.reviewed_by_id = actor_user_id
    quote.reviewed_at = datetime.now(UTC)
    await record_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="quote.reviewed",
        entity_type="quote",
        entity_id=quote_reference,
        details={
            "checks": [c.get("code") for c in (quote.checks or [])],
            "note": note.strip()[:500] if note and note.strip() else None,
        },
    )
    await db.commit()
    return to_schema(quote, quote.requisition.pr_number)
