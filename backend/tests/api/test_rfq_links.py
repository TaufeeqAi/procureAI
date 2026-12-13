"""Sending RFQs and the supplier's quote page (milestone 10, part 2)."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.main import app
from app.models.notification import Notification
from app.models.organization import AuditEvent, MemberRole, Organization
from app.models.quote import Quote
from app.models.requisition import PRStatus, Requisition
from app.models.rfq import RFQ, RFQLink, RFQRecipient, RFQRecipientStatus
from app.models.sourcing import Consent
from app.models.supplier import SupplierContact
from app.services.organization_service import hash_token
from app.services.privacy import NOTICE_VERSION
from app.services.rfq_send_service import recipients_needing_reminder
from tests.api.test_isolation import _as_app_role
from tests.conftest import TEST_ORG_ID, Person, add_person

VIEWER = Person(user_id="user-viewer", subject="test|viewer", email="viewer@company-a.test", name="Vik Viewer")
B_OWNER = Person(user_id="user-b-owner", subject="test|b-owner", email="owner@company-b.test", name="Bilal B")
YEAR = datetime.now(UTC).year
PORTAL = "/api/v1/supplier-quote"


def _due(days: float = 7) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


async def _pr(client: AsyncClient, **overrides) -> str:
    body = {
        "materialName": "Gear Coupling",
        "partCode": "GC-1750",
        "quantity": 25,
        "unit": "unit",
        "drawingRequired": False,
        "requiredDate": (datetime.now(UTC) + timedelta(days=30)).date().isoformat(),
        "requestingDepartment": "Maintenance",
        "deliveryStateCode": "24",
    }
    body.update(overrides)
    response = await client.post("/api/v1/requisitions", json=body)
    assert response.status_code == 201, response.text
    return response.json()["prNumber"]


async def _supplier(client: AsyncClient, name: str, **contact) -> str:
    body: dict = {"name": name, "categories": ["Couplings"]}
    if contact:
        body["contact"] = {"name": f"{name} sales", **contact}
    response = await client.post("/api/v1/suppliers", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _three_suppliers(client: AsyncClient) -> list[str]:
    return [
        await _supplier(client, "Shree Castings", email="sales@shree.test"),
        await _supplier(client, "Patel Engineering", email="quotes@patel.test", phone="9876543210"),
        await _supplier(client, "Om Forge", phone="9123456780"),  # no email: shared by hand
    ]


async def _send(client: AsyncClient, pr: str, supplier_ids: list[str], key: str | None = None, **extra):
    headers = {"Idempotency-Key": key} if key else {}
    body = {"recipients": [{"supplierId": s} for s in supplier_ids], "dueDate": _due(), **extra}
    return await client.post(f"/api/v1/requisitions/{pr}/rfqs", json=body, headers=headers)


def _token(link: dict) -> str:
    return link["url"].split("#", 1)[1]


@pytest.fixture
async def supplier_client(client: AsyncClient):
    """A browser with no sign-in, as a supplier opening their link."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def sent(client: AsyncClient) -> dict:
    """An RFQ sent to three suppliers; their tokens by supplier ID."""
    pr = await _pr(client)
    suppliers = await _three_suppliers(client)
    response = await _send(client, pr, suppliers, key="send-rfq-0001")
    assert response.status_code == 201, response.text
    body = response.json()
    return {
        "pr": pr,
        "rfq": body["rfq"]["rfqNumber"],
        "suppliers": suppliers,
        "tokens": {link["supplierId"]: _token(link) for link in body["links"]},
    }


def _quote(**overrides) -> dict:
    body = {
        "contactName": "Anil Shah",
        "contactEmail": "Anil@Shree.test",
        "unitPrice": 4850,
        "quantity": 25,
        "freight": 1500,
        "hsnCode": "8483 40",
        "gstRatePercent": 18,
        "leadTimeDays": 21,
        "paymentTermsDays": 45,
        "validityDays": 30,
        "supplierGstin": "24AAPFU0939F1Z1",
        "remarks": "Price includes packing.",
        "acceptPrivacyNotice": True,
        "noticeVersion": NOTICE_VERSION,
    }
    body.update(overrides)
    return body


