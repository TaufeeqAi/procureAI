"""
The supplier's quote page. No sign-in: the private link's token, sent in
the X-RFQ-Token header, is the only credential, and it opens one RFQ for
one supplier. Requests are limited per network.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response

from app.api.deps import DbSession
from app.core.rate_limit import limit_supplier_links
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
