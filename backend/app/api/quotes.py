from fastapi import APIRouter

from app.api.deps import DbSession, Sourcing
from app.schemas.quote import Quote, QuoteReviewInput
from app.services import quote_service

router = APIRouter(prefix="/quotes", tags=["quotes"])


@router.get("", response_model=list[Quote], response_model_by_alias=True)
async def list_quotes(db: DbSession) -> list[Quote]:
    return await quote_service.list_quotes(db)


@router.get("/{quote_reference}", response_model=Quote, response_model_by_alias=True)
async def get_quote_detail(quote_reference: str, db: DbSession) -> Quote:
    return await quote_service.get_quote_detail(db, quote_reference)


@router.post(
    "/{quote_reference}/review",
    response_model=Quote,
    response_model_by_alias=True,
    summary="Mark a quote as reviewed",
    responses={409: {"description": "The quote isn't waiting for review (`quote_not_in_review`)."}},
)
async def mark_reviewed(quote_reference: str, data: QuoteReviewInput, db: DbSession, ctx: Sourcing) -> Quote:
    """After checking what was flagged (an unusual GST rate, a different
    quantity), so the quote can be approved."""
    return await quote_service.mark_reviewed(
        db, quote_reference, organization_id=ctx.organization_id, actor_user_id=ctx.user.id, note=data.note
    )