# --- sending --------------------------------------------------------------------


async def test_sending_issues_one_link_per_supplier_and_emails_those_with_an_address(
    client: AsyncClient, db_session: AsyncSession
):
    pr = await _pr(client)
    suppliers = await _three_suppliers(client)

    response = await _send(client, pr, suppliers, key="send-rfq-0001", notes="Please quote ex-works.")

    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["replayed"] is False
    assert body["rfq"]["rfqNumber"] == f"RFQ-{YEAR}-00001"
    assert body["rfq"]["notes"] == "Please quote ex-works."
    deliveries = {link["supplierName"]: link["delivery"] for link in body["links"]}
    assert deliveries == {"Shree Castings": "EMAILED", "Patel Engineering": "EMAILED", "Om Forge": "SHARE"}
    om = next(link for link in body["links"] if link["supplierName"] == "Om Forge")
    assert om["phone"] == "919123456780"  # for the WhatsApp share button
    assert "WhatsApp" in om["message"]
    assert all("/q#" in link["url"] for link in body["links"])

    recipients = {r["supplierName"]: r for r in body["rfq"]["recipients"]}
    assert recipients["Shree Castings"]["deliveryChannel"] == "EMAIL"
    assert recipients["Om Forge"]["deliveryChannel"] == "LINK"
    assert recipients["Om Forge"]["linkExpiresAt"] is not None

    # Only each token's hash is kept.
    tokens = [_token(link) for link in body["links"]]
    hashes = set((await db_session.execute(select(RFQLink.token_hash))).scalars())
    assert hashes == {hash_token(t) for t in tokens}
    assert not hashes & set(tokens)

    status = (await db_session.execute(select(Requisition.status).where(Requisition.pr_number == pr))).scalar_one()
    assert status == PRStatus.RFQ_IN_PROGRESS
    actions = (await db_session.execute(select(AuditEvent.action))).scalars().all()
    assert "rfq.sent" in actions


async def test_sending_again_with_the_same_key_replays_the_first_rfq(client: AsyncClient, db_session: AsyncSession):
    pr = await _pr(client)
    suppliers = await _three_suppliers(client)
    first = await _send(client, pr, suppliers, key="send-rfq-0001")

    again = await _send(client, pr, suppliers, key="send-rfq-0001")

    assert again.status_code == 200
    assert again.json()["replayed"] is True
    assert again.json()["links"] == []  # tokens are shown only once
    assert again.json()["rfq"]["rfqNumber"] == first.json()["rfq"]["rfqNumber"]
    assert len((await db_session.execute(select(RFQ))).scalars().all()) == 1

    other_pr = await _pr(client, materialName="Shaft")
    reused = await _send(client, other_pr, suppliers, key="send-rfq-0001")
    assert reused.status_code == 409
    assert reused.json()["code"] == "idempotency_key_reused"


async def test_an_rfq_needs_a_ready_requisition_and_sensible_input(client: AsyncClient):
    suppliers = await _three_suppliers(client)
    blocked = await _pr(client, drawingRequired=True, drawingReference="GC-1750-R2")
    ready = await _pr(client)
    unapproved = await client.post(
        "/api/v1/suppliers", json={"name": "New Vendor", "approvalStatus": "PENDING_APPROVAL", "categories": []}
    )
    assert unapproved.status_code == 201, unapproved.text

    cases = [
        (await _send(client, blocked, suppliers), 409, "requirement_incomplete"),
        (await _send(client, ready, suppliers, dueDate=_due(days=0.01)), 422, "due_date_too_soon"),
        (await _send(client, ready, suppliers, dueDate=_due(days=120)), 422, "due_date_too_late"),
        (await _send(client, ready, [unapproved.json()["id"]]), 409, "supplier_not_approved"),
        (await _send(client, ready, ["no-such-supplier"]), 404, "supplier_not_found"),
        (await _send(client, ready, [suppliers[0], suppliers[0]]), 422, None),
        (await _send(client, ready, suppliers, key="short"), 422, None),
    ]
    for response, status, code in cases:
        assert response.status_code == status, response.text
        if code:
            assert response.json()["code"] == code


