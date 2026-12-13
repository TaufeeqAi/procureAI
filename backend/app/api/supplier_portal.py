"""
The supplier's quote page. No sign-in: the private link's token, sent in
the X-RFQ-Token header, is the only credential, and it opens one RFQ for
one supplier. Requests are limited per network.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Header, Request, Response, UploadFile

from app.api.attachments import UPLOAD_ERRORS, local_download_base
from app.api.deps import DbSession
from app.core.rate_limit import limit_supplier_links
from app.schemas.attachment import AttachmentLink
from app.schemas.rfq import SupplierDeclineInput, SupplierQuoteInput, SupplierRFQView
from app.services import supplier_portal_service

router = APIRouter(prefix="/supplier-quote", tags=["supplier quote page"], dependencies=[Depends(limit_supplier_links)])

Token = Annotated[str | None, Header(alias="X-RFQ-Token", description="The token from the supplier's link.")]

LINK_ERRORS = {
    404: {"description": "Unknown or altered link (`link_invalid`)."},
    410: {"description": "Replaced (`link_replaced`), expired (`link_expired`) or closed (`rfq_closed`)."},
}


def _private(response: Response) -> None:
    # The page shows one supplier's quote: never cache it or leak the URL.
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"


@router.get("", response_model=SupplierRFQView, response_model_by_alias=True, responses=LINK_ERRORS)
async def view_rfq(
    db: DbSession,
    response: Response,
    token: Token = None,
    preview: Annotated[
        bool, Header(alias="X-RFQ-Preview", description="The buyer checking the page: not recorded as opened.")
    ] = False,
) -> SupplierRFQView:
    """The RFQ as the supplier sees it, with their quote if they've sent one."""
    _private(response)
    return await supplier_portal_service.view(db, token, preview=preview)


@router.post(
    "",
    response_model=SupplierRFQView,
    response_model_by_alias=True,
    responses={
        **LINK_ERRORS,
        409: {"description": "Already quoted (`quote_already_submitted`) or declined (`rfq_declined`)."},
        422: {"description": "The privacy notice wasn't accepted (`consent_required`), or a field is invalid."},
    },
)
async def submit_quote(
    data: SupplierQuoteInput, db: DbSession, response: Response, token: Token = None
) -> SupplierRFQView:
    """Send a quote. One per link."""
    _private(response)
    return await supplier_portal_service.submit_quote(db, token, data)


@router.post(
    "/decline",
    response_model=SupplierRFQView,
    response_model_by_alias=True,
    responses={**LINK_ERRORS, 409: {"description": "Already quoted (`quote_already_submitted`)."}},
)
async def decline_rfq(
    data: SupplierDeclineInput, db: DbSession, response: Response, token: Token = None
) -> SupplierRFQView:
    """Tell the buyer you won't quote."""
    _private(response)
    return await supplier_portal_service.decline(db, token, data)


@router.post(
    "/attachments",
    response_model=SupplierRFQView,
    response_model_by_alias=True,
    responses={**LINK_ERRORS, **UPLOAD_ERRORS, 409: {"description": "The quote was already sent, or declined."}},
)
async def upload_file(
    file: Annotated[UploadFile, File()], db: DbSession, response: Response, token: Token = None
) -> SupplierRFQView:
    """Attach a document to the quote before sending it."""
    _private(response)
    return await supplier_portal_service.upload_file(db, token, file)


@router.delete(
    "/attachments/{attachment_id}",
    response_model=SupplierRFQView,
    response_model_by_alias=True,
    responses=LINK_ERRORS,
)
async def remove_file(attachment_id: str, db: DbSession, response: Response, token: Token = None) -> SupplierRFQView:
    _private(response)
    return await supplier_portal_service.remove_file(db, token, attachment_id)


@router.get(
    "/attachments/{attachment_id}/download",
    response_model=AttachmentLink,
    response_model_by_alias=True,
    responses=LINK_ERRORS,
)
async def download_file(
    attachment_id: str, db: DbSession, request: Request, response: Response, token: Token = None
) -> AttachmentLink:
    """The buyer's drawings, or the supplier's own files. Works for five minutes."""
    _private(response)
    return await supplier_portal_service.file_link(db, token, attachment_id, local_download_base(request))
