from typing import Annotated

from fastapi import APIRouter, Header, Response, status

from app.api.deps import DbSession, OrgContext, require
from app.core.exceptions import NotFoundError
from app.core.permissions import Permission
from app.schemas.approval import ApprovalRecord, ApprovalRequest
from app.services import approval_service

router = APIRouter(prefix="/requisitions", tags=["approvals"])


@router.get("/{pr_number}/approval", response_model=ApprovalRecord, response_model_by_alias=True)
async def get_approval(pr_number: str, db: DbSession) -> ApprovalRecord:
    record = await approval_service.get_approval(db, pr_number)
    if record is None:
        raise NotFoundError(f"{pr_number} has not been approved yet", code="approval_not_found")
    return record


@router.post(
    "/{pr_number}/approval",
    response_model=ApprovalRecord,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"description": "Replay of an approval already recorded with the same idempotency key."},
        403: {"description": "The caller's role can't approve, or the total is above their approval limit."},
        409: {"description": "Already approved, not in an approvable state, or idempotency key reused."},
        422: {"description": "The supplier has no quote on this requisition."},
    },
)
async def approve_requisition(
    pr_number: str,
    body: ApprovalRequest,
    db: DbSession,
    ctx: Annotated[OrgContext, require(Permission.APPROVE)],
    response: Response,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=100)],
) -> ApprovalRecord:
    """Approve a supplier for the requisition and move it to APPROVED.

    Safe to retry: resending the same `Idempotency-Key` returns the original
    approval (HTTP 200) instead of recording a second one.
    """
    record, replayed = await approval_service.approve_requisition(
        db,
        pr_number,
        supplier_id=body.supplier_id,
        note=body.note,
        idempotency_key=idempotency_key,
        approver=ctx.membership,
    )
    if replayed:
        response.status_code = status.HTTP_200_OK
    return record