async def test_viewers_cant_send_rfqs(client: AsyncClient, db_session: AsyncSession):
    await add_person(db_session, VIEWER, TEST_ORG_ID, MemberRole.VIEWER)
    pr = await _pr(client)
    suppliers = await _three_suppliers(client)

    response = await client.post(
        f"/api/v1/requisitions/{pr}/rfqs",
        json={"recipients": [{"supplierId": suppliers[0]}], "dueDate": _due()},
        headers=VIEWER.headers(),
    )

    assert response.status_code == 403


async def test_the_demo_company_never_emails(client: AsyncClient):
    token = (await client.post("/api/v1/auth/demo")).json()["token"]
    demo = {"Authorization": f"Bearer {token}"}
    supplier = (
        await client.post(
            "/api/v1/suppliers", json={"name": "Demo Vendor", "contact": {"name": "D", "email": "d@demo.test"}},
            headers=demo,
        )
    ).json()["id"]
    pr = (
        await client.post(
            "/api/v1/requisitions",
            json={
                "materialName": "Bush",
                "quantity": 5,
                "drawingRequired": False,
                "requiredDate": (datetime.now(UTC) + timedelta(days=20)).date().isoformat(),
                "requestingDepartment": "Stores",
            },
            headers=demo,
        )
    ).json()["prNumber"]

    response = await client.post(
        f"/api/v1/requisitions/{pr}/rfqs",
        json={"recipients": [{"supplierId": supplier}], "dueDate": _due()},
        headers=demo,
    )

    assert response.status_code == 201, response.text
    [link] = response.json()["links"]
    assert link["delivery"] == "SHARE"
    assert "demo" in link["message"]


# --- the supplier's page ----------------------------------------------------------


async def test_a_supplier_opens_their_link_without_signing_in(
    supplier_client: AsyncClient, sent: dict, db_session: AsyncSession
):
    token = sent["tokens"][sent["suppliers"][0]]

    response = await supplier_client.get(PORTAL, headers={"X-RFQ-Token": token})

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    view = response.json()
    assert view["buyerCompany"] == "Company A"
    assert view["supplierName"] == "Shree Castings"
    assert view["rfqNumber"] == sent["rfq"]
    assert view["materialName"] == "Gear Coupling"
    assert view["quantity"] == 25
    assert view["deliveryState"] == "Gujarat"
    assert view["state"] == "OPEN"
    assert view["privacyNotice"]["version"] == NOTICE_VERSION
    assert "Company A" in view["privacyNotice"]["text"]

    recipient = (
        await db_session.execute(select(RFQRecipient).where(RFQRecipient.supplier_id == sent["suppliers"][0]))
    ).scalar_one()
    assert recipient.status == RFQRecipientStatus.OPENED
    assert recipient.opened_at is not None


async def test_a_buyer_preview_isnt_recorded_as_opened(
    supplier_client: AsyncClient, sent: dict, db_session: AsyncSession
):
    token = sent["tokens"][sent["suppliers"][0]]

    response = await supplier_client.get(PORTAL, headers={"X-RFQ-Token": token, "X-RFQ-Preview": "true"})

    assert response.status_code == 200
    recipient = (
        await db_session.execute(select(RFQRecipient).where(RFQRecipient.supplier_id == sent["suppliers"][0]))
    ).scalar_one()
    assert recipient.status == RFQRecipientStatus.SENT
    assert recipient.opened_at is None


