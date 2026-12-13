"""Recording the buyer's procurement decision.

Approval is the first write path in the API, so it implements the
unsafe-mutation contract from docs/architecture/state-machines.md in full:
a client-generated idempotency key, explicit state checks, and a single
immutable record per requisition.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.calculations.pricing import compute_landed_cost
from app.core.exceptions import AppError, ConflictError, NotFoundError, PolicyViolationError
from app.models.approval import ProcurementApproval
from app.models.organization import OrganizationMembership
from app.models.quote import Quote, QuoteValidationStatus
from app.models.requisition import PRStatus, Requisition
from app.models.sourcing import SourcingEvent
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.approval import ApprovalRecord
from app.schemas.common import Money
from app.services.audit_service import record_audit
from app.services.intelligence_service import build_procurement_truth

APPROVABLE_STATES = frozenset({PRStatus.ANALYSIS_READY, PRStatus.AWAITING_APPROVAL})


class InvalidApprovalError(AppError):
    status_code = 422
    code = "invalid_approval"


def _status_value(status: PRStatus | str) -> str:
    return status.value if hasattr(status, "value") else str(status)


async def _to_record(db: AsyncSession, approval: ProcurementApproval, requisition: Requisition) -> ApprovalRecord:
    supplier = await db.get(Supplier, approval.supplier_id)
    approver = await db.get(User, approval.approved_by_id) if approval.approved_by_id else None
    total = (
        Money(currency=approval.total_value_currency or "INR", amount=approval.total_value_amount)
        if approval.total_value_amount is not None
        else None
    )
    return ApprovalRecord(
        id=approval.id,
        pr_number=requisition.pr_number,
        supplier_id=approval.supplier_id,
        supplier_name=supplier.name if supplier else approval.supplier_id,
        recommended_supplier_id=approval.recommended_supplier_id,
        overrides_recommendation=approval.overrides_recommendation,
        note=approval.note,
        total_value=total,
        approved_by_id=approval.approved_by_id,
        approved_by_name=approver.name if approver else None,
        approved_at=approval.approved_at,
        requisition_status=_status_value(requisition.status),
    )


async def _load_requisition(db: AsyncSession, pr_number: str) -> Requisition:
    requisition = (
        await db.execute(select(Requisition).where(Requisition.pr_number == pr_number))
    ).scalar_one_or_none()
    if requisition is None:
        raise NotFoundError(f"Requisition {pr_number} not found", code="requisition_not_found")
    return requisition


async def _replay(db: AsyncSession, pr_number: str, supplier_id: str, idempotency_key: str) -> ApprovalRecord | None:
    """Return the original approval for a repeated idempotency key."""
    existing = (
        await db.execute(select(ProcurementApproval).where(ProcurementApproval.idempotency_key == idempotency_key))
    ).scalar_one_or_none()
    if existing is None:
        return None
    requisition = await db.get(Requisition, existing.requisition_id)
    if requisition is None or requisition.pr_number != pr_number or existing.supplier_id != supplier_id:
        raise ConflictError(
            "This idempotency key was already used for a different approval.", code="idempotency_key_reused"
        )
    return await _to_record(db, existing, requisition)


async def get_approval(db: AsyncSession, pr_number: str) -> ApprovalRecord | None:
    requisition = await _load_requisition(db, pr_number)
    approval = (
        await db.execute(select(ProcurementApproval).where(ProcurementApproval.requisition_id == requisition.id))
    ).scalar_one_or_none()
    return await _to_record(db, approval, requisition) if approval else None


def _check_approval_limit(approver: OrganizationMembership, total: Money) -> None:
    """An approver may approve up to their limit, in the limit's currency.
    No limit means any amount."""
    limit = approver.approval_limit_amount
    if limit is None:
        return
    currency = approver.approval_limit_currency or "INR"
    if total.currency != currency:
        raise PolicyViolationError(
            f"Your approval limit is in {currency} and this purchase is in {total.currency}. "
            "Ask an admin to approve it.",
            code="approval_limit_currency",
        )
    if total.amount > limit:
        raise PolicyViolationError(
            f"This purchase ({total.currency} {total.amount:,.2f}) is above your approval limit "
            f"({currency} {limit:,.2f}). Ask someone with a higher limit to approve it.",
            code="approval_limit_exceeded",
        )


async def approve_requisition(
    db: AsyncSession,
    pr_number: str,
    *,
    supplier_id: str,
    note: str,
    idempotency_key: str,
    approver: OrganizationMembership,
) -> tuple[ApprovalRecord, bool]:
    """Approve `supplier_id` for the requisition, as `approver`.

    Returns `(record, replayed)`: `replayed` is True when the same
    idempotency key was already processed and the original record is
    returned unchanged.
    """
    replay = await _replay(db, pr_number, supplier_id, idempotency_key)
    if replay is not None:
        return replay, True

    requisition = await _load_requisition(db, pr_number)

    already = (
        await db.execute(select(ProcurementApproval).where(ProcurementApproval.requisition_id == requisition.id))
    ).scalar_one_or_none()
    if already is not None:
        raise ConflictError(f"{pr_number} has already been approved.", code="already_approved")

    if requisition.status not in APPROVABLE_STATES:
        raise ConflictError(
            f"{pr_number} is {_status_value(requisition.status)} and cannot be approved.",
            code="invalid_requisition_state",
        )

    truth = await build_procurement_truth(db, pr_number)
    candidate = next((item for item in truth.suppliers if item.supplier_id == supplier_id), None)
    if candidate is None:
        raise InvalidApprovalError(
            f"Supplier {supplier_id} has no quote on {pr_number}.", code="supplier_not_quoted"
        )

    quote = (
        await db.execute(
            select(Quote).where(Quote.requisition_id == requisition.id, Quote.supplier_id == supplier_id)
        )
    ).scalars().first()
    if quote is None or quote.validation_status != QuoteValidationStatus.VALID:
        raise PolicyViolationError(
            "The selected supplier's quote needs review before it can be approved.", code="quote_not_valid"
        )

    landed = compute_landed_cost(
        quote.quantity, quote.unit_price_amount, quote.freight_amount, quote.tax_rate_percent, quote.unit_price_currency
    )
    _check_approval_limit(approver, landed.total)
    recommended = truth.recommendation.supplier_id if truth.recommendation else None

    approval = ProcurementApproval(
        requisition_id=requisition.id,
        supplier_id=supplier_id,
        recommended_supplier_id=recommended,
        overrides_recommendation=recommended is not None and recommended != supplier_id,
        note=note.strip(),
        total_value_amount=landed.total.amount,
        total_value_currency=landed.total.currency,
        idempotency_key=idempotency_key,
        approved_by_id=approver.user_id,
        approved_at=datetime.now(UTC),
    )
    db.add(approval)
    requisition.status = PRStatus.APPROVED
    await db.execute(
        update(SourcingEvent)
        .where(SourcingEvent.requisition_id == requisition.id)
        .values(awarded_supplier_id=supplier_id, awarded_at=approval.approved_at)
    )
    await record_audit(
        db,
        organization_id=requisition.organization_id,
        actor_user_id=approver.user_id,
        action="requisition.approved",
        entity_type="requisition",
        entity_id=requisition.id,
        details={
            "pr_number": pr_number,
            "supplier_id": supplier_id,
            "total": {"currency": landed.total.currency, "amount": landed.total.amount},
            "overrides_recommendation": approval.overrides_recommendation,
        },
    )

    try:
        await db.commit()
    except IntegrityError:
        # A concurrent submission won the race: same key → replay it,
        # otherwise the requisition was approved by someone else.
        await db.rollback()
        replay = await _replay(db, pr_number, supplier_id, idempotency_key)
        if replay is not None:
            return replay, True
        raise ConflictError(f"{pr_number} has already been approved.", code="already_approved") from None

    return await _to_record(db, approval, requisition), False
