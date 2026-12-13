"""Creating and editing requisitions and suppliers (milestone 10, part 1)."""

from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import AuditEvent, MemberRole, Organization
from app.models.requisition import Requisition
from app.models.sourcing import SourcingEvent
from tests.conftest import TEST_ORG_ID, Person, add_person

VIEWER = Person(user_id="user-viewer", subject="test|viewer", email="viewer@company-a.test", name="Vik Viewer")
BUYER = Person(user_id="user-buyer", subject="test|buyer", email="buyer@company-a.test", name="Bina Buyer")
YEAR = datetime.now(UTC).year


def _requisition(**overrides) -> dict:
    body = {
        "materialName": "Gear Coupling",
        "partCode": "GC-1750",
        "quantity": 25,
        "unit": "unit",
        "application": "Auxiliary drive",
        "drawingRequired": False,
        "requiredDate": (datetime.now(UTC) + timedelta(days=30)).date().isoformat(),
        "requestingDepartment": "Maintenance",
    }
    body.update(overrides)
    return body


async def _create_pr(client: AsyncClient, **overrides) -> dict:
    response = await client.post("/api/v1/requisitions", json=_requisition(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


# --- requisitions ---------------------------------------------------------------


async def test_creating_a_requisition_numbers_it_and_opens_a_sourcing_event(
    client: AsyncClient, db_session: AsyncSession
):
    await db_session.execute(update(Organization).where(Organization.id == TEST_ORG_ID).values(state_code="24"))
    await db_session.commit()

    first = await _create_pr(client)
    second = await _create_pr(client, materialName="Shaft")

    assert first["prNumber"] == f"PR-{YEAR}-00001"
    assert second["prNumber"] == f"PR-{YEAR}-00002"
    assert first["status"] == "READY_FOR_SOURCING"  # no drawing needed, so nothing blocks sourcing
    assert first["deliveryStateCode"] == "24"  # the company's state
    assert first["editable"] is True
    events = (await db_session.execute(select(SourcingEvent))).scalars().all()
    assert len(events) == 2
    actions = (await db_session.execute(select(AuditEvent.action))).scalars().all()
    assert actions.count("requisition.created") == 2


async def test_a_missing_drawing_blocks_sourcing_until_confirmed(client: AsyncClient):
    pr = await _create_pr(client, drawingRequired=True, drawingReference="GC-1750-R2")
    assert pr["status"] == "RECEIVED"
    requirement = (await client.get(f"/api/v1/requisitions/{pr['prNumber']}/requirement")).json()
    assert requirement["blockingIssues"] == ["Drawing revision has not been provided."]

    edited = await client.patch(f"/api/v1/requisitions/{pr['prNumber']}", json={"drawingRevisionAvailable": True})

    assert edited.status_code == 200
    assert edited.json()["status"] == "READY_FOR_SOURCING"
    requirement = (await client.get(f"/api/v1/requisitions/{pr['prNumber']}/requirement")).json()
    assert requirement["blockingIssues"] == []


async def test_editing_changes_only_the_fields_sent(client: AsyncClient, db_session: AsyncSession):
    pr = await _create_pr(client, notes="Original note")

    edited = await client.patch(
        f"/api/v1/requisitions/{pr['prNumber']}",
        json={"quantity": 40, "estimatedValue": {"currency": "INR", "amount": 52000}},
    )

    body = edited.json()
    assert body["material"]["quantity"] == 40
    assert body["estimatedValue"] == {"currency": "INR", "amount": 52000.0}
    assert body["notes"] == "Original note"
    assert body["material"]["materialName"] == "Gear Coupling"
    audit = (
        await db_session.execute(select(AuditEvent).where(AuditEvent.action == "requisition.updated"))
    ).scalar_one()
    assert audit.details == {"fields": ["estimated_value", "quantity"]}


async def test_a_requisition_is_locked_once_its_rfq_is_out(client: AsyncClient, db_session: AsyncSession):
    pr = await _create_pr(client)
    await db_session.execute(
        update(Requisition).where(Requisition.pr_number == pr["prNumber"]).values(status="RFQ_IN_PROGRESS")
    )
    await db_session.commit()

    response = await client.patch(f"/api/v1/requisitions/{pr['prNumber']}", json={"quantity": 99})

    assert response.status_code == 409
    assert response.json()["code"] == "requisition_locked"


async def test_requisition_input_is_validated(client: AsyncClient):
    past = (datetime.now(UTC) - timedelta(days=5)).date().isoformat()
    cases = [
        _requisition(quantity=0),
        _requisition(materialName="   "),
        _requisition(requiredDate=past),
        _requisition(deliveryStateCode="99"),
        _requisition(estimatedValue={"currency": "INR", "amount": -1}),
    ]
    for body in cases:
        response = await client.post("/api/v1/requisitions", json=body)
        assert response.status_code == 422, body


async def test_viewers_cant_create_or_edit_but_buyers_can(client: AsyncClient, db_session: AsyncSession):
    await add_person(db_session, VIEWER, TEST_ORG_ID, MemberRole.VIEWER)
    await add_person(db_session, BUYER, TEST_ORG_ID, MemberRole.BUYER)

    refused = await client.post("/api/v1/requisitions", json=_requisition(), headers=VIEWER.headers())
    allowed = await client.post("/api/v1/requisitions", json=_requisition(), headers=BUYER.headers())

    assert refused.status_code == 403
    assert refused.json()["code"] == "permission_denied"
    assert allowed.status_code == 201


async def test_demo_visitors_can_create_in_the_demo_company_within_a_limit(client: AsyncClient, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "demo_write_rate_limit", "2/hour")
    token = (await client.post("/api/v1/auth/demo")).json()["token"]
    demo = {"Authorization": f"Bearer {token}"}

    statuses = [
        (await client.post("/api/v1/requisitions", json=_requisition(), headers=demo)).status_code for _ in range(3)
    ]

    assert statuses == [201, 201, 429]


# --- suppliers --------------------------------------------------------------------


async def test_adding_a_supplier_with_a_contact(client: AsyncClient, db_session: AsyncSession):
    response = await client.post(
        "/api/v1/suppliers",
        json={
            "name": "Shree Castings",
            "categories": ["Castings", " castings ", "Housings"],
            "gstin": "27aapfu0939f1zv",
            "contact": {"name": "Anil", "email": "Anil@Shree.test", "phone": "98765 43210"},
        },
    )

    assert response.status_code == 201, response.text
    supplier = response.json()
    assert supplier["code"] == "SUP-0001"
    assert supplier["stateCode"] == "27"  # from the GSTIN
    assert supplier["categories"] == ["Castings", "Housings"]
    assert supplier["performance"] is None
    assert supplier["scoreBreakdown"] is None  # no history, so no score
    [contact] = supplier["contacts"]
    assert contact["email"] == "anil@shree.test"
    assert contact["phone"] == "919876543210"
    assert contact["isPrimary"] is True
    assert contact["obtainedVia"] == "ADDED_BY_BUYER"

    detail = await client.get("/api/v1/suppliers/SUP-0001")
    assert detail.status_code == 200
    assert detail.json()["performance"] is None


async def test_supplier_input_is_validated(client: AsyncClient):
    cases = [
        {"name": "Bad GSTIN", "gstin": "27AAPFU0939F1ZA"},  # wrong check character
        {"name": "Wrong state", "gstin": "27AAPFU0939F1ZV", "stateCode": "24"},
        {"name": "No way to reach", "contact": {"name": "Ravi"}},
        {"name": "Bad email", "contact": {"name": "Ravi", "email": "ravi@"}},
        {"name": ""},
    ]
    for body in cases:
        response = await client.post("/api/v1/suppliers", json=body)
        assert response.status_code == 422, body


async def test_duplicate_suppliers_are_refused(client: AsyncClient):
    await client.post("/api/v1/suppliers", json={"name": "Shree Castings", "code": "SHREE"})

    same_name = await client.post("/api/v1/suppliers", json={"name": "shree castings"})
    same_code = await client.post("/api/v1/suppliers", json={"name": "Other", "code": "shree"})

    assert same_name.json()["code"] == "supplier_exists"
    assert same_code.json()["code"] == "supplier_code_taken"
    assert same_name.status_code == same_code.status_code == 409


async def test_managing_contacts_keeps_one_primary(client: AsyncClient):
    await client.post("/api/v1/suppliers", json={"name": "Shree", "contact": {"name": "Anil", "email": "a@s.test"}})

    added = await client.post(
        "/api/v1/suppliers/SUP-0001/contacts", json={"name": "Bela", "phone": "+91 99999 00000", "isPrimary": True}
    )
    contacts = added.json()["contacts"]
    assert [(c["name"], c["isPrimary"]) for c in contacts] == [("Bela", True), ("Anil", False)]

    anil = next(c for c in contacts if c["name"] == "Anil")
    cleared = await client.patch(f"/api/v1/suppliers/SUP-0001/contacts/{anil['id']}", json={"email": None})
    assert cleared.status_code == 409
    assert cleared.json()["code"] == "contact_unreachable"

    bela = next(c for c in contacts if c["name"] == "Bela")
    removed = await client.delete(f"/api/v1/suppliers/SUP-0001/contacts/{bela['id']}")
    assert [(c["name"], c["isPrimary"]) for c in removed.json()["contacts"]] == [("Anil", True)]


async def test_editing_a_supplier(client: AsyncClient):
    await client.post("/api/v1/suppliers", json={"name": "Shree"})

    edited = await client.patch("/api/v1/suppliers/SUP-0001", json={"gstin": "27AAPFU0939F1ZV", "name": "Shree Ltd"})

    assert edited.status_code == 200
    assert edited.json()["name"] == "Shree Ltd"
    assert edited.json()["stateCode"] == "27"


# --- import -------------------------------------------------------------------------

CSV = (
    "Supplier name,GST No,Categories,Contact person,Email,WhatsApp\n"
    "Shree Castings,27AAPFU0939F1ZV,Castings;Housings,Anil,anil@shree.test,9876543210\n"
    "Patel Forge,,Forgings,,,\n"
    "shree castings,,,,,\n"
)


async def test_import_previews_then_creates(client: AsyncClient, db_session: AsyncSession):
    files = {"file": ("suppliers.csv", CSV.encode(), "text/csv")}

    preview = await client.post("/api/v1/suppliers/import", files=files)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["applied"] is False
    assert [r["status"] for r in body["rows"]] == ["create", "create", "skip"]
    assert (await client.get("/api/v1/suppliers")).json() == []

    applied = (await client.post("/api/v1/suppliers/import?dryRun=false", files=files)).json()
    assert applied["applied"] is True
    assert applied["created"] == 2

    suppliers = {s["name"]: s for s in (await client.get("/api/v1/suppliers")).json()}
    assert set(suppliers) == {"Shree Castings", "Patel Forge"}
    shree = suppliers["Shree Castings"]
    assert shree["stateCode"] == "27"
    assert shree["contacts"][0]["obtainedVia"] == "IMPORTED"
    assert shree["contacts"][0]["phone"] == "919876543210"
    assert sorted(s["code"] for s in suppliers.values()) == ["SUP-0001", "SUP-0002"]

    again = (await client.post("/api/v1/suppliers/import?dryRun=false", files=files)).json()
    assert again["created"] == 0
    assert [r["status"] for r in again["rows"]] == ["skip", "skip", "skip"]


async def test_an_import_with_errors_creates_nothing(client: AsyncClient):
    bad = "Name,GSTIN\nGood Supplier,\nBad Supplier,27AAPFU0939F1ZA\n"

    result = await client.post(
        "/api/v1/suppliers/import?dryRun=false", files={"file": ("s.csv", bad.encode(), "text/csv")}
    )

    body = result.json()
    assert body["applied"] is False
    assert body["errors"] == 1
    assert body["rows"][1]["row"] == 3
    assert "check it for typos" in body["rows"][1]["message"]
    assert (await client.get("/api/v1/suppliers")).json() == []


async def test_import_reads_excel_and_refuses_other_files(client: AsyncClient):
    import io

    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Name", "Phone"])
    sheet.append(["Excel Supplier", 9876543210])
    buffer = io.BytesIO()
    workbook.save(buffer)
    xlsx = buffer.getvalue()

    excel = await client.post("/api/v1/suppliers/import", files={"file": ("s.xlsx", xlsx, "application/octet-stream")})
    other = await client.post("/api/v1/suppliers/import", files={"file": ("s.pdf", b"%PDF", "application/pdf")})
    no_name = await client.post("/api/v1/suppliers/import", files={"file": ("s.csv", b"Email\na@b.test\n", "text/csv")})

    assert excel.json()["rows"] == [{"row": 2, "name": "Excel Supplier", "status": "create", "message": None}]
    assert other.status_code == 422
    assert other.json()["code"] == "import_wrong_type"
    assert no_name.json()["code"] == "import_no_name_column"