async def test_a_supplier_submits_one_quote(
    client: AsyncClient, supplier_client: AsyncClient, sent: dict, db_session: AsyncSession
):
    supplier_id = sent["suppliers"][0]
    headers = {"X-RFQ-Token": sent["tokens"][supplier_id]}

    response = await supplier_client.post(PORTAL, json=_quote(), headers=headers)

    assert response.status_code == 200, response.text
    view = response.json()
    assert view["state"] == "SUBMITTED"
    submitted = view["submittedQuote"]
    assert submitted["quoteReference"] == f"QT-{YEAR}-00001"
    assert submitted["unitPrice"] == {"currency": "INR", "amount": 4850.0}
    assert submitted["hsnCode"] == "848340"

    quote = (await db_session.execute(select(Quote))).scalar_one()
    assert quote.submitted_via == "SUPPLIER_LINK"
    assert quote.supplier_state_code == "24"  # from the GSTIN
    assert quote.delivery_state_code == "24"
    assert quote.validation_status == "VALID"  # usual rate, quantity as asked
    assert quote.checks == []
    assert quote.submitted_by_name == "Anil Shah"

    consent = (await db_session.execute(select(Consent))).scalar_one()
    assert consent.notice_version == NOTICE_VERSION
    assert consent.subject_email == "anil@shree.test"
    assert "Company A" in consent.notice_text

    notifications = (await db_session.execute(select(Notification.title))).scalars().all()
    assert "Quote from Shree Castings" in notifications

    rfq = (await client.get(f"/api/v1/rfqs/{sent['rfq']}")).json()
    shree = next(r for r in rfq["recipients"] if r["supplierId"] == supplier_id)
    assert shree["status"] == "RESPONDED"
    assert shree["quoteReference"] == f"QT-{YEAR}-00001"
    pr = (await client.get(f"/api/v1/requisitions/{sent['pr']}")).json()
    assert pr["requisition"]["status"] == "RESPONSES_RECEIVED"

    again = await supplier_client.post(PORTAL, json=_quote(unitPrice=4700), headers=headers)
    assert again.status_code == 409
    assert again.json()["code"] == "quote_already_submitted"
    # The page still shows what was sent.
    reopened = (await supplier_client.get(PORTAL, headers=headers)).json()
    assert reopened["state"] == "SUBMITTED"
    assert reopened["submittedQuote"]["unitPrice"]["amount"] == 4850.0


async def test_an_unusual_quote_is_sent_for_review(supplier_client: AsyncClient, sent: dict, db_session: AsyncSession):
    headers = {"X-RFQ-Token": sent["tokens"][sent["suppliers"][1]]}

    response = await supplier_client.post(
        PORTAL, json=_quote(gstRatePercent=12, quantity=20, supplierGstin=None), headers=headers
    )

    assert response.status_code == 200, response.text
    quote = (await db_session.execute(select(Quote))).scalar_one()
    assert quote.validation_status == "NEEDS_REVIEW"
    codes = {check["code"] for check in quote.checks}
    assert codes == {"gst_rate_unusual", "quantity_differs", "gst_split_unknown"}


async def test_the_privacy_notice_must_be_accepted(supplier_client: AsyncClient, sent: dict):
    headers = {"X-RFQ-Token": sent["tokens"][sent["suppliers"][0]]}

    for body in (_quote(acceptPrivacyNotice=False), _quote(noticeVersion="an-older-notice")):
        response = await supplier_client.post(PORTAL, json=body, headers=headers)
        assert response.status_code == 422
        assert response.json()["code"] == "consent_required"


async def test_quote_input_is_validated(supplier_client: AsyncClient, sent: dict):
    headers = {"X-RFQ-Token": sent["tokens"][sent["suppliers"][0]]}

    for body in (
        _quote(hsnCode="84834"),  # 5 digits
        _quote(unitPrice=0),
        _quote(gstRatePercent=55),
        _quote(supplierGstin="24AAPFU0939F1Z2"),  # bad check character
        _quote(contactName="  "),
    ):
        response = await supplier_client.post(PORTAL, json=body, headers=headers)
        assert response.status_code == 422, body


