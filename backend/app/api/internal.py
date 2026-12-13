"""
Endpoints for scheduled jobs, not people. Each call must carry
CRON_SECRET in the X-Cron-Secret header; without CRON_SECRET set they
answer 404, as if they didn't exist.
"""

import hmac
from typing import Annotated

from fastapi import APIRouter, Header
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import DbSession
from app.core.config import get_settings
from app.core.exceptions import NotAuthenticatedError, NotFoundError
from app.schemas.common import CamelModel
from app.services.reminder_service import run_due_reminders

router = APIRouter(prefix="/internal", tags=["scheduled jobs"], include_in_schema=False)


class ReminderRunResult(CamelModel):
    reminders_sent: int
    reminders_failed: int
    marked_no_response: int
    companies: int
    email_enabled: bool


def _check_secret(given: str | None) -> None:
    expected = get_settings().cron_secret
    if not expected:
        raise NotFoundError("Not found.", code="not_found")
    if not given or not hmac.compare_digest(given.encode(), expected.encode()):
        raise NotAuthenticatedError("A valid X-Cron-Secret header is required.", code="cron_secret_invalid")


@router.post("/reminders/run", response_model=ReminderRunResult, response_model_by_alias=True)
async def run_reminders(
    db: DbSession,
    cron_secret: Annotated[str | None, Header(alias="X-Cron-Secret")] = None,
) -> ReminderRunResult:
    """Email due reminders and mark suppliers who missed a deadline."""
    _check_secret(cron_secret)
    # Each company gets its own session; they share this request's engine.
    sessions = async_sessionmaker(bind=db.bind, class_=AsyncSession, expire_on_commit=False, autoflush=False)
    run = await run_due_reminders(sessions)
    return ReminderRunResult(
        reminders_sent=run.reminders_sent,
        reminders_failed=run.reminders_failed,
        marked_no_response=run.marked_no_response,
        companies=run.companies,
        email_enabled=run.email_enabled,
    )
