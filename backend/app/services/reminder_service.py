"""
The scheduled reminder job, run by a timer outside the app (a GitHub
Actions schedule calling POST /internal/reminders/run).

It finds RFQs across every company with a deadline in the next two days
and emails each supplier who hasn't answered a reminder with a fresh link
(at most two, a day apart; see rfq_send_service.recipients_needing_reminder).
Suppliers who still haven't answered once a deadline passes are marked
NO_RESPONSE. Each company is handled in its own session scoped to it, so
row-level security applies as in any request.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import AppError
from app.core.tenancy import set_session_organization
from app.models.organization import Organization
from app.models.rfq import RFQ, RFQRecipient, RFQRecipientStatus
from app.services import rfq_send_service
from app.services.email_service import email_enabled

logger = logging.getLogger(__name__)

REMIND_WITHIN = timedelta(days=2)
# Bounds one run's work; the next run picks up the rest.
MAX_RFQS_PER_RUN = 200
WAITING = (RFQRecipientStatus.SENT, RFQRecipientStatus.DELIVERED, RFQRecipientStatus.OPENED)


@dataclass
class ReminderRun:
    reminders_sent: int = 0
    reminders_failed: int = 0
    marked_no_response: int = 0
    companies: int = 0
    email_enabled: bool = True


async def _due_by_company(db: AsyncSession, now: datetime) -> dict[str, list[str]]:
    """RFQ numbers with a deadline in the reminder window, by company. Runs
    as the table owner (no company yet), so it filters explicitly and
    reads only IDs."""
    rows = (
        await db.execute(
            select(RFQ.organization_id, RFQ.rfq_number)
            .join(Organization, Organization.id == RFQ.organization_id)
            .where(RFQ.due_date > now, RFQ.due_date <= now + REMIND_WITHIN, Organization.is_demo.is_(False))
            .order_by(RFQ.due_date)
            .limit(MAX_RFQS_PER_RUN)
        )
    ).all()
    by_company: dict[str, list[str]] = {}
    for organization_id, rfq_number in rows:
        by_company.setdefault(organization_id, []).append(rfq_number)
    return by_company


async def _remind_rfq(
    sessions: async_sessionmaker[AsyncSession], organization_id: str, rfq_number: str, now: datetime, run: ReminderRun
) -> None:
    """One RFQ per session: a failed reminder rolls its session back, and
    the suppliers left are tried on the next run."""
    async with sessions() as db:
        await set_session_organization(db, organization_id)
        organization = await db.get(Organization, organization_id)
        rfq = await rfq_send_service.load_rfq(db, rfq_number)
        for recipient in rfq_send_service.recipients_needing_reminder(rfq, now):
            try:
                link = await rfq_send_service.remind(db, recipient, rfq=rfq, organization=organization, actor=None)
            except AppError as exc:
                logger.info("Reminder skipped for %s: %s", rfq_number, exc.code)
                return
            if link.delivery != "EMAILED":
                run.reminders_failed += 1
                return
            run.reminders_sent += 1


async def _mark_no_response(sessions: async_sessionmaker[AsyncSession], now: datetime) -> int:
    """Suppliers who let a deadline pass without answering. Grouped by
    company so each update runs under that company's row-level security."""
    async with sessions() as db:
        rows = (
            await db.execute(
                select(RFQRecipient.organization_id, RFQRecipient.id)
                .join(RFQ, RFQ.id == RFQRecipient.rfq_id)
                .where(RFQ.due_date <= now, RFQRecipient.status.in_(WAITING))
                .limit(MAX_RFQS_PER_RUN * 20)
            )
        ).all()
    by_company: dict[str, list[str]] = {}
    for organization_id, recipient_id in rows:
        by_company.setdefault(organization_id, []).append(recipient_id)

    marked = 0
    for organization_id, recipient_ids in by_company.items():
        async with sessions() as db:
            await set_session_organization(db, organization_id)
            result = await db.execute(
                update(RFQRecipient)
                .where(RFQRecipient.id.in_(recipient_ids), RFQRecipient.status.in_(WAITING))
                .values(status=RFQRecipientStatus.NO_RESPONSE)
            )
            await db.commit()
            marked += result.rowcount or 0
    return marked


async def run_due_reminders(sessions: async_sessionmaker[AsyncSession], now: datetime | None = None) -> ReminderRun:
    now = now or datetime.now(UTC)
    run = ReminderRun(email_enabled=email_enabled())
    if run.email_enabled:
        async with sessions() as db:
            due = await _due_by_company(db, now)
        run.companies = len(due)
        for organization_id, rfq_numbers in due.items():
            for rfq_number in rfq_numbers:
                await _remind_rfq(sessions, organization_id, rfq_number, now, run)
    run.marked_no_response = await _mark_no_response(sessions, now)
    logger.info(
        "Reminder run: %s sent, %s failed, %s marked no response, %s companies",
        run.reminders_sent,
        run.reminders_failed,
        run.marked_no_response,
        run.companies,
    )
    return run