async def test_a_supplier_can_decline(
    client: AsyncClient, supplier_client: AsyncClient, sent: dict, db_session: AsyncSession
):
    supplier_id = sent["suppliers"][2]
    headers = {"X-RFQ-Token": sent["tokens"][supplier_id]}

    response = await supplier_client.post(
        f"{PORTAL}/decline", json={"reason": "  Fully booked this month. "}, headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["state"] == "DECLINED"
    assert response.json()["declinedReason"] == "Fully booked this month."
    rfq = (await client.get(f"/api/v1/rfqs/{sent['rfq']}")).json()
    om = next(r for r in rfq["recipients"] if r["supplierId"] == supplier_id)
    assert om["status"] == "DECLINED"
    assert om["declineReason"] == "Fully booked this month."

    late = await supplier_client.post(PORTAL, json=_quote(), headers=headers)
    assert late.status_code == 409
    assert late.json()["code"] == "rfq_declined"


# --- links that don't work -------------------------------------------------------


async def test_unknown_and_altered_links_are_rejected(supplier_client: AsyncClient, sent: dict):
    token = sent["tokens"][sent["suppliers"][0]]
    altered = token[:-1] + ("A" if token[-1] != "A" else "B")

    for headers in ({"X-RFQ-Token": altered}, {"X-RFQ-Token": token[:20]}, {"X-RFQ-Token": token + "x"}, {}):
        response = await supplier_client.get(PORTAL, headers=headers)
        assert response.status_code == 404, headers
        assert response.json()["code"] == "link_invalid"


async def test_a_new_link_replaces_the_old_one(
    client: AsyncClient, supplier_client: AsyncClient, sent: dict, db_session: AsyncSession
):
    supplier_id = sent["suppliers"][2]
    old = sent["tokens"][supplier_id]

    response = await client.post(f"/api/v1/rfqs/{sent['rfq']}/recipients/{supplier_id}/link")

    assert response.status_code == 200, response.text
    new = _token(response.json())
    assert new != old
    replaced = await supplier_client.get(PORTAL, headers={"X-RFQ-Token": old})
    assert replaced.status_code == 410
    assert replaced.json()["code"] == "link_replaced"
    assert (await supplier_client.get(PORTAL, headers={"X-RFQ-Token": new})).status_code == 200
    actions = (await db_session.execute(select(AuditEvent.action))).scalars().all()
    assert "rfq.link_reissued" in actions


async def test_an_expired_link_is_rejected(supplier_client: AsyncClient, sent: dict, db_session: AsyncSession):
    token = sent["tokens"][sent["suppliers"][0]]
    await db_session.execute(
        update(RFQLink)
        .where(RFQLink.token_hash == hash_token(token))
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db_session.commit()

    response = await supplier_client.get(PORTAL, headers={"X-RFQ-Token": token})

    assert response.status_code == 410
    assert response.json()["code"] == "link_expired"


async def test_a_closed_rfq_takes_no_quotes(supplier_client: AsyncClient, sent: dict, db_session: AsyncSession):
    await db_session.execute(
        update(Requisition).where(Requisition.pr_number == sent["pr"]).values(status=PRStatus.APPROVED)
    )
    await db_session.commit()
    headers = {"X-RFQ-Token": sent["tokens"][sent["suppliers"][0]]}

    for response in (
        await supplier_client.get(PORTAL, headers=headers),
        await supplier_client.post(PORTAL, json=_quote(), headers=headers),
    ):
        assert response.status_code == 410
        assert response.json()["code"] == "rfq_closed"


async def test_a_supplier_still_sees_their_quote_after_closing(
    supplier_client: AsyncClient, sent: dict, db_session: AsyncSession
):
    headers = {"X-RFQ-Token": sent["tokens"][sent["suppliers"][0]]}
    await supplier_client.post(PORTAL, json=_quote(), headers=headers)
    await db_session.execute(
        update(Requisition).where(Requisition.pr_number == sent["pr"]).values(status=PRStatus.APPROVED)
    )
    await db_session.commit()

    response = await supplier_client.get(PORTAL, headers=headers)

    assert response.status_code == 200
    assert response.json()["state"] == "SUBMITTED"


async def test_the_quote_page_is_rate_limited(supplier_client: AsyncClient, sent: dict, monkeypatch):
    monkeypatch.setattr(get_settings(), "supplier_link_rate_limit", "2/minute")
    headers = {"X-RFQ-Token": sent["tokens"][sent["suppliers"][0]]}

    statuses = [(await supplier_client.get(PORTAL, headers=headers)).status_code for _ in range(3)]

    assert statuses == [200, 200, 429]


# --- reminders ---------------------------------------------------------------------


async def test_a_reminder_emails_a_fresh_link(client: AsyncClient, supplier_client: AsyncClient, sent: dict):
    shree, _, om = sent["suppliers"]

    response = await client.post(f"/api/v1/rfqs/{sent['rfq']}/recipients/{shree}/remind")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["link"]["delivery"] == "EMAILED"
    assert body["recipient"]["remindersSent"] == 1
    assert body["recipient"]["lastRemindedAt"] is not None
    old = await supplier_client.get(PORTAL, headers={"X-RFQ-Token": sent["tokens"][shree]})
    assert old.json()["code"] == "link_replaced"

    no_email = await client.post(f"/api/v1/rfqs/{sent['rfq']}/recipients/{om}/remind")
    assert no_email.status_code == 409
    assert no_email.json()["code"] == "reminder_needs_email"


async def test_no_reminder_after_a_supplier_answers(client: AsyncClient, supplier_client: AsyncClient, sent: dict):
    patel = sent["suppliers"][1]
    await supplier_client.post(PORTAL, json=_quote(), headers={"X-RFQ-Token": sent["tokens"][patel]})

    response = await client.post(f"/api/v1/rfqs/{sent['rfq']}/recipients/{patel}/remind")

    assert response.status_code == 409
    assert response.json()["code"] == "already_answered"


def test_who_needs_an_automatic_reminder():
    now = datetime.now(UTC)

    def recipient(**overrides) -> RFQRecipient:
        values = {
            "status": RFQRecipientStatus.SENT,
            "reminders_sent": 0,
            "last_reminded_at": None,
            "contact": SupplierContact(name="A", email="a@x.test"),
        }
        values.update(overrides)
        return RFQRecipient(**values)

    waiting = recipient()
    answered = recipient(status=RFQRecipientStatus.RESPONDED)
    declined = recipient(status=RFQRecipientStatus.DECLINED)
    twice = recipient(reminders_sent=2)
    recently = recipient(last_reminded_at=now - timedelta(hours=3))
    yesterday = recipient(last_reminded_at=now - timedelta(hours=25))
    no_email = recipient(contact=SupplierContact(name="B", phone="919000000000"))
    everyone = [waiting, answered, declined, twice, recently, yesterday, no_email]

    rfq = RFQ(due_date=now + timedelta(days=1), recipients=everyone)
    assert recipients_needing_reminder(rfq, now) == [waiting, yesterday]

    rfq.due_date = now + timedelta(days=5)  # not close enough yet
    assert recipients_needing_reminder(rfq, now) == []

    rfq.due_date = now - timedelta(hours=1)  # closed
    assert recipients_needing_reminder(rfq, now) == []


# --- companies ---------------------------------------------------------------------


async def test_links_and_consents_stay_within_their_company(
    client: AsyncClient, supplier_client: AsyncClient, sent: dict, session_factory
):
    await supplier_client.post(PORTAL, json=_quote(), headers={"X-RFQ-Token": sent["tokens"][sent["suppliers"][0]]})
    async with session_factory() as setup:
        setup.add(Organization(id="org-b", name="Company B"))
        await setup.flush()
        await add_person(setup, B_OWNER, "org-b", MemberRole.OWNER)

    for table in ("rfq_links", "consents", "supplier_contacts", "sourcing_events"):
        assert _as_app_role(TEST_ORG_ID, f"SELECT count(*) FROM {table}")[0][0] > 0, table
        assert _as_app_role("org-b", f"SELECT count(*) FROM {table}")[0][0] == 0, table

    b = B_OWNER.headers("org-b")
    supplier_id = sent["suppliers"][0]
    for path in (
        f"/api/v1/rfqs/{sent['rfq']}/recipients/{supplier_id}/link",
        f"/api/v1/rfqs/{sent['rfq']}/recipients/{supplier_id}/remind",
    ):
        response = await client.post(path, headers=b)
        assert response.status_code == 404, path
    response = await client.post(
        f"/api/v1/requisitions/{sent['pr']}/rfqs",
        json={"recipients": [{"supplierId": supplier_id}], "dueDate": _due()},
        headers=b,
    )
    assert response.status_code == 404
