"""POST/GET /requisitions/{pr_number}/approval — the first write path."""

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import AuditEvent, MemberRole
from tests.conftest import OWNER, TEST_ORG_ID, Person, add_person
from tests.factories import PR_NUMBER, seed_sourcing_scenario

URL = f"/api/v1/requisitions/{PR_NUMBER}/approval"


async def _approve(client: AsyncClient, supplier_id: str, key: str, note: str = "Best combined value."):
    return await client.post(URL, json={"supplierId": supplier_id, "note": note}, headers={"Idempotency-Key": key})


async def test_approving_the_recommended_supplier_records_the_decision(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)

    response = await _approve(client, "sup-a", "key-approve-0001")

    assert response.status_code == 201
    body = response.json()
    assert body["supplierId"] == "sup-a"
    assert body["supplierName"] == "Alpha Precision"
    assert body["requisitionStatus"] == "APPROVED"
    assert body["overridesRecommendation"] is False
    assert body["recommendedSupplierId"] == "sup-a"
    # 10 × 100 + 100 freight = 1,100 taxable; 18% GST = 198; landed 1,298.
    assert body["totalValue"] == {"currency": "INR", "amount": 1298.0}
    # The signed-in person is the approver of record.
    assert body["approvedById"] == OWNER.user_id
    assert body["approvedByName"] == OWNER.name

    fetched = await client.get(URL)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]

    timeline = (await client.get(f"/api/v1/requisitions/{PR_NUMBER}/timeline")).json()
    assert any(entry["label"] == "Decision approved" for entry in timeline["entries"])


async def test_retrying_with_the_same_key_replays_the_original_approval(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)

    first = await _approve(client, "sup-a", "key-replay-0001")
    second = await _approve(client, "sup-a", "key-replay-0001")

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]


async def test_a_second_approval_with_a_new_key_is_rejected(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    await _approve(client, "sup-a", "key-first-00001")

    response = await _approve(client, "sup-a", "key-second-0001")

    assert response.status_code == 409
    assert response.json()["code"] == "already_approved"


async def test_reusing_a_key_for_a_different_supplier_is_rejected(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    await _approve(client, "sup-a", "key-reuse-00001")

    response = await _approve(client, "sup-b", "key-reuse-00001")

    assert response.status_code == 409
    assert response.json()["code"] == "idempotency_key_reused"


async def test_approving_a_non_recommended_supplier_is_recorded_as_an_override(
    client: AsyncClient, db_session: AsyncSession
):
    await seed_sourcing_scenario(db_session)

    response = await _approve(client, "sup-b", "key-override-01", note="Price outweighs delivery risk here.")

    assert response.status_code == 201
    assert response.json()["overridesRecommendation"] is True
    assert response.json()["recommendedSupplierId"] == "sup-a"


async def test_supplier_without_a_quote_cannot_be_approved(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)

    response = await _approve(client, "sup-d", "key-noquote-001")

    assert response.status_code == 422
    assert response.json()["code"] == "supplier_not_quoted"


async def test_quote_needing_review_cannot_be_approved(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)

    response = await _approve(client, "sup-c", "key-review-0001")

    assert response.status_code == 403
    assert response.json()["code"] == "quote_not_valid"


async def test_requisition_outside_an_approvable_state_is_rejected(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session, status="RFQ_IN_PROGRESS")

    response = await _approve(client, "sup-a", "key-state-00001")

    assert response.status_code == 409
    assert response.json()["code"] == "invalid_requisition_state"


async def test_idempotency_key_header_is_required(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)

    response = await client.post(URL, json={"supplierId": "sup-a", "note": "No key."})

    assert response.status_code == 422


async def test_unapproved_requisition_has_no_approval_record(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)

    response = await client.get(URL)

    assert response.status_code == 404
    assert response.json()["code"] == "approval_not_found"


APPROVER = Person(user_id="user-approver", subject="test|approver", email="appr@company-a.test", name="Arun Approver")
BUYER = Person(user_id="user-buyer", subject="test|buyer", email="buyer@company-a.test", name="Bina Buyer")


async def _approve_as(client: AsyncClient, person: Person, key: str):
    return await client.post(
        URL,
        json={"supplierId": "sup-a", "note": "Within budget."},
        headers={**person.headers(), "Idempotency-Key": key},
    )


async def test_roles_without_approval_rights_cannot_approve(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    await add_person(db_session, BUYER, TEST_ORG_ID, MemberRole.BUYER)

    response = await _approve_as(client, BUYER, "key-buyer-0001")

    assert response.status_code == 403
    assert response.json()["code"] == "permission_denied"


async def test_an_approver_can_approve_up_to_their_limit(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    await add_person(db_session, APPROVER, TEST_ORG_ID, MemberRole.APPROVER, approval_limit=1298)

    response = await _approve_as(client, APPROVER, "key-limit-0001")

    assert response.status_code == 201
    assert response.json()["approvedByName"] == APPROVER.name
    events = (await db_session.execute(select(AuditEvent))).scalars().all()
    assert [(e.action, e.actor_user_id) for e in events] == [("requisition.approved", APPROVER.user_id)]


async def test_a_purchase_above_the_limit_is_refused(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    await add_person(db_session, APPROVER, TEST_ORG_ID, MemberRole.APPROVER, approval_limit=1000)

    response = await _approve_as(client, APPROVER, "key-limit-0002")

    assert response.status_code == 403
    assert response.json()["code"] == "approval_limit_exceeded"
    assert "1,298.00" in response.json()["message"]
    assert (await client.get(URL)).status_code == 404
