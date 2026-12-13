from typing import Annotated

from fastapi import APIRouter, Header, Query, Response, status

from app.api.deps import DbSession, Sourcing
from app.schemas.requisition import (
    PRDetailData,
    PRTimelineData,
    RequirementValidation,
    RequisitionCreate,
    RequisitionUpdate,
)
from app.schemas.requisition import Requisition as RequisitionSchema
from app.schemas.rfq import RFQCreate, RFQSendResult
from app.services import requisition_service, rfq_send_service

router = APIRouter(prefix="/requisitions", tags=["requisitions"])


@router.get("", response_model=list[RequisitionSchema], response_model_by_alias=True)
async def list_requisitions(
    db: DbSession,
    filter: str | None = Query(default=None, pattern="^(awaiting-supplier|awaiting-decision|exceptions)$"),
) -> list[RequisitionSchema]:
    return await requisition_service.list_requisitions(db, status_filter=filter)


@router.post(
    "",
    response_model=RequisitionSchema,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    summary="Create a requisition",
)
async def create_requisition(data: RequisitionCreate, db: DbSession, ctx: Sourcing) -> RequisitionSchema:
    """Numbered PR-<year>-<sequence> within the company. Its delivery state
    defaults to the company's."""
    return await requisition_service.create_requisition(
        db, data=data, organization=ctx.organization, actor_user_id=ctx.user.id
    )


@router.patch(
    "/{pr_number}",
    response_model=RequisitionSchema,
    response_model_by_alias=True,
    summary="Edit a requisition",
    responses={409: {"description": "An RFQ has already been sent (`requisition_locked`)."}},
)
async def update_requisition(
    pr_number: str, data: RequisitionUpdate, db: DbSession, ctx: Sourcing
) -> RequisitionSchema:
    return await requisition_service.update_requisition(
        db, pr_number=pr_number, data=data, organization_id=ctx.organization_id, actor_user_id=ctx.user.id
    )


@router.post(
    "/{pr_number}/rfqs",
    response_model=RFQSendResult,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    summary="Send an RFQ to suppliers",
    responses={
        200: {"description": "Repeats an earlier request with the same Idempotency-Key; links aren't returned again."},
        409: {
            "description": "The requisition can't be sourced yet (`requirement_incomplete`, "
            "`requisition_not_sourceable`), or the key was used for another requisition (`idempotency_key_reused`)."
        },
    },
)
async def send_rfq(
    pr_number: str,
    data: RFQCreate,
    db: DbSession,
    ctx: Sourcing,
    response: Response,
    idempotency_key: Annotated[
        str | None,
        Header(
            alias="Idempotency-Key",
            min_length=8,
            max_length=100,
            pattern=r"^[A-Za-z0-9_.:-]+$",
            description="Any unique value; sending the same request again with it returns the first result.",
        ),
    ] = None,
) -> RFQSendResult:
    """Creates the RFQ, makes each supplier a private link and emails the
    suppliers with an address. Links are returned once, so the buyer can
    share the rest by hand (WhatsApp, for example)."""
    result, created = await rfq_send_service.create_and_send(
        db,
        pr_number=pr_number,
        data=data,
        idempotency_key=idempotency_key,
        organization=ctx.organization,
        actor=ctx.user,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/{pr_number}", response_model=PRDetailData, response_model_by_alias=True)
async def get_requisition_detail(pr_number: str, db: DbSession) -> PRDetailData:
    return await requisition_service.get_requisition_detail(db, pr_number)


@router.get("/{pr_number}/requirement", response_model=RequirementValidation, response_model_by_alias=True)
async def get_requirement_validation(pr_number: str, db: DbSession) -> RequirementValidation:
    return await requisition_service.get_requirement_validation(db, pr_number)


@router.get("/{pr_number}/timeline", response_model=PRTimelineData, response_model_by_alias=True)
async def get_requisition_timeline(pr_number: str, db: DbSession) -> PRTimelineData:
    return await requisition_service.get_requisition_timeline(db, pr_number)
