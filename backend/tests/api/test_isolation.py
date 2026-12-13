"""Company A must never see Company B's data.

Company B gets the full demo dataset (suppliers, requisitions, RFQs, quotes,
POs, deliveries, AI results, notifications); Company A gets nothing. A's
owner then asks for every one of B's records, through the API and through
raw SQL that relies on row-level security alone.
"""

import psycopg
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import MemberRole, Organization
from seed import seed as demo_data
from tests.conftest import OWNER, TEST_ORG_ID, Person, _libpq_url, add_person

COMPANY_B = "org-b"
B_OWNER = Person(user_id="user-b-owner", subject="test|b-owner", email="owner@company-b.test", name="Bilal B")

PR = "PR-2026-00983"  # has RFQ, quotes, communication and an AI recommendation
PR_WITH_PO = "PR-2026-00954"
PO = "PO-2026-001288"
RFQ = "RFQ-2026-00481"
QUOTE = "ABC-9841"
SUPPLIER = "SUP-ABC"

# Every route that names one record.
RECORD_PATHS = [
    f"/api/v1/requisitions/{PR}",
    f"/api/v1/requisitions/{PR}/requirement",
    f"/api/v1/requisitions/{PR}/timeline",
    f"/api/v1/requisitions/{PR}/communication",
    f"/api/v1/requisitions/{PR}/quotes",
    f"/api/v1/requisitions/{PR}/decision",
    f"/api/v1/requisitions/{PR}/agent-runs",
    f"/api/v1/requisitions/{PR}/intelligence",
    f"/api/v1/requisitions/{PR}/what-if",
    f"/api/v1/requisitions/{PR}/comparison-sheet",
    f"/api/v1/requisitions/{PR}/comparison-sheet.xlsx",
    f"/api/v1/requisitions/{PR_WITH_PO}",
    f"/api/v1/suppliers/{SUPPLIER}",
    f"/api/v1/rfqs/{RFQ}",
    f"/api/v1/quotes/{QUOTE}",
    f"/api/v1/purchase-orders/{PO}",
    f"/api/v1/deliveries/{PO}",
]
LIST_PATHS = [
    "/api/v1/requisitions",
    "/api/v1/suppliers",
    "/api/v1/rfqs",
    "/api/v1/quotes",
    "/api/v1/purchase-orders",
    "/api/v1/deliveries",
    "/api/v1/notifications",
]


@pytest.fixture
async def company_b(db_session: AsyncSession, session_factory, company_session) -> None:
    async with session_factory() as setup:
        setup.add(Organization(id=COMPANY_B, name="Company B"))
        await setup.flush()
        await add_person(setup, B_OWNER, COMPANY_B, MemberRole.OWNER)

    async with company_session(COMPANY_B) as session:
        await demo_data.seed_suppliers(session)
        await demo_data.seed_requisitions(session)
        await demo_data.seed_sourcing(session)
        await demo_data.seed_quotes(session)
        await demo_data.seed_purchase_orders_and_deliveries(session)
        await demo_data.seed_ai(session)
        await demo_data.seed_notifications(session)
        await session.flush()
        await demo_data.seed_sourcing_links_and_gst(session)
        await session.commit()


async def test_company_b_records_are_reachable_by_company_b(client: AsyncClient, company_b):
    """The paths below are real records, so the 404s in the next test mean
    something."""
    for path in RECORD_PATHS:
        response = await client.get(path, headers=B_OWNER.headers())
        assert response.status_code == 200, path


async def test_company_a_gets_404_for_every_company_b_record(client: AsyncClient, company_b):
    for path in RECORD_PATHS:
        response = await client.get(path)
        assert response.status_code == 404, f"{path} answered {response.status_code}: {response.text[:200]}"


async def test_company_a_lists_none_of_company_b_rows(client: AsyncClient, company_b):
    for path in LIST_PATHS:
        response = await client.get(path)
        assert response.status_code == 200, path
        assert response.json() == [], path

    search = await client.get("/api/v1/search", params={"q": "Bearing"})
    assert search.status_code == 200
    assert all(not group for group in search.json().values() if isinstance(group, list))


async def test_company_a_cannot_approve_or_run_ai_on_company_b_records(client: AsyncClient, company_b):
    approval = await client.post(
        f"/api/v1/requisitions/{PR}/approval",
        json={"supplierId": "sup-abc", "note": "Not ours."},
        headers={"Idempotency-Key": "cross-company-1"},
    )
    assert approval.status_code == 404

    ai = await client.post(f"/api/v1/ai/procurement/{PR}/ask", json={"question": "Who wins?"})
    assert ai.status_code in (400, 404)  # 400 when no model key is set; never B's data


async def test_naming_company_b_in_the_header_is_refused(client: AsyncClient, company_b):
    response = await client.get("/api/v1/requisitions", headers=OWNER.headers(COMPANY_B))

    assert response.status_code == 403
    assert response.json()["code"] == "not_a_member"


def _as_app_role(organization_id: str | None, sql: str, params: tuple = ()) -> list[tuple]:
    """Run `sql` the way the API's company-scoped transactions do, with no
    help from the ORM: only row-level security stands between companies."""
    with psycopg.connect(_libpq_url()) as conn, conn.transaction():
        conn.execute("SET LOCAL ROLE procurenix_app")
        if organization_id is not None:
            conn.execute("SELECT set_config('app.organization_id', %s, true)", (organization_id,))
        return conn.execute(sql, params).fetchall()


COMPANY_TABLES = [
    "suppliers",
    "supplier_contacts",
    "sourcing_events",
    "supplier_price_history",
    "supplier_transactions",
    "requisitions",
    "rfqs",
    "rfq_recipients",
    "quotes",
    "purchase_orders",
    "po_line_items",
    "deliveries",
    "delivery_timeline_steps",
    "delivery_exceptions",
    "communication_messages",
    "notifications",
    "agent_runs",
    "ai_recommendations",
]


async def test_row_level_security_hides_company_b_from_raw_sql(company_b):
    for table in COMPANY_TABLES:
        assert _as_app_role(COMPANY_B, f"SELECT count(*) FROM {table}")[0][0] > 0, table
        assert _as_app_role(TEST_ORG_ID, f"SELECT count(*) FROM {table}")[0][0] == 0, table
        # No company set means no rows at all, not every row.
        assert _as_app_role(None, f"SELECT count(*) FROM {table}")[0][0] == 0, table

    rows = _as_app_role(TEST_ORG_ID, "SELECT id FROM requisitions WHERE pr_number = %s", (PR,))
    assert rows == []


async def test_row_level_security_blocks_writes_into_another_company(company_b):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _as_app_role(
            TEST_ORG_ID,
            "INSERT INTO notifications (id, organization_id, severity, title, message, created_at, read) "
            "VALUES ('n-x', %s, 'SYSTEM', 't', 'm', now(), false)",
            (COMPANY_B,),
        )

    # Updates and deletes simply find nothing to change.
    assert _as_app_role(TEST_ORG_ID, "UPDATE requisitions SET material_name = 'x' RETURNING id") == []
    assert _as_app_role(TEST_ORG_ID, "DELETE FROM notifications RETURNING id") == []
    assert _as_app_role(COMPANY_B, "SELECT count(*) FROM notifications")[0][0] > 0
