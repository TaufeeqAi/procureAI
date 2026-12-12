"""POST/GET /requisitions/{pr_number}/approval — the first write path."""

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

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
