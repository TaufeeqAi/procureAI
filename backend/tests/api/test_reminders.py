"""The scheduled reminder job (milestone 10, part 4)."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.rfq import RFQ, RFQRecipient, RFQRecipientStatus
from app.services import rfq_send_service
from app.services.email_service import EmailNotSent
from tests.api.test_rfq_links import PORTAL, _quote, sent, supplier_client  # noqa: F401  (fixtures)

RUN = "/api/v1/internal/reminders/run"
SECRET = "test-cron-secret-0123456789abcdef-0123"


@pytest.fixture
def cron(monkeypatch) -> dict[str, str]:
    monkeypatch.setattr(get_settings(), "cron_secret", SECRET)
    return {"X-Cron-Secret": SECRET}


async def _set_due(db: AsyncSession, rfq_number: str, due: datetime) -> None:
    await db.execute(update(RFQ).where(RFQ.rfq_number == rfq_number).values(due_date=due))
    await db.commit()


async def _recipients(db: AsyncSession) -> dict[str, RFQRecipient]:
    rows = (await db.execute(select(RFQRecipient).execution_options(populate_existing=True))).scalars()
    return {r.supplier_id: r for r in rows}


async def test_the_job_is_hidden_without_a_secret_and_refuses_a_wrong_one(client: AsyncClient, monkeypatch):
    assert (await client.post(RUN)).status_code == 404

    monkeypatch.setattr(get_settings(), "cron_secret", SECRET)
    assert (await client.post(RUN)).status_code == 401
    assert (await client.post(RUN, headers={"X-Cron-Secret": SECRET[:-1] + "x"})).status_code == 401
    assert (await client.post(RUN, headers={"X-Cron-Secret": SECRET})).status_code == 200


async def test_suppliers_who_havent_answered_are_reminded_once_a_day(
    client: AsyncClient, supplier_client: AsyncClient, sent: dict, db_session: AsyncSession, cron: dict  # noqa: F811
):
    shree, patel, om = sent["suppliers"]
    await supplier_client.post(PORTAL, json=_quote(), headers={"X-RFQ-Token": sent["tokens"][shree]})
    await _set_due(db_session, sent["rfq"], datetime.now(UTC) + timedelta(days=1))

    response = await client.post(RUN, headers=cron)

    assert response.status_code == 200, response.text
    # Shree has quoted and Om has no email address: only Patel is reminded.
    assert response.json() == {
        "remindersSent": 1,
        "remindersFailed": 0,
        "markedNoResponse": 0,
        "companies": 1,
        "emailEnabled": True,
    }
    recipients = await _recipients(db_session)
    assert recipients[patel].reminders_sent == 1
    assert recipients[patel].last_reminded_at is not None
    assert recipients[om].reminders_sent == 0
    old = await supplier_client.get(PORTAL, headers={"X-RFQ-Token": sent["tokens"][patel]})
    assert old.json()["code"] == "link_replaced"  # the reminder carried a fresh link

    again = await client.post(RUN, headers=cron)
    assert again.json()["remindersSent"] == 0  # reminded less than a day ago


async def test_rfqs_not_yet_close_to_their_deadline_are_left_alone(
    client: AsyncClient, sent: dict, db_session: AsyncSession, cron: dict  # noqa: F811
):
    response = await client.post(RUN, headers=cron)  # due in a week

    assert response.json()["remindersSent"] == 0
    assert all(r.reminders_sent == 0 for r in (await _recipients(db_session)).values())


async def test_a_failed_reminder_keeps_the_suppliers_link_working(
    client: AsyncClient, supplier_client: AsyncClient, sent: dict, db_session: AsyncSession, cron: dict, monkeypatch  # noqa: F811
):
    async def refuse(*_args, **_kwargs):
        raise EmailNotSent("The email service refused the message (HTTP 500).")

    monkeypatch.setattr(rfq_send_service, "send_email", refuse)
    await _set_due(db_session, sent["rfq"], datetime.now(UTC) + timedelta(hours=20))

    response = await client.post(RUN, headers=cron)

    assert response.json()["remindersSent"] == 0
    assert response.json()["remindersFailed"] >= 1
    for supplier_id, token in sent["tokens"].items():
        page = await supplier_client.get(PORTAL, headers={"X-RFQ-Token": token})
        assert page.status_code == 200, supplier_id
    assert all(r.reminders_sent == 0 for r in (await _recipients(db_session)).values())


async def test_suppliers_who_miss_the_deadline_are_marked_no_response(
    client: AsyncClient, supplier_client: AsyncClient, sent: dict, db_session: AsyncSession, cron: dict, monkeypatch  # noqa: F811
):
    shree, patel, om = sent["suppliers"]
    await supplier_client.post(PORTAL, json=_quote(), headers={"X-RFQ-Token": sent["tokens"][shree]})
    await supplier_client.post(f"{PORTAL}/decline", json={}, headers={"X-RFQ-Token": sent["tokens"][om]})
    await _set_due(db_session, sent["rfq"], datetime.now(UTC) - timedelta(hours=1))
    monkeypatch.setattr(get_settings(), "email_provider", "none")  # marking needs no email

    response = await client.post(RUN, headers=cron)

    assert response.json()["markedNoResponse"] == 1
    assert response.json()["emailEnabled"] is False
    recipients = await _recipients(db_session)
    assert recipients[patel].status == RFQRecipientStatus.NO_RESPONSE
    assert recipients[shree].status == RFQRecipientStatus.RESPONDED
    assert recipients[om].status == RFQRecipientStatus.DECLINED
