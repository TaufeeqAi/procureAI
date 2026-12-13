from fastapi import APIRouter, Query, status

from app.api.deps import DbSession, Sourcing
from app.schemas.requisition import (
    PRDetailData,
    PRTimelineData,
    RequirementValidation,
    RequisitionCreate,
    RequisitionUpdate,
)
from app.schemas.requisition import Requisition as RequisitionSchema
from app.services import requisition_service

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


@router.get("/{pr_number}", response_model=PRDetailData, response_model_by_alias=True)
async def get_requisition_detail(pr_number: str, db: DbSession) -> PRDetailData:
    return await requisition_service.get_requisition_detail(db, pr_number)


@router.get("/{pr_number}/requirement", response_model=RequirementValidation, response_model_by_alias=True)
async def get_requirement_validation(pr_number: str, db: DbSession) -> RequirementValidation:
    return await requisition_service.get_requirement_validation(db, pr_number)


@router.get("/{pr_number}/timeline", response_model=PRTimelineData, response_model_by_alias=True)
async def get_requisition_timeline(pr_number: str, db: DbSession) -> PRTimelineData:
    return await requisition_service.get_requisition_timeline(db, pr_number)
