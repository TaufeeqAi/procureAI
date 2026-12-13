from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.quote import Quote
from tests.factories import PR_NUMBER, seed_sourcing_scenario


async def test_lists_quotes_well_above_the_suppliers_average(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    # Every supplier's historical average is 100; push Alpha's quote to 110.
    await db_session.execute(update(Quote).where(Quote.id == "q-a").values(unit_price_amount=110))
    await db_session.commit()

    response = await client.get("/api/v1/negotiation-opportunities")

    assert response.status_code == 200
    assert response.json() == [
        {
            "prNumber": PR_NUMBER,
            "materialName": "Bearing Housing",
            "supplierId": "sup-a",
            "supplierName": "Alpha Precision",
            "quoteReference": "Q-A",
            "quotedUnitPrice": {"currency": "INR", "amount": 110.0},
            "averageUnitPrice": {"currency": "INR", "amount": 100.0},
            "variancePercent": 10.0,
        }
    ]
    dashboard = (await client.get("/api/v1/dashboard")).json()
    assert dashboard["aiOpportunities"]["negotiationCount"] == 1


async def test_quotes_within_three_percent_are_not_listed(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    await db_session.execute(update(Quote).where(Quote.id == "q-a").values(unit_price_amount=103))
    await db_session.commit()

    response = await client.get("/api/v1/negotiation-opportunities")

    assert response.json() == []
