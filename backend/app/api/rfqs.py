from fastapi import APIRouter

from app.api.deps import DbSession, Sourcing
from app.schemas.rfq import RFQ, ReminderResult, SupplierLink
from app.services import rfq_send_service, rfq_service

router = APIRouter(prefix="/rfqs", tags=["rfqs"])


@router.get("", response_model=list[RFQ], response_model_by_alias=True)
async def list_rfqs(db: DbSession) -> list[RFQ]:
    return await rfq_service.list_rfqs(db)


@router.get("/{rfq_number}", response_model=RFQ, response_model_by_alias=True)
async def get_rfq_detail(rfq_number: str, db: DbSession) -> RFQ:
    return await rfq_service.get_rfq_detail(db, rfq_number)


@router.post(
    "/{rfq_number}/recipients/{supplier_id}/link",
    response_model=SupplierLink,
    response_model_by_alias=True,
    summary="Make a new link for a supplier",
)
async def new_link(rfq_number: str, supplier_id: str, db: DbSession, ctx: Sourcing) -> SupplierLink:
    """For the buyer to share by hand. The supplier's previous link stops
    working. Lasts until the RFQ's deadline, and at least three days."""
    return await rfq_send_service.new_link(
        db,
        rfq_number=rfq_number,
        supplier_id=supplier_id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
    )


@router.post(
    "/{rfq_number}/recipients/{supplier_id}/remind",
    response_model=ReminderResult,
    response_model_by_alias=True,
    summary="Email a supplier a reminder",
    responses={
        409: {
            "description": "Already answered (`already_answered`), no email address (`reminder_needs_email`), "
            "or email isn't available (`email_disabled`, `reminder_unavailable`)."
        }
    },
)
async def send_reminder(rfq_number: str, supplier_id: str, db: DbSession, ctx: Sourcing) -> ReminderResult:
    """Emails a fresh link; the previous one stops working."""
    return await rfq_send_service.send_reminder(
        db, rfq_number=rfq_number, supplier_id=supplier_id, organization=ctx.organization, actor=ctx.user
    )
