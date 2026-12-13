"""Files on requisitions (the buyer's drawings) and on quotes (the supplier's documents)."""

from typing import Annotated

from fastapi import APIRouter, File, Request, Response, UploadFile, status
from sqlalchemy import select

from app.api.deps import DbSession, Sourcing
from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.models.quote import Quote
from app.schemas.attachment import Attachment, AttachmentLink, AttachmentList
from app.services import attachment_service, requisition_service
from app.services.audit_service import record_audit

router = APIRouter(tags=["attachments"])

UPLOAD_ERRORS = {
    413: {"description": "Larger than MAX_UPLOAD_MB (`file_too_large`)."},
    422: {"description": "Not an accepted file (`file_type_not_allowed`), empty, or too many files."},
    503: {"description": "File uploads aren't set up on this server (`uploads_disabled`)."},
}


def local_download_base(request: Request) -> str:
    """Where this API serves locally stored files (development only)."""
    return f"{str(request.base_url).rstrip('/')}{get_settings().api_v1_prefix}/files"


@router.get("/requisitions/{pr_number}/attachments", response_model=AttachmentList, response_model_by_alias=True)
async def list_requisition_files(pr_number: str, db: DbSession) -> AttachmentList:
    pr = await requisition_service.get_orm(db, pr_number)
    return attachment_service.file_list(
        await attachment_service.list_for(db, entity_type="requisition", entity_id=pr.id)
    )


@router.post(
    "/requisitions/{pr_number}/attachments",
    response_model=Attachment,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    summary="Attach a drawing or specification",
    responses=UPLOAD_ERRORS,
)
async def upload_requisition_file(
    pr_number: str, file: Annotated[UploadFile, File()], db: DbSession, ctx: Sourcing
) -> Attachment:
    """Suppliers on this requisition's RFQs can download it from their quote page."""
    pr = await requisition_service.get_orm(db, pr_number)
    attachment = await attachment_service.store(
        db,
        file,
        organization_id=ctx.organization_id,
        entity_type="requisition",
        entity_id=pr.id,
        limit=attachment_service.MAX_PER_REQUISITION,
        uploaded_via="BUYER",
        uploaded_by_id=ctx.user.id,
    )
    await record_audit(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="attachment.uploaded",
        entity_type="requisition",
        entity_id=pr.pr_number,
        details={"file": attachment.file_name, "bytes": attachment.size_bytes},
    )
    await db.commit()
    return attachment_service.to_schema(attachment)


@router.get("/quotes/{quote_reference}/attachments", response_model=AttachmentList, response_model_by_alias=True)
async def list_quote_files(quote_reference: str, db: DbSession) -> AttachmentList:
    """What the supplier uploaded with their quote."""
    quote = (await db.execute(select(Quote).where(Quote.quote_reference == quote_reference))).scalar_one_or_none()
    if quote is None:
        raise NotFoundError(f"Quote {quote_reference} not found", code="quote_not_found")
    rows = []
    if quote.rfq_recipient_id:
        rows = await attachment_service.list_for(db, entity_type="rfq_recipient", entity_id=quote.rfq_recipient_id)
    return attachment_service.file_list(rows)


@router.get("/attachments/{attachment_id}/download", response_model=AttachmentLink, response_model_by_alias=True)
async def download_file(attachment_id: str, db: DbSession, request: Request) -> AttachmentLink:
    """A link that works for five minutes."""
    attachment = await attachment_service.get(db, attachment_id)
    return attachment_service.download_link(attachment, local_download_base(request))


@router.delete(
    "/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={409: {"description": "A supplier's file, which is kept as sent (`attachment_locked`)."}},
)
async def delete_file(attachment_id: str, db: DbSession, ctx: Sourcing) -> Response:
    attachment = await attachment_service.get(db, attachment_id)
    if attachment.uploaded_via != "BUYER":
        raise ConflictError("Files a supplier sent are kept as they sent them.", code="attachment_locked")
    await record_audit(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="attachment.deleted",
        entity_type=attachment.entity_type,
        entity_id=attachment.entity_id,
        details={"file": attachment.file_name},
    )
    await attachment_service.remove(db, attachment)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
