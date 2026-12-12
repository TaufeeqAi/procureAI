"""Shared test data builders."""

from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.quote import Quote
from app.models.requisition import Requisition
from app.models.supplier import Supplier
from app.schemas.ai import ProcurementRecommendation

PR_NUMBER = "PR-2026-00900"
PR_ID = "pr-fx-1"


def _supplier(supplier_id: str, name: str, *, quality: float, on_time: float) -> Supplier:
    return Supplier(
        id=supplier_id,
        code=supplier_id.upper(),
        name=name,
        approval_status="APPROVED",
        risk_level="LOW",
        categories=["Bearings"],
        on_time_delivery_rate=on_time,
        quality_acceptance_rate=quality,
        response_rate=0.9,
        average_unit_price_amount=100,
        average_unit_price_currency="INR",
        total_purchases=10,
        sample_size_transactions=10,
    )


def _quote(quote_id: str, supplier_id: str, *, unit_price: float, terms: int, status: str = "VALID") -> Quote:
    return Quote(
        id=quote_id,
        quote_reference=quote_id.upper(),
        requisition_id=PR_ID,
        supplier_id=supplier_id,
        source_document_name=f"{quote_id}.pdf",
        unit_price_amount=unit_price,
        unit_price_currency="INR",
        quantity=10,
        freight_amount=100,
        freight_currency="INR",
        tax_rate_percent=18,
        lead_time_days=5,
        payment_terms_days=terms,
        validity_days=30,
        extracted_fields=[],
        conflicts=[],
        validation_status=status,
        received_at=datetime.now(UTC),
    )


async def seed_sourcing_scenario(db: AsyncSession, *, status: str = "AWAITING_APPROVAL") -> None:
    """A requisition with three quoted suppliers.

    - sup-a: the deterministic winner (strong quality and delivery).
    - sup-b: cheaper but weaker history — a valid quote, approvable as an override.
    - sup-c: a quote that still needs review.
    - sup-d: approved supplier with no quote on this requisition.
    """
    db.add_all(
        [
            _supplier("sup-a", "Alpha Precision", quality=0.98, on_time=0.96),
            _supplier("sup-b", "Beta Industrial", quality=0.80, on_time=0.75),
            _supplier("sup-c", "Gamma Engineering", quality=0.85, on_time=0.80),
            _supplier("sup-d", "Delta Components", quality=0.90, on_time=0.90),
            Requisition(
                id=PR_ID,
                pr_number=PR_NUMBER,
                material_name="Bearing Housing",
                part_code="BH-1",
                quantity=10,
                unit="unit",
                drawing_revision_available=True,
                required_date=date(2026, 12, 31),
                requesting_department="Test",
                status=status,
                exceptions=[],
                created_at=datetime(2026, 9, 1, tzinfo=UTC),
                updated_at=datetime(2026, 9, 1, tzinfo=UTC),
                has_been_analyzed=False,
            ),
            _quote("q-a", "sup-a", unit_price=100, terms=45),
            _quote("q-b", "sup-b", unit_price=95, terms=30),
            _quote("q-c", "sup-c", unit_price=97, terms=30, status="NEEDS_REVIEW"),
        ]
    )
    await db.commit()


def make_recommendation(
    *, supplier_id: str = "sup-a", overall_score: float = 90.0, reasons: list[str] | None = None
) -> ProcurementRecommendation:
    dimension = {"value": 0.9, "label": "Dimension", "detail": "test"}
    return ProcurementRecommendation(
        id="ai-test",
        pr_id=PR_ID,
        supplier_id=supplier_id,
        supplier_name="Alpha Precision",
        confidence=0.9,
        confidence_band="HIGH",
        recommendation_state="READY",
        overall_score=overall_score,
        dimensions={
            "price": dimension,
            "quality": dimension,
            "delivery": dimension,
            "commercial_terms": dimension,
            "risk": dimension,
        },
        reasons=reasons or ["Grounded AI reason."],
        trade_off="Beta Industrial is cheaper but less reliable.",
        risks=[],
        evidence=[],
        policy_checks=[],
        alternatives=[],
        generated_at=datetime.now(UTC),
    )


def activity_event(agent: str, status: str, *, model: str | None = None, label: str | None = None) -> dict:
    return {
        "id": f"act-{agent}-{status}",
        "agent": agent,
        "label": label or agent.replace("_", " ").title(),
        "status": status,
        "detail": f"{agent} {status}",
        "model": model,
        "timestamp": datetime.now(UTC).isoformat(),
    }
